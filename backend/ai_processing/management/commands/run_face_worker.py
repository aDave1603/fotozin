"""Run the single local CPU worker that consumes face-processing jobs."""

import os
import time
from contextlib import contextmanager

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_processing.models import (
    FaceJobPhotoStatus,
    FaceJobStatus,
    FaceProcessingJob,
    FaceProcessingJobPhoto,
)
from ai_processing.services import process_face_job, purge_expired_face_data
from galleries.models import AIProcessingStatus, Photo


@contextmanager
def worker_lock():
    lock_path = settings.BASE_DIR / ".face_processing_worker.lock"
    lock_file = lock_path.open("a+b")
    locked = False
    try:
        lock_file.seek(0, 2)
        if lock_file.tell() == 0:
            lock_file.write(b"0")
            lock_file.flush()
        lock_file.seek(0)
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                locked = True
            except OSError as exc:
                raise CommandError("A face-processing worker is already running.") from exc
        else:
            import fcntl

            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except OSError as exc:
                raise CommandError("A face-processing worker is already running.") from exc
        yield
    finally:
        if not lock_file.closed:
            if locked and os.name == "nt":
                import msvcrt

                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            elif locked:
                import fcntl

                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            lock_file.close()


def recover_interrupted_jobs():
    with transaction.atomic():
        interrupted = FaceProcessingJob.objects.filter(
            status=FaceJobStatus.PROCESSING
        )
        job_ids = list(interrupted.values_list("pk", flat=True))
        interrupted.update(
            status=FaceJobStatus.QUEUED,
            started_at=None,
            cancel_requested=False,
            error_message="Worker restarted; this job was safely re-queued.",
        )
        FaceProcessingJobPhoto.objects.filter(
            job_id__in=job_ids,
            status=FaceJobPhotoStatus.PROCESSING,
        ).update(
            status=FaceJobPhotoStatus.QUEUED,
            started_at=None,
            error_message="Worker restarted; this image was safely re-queued.",
        )
        Photo.objects.filter(
            face_processing_records__job_id__in=job_ids,
            face_processing_records__status=FaceJobPhotoStatus.QUEUED,
            ai_status=AIProcessingStatus.PROCESSING,
        ).update(ai_status=AIProcessingStatus.PENDING)


class Command(BaseCommand):
    help = "Process queued face detection and grouping jobs using local CPU inference."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process at most one queued job, then exit.",
        )
        parser.add_argument(
            "--poll-seconds",
            type=float,
            default=5,
            help="Seconds to wait when the queue is empty.",
        )

    def handle(self, *args, **options):
        poll_seconds = options["poll_seconds"]
        if poll_seconds <= 0:
            raise CommandError("--poll-seconds must be greater than zero.")
        with worker_lock():
            recover_interrupted_jobs()
            next_cleanup = 0
            self.stdout.write("Face worker started. Press Ctrl+C to stop.")
            while True:
                if time.monotonic() >= next_cleanup:
                    purged = purge_expired_face_data()
                    if purged:
                        self.stdout.write(
                            f"Retention cleanup removed face data for "
                            f"{len(purged)} event(s)."
                        )
                    next_cleanup = time.monotonic() + 24 * 60 * 60
                job_id = (
                    FaceProcessingJob.objects.filter(status=FaceJobStatus.QUEUED)
                    .order_by("created_at")
                    .values_list("pk", flat=True)
                    .first()
                )
                if job_id is not None:
                    processed = process_face_job(job_id)
                    if processed:
                        self.stdout.write(f"Processed face job {job_id}.")
                    if options["once"]:
                        break
                elif options["once"]:
                    self.stdout.write("No queued face-processing jobs.")
                    break
                else:
                    time.sleep(poll_seconds)

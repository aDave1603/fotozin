from django.core.management.base import BaseCommand

from ai_processing.services import purge_expired_face_data


class Command(BaseCommand):
    help = "Remove event face features and groups that passed the configured retention period."

    def handle(self, *args, **options):
        purged = purge_expired_face_data()
        if not purged:
            self.stdout.write("No expired face data found.")
            return
        removed_faces = sum(face_count for _, face_count in purged)
        self.stdout.write(
            f"Purged {removed_faces} face detections from {len(purged)} event(s)."
        )

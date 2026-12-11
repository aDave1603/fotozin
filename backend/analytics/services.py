from django.db.models import Count, Sum
from django.utils import timezone
from datetime import timedelta

from analytics.models import ActivityLog, ActivityType, GalleryVisit, GalleryVisitType, hash_gallery_session


def log_activity(studio, activity_type, description, actor=None, event=None, metadata=None):
    if not studio:
        return None
    return ActivityLog.objects.create(
        studio=studio,
        actor=actor,
        event=event,
        activity_type=activity_type,
        description=description[:300],
        metadata=metadata or {},
    )


def record_gallery_visit(event, session_id, qr_code=None):
    if not event or not session_id:
        return None
    session_hash = hash_gallery_session(session_id)
    recent_threshold = timezone.now() - timedelta(minutes=15)
    existing = GalleryVisit.objects.filter(
        event=event,
        session_hash=session_hash,
        visited_at__gte=recent_threshold,
    )
    if qr_code:
        existing = existing.filter(qr_code=qr_code)
    else:
        existing = existing.filter(qr_code__isnull=True)
    if existing.exists():
        return None
    return GalleryVisit.objects.create(
        studio=event.studio,
        event=event,
        qr_code=qr_code,
        access_type=(
            GalleryVisitType.QR if qr_code else GalleryVisitType.DIRECT
        ),
        session_hash=session_hash,
    )

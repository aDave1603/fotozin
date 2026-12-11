from datetime import datetime, timedelta
from decimal import Decimal

from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q, Sum
from django.db.models.functions import TruncDay, TruncMonth
from django.http import Http404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import PhotographerStudio, StudioMembership, StudioMemberRole, User, UserRole
from ai_processing.models import (
    DetectedFace,
    FaceJobStatus,
    FaceProcessingJob,
    PersonGroup,
)
from analytics.models import ActivityLog, GalleryVisit
from common.permissions import (
    has_active_studio_membership,
    is_super_admin,
)
from events.models import Event, EventStatus
from galleries.models import DownloadLog, MediaType, Photo, UploadBatchFile, UploadBatchFileStatus
from subscriptions.models import (
    Payment,
    PaymentStatus,
    StudioSubscription,
    SubscriptionStatus,
)
from subscriptions.usage import actual_media_storage_bytes, usage_snapshot


def parse_date_range(request):
    preset = request.query_params.get("range", "")
    now = timezone.now()
    end = now
    start = None
    if preset in ("7d", "30d", "90d", "180d", "365d"):
        days = int(preset[:-1])
        start = now - timedelta(days=days)
    elif preset:
        start_value = request.query_params.get("start")
        end_value = request.query_params.get("end")
        if preset != "custom" or not start_value or not end_value:
            raise ValidationError(
                {"range": "Use 7d, 30d, 90d, 180d, 365d, or custom with start/end."}
            )
        start_date = parse_date(start_value)
        end_date = parse_date(end_value)
        if not start_date or not end_date or start_date > end_date:
            raise ValidationError({"range": "Provide a valid custom date range."})
        start = datetime.combine(
            start_date,
            datetime.min.time(),
            tzinfo=timezone.get_current_timezone(),
        )
        end = datetime.combine(
            end_date,
            datetime.max.time(),
            tzinfo=timezone.get_current_timezone(),
        )
    return start, end


def monthly_series(queryset, date_field):
    rows = (
        queryset
        .annotate(period=TruncMonth(date_field))
        .values("period")
        .annotate(count=Count("id"))
        .order_by("period")
    )
    return [
        {
            "period": row["period"].date().isoformat(),
            "count": row["count"],
        }
        for row in rows
    ]


def studio_from_request(request, studio_id=None, manage=False):
    studio_id = studio_id or request.query_params.get("studio_id")
    from common.permissions import accessible_studios

    studios = accessible_studios(request.user)
    if studio_id:
        try:
            studio = studios.get(pk=studio_id)
        except (PhotographerStudio.DoesNotExist, ValueError) as exc:
            raise Http404 from exc
    else:
        studio = request.user.studio
        if studio is None or not studios.filter(pk=studio.pk).exists():
            raise Http404
    if not is_super_admin(request.user) and not has_active_studio_membership(
        request.user,
        studio,
    ):
        raise Http404
    return studio


class SuperAdminOverviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")
        studios = PhotographerStudio.objects.all()
        photographer_users = User.objects.filter(role=UserRole.PHOTOGRAPHER)
        events = Event.objects.all()
        photos = Photo.objects.filter(is_deleted=False)
        subscriptions = StudioSubscription.objects.all()
        payments = Payment.objects.all()
        successful = payments.filter(status=PaymentStatus.SUCCESS)
        storage_bytes = sum(
            actual_media_storage_bytes(studio)
            for studio in studios.iterator()
        )
        plan_distribution = list(
            subscriptions.values("plan__name")
            .annotate(count=Count("id"))
            .order_by("plan__name")
        )
        status_distribution = list(
            subscriptions.values("status")
            .annotate(count=Count("id"))
            .order_by("status")
        )
        return Response(
            {
                "platform": {
                    "total_studios": studios.count(),
                    "active_studios": studios.filter(is_active=True).count(),
                    "inactive_studios": studios.filter(is_active=False).count(),
                    "total_photographers": photographer_users.count(),
                    "active_photographers": photographer_users.filter(is_active=True).count(),
                    "total_events": events.count(),
                    "published_events": events.filter(status=EventStatus.PUBLISHED).count(),
                    "archived_events": events.filter(status=EventStatus.ARCHIVED).count(),
                    "total_photos": photos.filter(media_type=MediaType.IMAGE).count(),
                    "total_videos": photos.filter(media_type=MediaType.VIDEO).count(),
                    "total_storage_bytes": storage_bytes,
                },
                "subscriptions": {
                    "active": subscriptions.filter(status=SubscriptionStatus.ACTIVE).count(),
                    "trial": subscriptions.filter(status=SubscriptionStatus.TRIALING).count(),
                    "expired": subscriptions.filter(status=SubscriptionStatus.EXPIRED).count(),
                    "cancelled": subscriptions.filter(status=SubscriptionStatus.CANCELLED).count(),
                    "past_due": subscriptions.filter(status=SubscriptionStatus.PAST_DUE).count(),
                    "plan_distribution": [
                        {"name": row["plan__name"], "count": row["count"]}
                        for row in plan_distribution
                    ],
                    "status_distribution": [
                        {"status": row["status"], "count": row["count"]}
                        for row in status_distribution
                    ],
                },
                "payments": {
                    "successful": successful.count(),
                    "failed": payments.filter(status=PaymentStatus.FAILED).count(),
                    "refunded": payments.filter(status=PaymentStatus.REFUNDED).count(),
                    "collected_revenue": successful.aggregate(
                        total=Sum("amount")
                    )["total"] or Decimal("0"),
                },
            }
        )


class SuperAdminAnalyticsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")
        start, end = parse_date_range(request)
        studios = PhotographerStudio.objects.all()
        users = User.objects.filter(role=UserRole.PHOTOGRAPHER)
        events = Event.objects.all()
        payments = Payment.objects.filter(status=PaymentStatus.SUCCESS)
        if start:
            studios = studios.filter(created_at__gte=start, created_at__lte=end)
            users = users.filter(created_at__gte=start, created_at__lte=end)
            events = events.filter(created_at__gte=start, created_at__lte=end)
            payments = payments.filter(paid_at__gte=start, paid_at__lte=end)

        studio_series = monthly_series(studios, "created_at")
        user_series = monthly_series(users, "created_at")
        event_series = monthly_series(events, "created_at")
        revenue_rows = (
            payments.annotate(period=TruncMonth("paid_at"))
            .values("period")
            .annotate(total=Sum("amount"))
            .order_by("period")
        )
        revenue_series = [
            {
                "period": row["period"].date().isoformat(),
                "amount": str(row["total"] or Decimal("0")),
            }
            for row in revenue_rows
        ]
        storage = [
            {
                "studio_id": str(studio.pk),
                "studio_name": studio.name,
                "storage_bytes": actual_media_storage_bytes(studio),
            }
            for studio in PhotographerStudio.objects.filter(is_active=True).iterator()
        ]
        return Response(
            {
                "studio_registrations": studio_series,
                "photographer_registrations": user_series,
                "event_creations": event_series,
                "monthly_revenue": revenue_series,
                "storage_by_studio": storage,
            }
        )


class SuperAdminStudioListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")
        studios = PhotographerStudio.objects.select_related("owner").all()
        search = request.query_params.get("search", "").strip()
        if search:
            studios = studios.filter(
                Q(name__icontains=search)
                | Q(slug__icontains=search)
                | Q(owner__email__icontains=search)
            )
        if request.query_params.get("status") == "active":
            studios = studios.filter(is_active=True)
        elif request.query_params.get("status") == "inactive":
            studios = studios.filter(is_active=False)
        plan = request.query_params.get("plan", "").strip()
        if plan:
            studios = studios.filter(subscriptions__plan_id=plan)

        studios = studios.distinct().order_by("name")
        page = Paginator(studios, 20).get_page(request.query_params.get("page"))
        results = []
        for studio in page.object_list:
            subscription = (
                StudioSubscription.objects.filter(studio=studio)
                .select_related("plan")
                .order_by("-start_date")
                .first()
            )
            results.append(
                {
                    "id": str(studio.pk),
                    "name": studio.name,
                    "owner": studio.owner.email,
                    "photographer_count": StudioMembership.objects.filter(
                        studio=studio,
                        is_active=True,
                        member_role__in=[
                            StudioMemberRole.OWNER,
                            StudioMemberRole.PHOTOGRAPHER,
                        ],
                    ).count(),
                    "event_count": Event.objects.filter(studio=studio).count(),
                    "storage_bytes": actual_media_storage_bytes(studio),
                    "subscription_plan": subscription.plan.name if subscription else None,
                    "subscription_status": subscription.status if subscription else None,
                    "created_at": studio.created_at,
                    "is_active": studio.is_active,
                }
            )
        return Response(
            {
                "count": page.paginator.count,
                "page": page.number,
                "pages": page.paginator.num_pages,
                "results": results,
            }
        )


class SuperAdminPhotographerListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")

        photographers = User.objects.filter(role=UserRole.PHOTOGRAPHER)
        search = request.query_params.get("search", "").strip()
        if search:
            photographers = photographers.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(email__icontains=search)
                | Q(username__icontains=search)
                | Q(phone__icontains=search)
                | Q(studio_memberships__studio__name__icontains=search)
                | Q(owned_studios__name__icontains=search)
            )
        account_status = request.query_params.get("status", "")
        if account_status == "active":
            photographers = photographers.filter(is_active=True)
        elif account_status == "inactive":
            photographers = photographers.filter(is_active=False)

        photographers = photographers.distinct().order_by("-date_joined", "email")
        page = Paginator(
            photographers.prefetch_related(
                Prefetch(
                    "studio_memberships",
                    queryset=StudioMembership.objects.select_related("studio").order_by(
                        "studio__name",
                        "joined_at",
                    ),
                )
            ),
            20,
        ).get_page(request.query_params.get("page"))
        results = []
        for photographer in page.object_list:
            results.append(
                {
                    "id": str(photographer.pk),
                    "full_name": photographer.get_full_name(),
                    "username": photographer.username,
                    "email": photographer.email,
                    "phone": photographer.phone,
                    "is_active": photographer.is_active,
                    "is_verified": photographer.is_verified,
                    "date_joined": photographer.date_joined,
                    "studios": [
                        {
                            "membership_id": str(membership.pk),
                            "id": str(membership.studio_id),
                            "name": membership.studio.name,
                            "email": membership.studio.email,
                            "phone": membership.studio.phone,
                            "city": membership.studio.city,
                            "country": membership.studio.country,
                            "is_active": membership.studio.is_active,
                            "role": membership.member_role,
                            "membership_active": membership.is_active,
                            "joined_at": membership.joined_at,
                        }
                        for membership in photographer.studio_memberships.all()
                    ],
                }
            )
        return Response(
            {
                "count": page.paginator.count,
                "page": page.number,
                "pages": page.paginator.num_pages,
                "results": results,
            }
        )


class SuperAdminStudioDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, studio_id):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")
        try:
            studio = PhotographerStudio.objects.get(pk=studio_id)
        except (PhotographerStudio.DoesNotExist, ValueError) as exc:
            raise Http404 from exc
        return Response(
            {
                "studio": {
                    "id": str(studio.pk),
                    "name": studio.name,
                    "slug": studio.slug,
                    "owner": studio.owner.email,
                    "is_active": studio.is_active,
                    "created_at": studio.created_at,
                },
                "usage": usage_snapshot(studio),
            }
        )

    def patch(self, request, studio_id):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")
        try:
            studio = PhotographerStudio.objects.get(pk=studio_id)
        except (PhotographerStudio.DoesNotExist, ValueError) as exc:
            raise Http404 from exc
        if set(request.data) != {"is_active"} or not isinstance(
            request.data["is_active"], bool
        ):
            raise ValidationError({"is_active": "Provide a boolean is_active value."})
        studio.is_active = request.data["is_active"]
        studio.save(update_fields=["is_active", "updated_at"])
        return Response(
            {
                "id": str(studio.pk),
                "name": studio.name,
                "is_active": studio.is_active,
            }
        )


class PhotographerStudioOverviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        studio = studio_from_request(request)
        events = Event.objects.filter(studio=studio)
        media = Photo.objects.filter(studio=studio, is_deleted=False)
        upload_files = UploadBatchFile.objects.filter(batch__studio=studio)
        event_ids = events.values("pk")
        subscription_usage = usage_snapshot(studio)
        subscription_value = subscription_usage.get("subscription")
        plan_value = subscription_usage.get("plan")
        subscription_payload = (
            {
                "id": str(subscription_value.pk),
                "status": subscription_value.status,
                "billing_cycle": subscription_value.billing_cycle,
                "start_date": subscription_value.start_date,
                "end_date": subscription_value.end_date,
                "trial_end_date": subscription_value.trial_end_date,
                "auto_renew": subscription_value.auto_renew,
                "plan": (
                    {
                        "id": str(plan_value.pk),
                        "name": plan_value.name,
                        "slug": plan_value.slug,
                        "price": str(plan_value.price),
                        "currency": plan_value.currency,
                    }
                    if plan_value
                    else None
                ),
            }
            if subscription_value
            else None
        )
        return Response(
            {
                "studio": {
                    "id": str(studio.pk),
                    "name": studio.name,
                    "is_active": studio.is_active,
                },
                "events": {
                    "total": events.count(),
                    "active": events.exclude(status=EventStatus.ARCHIVED).count(),
                    "published": events.filter(status=EventStatus.PUBLISHED).count(),
                    "draft": events.filter(status=EventStatus.DRAFT).count(),
                    "archived": events.filter(status=EventStatus.ARCHIVED).count(),
                },
                "media": {
                    "photos": media.filter(media_type=MediaType.IMAGE).count(),
                    "videos": media.filter(media_type=MediaType.VIDEO).count(),
                    "published_photos": media.filter(
                        media_type=MediaType.IMAGE,
                        is_published=True,
                    ).count(),
                    "published_videos": media.filter(
                        media_type=MediaType.VIDEO,
                        is_published=True,
                    ).count(),
                    "storage_bytes": actual_media_storage_bytes(studio),
                    "uploads_completed": upload_files.filter(
                        status=UploadBatchFileStatus.COMPLETED
                    ).count(),
                    "uploads_failed": upload_files.filter(
                        status=UploadBatchFileStatus.FAILED
                    ).count(),
                },
                "ai": {
                    "detected_faces": DetectedFace.objects.filter(
                        studio=studio
                    ).count(),
                    "person_groups": PersonGroup.objects.filter(
                        studio=studio,
                        is_hidden=False,
                    ).count(),
                    "groups_needing_review": PersonGroup.objects.filter(
                        studio=studio,
                        is_hidden=False,
                        is_confirmed=False,
                    ).count(),
                    "unassigned_faces": DetectedFace.objects.filter(
                        studio=studio,
                        group_assignments__isnull=True,
                    ).count(),
                    "jobs_pending": FaceProcessingJob.objects.filter(
                        studio=studio,
                        status__in=[
                            FaceJobStatus.QUEUED,
                            FaceJobStatus.PROCESSING,
                        ],
                    ).count(),
                    "jobs_failed": FaceProcessingJob.objects.filter(
                        studio=studio,
                        status=FaceJobStatus.FAILED,
                    ).count(),
                },
                "galleries": {
                    "published": events.filter(
                        status=EventStatus.PUBLISHED,
                        is_public_gallery=True,
                    ).count(),
                    "visits": GalleryVisit.objects.filter(studio=studio).count(),
                    "unique_sessions": GalleryVisit.objects.filter(
                        studio=studio
                    ).values("session_hash").distinct().count(),
                    "photo_downloads": DownloadLog.objects.filter(
                        studio=studio,
                        photo__media_type=MediaType.IMAGE,
                    ).count(),
                    "video_downloads": DownloadLog.objects.filter(
                        studio=studio,
                        photo__media_type=MediaType.VIDEO,
                    ).count(),
                },
                "subscription": {
                    "current": subscription_payload,
                    "usage": {
                        key: value
                        for key, value in subscription_usage.items()
                        if key not in ("subscription", "plan")
                    },
                },
            }
        )


class EventAnalyticsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, event_id):
        from events.permissions import accessible_events

        try:
            event = accessible_events(request.user).get(pk=event_id)
        except Event.DoesNotExist as exc:
            raise Http404 from exc
        media = Photo.objects.filter(
            event=event,
            is_deleted=False,
        )
        base_media = media
        download_logs = DownloadLog.objects.filter(event=event)
        qr_codes = event.qr_codes.all()
        visits = GalleryVisit.objects.filter(event=event)
        start, end = parse_date_range(request)
        if start:
            media = media.filter(created_at__gte=start, created_at__lte=end)
            download_logs = download_logs.filter(created_at__gte=start, created_at__lte=end)
            visits = visits.filter(visited_at__gte=start, visited_at__lte=end)

        upload_rows = (
            media.annotate(period=TruncDay("created_at"))
            .values("period")
            .annotate(count=Count("id"))
            .order_by("period")
        )
        visit_rows = (
            visits.annotate(period=TruncDay("visited_at"))
            .values("period")
            .annotate(count=Count("id"))
            .order_by("period")
        )
        download_rows = (
            download_logs.annotate(period=TruncDay("created_at"))
            .values("period")
            .annotate(count=Count("id"))
            .order_by("period")
        )
        qr_rows = list(
            qr_codes.annotate(
                visit_count=Count(
                    "gallery_visits",
                    filter=Q(gallery_visits__visited_at__gte=start)
                    if start
                    else Q(),
                )
            )
            .values("id", "is_active", "created_at", "visit_count")
            .order_by("-visit_count")
        )
        return Response(
            {
                "event": {
                    "id": str(event.pk),
                    "name": event.title,
                    "event_date": event.event_date,
                    "publication_status": event.status,
                    "gallery_published": event.is_public_gallery,
                },
                "media": {
                    "total_photos": base_media.filter(media_type=MediaType.IMAGE).count(),
                    "total_videos": base_media.filter(media_type=MediaType.VIDEO).count(),
                    "published_photos": base_media.filter(
                        media_type=MediaType.IMAGE,
                        is_published=True,
                    ).count(),
                    "published_videos": base_media.filter(
                        media_type=MediaType.VIDEO,
                        is_published=True,
                    ).count(),
                },
                "people": {
                    "detected_faces": DetectedFace.objects.filter(event=event).count(),
                    "person_groups": PersonGroup.objects.filter(
                        event=event,
                        is_hidden=False,
                    ).count(),
                    "unassigned_faces": DetectedFace.objects.filter(
                        event=event,
                        group_assignments__isnull=True,
                    ).count(),
                },
                "gallery": {
                    "visits": visits.count(),
                    "unique_sessions": visits.values("session_hash").distinct().count(),
                    "photo_downloads": download_logs.filter(
                        photo__media_type=MediaType.IMAGE
                    ).count(),
                    "video_downloads": download_logs.filter(
                        photo__media_type=MediaType.VIDEO
                    ).count(),
                },
                "qr": {
                    "generated": qr_codes.count(),
                    "active": qr_codes.filter(is_active=True).count(),
                    "codes": [
                        {
                            "id": str(row["id"]),
                            "is_active": row["is_active"],
                            "created_at": row["created_at"],
                            "visits": row["visit_count"],
                        }
                        for row in qr_rows
                    ],
                },
                "ai_jobs": {
                    status: FaceProcessingJob.objects.filter(
                        event=event,
                        status=status,
                    ).count()
                    for status in (
                        FaceJobStatus.QUEUED,
                        FaceJobStatus.PROCESSING,
                        FaceJobStatus.COMPLETED,
                        FaceJobStatus.FAILED,
                        FaceJobStatus.CANCELLED,
                    )
                },
                "upload_activity": [
                    {"period": row["period"].date().isoformat(), "count": row["count"]}
                    for row in upload_rows
                ],
                "visit_activity": [
                    {"period": row["period"].date().isoformat(), "count": row["count"]}
                    for row in visit_rows
                ],
                "download_activity": [
                    {"period": row["period"].date().isoformat(), "count": row["count"]}
                    for row in download_rows
                ],
            }
        )


class RecentActivityView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if is_super_admin(request.user):
            activities = ActivityLog.objects.select_related(
                "studio", "event", "actor"
            ).all()
        else:
            studio = studio_from_request(request)
            activities = ActivityLog.objects.select_related(
                "studio", "event", "actor"
            ).filter(studio=studio)
        page = Paginator(activities, 20).get_page(request.query_params.get("page"))
        return Response(
            {
                "count": page.paginator.count,
                "page": page.number,
                "pages": page.paginator.num_pages,
                "results": [
                    {
                        "id": str(item.pk),
                        "activity_type": item.activity_type,
                        "description": item.description,
                        "metadata": item.metadata,
                        "actor": item.actor.email if item.actor else None,
                        "event": item.event.title if item.event else None,
                        "studio": item.studio.name,
                        "created_at": item.created_at,
                    }
                    for item in page.object_list
                ],
            }
        )

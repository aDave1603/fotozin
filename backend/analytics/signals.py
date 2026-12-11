from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import PhotographerStudio
from analytics.models import ActivityType
from analytics.services import log_activity
from events.models import Event, EventQRCode
from galleries.models import Photo
from subscriptions.models import Payment, PaymentStatus


@receiver(post_save, sender=PhotographerStudio)
def studio_activity(sender, instance, created, **kwargs):
    if created:
        log_activity(
            instance,
            ActivityType.STUDIO_CREATED,
            f"{instance.name} was created",
            actor=instance.owner,
        )


@receiver(post_save, sender=Event)
def event_activity(sender, instance, created, **kwargs):
    if created:
        log_activity(
            instance.studio,
            ActivityType.EVENT_CREATED,
            f"{instance.title} was created",
            actor=instance.created_by,
            event=instance,
        )


@receiver(post_save, sender=Photo)
def media_activity(sender, instance, created, **kwargs):
    if created:
        log_activity(
            instance.studio,
            ActivityType.MEDIA_UPLOADED,
            f"{instance.original_filename} was uploaded",
            actor=instance.uploaded_by,
            event=instance.event,
            metadata={"media_type": instance.media_type},
        )


@receiver(post_save, sender=EventQRCode)
def qr_activity(sender, instance, created, **kwargs):
    if created:
        log_activity(
            instance.event.studio,
            ActivityType.QR_GENERATED,
            f"QR code generated for {instance.event.title}",
            event=instance.event,
        )


@receiver(post_save, sender=Payment)
def payment_activity(sender, instance, created, **kwargs):
    if instance.status == PaymentStatus.SUCCESS:
        from analytics.models import ActivityLog
        key = f"payment-success:{instance.pk}"

        if not ActivityLog.objects.filter(
            studio=instance.studio,
            activity_type=ActivityType.PAYMENT_COMPLETED,
            description=f"Verified payment completed for {instance.currency} {instance.amount}",
        ).exists():
            log_activity(
                instance.studio,
                ActivityType.PAYMENT_COMPLETED,
                f"Verified payment completed for {instance.currency} {instance.amount}",
                metadata={
                    "payment_id": str(instance.pk),
                    "deduplication_key": key,
                },
            )

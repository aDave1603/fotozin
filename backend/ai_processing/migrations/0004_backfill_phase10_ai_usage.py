from django.db import migrations


def migrate_existing_ai_usage(apps, schema_editor):
    database = schema_editor.connection.alias
    UsageRecord = apps.get_model("subscriptions", "AIProcessingUsageRecord")
    Subscription = apps.get_model("subscriptions", "StudioSubscription")
    JobPhoto = apps.get_model("ai_processing", "FaceProcessingJobPhoto")
    subscriptions_by_studio = {}

    items = JobPhoto.objects.using(database).select_related("job").order_by("created_at")
    for item in items.iterator():
        studio_id = item.job.studio_id
        candidates = subscriptions_by_studio.get(studio_id)
        if candidates is None:
            candidates = list(
                Subscription.objects.using(database)
                .filter(studio_id=studio_id)
                .order_by("-start_date")
            )
            subscriptions_by_studio[studio_id] = candidates

        subscription = next(
            (
                candidate
                for candidate in candidates
                if candidate.start_date <= item.created_at
                and (
                    candidate.end_date is None
                    or candidate.end_date >= item.created_at
                )
            ),
            candidates[0] if candidates else None,
        )
        if subscription is None:
            continue

        record, _ = UsageRecord.objects.using(database).get_or_create(
            studio_subscription_id=subscription.pk,
            photo_id=item.photo_id,
            defaults={
                "studio_id": studio_id,
                "faces_processed": item.detected_face_count,
                "processed_at": item.completed_at,
            },
        )
        if item.detected_face_count > record.faces_processed:
            record.faces_processed = item.detected_face_count
        if item.completed_at and (
            record.processed_at is None or item.completed_at > record.processed_at
        ):
            record.processed_at = item.completed_at
        record.save(
            using=database,
            update_fields=["faces_processed", "processed_at"],
        )
        JobPhoto.objects.using(database).filter(pk=item.pk).update(
            usage_record_id=record.pk
        )


class Migration(migrations.Migration):
    dependencies = [
        ("ai_processing", "0003_phase10_usage_and_meters"),
        ("subscriptions", "0003_phase10_usage_and_meters"),
    ]

    operations = [
        migrations.RunPython(migrate_existing_ai_usage, migrations.RunPython.noop),
    ]

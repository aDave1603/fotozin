import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("accounts", "0004_studio_memberships"),
        ("events", "0005_eventqrcode"),
        ("subscriptions", "0003_phase10_usage_and_meters"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="GalleryVisit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("access_type", models.CharField(choices=[("direct", "Direct public link"), ("qr", "QR code")], db_index=True, default="direct", max_length=10)),
                ("session_hash", models.CharField(db_index=True, max_length=64)),
                ("visited_at", models.DateTimeField(db_index=True, default=timezone.now)),
                ("event", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="gallery_visits", to="events.event")),
                ("studio", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="analytics_galleryvisit_set", to="accounts.photographerstudio")),
                ("qr_code", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="gallery_visits", to="events.eventqrcode")),
            ],
            options={"ordering": ["-visited_at"]},
        ),
        migrations.CreateModel(
            name="ActivityLog",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("activity_type", models.CharField(choices=[("studio_created", "Studio created"), ("event_created", "Event created"), ("event_published", "Gallery published"), ("media_uploaded", "Media uploaded"), ("ai_completed", "AI processing completed"), ("people_reviewed", "People groups reviewed"), ("qr_generated", "QR code generated"), ("subscription_changed", "Subscription changed"), ("payment_completed", "Payment completed")], db_index=True, max_length=32)),
                ("description", models.CharField(max_length=300)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="analytics_activity_logs", to=settings.AUTH_USER_MODEL)),
                ("event", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="activity_logs", to="events.event")),
                ("studio", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="analytics_activitylog_set", to="accounts.photographerstudio")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(
            model_name="galleryvisit",
            index=models.Index(fields=["studio", "event", "visited_at"], name="analytics_g_studio__idx"),
        ),
        migrations.AddIndex(
            model_name="galleryvisit",
            index=models.Index(fields=["event", "qr_code", "visited_at"], name="analytics_g_event_q_idx"),
        ),
        migrations.AddIndex(
            model_name="activitylog",
            index=models.Index(fields=["studio", "activity_type", "created_at"], name="analytics_a_studio__idx"),
        ),
        migrations.AddIndex(
            model_name="activitylog",
            index=models.Index(fields=["event", "created_at"], name="analytics_a_event_c_idx"),
        ),
    ]

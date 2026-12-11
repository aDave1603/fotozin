from django.db import migrations, models


def backfill_ai_processing_limits(apps, schema_editor):
    database = schema_editor.connection.alias
    SubscriptionPlan = apps.get_model("subscriptions", "SubscriptionPlan")
    SubscriptionPlan.objects.using(database).filter(
        ai_face_processing_limit__isnull=True
    ).update(ai_face_processing_limit=0)


class Migration(migrations.Migration):

    dependencies = [
        ("subscriptions", "0003_phase10_usage_and_meters"),
    ]

    operations = [
        migrations.RunPython(
            backfill_ai_processing_limits,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="subscriptionplan",
            name="ai_face_processing_limit",
            field=models.PositiveIntegerField(default=0),
        ),
    ]

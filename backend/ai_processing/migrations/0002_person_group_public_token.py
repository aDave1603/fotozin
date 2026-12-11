import secrets

import ai_processing.models
from django.db import migrations, models


def populate_public_tokens(apps, schema_editor):
    PersonGroup = apps.get_model("ai_processing", "PersonGroup")
    for group in PersonGroup.objects.filter(public_token__isnull=True).iterator():
        token = secrets.token_urlsafe(24)
        while PersonGroup.objects.filter(public_token=token).exists():
            token = secrets.token_urlsafe(24)
        PersonGroup.objects.filter(pk=group.pk).update(public_token=token)


class Migration(migrations.Migration):

    dependencies = [
        ("ai_processing", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="persongroup",
            name="public_token",
            field=models.CharField(
                editable=False,
                max_length=64,
                null=True,
            ),
        ),
        migrations.RunPython(
            populate_public_tokens,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="persongroup",
            name="public_token",
            field=models.CharField(
                default=ai_processing.models.generate_public_person_token,
                editable=False,
                max_length=64,
                unique=True,
            ),
        ),
    ]

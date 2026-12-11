import django.core.validators
import django.db.models.deletion
import django.utils.timezone
import uuid
from django.conf import settings
from django.db import migrations, models


def migrate_legacy_studios(apps, schema_editor):
    Studio = apps.get_model("accounts", "PhotographerStudio")
    Membership = apps.get_model("accounts", "StudioMembership")
    database = schema_editor.connection.alias

    for studio in Studio.objects.using(database).select_related("owner").iterator():
        studio.email = studio.owner.email
        studio.phone = studio.owner.phone
        studio.address = ", ".join(
            value for value in (studio.city, studio.country) if value
        )
        studio.description = studio.bio
        studio.save(
            using=database,
            update_fields=["email", "phone", "address", "description"],
        )
        Membership.objects.using(database).get_or_create(
            studio_id=studio.pk,
            user_id=studio.owner_id,
            defaults={
                "member_role": "owner",
                "is_active": True,
                "joined_at": studio.created_at,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0003_user_account_fields"),
    ]

    operations = [
        migrations.RenameField(
            model_name="photographerstudio",
            old_name="studio_name",
            new_name="name",
        ),
        migrations.AlterModelOptions(
            name="photographerstudio",
            options={"ordering": ["name"]},
        ),
        migrations.AlterField(
            model_name="photographerstudio",
            name="owner",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="owned_studios",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="photographerstudio",
            name="email",
            field=models.EmailField(blank=True, max_length=254),
        ),
        migrations.AddField(
            model_name="photographerstudio",
            name="phone",
            field=models.CharField(
                blank=True,
                max_length=30,
                validators=[
                    django.core.validators.RegexValidator(
                        message="Enter a valid phone number (digits, spaces, and + - ( ) only).",
                        regex=r"^\+?[0-9][0-9\s().-]{6,28}$",
                    )
                ],
            ),
        ),
        migrations.AddField(
            model_name="photographerstudio",
            name="logo",
            field=models.FileField(blank=True, upload_to="studios/logos/"),
        ),
        migrations.AddField(
            model_name="photographerstudio",
            name="address",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="photographerstudio",
            name="description",
            field=models.TextField(blank=True),
        ),
        migrations.CreateModel(
            name="StudioMembership",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "member_role",
                    models.CharField(
                        choices=[
                            ("owner", "Owner"),
                            ("photographer", "Photographer"),
                            ("editor", "Editor"),
                            ("manager", "Manager"),
                        ],
                        max_length=20,
                    ),
                ),
                (
                    "joined_at",
                    models.DateTimeField(
                        default=django.utils.timezone.now,
                        editable=False,
                    ),
                ),
                ("is_active", models.BooleanField(default=True)),
                (
                    "studio",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="memberships",
                        to="accounts.photographerstudio",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="studio_memberships",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["joined_at", "id"],
            },
        ),
        migrations.AddIndex(
            model_name="studiomembership",
            index=models.Index(
                fields=["user", "is_active"],
                name="accounts_st_user_id_57d068_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="studiomembership",
            index=models.Index(
                fields=["studio", "is_active", "member_role"],
                name="accounts_st_studio__e5cdfe_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="studiomembership",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_active", True)),
                fields=("studio", "user"),
                name="unique_active_studio_membership",
            ),
        ),
        migrations.RunPython(
            migrate_legacy_studios,
            migrations.RunPython.noop,
        ),
    ]

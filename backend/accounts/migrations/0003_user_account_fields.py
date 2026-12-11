import re

import django.contrib.auth.validators
import django.core.validators
import django.utils.timezone
from django.db import migrations, models


def copy_account_fields(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    role_map = {
        "SUPER_ADMIN": "super_admin",
        "PHOTOGRAPHER": "photographer",
    }
    for user in User.objects.using(schema_editor.connection.alias).all():
        full_name = (user.full_name or "").strip()
        parts = full_name.split()
        user.first_name = (parts[0] if parts else "User")[:150]
        user.last_name = (" ".join(parts[1:]) if len(parts) > 1 else "")[:150]

        local = (user.email or "user").split("@")[0].lower()
        base = re.sub(r"[^\w.@+-]", "", local)[:140] or "user"
        candidate = base
        suffix = 1
        taken = User.objects.using(schema_editor.connection.alias)
        while taken.exclude(pk=user.pk).filter(username=candidate).exists():
            tail = f"-{suffix}"
            candidate = f"{base[: 150 - len(tail)]}{tail}"
            suffix += 1
        user.username = candidate
        user.date_joined = user.created_at
        user.role = role_map.get(user.role, user.role)
        user.save()


def restore_legacy_fields(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    role_map = {
        "super_admin": "SUPER_ADMIN",
        "photographer": "PHOTOGRAPHER",
    }
    for user in User.objects.using(schema_editor.connection.alias).all():
        user.full_name = f"{user.first_name} {user.last_name}".strip() or user.email
        user.role = role_map.get(user.role, user.role)
        user.save()


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_alter_user_role"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="first_name",
            field=models.CharField(default="", max_length=150),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="user",
            name="last_name",
            field=models.CharField(blank=True, default="", max_length=150),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="user",
            name="username",
            field=models.CharField(
                max_length=150,
                null=True,
                unique=True,
                validators=[django.contrib.auth.validators.UnicodeUsernameValidator()],
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="date_joined",
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
        migrations.RunPython(copy_account_fields, restore_legacy_fields),
        migrations.AlterField(
            model_name="user",
            name="username",
            field=models.CharField(
                max_length=150,
                unique=True,
                validators=[django.contrib.auth.validators.UnicodeUsernameValidator()],
            ),
        ),
        migrations.RemoveField(
            model_name="user",
            name="full_name",
        ),
        migrations.AlterField(
            model_name="user",
            name="phone",
            field=models.CharField(
                blank=True,
                max_length=30,
                validators=[
                    django.core.validators.RegexValidator(
                        message="Enter a valid phone number (digits, spaces, and + - ( ) only).",
                        regex="^\\+?[0-9][0-9\\s().-]{6,28}$",
                    )
                ],
            ),
        ),
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("super_admin", "Super Admin"),
                    ("photographer", "Photographer"),
                ],
                db_index=True,
                default="photographer",
                max_length=20,
            ),
        ),
    ]

import json

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import migrations


LEGACY_PIPELINE_VERSION = "legacy-encrypted-v1"


def _fernet():
    key = getattr(settings, "AI_EMBEDDING_ENCRYPTION_KEY", "")
    if not key:
        raise RuntimeError(
            "AI_EMBEDDING_ENCRYPTION_KEY is required to migrate existing face embeddings."
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise RuntimeError(
            "AI_EMBEDDING_ENCRYPTION_KEY must be a valid Fernet key."
        ) from exc


def encrypt_legacy_embeddings(apps, schema_editor):
    FaceEmbedding = apps.get_model("galleries", "FaceEmbedding")
    DetectedFace = apps.get_model("ai_processing", "DetectedFace")
    Photo = apps.get_model("galleries", "Photo")
    database = schema_editor.connection.alias
    embeddings = FaceEmbedding.objects.using(database).order_by("photo_id", "pk")
    if not embeddings.exists():
        Photo.objects.using(database).update(
            ai_status="DISABLED",
            faces_detected_count=0,
        )
        return

    cipher = _fernet()
    ordinal_by_photo = {}
    count_by_photo = {}
    for legacy_face in embeddings.iterator():
        if not isinstance(legacy_face.embedding, list):
            raise RuntimeError(
                f"Legacy face embedding {legacy_face.pk} is not a JSON vector."
            )
        photo = Photo.objects.using(database).get(pk=legacy_face.photo_id)
        ordinal = ordinal_by_photo.get(photo.pk, 0)
        ordinal_by_photo[photo.pk] = ordinal + 1
        token = cipher.encrypt(
            json.dumps(
                legacy_face.embedding,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        ).decode("ascii")
        DetectedFace.objects.using(database).create(
            id=legacy_face.pk,
            studio_id=legacy_face.studio_id,
            event_id=photo.event_id,
            photo_id=photo.pk,
            pipeline_version=LEGACY_PIPELINE_VERSION,
            ordinal=ordinal,
            bbox=legacy_face.bbox,
            confidence=legacy_face.confidence,
            encrypted_embedding=token,
            created_at=legacy_face.created_at,
            updated_at=legacy_face.updated_at,
        )
        count_by_photo[photo.pk] = count_by_photo.get(photo.pk, 0) + 1

    Photo.objects.using(database).update(
        ai_status="DISABLED",
        faces_detected_count=0,
    )
    for photo_id, face_count in count_by_photo.items():
        Photo.objects.using(database).filter(pk=photo_id).update(
            ai_status="COMPLETED",
            faces_detected_count=face_count,
        )


def restore_legacy_embeddings(apps, schema_editor):
    FaceEmbedding = apps.get_model("galleries", "FaceEmbedding")
    DetectedFace = apps.get_model("ai_processing", "DetectedFace")
    Photo = apps.get_model("galleries", "Photo")
    database = schema_editor.connection.alias
    rows = DetectedFace.objects.using(database).filter(
        pipeline_version=LEGACY_PIPELINE_VERSION
    )
    if not rows.exists():
        return
    cipher = _fernet()
    count_by_photo = {}
    for face in rows.iterator():
        try:
            embedding = json.loads(
                cipher.decrypt(face.encrypted_embedding.encode("ascii")).decode("utf-8")
            )
        except (InvalidToken, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                "Could not restore a legacy embedding; verify the encryption key."
            ) from exc
        FaceEmbedding.objects.using(database).create(
            id=face.pk,
            studio_id=face.studio_id,
            photo_id=face.photo_id,
            bbox=face.bbox,
            embedding=embedding,
            confidence=face.confidence,
            created_at=face.created_at,
            updated_at=face.updated_at,
        )
        count_by_photo[face.photo_id] = count_by_photo.get(face.photo_id, 0) + 1
    Photo.objects.using(database).update(
        ai_status="PENDING",
        faces_detected_count=0,
    )
    for photo_id, face_count in count_by_photo.items():
        Photo.objects.using(database).filter(pk=photo_id).update(
            ai_status="COMPLETED",
            faces_detected_count=face_count,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("ai_processing", "0001_initial"),
        ("galleries", "0003_alter_customerselfiesearch_status_and_more"),
    ]

    operations = [
        migrations.RunPython(
            encrypt_legacy_embeddings,
            restore_legacy_embeddings,
        ),
        migrations.DeleteModel(name="FaceEmbedding"),
    ]

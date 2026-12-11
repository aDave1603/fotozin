"""QR generation and lifecycle services for public event gallery links."""

from io import BytesIO

import qrcode
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from qrcode.constants import (
    ERROR_CORRECT_H,
    ERROR_CORRECT_L,
    ERROR_CORRECT_M,
    ERROR_CORRECT_Q,
)

from events.models import Event, EventQRCode, generate_public_token


ERROR_CORRECTION_MAP = {
    "L": ERROR_CORRECT_L,
    "M": ERROR_CORRECT_M,
    "Q": ERROR_CORRECT_Q,
    "H": ERROR_CORRECT_H,
}


def public_gallery_url(event):
    return (
        f"{settings.PUBLIC_GALLERY_BASE_URL}/gallery/"
        f"{event.public_token}/"
    )


def qr_resolver_url(qr_token):
    return f"{settings.PUBLIC_GALLERY_BASE_URL}/qr/{qr_token}/"


def _render_and_store(qr_code, old_image_name=""):
    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECTION_MAP[qr_code.error_correction],
        box_size=qr_code.box_size,
        border=4,
    )
    qr.add_data(qr_code.target_url)
    qr.make(fit=True)
    image = qr.make_image(
        fill_color=qr_code.foreground_color,
        back_color=qr_code.background_color,
    ).convert("RGB")
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    filename = f"{qr_code.qr_token}.png"
    qr_code.qr_image.save(
        filename,
        ContentFile(output.getvalue()),
        save=False,
    )
    new_image_name = qr_code.qr_image.name
    qr_code.full_clean()
    qr_code.save()
    if old_image_name and old_image_name != new_image_name:
        storage = qr_code.qr_image.storage
        transaction.on_commit(lambda: storage.delete(old_image_name))


def create_event_qr_code(event, options, create_another=False):
    with transaction.atomic():
        locked_event = Event.objects.select_for_update().get(pk=event.pk)
        if not create_another:
            existing = EventQRCode.objects.filter(
                event=locked_event,
                is_active=True,
                box_size=options["box_size"],
                error_correction=options["error_correction"],
                foreground_color=options["foreground_color"],
                background_color=options["background_color"],
            ).first()
            if existing:
                return existing, False

        qr_code = EventQRCode(
            event=locked_event,
            box_size=options["box_size"],
            error_correction=options["error_correction"],
            foreground_color=options["foreground_color"],
            background_color=options["background_color"],
        )
        qr_code.target_url = qr_resolver_url(qr_code.qr_token)
        qr_code.full_clean(exclude=["qr_image"])
        qr_code.save()
        _render_and_store(qr_code)
        return qr_code, True


def update_event_qr_code(qr_code, options):
    with transaction.atomic():
        locked = EventQRCode.objects.select_for_update().get(
            pk=qr_code.pk,
            event_id=qr_code.event_id,
        )
        old_image_name = locked.qr_image.name
        needs_render = any(
            getattr(locked, field) != value
            for field, value in options.items()
            if field != "is_active"
        )
        for field, value in options.items():
            setattr(locked, field, value)
        if needs_render:
            locked.target_url = qr_resolver_url(locked.qr_token)
            _render_and_store(locked, old_image_name=old_image_name)
        else:
            locked.full_clean()
            locked.save()
        return locked


def regenerate_event_qr_code(qr_code):
    with transaction.atomic():
        locked = EventQRCode.objects.select_for_update().get(
            pk=qr_code.pk,
            event_id=qr_code.event_id,
        )
        old_image_name = locked.qr_image.name
        locked.qr_token = generate_public_token()
        locked.target_url = qr_resolver_url(locked.qr_token)
        locked.is_active = True
        _render_and_store(locked, old_image_name=old_image_name)
        return locked

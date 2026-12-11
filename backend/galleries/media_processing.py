"""Content validation and optional media metadata extraction."""

import json
import logging
import os
import shutil
import subprocess
import tempfile
from io import BytesIO

from django.conf import settings
from PIL import Image, ImageOps, UnidentifiedImageError


logger = logging.getLogger(__name__)

IMAGE_FORMATS = {
    ".jpg": ("JPEG", "image/jpeg"),
    ".jpeg": ("JPEG", "image/jpeg"),
    ".png": ("PNG", "image/png"),
    ".webp": ("WEBP", "image/webp"),
}
VIDEO_FORMATS = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
}


class MediaUploadError(ValueError):
    """Raised when an uploaded file is invalid or unsupported."""


def _tool_path(configured_path):
    if not configured_path:
        return ""
    return shutil.which(configured_path) or (
        configured_path if os.path.isfile(configured_path) else ""
    )


def _analyze_image(uploaded_file, extension):
    expected_format, mime_type = IMAGE_FORMATS[extension]
    if expected_format not in settings.MEDIA_ALLOWED_IMAGE_FORMATS:
        raise MediaUploadError("This image format is not enabled.")
    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as image:
            actual_format = (image.format or "").upper()
            width, height = image.size
            if actual_format != expected_format:
                raise MediaUploadError(
                    "The file content does not match its image extension."
                )
            if width <= 0 or height <= 0 or width * height > settings.MEDIA_MAX_IMAGE_PIXELS:
                raise MediaUploadError("The image dimensions exceed the configured limit.")
            image.verify()

        uploaded_file.seek(0)
        with Image.open(uploaded_file) as image:
            image = ImageOps.exif_transpose(image)
            width, height = image.size
            image.thumbnail(
                (settings.MEDIA_THUMBNAIL_SIZE, settings.MEDIA_THUMBNAIL_SIZE),
                Image.Resampling.LANCZOS,
            )
            if image.mode in ("RGBA", "LA"):
                background = Image.new("RGB", image.size, "white")
                alpha = image.getchannel("A")
                background.paste(image.convert("RGB"), mask=alpha)
                thumbnail = background
            else:
                thumbnail = image.convert("RGB")
            output = BytesIO()
            thumbnail.save(output, format="JPEG", quality=84, optimize=True)
            output.seek(0)
    except MediaUploadError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise MediaUploadError("The image is corrupted or unsupported.") from exc
    finally:
        uploaded_file.seek(0)

    return {
        "media_type": "image",
        "mime_type": mime_type,
        "width": width,
        "height": height,
        "duration": None,
        "thumbnail": output,
    }


def _analyze_video(uploaded_file, extension):
    mime_type = VIDEO_FORMATS[extension]
    expected_format = extension[1:].upper()
    if expected_format not in settings.MEDIA_ALLOWED_VIDEO_FORMATS:
        raise MediaUploadError("This video format is not enabled.")

    ffprobe = _tool_path(settings.MEDIA_FFPROBE_PATH)
    if not ffprobe:
        raise MediaUploadError(
            "Video uploads require ffprobe. Configure MEDIA_FFPROBE_PATH and retry."
        )

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as temp_file:
            temp_path = temp_file.name
            for chunk in uploaded_file.chunks():
                temp_file.write(chunk)
        with open(temp_path, "rb") as media_file:
            if media_file.read(8)[4:8] != b"ftyp":
                raise MediaUploadError("The file is not a supported MP4 or MOV video.")
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=format_name,duration:stream=codec_type,width,height,duration",
                "-of",
                "json",
                temp_path,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        metadata = json.loads(result.stdout)
        format_names = set(metadata.get("format", {}).get("format_name", "").split(","))
        if not ({"mov", "mp4"} & format_names):
            raise MediaUploadError("The video container is not supported.")
        video_stream = next(
            (
                stream
                for stream in metadata.get("streams", [])
                if stream.get("codec_type") == "video"
            ),
            None,
        )
        if not video_stream:
            raise MediaUploadError("The file does not contain a video stream.")
        duration_value = video_stream.get("duration") or metadata.get(
            "format", {}
        ).get("duration")
        return {
            "media_type": "video",
            "mime_type": mime_type,
            "width": video_stream.get("width"),
            "height": video_stream.get("height"),
            "duration": float(duration_value) if duration_value else None,
            "thumbnail": None,
        }
    except MediaUploadError:
        raise
    except (
        OSError,
        subprocess.SubprocessError,
        json.JSONDecodeError,
        ValueError,
    ) as exc:
        raise MediaUploadError("The video is corrupted or unsupported by ffprobe.") from exc
    finally:
        uploaded_file.seek(0)
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def inspect_uploaded_media(uploaded_file, filename):
    """Validate actual file content and return safe metadata/thumbnail bytes."""
    extension = os.path.splitext(filename)[1].lower()
    size = getattr(uploaded_file, "size", None)
    if not size:
        raise MediaUploadError("Empty files cannot be uploaded.")

    if extension in IMAGE_FORMATS:
        if size > settings.MEDIA_IMAGE_MAX_BYTES:
            raise MediaUploadError("The image exceeds the configured file size limit.")
        return _analyze_image(uploaded_file, extension)
    if extension in VIDEO_FORMATS:
        if size > settings.MEDIA_VIDEO_MAX_BYTES:
            raise MediaUploadError("The video exceeds the configured file size limit.")
        return _analyze_video(uploaded_file, extension)
    raise MediaUploadError("Only JPG, JPEG, PNG, WEBP, MP4, and MOV files are supported.")


def generate_video_thumbnail(photo):
    """Generate an optional thumbnail when ffmpeg and local storage are available."""
    ffmpeg = _tool_path(settings.MEDIA_FFMPEG_PATH)
    if not ffmpeg:
        return
    try:
        source_path = photo.image_file.path
        result = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-ss",
                "00:00:01",
                "-i",
                source_path,
                "-frames:v",
                "1",
                "-vf",
                f"scale={settings.MEDIA_THUMBNAIL_SIZE}:-2",
                "-f",
                "image2pipe",
                "-vcodec",
                "mjpeg",
                "pipe:1",
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        if result.stdout:
            photo.thumbnail_file.save(
                f"{photo.pk}.jpg",
                BytesIO(result.stdout),
                save=True,
            )
    except (OSError, subprocess.SubprocessError, NotImplementedError):
        logger.exception("Could not generate video thumbnail for media asset %s", photo.pk)

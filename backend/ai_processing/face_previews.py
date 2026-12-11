import io

from PIL import Image, UnidentifiedImageError


class FacePreviewError(Exception):
    pass


def render_face_preview(face):
    try:
        with face.photo.image_file.open("rb") as source:
            image = Image.open(source).convert("RGB")
        if not isinstance(face.bbox, (list, tuple)) or len(face.bbox) != 4:
            raise ValueError("Invalid face bounding box.")
        left, top, right, bottom = (int(value) for value in face.bbox)
        if right <= left or bottom <= top:
            raise ValueError("Invalid face bounding box.")
        pad_x = max(4, round((right - left) * 0.15))
        pad_y = max(4, round((bottom - top) * 0.15))
        crop = image.crop(
            (
                max(0, left - pad_x),
                max(0, top - pad_y),
                min(image.width, right + pad_x),
                min(image.height, bottom + pad_y),
            )
        )
        output = io.BytesIO()
        crop.save(output, format="JPEG", quality=86, optimize=True)
        return output.getvalue()
    except (OSError, TypeError, ValueError, UnidentifiedImageError) as exc:
        raise FacePreviewError("Could not create a face preview.") from exc

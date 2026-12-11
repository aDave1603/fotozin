"""Private local storage for photographer-uploaded media assets."""

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateMediaStorage(FileSystemStorage):
    """Storage API-backed local store that is not served by MEDIA_URL."""

    def __init__(self, location=None, base_url=None):
        super().__init__(
            location=location or settings.PRIVATE_MEDIA_ROOT,
            base_url=base_url,
        )

    def url(self, name):
        raise ValueError(
            "Private media is available only through an authorized media endpoint."
        )


private_media_storage = PrivateMediaStorage()

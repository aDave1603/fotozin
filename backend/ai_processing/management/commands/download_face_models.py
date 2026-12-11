"""Download pinned OpenCV Zoo YuNet/SFace artifacts and their licenses."""

import hashlib
import os
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


ARTIFACTS = (
    {
        "repo": "face_detection_yunet",
        "revision": "3cc26e7f1014a5ee5d74a42acee58bafc9d0a310",
        "filename": "face_detection_yunet_2023mar.onnx",
        "sha256": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        "license": "MIT",
    },
    {
        "repo": "face_recognition_sface",
        "revision": "3d7082438a6e4551e840c9b2bb60b71e8da4b524",
        "filename": "face_recognition_sface_2021dec.onnx",
        "sha256": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        "license": "Apache-2.0",
    },
)


class Command(BaseCommand):
    help = "Download checksum-verified YuNet/SFace ONNX models and license texts."

    def handle(self, *args, **options):
        destination = Path(settings.AI_MODELS_DIR)
        destination.mkdir(parents=True, exist_ok=True)
        license_dir = destination / "licenses"
        license_dir.mkdir(exist_ok=True)
        for artifact in ARTIFACTS:
            base_url = (
                "https://huggingface.co/opencv/"
                f"{artifact['repo']}/resolve/{artifact['revision']}"
            )
            target = destination / artifact["filename"]
            if not self._download(
                f"{base_url}/{artifact['filename']}",
                target,
                artifact["sha256"],
            ):
                self.stdout.write(f"Verified existing model: {target}")
            else:
                self.stdout.write(f"Downloaded verified model: {target}")
            license_path = license_dir / f"{artifact['repo']}-LICENSE.txt"
            self._download(f"{base_url}/LICENSE", license_path)
            self.stdout.write(
                f"License preserved: {license_path} ({artifact['license']})"
            )

    def _download(self, url, target, expected_sha256=None):
        if target.is_file() and expected_sha256:
            if self._sha256(target) == expected_sha256:
                return False
        temporary_path = None
        digest = hashlib.sha256()
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=target.parent,
                    prefix=f"{target.name}.",
                    suffix=".download",
                    delete=False,
                ) as temporary:
                    temporary_path = Path(temporary.name)
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        digest.update(chunk)
                        temporary.write(chunk)
            if expected_sha256 and digest.hexdigest() != expected_sha256:
                raise CommandError(
                    f"Checksum verification failed for {target.name}; "
                    "the downloaded file was discarded."
                )
            os.replace(temporary_path, target)
            return True
        except (OSError, urllib.error.URLError) as exc:
            raise CommandError(f"Could not download {target.name}: {exc}") from exc
        finally:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink()

    @staticmethod
    def _sha256(path):
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

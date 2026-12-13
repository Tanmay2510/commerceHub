from io import BytesIO
from pathlib import Path

import pytest
from django.core.files.storage import storages
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.response import Response
from storages.backends.s3 import S3Storage

from apps.accounts.models import User
from apps.catalog.models import Product, ProductImage
from config.settings import prod

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_folder(settings, tmp_path: Path) -> Path:
    """Tests never write into the real media folder."""
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


def image_file(name: str = "photo.png", image_format: str = "PNG") -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new("RGB", (2, 2)).save(buffer, image_format)
    return SimpleUploadedFile(name, buffer.getvalue())


@pytest.fixture
def upload(api_as, admin: User, product: Product):
    def send(file: SimpleUploadedFile, **fields) -> Response:
        return api_as(admin).post(
            f"/api/admin/products/{product.pk}/images/", {"image": file, **fields}, format="multipart"
        )

    return send


def test_admin_uploads_an_image_and_the_public_sees_it(upload, api, product: Product, media_folder: Path) -> None:
    response = upload(image_file("My Photo.PNG"), alt_text="Front view", position=1)

    assert response.status_code == 201
    saved = ProductImage.objects.get()
    assert (media_folder / saved.image.name).exists()
    assert saved.image.name.startswith(f"products/{product.pk}/")
    assert "My" not in saved.image.name

    shown = api.get(f"/api/products/{product.pk}/").data["images"]
    assert shown == [response.data]
    assert shown[0]["image"] == f"http://testserver/media/{saved.image.name}"
    assert shown[0]["alt_text"] == "Front view"


def test_images_are_shown_in_position_order(upload, api, product: Product) -> None:
    for position in (2, 0, 1):
        assert upload(image_file(), position=position).status_code == 201

    images = api.get(f"/api/products/{product.pk}/").data["images"]
    assert [image["position"] for image in images] == [0, 1, 2]


@pytest.mark.parametrize(
    "file",
    [
        SimpleUploadedFile("notes.png", b"this is not an image"),
        image_file("photo.gif", "GIF"),
        image_file("gif-with-a-wrong-name.png", "GIF"),
        image_file("photo.html", "PNG"),
    ],
    ids=["not an image", "gif", "gif named png", "png named html"],
)
def test_only_real_jpeg_png_and_webp_files_are_accepted(upload, file: SimpleUploadedFile) -> None:
    file.seek(0)
    response = upload(file)

    assert response.status_code == 400
    assert set(response.data["error"]["details"]) == {"image"}
    assert not ProductImage.objects.exists()


def test_large_image_is_rejected(upload, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("apps.catalog.serializers.MAX_IMAGE_BYTES", 10)

    response = upload(image_file())

    assert response.status_code == 400
    assert "5 MB" in response.data["error"]["details"]["image"][0]


def test_image_is_required_and_the_product_must_exist(api_as, admin: User, product: Product) -> None:
    client = api_as(admin)

    missing_file = client.post(f"/api/admin/products/{product.pk}/images/", {}, format="multipart")
    unknown_product = client.post("/api/admin/products/999/images/", {"image": image_file()}, format="multipart")

    assert missing_file.status_code == 400
    assert unknown_product.status_code == 404


def test_production_settings_store_uploads_in_s3_and_not_on_disk(settings) -> None:
    settings.STORAGES = prod.STORAGES

    assert isinstance(storages["default"], S3Storage)


def test_production_image_links_use_signature_version_4() -> None:
    """Signing happens locally, so this needs no bucket and no network."""
    options = prod.STORAGES["default"]["OPTIONS"]
    storage = S3Storage(
        **{**options, "bucket_name": "images", "region_name": "ap-south-1", "access_key": "test", "secret_key": "test"}
    )

    assert "X-Amz-Algorithm=AWS4-HMAC-SHA256" in storage.url("products/1/photo.png")

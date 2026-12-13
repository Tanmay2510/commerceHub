"""Input checking and output shape only. Rules live in services.py."""

from django.core.files.uploadedfile import UploadedFile
from rest_framework import serializers

from apps.catalog.models import Category, Product, ProductImage

MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "image", "alt_text", "position"]

    def validate_image(self, file: UploadedFile) -> UploadedFile:
        if file.size > MAX_IMAGE_BYTES:
            raise serializers.ValidationError("The image must be 5 MB or smaller.")
        # Django has already opened the file with Pillow, so this is the real format and not the file extension.
        if file.image.format not in IMAGE_FORMATS:
            raise serializers.ValidationError("Upload a JPEG, PNG or WebP image.")
        return file


# --- Public ---


class SubcategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug"]


class CategoryTreeSerializer(serializers.ModelSerializer):
    children = SubcategorySerializer(many=True)

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "children"]


class ProductSerializer(serializers.ModelSerializer):
    category = SubcategorySerializer()
    images = ProductImageSerializer(many=True)
    available = serializers.IntegerField()  # Calculated by the database, see ProductViewSet.

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "sku",
            "description",
            "price",
            "available",
            "category",
            "images",
            "created_at",
        ]


# --- Admin ---


class AdminCategorySerializer(serializers.ModelSerializer):
    # Declared by hand to leave out DRF's own "is it unique?" query. The constraint decides, and the answer is a 409.
    slug = serializers.SlugField(max_length=120, required=False)

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "parent", "is_active"]
        read_only_fields = ["is_active"]  # Changed by the deactivate and reactivate endpoints.


class AdminProductSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(max_length=255, required=False)
    category_name = serializers.CharField(source="category.name", read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "sku",
            "description",
            "price",
            "category",
            "category_name",
            "is_active",
            "images",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["is_active"]

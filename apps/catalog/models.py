from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from django.contrib.postgres.indexes import GinIndex, OpClass
from django.core.validators import FileExtensionValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower, Upper


class Category(models.Model):
    name = models.CharField(max_length=100)
    # db_index=False because the unique constraint below already creates an index.
    slug = models.SlugField(max_length=120, db_index=False)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["slug"], name="category_slug_unique"),
            # Longer cycles and the depth limit need other rows, so services.py checks those.
            models.CheckConstraint(condition=~Q(parent=F("id")), name="category_not_its_own_parent"),
        ]

    def __str__(self) -> str:
        return self.name


class ProductQuerySet(models.QuerySet):
    def visible(self) -> "ProductQuerySet":
        """What the public may see: the product, its category and the parent category are all active (A8)."""
        return self.filter(
            Q(category__parent=None) | Q(category__parent__is_active=True),
            is_active=True,
            category__is_active=True,
        )


class Product(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=255, db_index=False)
    sku = models.CharField(
        max_length=50,
        validators=[
            RegexValidator(
                r"^[A-Za-z0-9][A-Za-z0-9._-]*\Z", "Use letters, digits, dots, hyphens and underscores only."
            )
        ],
    )
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        # One per sort order of the product list, measured in docs/performance.md. Each can be read from either end.
        # The id is the tie-breaker of StableOrderingFilter.
        indexes = [
            models.Index(fields=["created_at", "id"], name="product_created"),
            models.Index(fields=["price", "id"], name="product_price"),
            models.Index(fields=["name", "id"], name="product_name"),
            # One per column that ?search= looks at (D40). Django writes the search as UPPER(name) LIKE UPPER('%lamp%'),
            # so the index has to be on the upper-case text too.
            GinIndex(OpClass(Upper("name"), name="gin_trgm_ops"), name="product_name_search"),
            GinIndex(OpClass(Upper("sku"), name="gin_trgm_ops"), name="product_sku_search"),
            GinIndex(OpClass(Upper("description"), name="gin_trgm_ops"), name="product_description_search"),
        ]
        constraints = [
            models.UniqueConstraint(Lower("sku"), name="product_sku_unique_ignoring_case"),
            models.UniqueConstraint(fields=["slug"], name="product_slug_unique"),
            # The validator on `price` only runs in serializers and forms. This one always runs.
            models.CheckConstraint(condition=Q(price__gte=0), name="product_price_not_negative"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.sku})"


def product_image_path(image: "ProductImage", filename: str) -> str:
    """A random name, so uploads never overwrite each other and the client's file name is not trusted."""
    return f"products/{image.product_id}/{uuid4().hex}{Path(filename).suffix.lower()}"


class ProductImage(models.Model):
    # db_index=False because the (product, position) index below also covers lookups by product.
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images", db_index=False)
    # The database stores only the path. The file goes to the storage backend chosen in settings.
    image = models.ImageField(
        upload_to=product_image_path,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    alt_text = models.CharField(max_length=255, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        indexes = [models.Index(fields=["product", "position"], name="product_image_order")]

    def __str__(self) -> str:
        return self.image.name

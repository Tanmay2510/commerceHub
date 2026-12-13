"""Business rules for the catalogue. Nothing here deletes a product or a category (D7)."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from django.db import IntegrityError, transaction
from django.utils.text import slugify

from apps.catalog.exceptions import (
    CategoryCycle,
    CategoryTooDeep,
    SkuAlreadyExists,
    SlugAlreadyExists,
    SlugRequired,
)
from apps.catalog.models import Category, Product, ProductImage
from apps.inventory.services import create_inventory_item

ERROR_FOR_CONSTRAINT = {
    "category_slug_unique": SlugAlreadyExists,
    "product_slug_unique": SlugAlreadyExists,
    "product_sku_unique_ignoring_case": SkuAlreadyExists,
}


@contextmanager
def unique_conflicts_as_domain_errors() -> Iterator[None]:
    """Let the unique constraints decide (D37), then say which one was broken.

    Checking first with a query would leave a gap in which another request could take the same SKU.
    """
    try:
        with transaction.atomic():
            yield
    except IntegrityError as exc:
        # __cause__ is psycopg's own error, which knows the name of the constraint.
        domain_error = ERROR_FOR_CONSTRAINT.get(exc.__cause__.diag.constraint_name)
        if domain_error is None:
            raise
        raise domain_error from exc


# --- Categories ---


@transaction.atomic
def create_category(data: dict[str, Any]) -> Category:
    slug = data.get("slug") or slugify(data["name"])[:120]
    if not slug:
        # For example a name written only in Hindi: slugify() keeps ASCII letters and digits only.
        raise SlugRequired
    if data.get("parent"):
        _check_parent(data["parent"])
    with unique_conflicts_as_domain_errors():
        return Category.objects.create(**{**data, "slug": slug})


@transaction.atomic
def update_category(category: Category, changes: dict[str, Any]) -> Category:
    if changes.get("parent"):
        _check_parent(changes["parent"], category)
    with unique_conflicts_as_domain_errors():
        _save_changes(category, changes)
    return category


def set_category_active(category: Category, is_active: bool) -> Category:
    """Products keep their own is_active. A hidden category hides them, and reactivating it brings them back."""
    _save_changes(category, {"is_active": is_active})
    return category


def _check_parent(parent: Category, category: Category | None = None) -> None:
    """Refuse a parent that would make a cycle or a third level. Call inside a transaction.

    Both rows are locked, lowest id first. Otherwise "A under B" and "B under A" could each pass the check
    at the same moment.
    """
    ids = [parent.pk] if category is None else [parent.pk, category.pk]
    locked = {row.pk: row for row in Category.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    parent = locked[parent.pk]  # Read again after locking: the version we were given may be out of date.

    if category is not None and category.pk in (parent.pk, parent.parent_id):
        raise CategoryCycle
    if parent.parent_id is not None:
        raise CategoryTooDeep
    if category is not None and category.children.exists():
        raise CategoryTooDeep


# --- Products ---


def create_product(data: dict[str, Any]) -> Product:
    # The SKU is part of the default slug, so two products may share a name.
    slug = data.get("slug") or slugify(f"{data['name']} {data['sku']}")[:255]
    with unique_conflicts_as_domain_errors():  # Also a transaction: the product and its stock row exist together.
        product = Product.objects.create(**{**data, "slug": slug})
        # A plain call and not a signal: it is a required step, so it should be visible here (D14).
        create_inventory_item(product)
    return product


def update_product(product: Product, changes: dict[str, Any]) -> Product:
    """The slug stays the same when the name changes, so existing links keep working."""
    with unique_conflicts_as_domain_errors():
        _save_changes(product, changes, extra_columns=["updated_at"])
    return product


def set_product_active(product: Product, is_active: bool) -> Product:
    _save_changes(product, {"is_active": is_active}, extra_columns=["updated_at"])
    return product


def add_product_image(product: Product, data: dict[str, Any]) -> ProductImage:
    return ProductImage.objects.create(product=product, **data)


def _save_changes(
    instance: Category | Product, changes: dict[str, Any], extra_columns: list[str] | None = None
) -> None:
    """Write only the changed columns, so an edit cannot undo a deactivation made a moment earlier."""
    for field, value in changes.items():
        setattr(instance, field, value)
    instance.save(update_fields=[*changes, *(extra_columns or [])])

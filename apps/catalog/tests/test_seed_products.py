import pytest
from django.core.management import CommandError, call_command

from apps.catalog.models import Category, Product

pytestmark = pytest.mark.django_db


def test_seed_products_creates_visible_products_in_subcategories() -> None:
    call_command("seed_products", count=30)

    assert Product.objects.visible().count() == 30
    assert not Product.objects.filter(category__parent=None).exists()
    assert not Product.objects.filter(price__lte=0).exists()


def test_seed_products_can_run_again_to_add_more() -> None:
    call_command("seed_products", count=10)
    categories = Category.objects.count()
    call_command("seed_products", count=5)

    assert Product.objects.count() == 15
    assert Category.objects.count() == categories


def test_seed_products_rejects_a_count_below_one() -> None:
    with pytest.raises(CommandError, match="1 or more"):
        call_command("seed_products", count=0)

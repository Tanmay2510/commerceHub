import random
from argparse import ArgumentParser
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from apps.catalog.models import Category, Product
from apps.inventory.models import InventoryItem, MovementType, StockMovement

BATCH_SIZE = 1000

# category -> subcategory -> (product types, lowest price, highest price)
CATALOGUE = {
    "Electronics": {
        "Headphones": (["Wireless Headphones", "Wired Earphones", "Gaming Headset"], 499, 14999),
        "Phones": (["Smartphone", "5G Phone", "Feature Phone"], 1499, 79999),
        "Computer Accessories": (["Mechanical Keyboard", "Wireless Mouse", "USB-C Hub"], 299, 8999),
    },
    "Home and Kitchen": {
        "Cookware": (["Frying Pan", "Pressure Cooker", "Saucepan"], 399, 5999),
        "Lighting": (["Table Lamp", "Floor Lamp", "LED Bulb Pack"], 149, 4999),
        "Bedding": (["Cotton Bedsheet", "Memory Foam Pillow", "Quilt"], 349, 6999),
    },
    "Fashion": {
        "Men's Clothing": (["Cotton Shirt", "Slim Fit Jeans", "Polo T-Shirt"], 399, 3999),
        "Women's Clothing": (["Printed Kurta", "Denim Jacket", "Maxi Dress"], 449, 5999),
        "Footwear": (["Running Shoes", "Leather Sandals", "Canvas Sneakers"], 599, 8999),
    },
    "Sports": {
        "Fitness": (["Yoga Mat", "Adjustable Dumbbell", "Resistance Band Set"], 249, 9999),
        "Cricket": (["Cricket Bat", "Batting Gloves", "Cricket Ball Pack"], 199, 12999),
    },
}
BRANDS = ["Northwind", "Aarohi", "Kestrel", "Bluepeak", "Saffron", "Urbanleaf", "Ironwood", "Nimbus"]  # Invented names.
STYLES = ["Classic", "Pro", "Lite", "Everyday", "Premium", "Compact", "Essential", "Max"]
COLOURS = ["Black", "White", "Navy", "Olive", "Maroon", "Grey", "Teal", "Sand"]


class Command(BaseCommand):
    help = "Add fake products for development and speed tests. Running it again adds more."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--count", type=int, default=5000)

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        count = options["count"]
        if count < 1:
            raise CommandError("--count must be 1 or more.")

        subcategories = self.get_or_create_subcategories()
        # Products are never deleted, so this is also the last number used.
        first_number = Product.objects.filter(sku__startswith="SEED-").count() + 1
        products = self.generate_products(subcategories, range(first_number, first_number + count))
        # One INSERT per 1000 rows. bulk_create skips save() and the product service, which is fine for generated data.
        created = Product.objects.bulk_create(products, batch_size=BATCH_SIZE)
        self.create_stock(created, random.Random(first_number))
        self.stdout.write(self.style.SUCCESS(f"Created {count} products in {len(subcategories)} subcategories."))

    def create_stock(self, products: list[Product], rng: random.Random) -> None:
        """Stock rows plus the matching ledger lines, so the ledger adds up for seeded products too."""
        items = InventoryItem.objects.bulk_create(
            [InventoryItem(product=product, on_hand=rng.randint(0, 100)) for product in products],
            batch_size=BATCH_SIZE,
        )
        StockMovement.objects.bulk_create(
            [
                StockMovement(
                    inventory_item=item,
                    movement_type=MovementType.ADJUSTMENT_ADD,
                    on_hand_change=item.on_hand,
                    reserved_change=0,
                    reason="Opening stock (seed data)",
                )
                for item in items
                if item.on_hand > 0
            ],
            batch_size=BATCH_SIZE,
        )

    def get_or_create_subcategories(self) -> list[Category]:
        subcategories = []
        for parent_name, children in CATALOGUE.items():
            parent, _ = Category.objects.get_or_create(slug=slugify(parent_name), defaults={"name": parent_name})
            for name in children:
                child, _ = Category.objects.get_or_create(
                    slug=slugify(name), defaults={"name": name, "parent": parent}
                )
                subcategories.append(child)
        return subcategories

    def generate_products(self, subcategories: list[Category], numbers: range) -> Iterator[Product]:
        details = {slugify(name): row for children in CATALOGUE.values() for name, row in children.items()}
        rng = random.Random(numbers.start)  # A fixed seed, so every developer gets the same catalogue.
        for number in numbers:
            category = rng.choice(subcategories)
            product_types, lowest, highest = details[category.slug]
            product_type, brand, colour = rng.choice(product_types), rng.choice(BRANDS), rng.choice(COLOURS)
            name = f"{brand} {rng.choice(STYLES)} {product_type} {colour}"
            sku = f"SEED-{number:06d}"
            yield Product(
                name=name,
                slug=slugify(f"{name} {sku}"),
                sku=sku,
                description=f"{product_type} by {brand} in {colour.lower()}. Comes with a one-year warranty.",
                price=Decimal(rng.randrange(lowest, highest + 1, 10)),
                category=category,
            )

from django.db import migrations


def create_missing_items(apps, schema_editor):
    """Products created before this app existed have no stock row yet. Give each one a row with zero stock."""
    Product = apps.get_model("catalog", "Product")
    InventoryItem = apps.get_model("inventory", "InventoryItem")
    product_ids = Product.objects.filter(inventory=None).values_list("id", flat=True)
    InventoryItem.objects.bulk_create(
        [InventoryItem(product_id=product_id) for product_id in product_ids], batch_size=1000
    )


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_initial")]

    # Going backwards does nothing here: undoing 0001 drops the whole table.
    operations = [migrations.RunPython(create_missing_items, migrations.RunPython.noop)]

from django.db import migrations
from django.db.models import Q


def generate_existing_skus(apps, schema_editor):

    ProductVariant = apps.get_model(
        "store",
        "ProductVariant",
    )

    database = schema_editor.connection.alias

    variants = (
        ProductVariant.objects
        .using(database)
        .filter(
            Q(sku__isnull=True)
            | Q(sku="")
        )
        .order_by("pk")
    )

    for variant in variants.iterator():

        sku = (
            f"VGB-{variant.product_id:03d}-"
            f"{variant.pk:03d}"
        )

        duplicate = (
            ProductVariant.objects
            .using(database)
            .filter(sku=sku)
            .exclude(pk=variant.pk)
            .exists()
        )

        if duplicate:

            raise RuntimeError(
                f"SKU conflict detected: {sku}"
            )

        (
            ProductVariant.objects
            .using(database)
            .filter(pk=variant.pk)
            .update(sku=sku)
        )


class Migration(migrations.Migration):

    dependencies = [
        ("store", "0011_productvariant"),
    ]

    operations = [
        migrations.RunPython(
            generate_existing_skus,
            migrations.RunPython.noop,
        ),
    ]

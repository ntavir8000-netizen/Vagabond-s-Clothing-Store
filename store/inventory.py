from django.core.exceptions import ValidationError
from django.db import router, transaction

from .models import Product, ProductVariant


def calculate_variant_inventory(product, using=None):

    database = using or (
        product._state.db
        or router.db_for_read(Product)
    )

    variants = list(
        ProductVariant.objects
        .using(database)
        .filter(product_id=product.pk)
        .order_by("pk")
    )

    if not variants:
        return None

    active_variants = [
        variant
        for variant in variants
        if variant.is_active
    ]

    total_stock = sum(
        variant.stock
        for variant in active_variants
    )

    sizes = []
    colors = []

    seen_sizes = set()
    seen_colors = set()

    for variant in active_variants:

        size = variant.size.strip().upper()
        color = variant.color.strip()

        if size.casefold() not in seen_sizes:
            sizes.append(size)
            seen_sizes.add(size.casefold())

        if color.casefold() not in seen_colors:
            colors.append(color)
            seen_colors.add(color.casefold())

    size_text = ", ".join(sizes)
    color_text = ", ".join(colors)

    size_limit = Product._meta.get_field(
        "sizes"
    ).max_length

    color_limit = Product._meta.get_field(
        "colors"
    ).max_length

    if len(size_text) > size_limit:
        raise ValidationError(
            "Combined sizes exceed the product field limit."
        )

    if len(color_text) > color_limit:
        raise ValidationError(
            "Combined colours exceed the product field limit."
        )

    return {
        "stock": total_stock,
        "sizes": size_text,
        "colors": color_text,
    }


def synchronize_product_inventory(
    product,
    using=None,
):

    database = using or (
        product._state.db
        or router.db_for_write(Product)
    )

    with transaction.atomic(using=database):

        locked_product = (
            Product.objects
            .using(database)
            .select_for_update()
            .get(pk=product.pk)
        )

        inventory = calculate_variant_inventory(
            locked_product,
            using=database,
        )

        if inventory is None:
            return None

        (
            Product.objects
            .using(database)
            .filter(pk=locked_product.pk)
            .update(**inventory)
        )

        product.stock = inventory["stock"]
        product.sizes = inventory["sizes"]
        product.colors = inventory["colors"]

        return inventory

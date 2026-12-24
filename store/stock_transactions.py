from django.db import transaction
from django.db.models import F

from .models import (
    Product,
    ProductVariant,
    OrderItem,
)


class InventoryUnavailable(Exception):
    """The requested inventory cannot be reserved."""


def normalize_options(value):

    return [
        option.strip()
        for option in (value or "").split(",")
        if option.strip()
    ]


@transaction.atomic
def reserve_order_inventory(order, cart):

    if not cart:
        raise InventoryUnavailable(
            "The shopping cart is empty."
        )

    product_ids = sorted({
        item["product_id"]
        for item in cart
    })

    products = {
        product.pk: product
        for product in (
            Product.objects
            .select_for_update()
            .filter(pk__in=product_ids)
            .order_by("pk")
        )
    }

    if len(products) != len(product_ids):

        raise InventoryUnavailable(
            "A product no longer exists."
        )

    locked_variants = list(
        ProductVariant.objects
        .select_for_update()
        .filter(product_id__in=product_ids)
        .order_by("product_id", "pk")
    )

    variants_by_product = {}

    for variant in locked_variants:

        variants_by_product.setdefault(
            variant.product_id,
            [],
        ).append(variant)

    for product_id in product_ids:

        product = products[product_id]

        variants = variants_by_product.get(
            product_id,
            [],
        )

        if variants:

            calculated_stock = sum(
                variant.stock
                for variant in variants
                if variant.is_active
            )

            if product.stock != calculated_stock:

                raise InventoryUnavailable(
                    "Product inventory requires reconciliation."
                )

    for item in cart:

        product = products[item["product_id"]]

        if not product.available:

            raise InventoryUnavailable(
                "Product is unavailable."
            )

        try:

            quantity = int(item["quantity"])

        except (ValueError, TypeError, KeyError):

            raise InventoryUnavailable(
                "Invalid quantity."
            )

        if quantity <= 0:

            raise InventoryUnavailable(
                "Quantity must be positive."
            )

        size = item.get("size", "").strip()

        color = item.get("color", "").strip()

        variants = variants_by_product.get(
            product.pk,
            [],
        )

        selected_variant = None

        if variants:

            selected_variant = next(
                (
                    variant
                    for variant in variants
                    if variant.is_active
                    and variant.size == size
                    and variant.color == color
                ),
                None,
            )

            if selected_variant is None:

                raise InventoryUnavailable(
                    "Selected variant is unavailable."
                )

            updated_variant = (
                ProductVariant.objects
                .filter(
                    pk=selected_variant.pk,
                    product_id=product.pk,
                    is_active=True,
                    stock__gte=quantity,
                )
                .update(
                    stock=F("stock") - quantity
                )
            )

            if updated_variant != 1:

                raise InventoryUnavailable(
                    "Insufficient variant stock."
                )

        else:

            sizes = normalize_options(
                product.sizes
            )

            colors = normalize_options(
                product.colors
            )

            if size not in (sizes or [""]):

                raise InventoryUnavailable(
                    "Invalid product size."
                )

            if color not in (colors or [""]):

                raise InventoryUnavailable(
                    "Invalid product colour."
                )

        updated_product = (
            Product.objects
            .filter(
                pk=product.pk,
                available=True,
                stock__gte=quantity,
            )
            .update(
                stock=F("stock") - quantity
            )
        )

        if updated_product != 1:

            raise InventoryUnavailable(
                "Insufficient product stock."
            )

        OrderItem.objects.create(
            order=order,
            product=product,
            variant=selected_variant,
            variant_sku=(
                selected_variant.sku or ""
                if selected_variant
                else ""
            ),
            product_name=product.name,
            size=size,
            color=color,
            price=product.price,
            quantity=quantity,
        )


def restore_order_inventory(order, using="default"):

    """
    Caller must hold the order row lock and verify
    that this is the first cancellation transition.
    """

    database = transaction.get_connection(using)

    if not database.in_atomic_block:

        raise RuntimeError(
            "Inventory restoration requires a transaction."
        )

    items = list(
        OrderItem.objects
        .using(using)
        .filter(order_id=order.pk)
        .order_by("product_id", "variant_id", "pk")
    )

    product_ids = sorted({
        item.product_id
        for item in items
        if item.product_id is not None
    })

    products = {
        product.pk: product
        for product in (
            Product.objects
            .using(using)
            .select_for_update()
            .filter(pk__in=product_ids)
            .order_by("pk")
        )
    }

    variants = {
        variant.pk: variant
        for variant in (
            ProductVariant.objects
            .using(using)
            .select_for_update()
            .filter(product_id__in=product_ids)
            .order_by("product_id", "pk")
        )
    }

    variant_products = {
        variant.product_id
        for variant in variants.values()
    }

    for item in items:

        if item.product_id is None:
            continue

        product = products.get(item.product_id)

        if product is None:
            continue

        if item.variant_id:

            variant = variants.get(item.variant_id)

            if (
                variant is None
                or variant.product_id != product.pk
            ):

                raise InventoryUnavailable(
                    "Order variant relationship is invalid."
                )

            (
                ProductVariant.objects
                .using(using)
                .filter(pk=variant.pk)
                .update(
                    stock=F("stock") + item.quantity
                )
            )

            if variant.is_active:

                (
                    Product.objects
                    .using(using)
                    .filter(pk=product.pk)
                    .update(
                        stock=F("stock") + item.quantity
                    )
                )

        elif product.pk not in variant_products:

            (
                Product.objects
                .using(using)
                .filter(pk=product.pk)
                .update(
                    stock=F("stock") + item.quantity
                )
            )

        else:

            # Historical order created before variant
            # recording. Avoid guessing the wrong SKU.

            matching = [
                variant
                for variant in variants.values()
                if variant.product_id == product.pk
                and variant.size.casefold()
                == item.size.strip().casefold()
                and variant.color.casefold()
                == item.color.strip().casefold()
            ]

            if len(matching) != 1:

                raise InventoryUnavailable(
                    "Historical order has no unique matching "
                    "variant. Manual reconciliation required."
                )

            variant = matching[0]

            (
                ProductVariant.objects
                .using(using)
                .filter(pk=variant.pk)
                .update(
                    stock=F("stock") + item.quantity
                )
            )

            if variant.is_active:

                (
                    Product.objects
                    .using(using)
                    .filter(pk=product.pk)
                    .update(
                        stock=F("stock") + item.quantity
                    )
                )

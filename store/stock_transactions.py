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


from django.utils import timezone

from .models import Restock


def credit(entry, using, chosen=None):

    line = entry.item

    product = (
        Product.objects
        .using(using)
        .select_for_update()
        .filter(pk=line.product_id)
        .first()
    )

    if not product:

        return "Original product is missing."

    variants = list(
        ProductVariant.objects
        .using(using)
        .select_for_update()
        .filter(product=product)
        .order_by("pk")
    )

    if (
        not variants
        and not line.variant_id
        and not line.variant_sku
        and chosen is None
    ):

        increase = True

    else:

        selected_variant = next(
            (
                variant
                for variant in variants
                if variant.pk == (
                    chosen or line.variant_id
                )
            ),
            None,
        )

        if (
            not selected_variant
            or not selected_variant.sku
        ):

            return (
                "The original variant cannot be "
                "confirmed. Manual review required."
            )

        if not chosen and (

            selected_variant.sku != line.variant_sku

            or selected_variant.size != line.size

            or selected_variant.color != line.color

        ):

            return (
                "The original SKU, size or colour "
                "has changed. Manual review required."
            )

        (
            ProductVariant.objects
            .using(using)
            .filter(pk=selected_variant.pk)
            .update(
                stock=F("stock") + line.quantity
            )
        )

        entry.sku = selected_variant.sku

        increase = selected_variant.is_active

    if increase:

        (
            Product.objects
            .using(using)
            .filter(pk=product.pk)
            .update(
                stock=F("stock") + line.quantity
            )
        )

    entry.completed = timezone.now()

    return ""


def restore_order_inventory(
    order,
    using="default",
    reason="Online payment failed or cancelled",
    actor="Payment handler",
):

    with transaction.atomic(using=using):

        items = (
            OrderItem.objects
            .using(using)
            .select_for_update()
            .filter(order=order)
            .order_by("product_id", "pk")
        )

        for line in items:

            entry, created = (
                Restock.objects
                .using(using)
                .get_or_create(
                    item=line,
                    defaults={
                        "reason": reason,
                        "actor": actor,
                    },
                )
            )

            if not created:
                continue

            entry.issue = credit(
                entry,
                using,
            )

            entry.save(using=using)


# ===================================================
# PHASE 2.9.2 - MANUAL RECONCILIATION
# ===================================================

def resolve_restock(
    entry_id,
    variant_id,
    actor,
    explanation,
    using="default",
):

    explanation = explanation.strip()

    if len(explanation) < 10:

        raise InventoryUnavailable(
            "Please provide a meaningful explanation "
            "of at least 10 characters."
        )

    with transaction.atomic(using=using):

        entry = (
            Restock.objects
            .using(using)
            .select_for_update()
            .get(pk=entry_id)
        )

        if entry.completed is not None:

            raise InventoryUnavailable(
                "This restoration has already been completed."
            )

        line = (
            OrderItem.objects
            .using(using)
            .select_for_update()
            .select_related("order")
            .get(pk=entry.item_id)
        )

        if line.order.status != "cancelled":

            raise InventoryUnavailable(
                "Only cancelled orders can be reconciled."
            )

        if not line.product_id:

            raise InventoryUnavailable(
                "The original product no longer exists."
            )

        product = (
            Product.objects
            .using(using)
            .select_for_update()
            .get(pk=line.product_id)
        )

        variant = (
            ProductVariant.objects
            .using(using)
            .select_for_update()
            .filter(
                pk=variant_id,
                product_id=product.pk,
            )
            .first()
        )

        if variant is None:

            raise InventoryUnavailable(
                "The selected variant does not belong "
                "to the original product."
            )

        if not variant.sku:

            raise InventoryUnavailable(
                "The selected variant has no valid SKU."
            )

        if line.quantity <= 0:

            raise InventoryUnavailable(
                "The original order quantity is invalid."
            )

        entry.item = line

        original_issue = entry.issue

        problem = credit(
            entry,
            using,
            chosen=variant.pk,
        )

        if problem:

            raise InventoryUnavailable(problem)

        entry.note = (
            f"Resolved by: {actor}\n"
            f"Original issue: {original_issue}\n"
            f"Selected SKU: {variant.sku}\n"
            f"Restored quantity: {line.quantity}\n"
            f"Explanation: {explanation}"
        )

        entry.issue = ""

        entry.save(
            using=using,
            update_fields=[
                "sku",
                "note",
                "issue",
                "completed",
            ],
        )

        return entry


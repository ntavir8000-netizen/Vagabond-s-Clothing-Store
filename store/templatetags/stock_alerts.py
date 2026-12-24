from django import template
from django.db.models import F

from store.models import Product, ProductVariant


register = template.Library()


def stock_severity(stock):

    if stock <= 0:
        return "empty"

    if stock <= 2:
        return "critical"

    return "low"


def build_inventory_notifications():

    notifications = []

    counts = {
        "empty": 0,
        "critical": 0,
        "low": 0,
    }

    variants = (
        ProductVariant.objects
        .filter(
            is_active=True,
            stock__lte=F("low_stock_threshold"),
        )
        .select_related("product")
        .order_by("stock", "product__name", "pk")
    )

    for variant in variants:

        severity = stock_severity(
            variant.stock
        )

        counts[severity] += 1

        notifications.append({
            "product_id": variant.product_id,
            "product_name": variant.product.name,
            "variant_id": variant.pk,
            "sku": variant.sku or "Pending SKU",
            "size": variant.size,
            "color": variant.color,
            "stock": variant.stock,
            "threshold": variant.low_stock_threshold,
            "severity": severity,
            "has_variant": True,
        })

    standard_products = (
        Product.objects
        .filter(
            variants__isnull=True,
            stock__lte=5,
        )
        .only(
            "id",
            "name",
            "stock",
        )
        .order_by("stock", "name", "pk")
    )

    for product in standard_products:

        severity = stock_severity(
            product.stock
        )

        counts[severity] += 1

        notifications.append({
            "product_id": product.pk,
            "product_name": product.name,
            "variant_id": None,
            "sku": "",
            "size": "",
            "color": "",
            "stock": product.stock,
            "threshold": 5,
            "severity": severity,
            "has_variant": False,
        })

    priority = {
        "empty": 0,
        "critical": 1,
        "low": 2,
    }

    notifications.sort(
        key=lambda item: (
            priority[item["severity"]],
            item["stock"],
            item["product_name"].casefold(),
            item["sku"],
        )
    )

    return {
        "items": notifications,
        "total": len(notifications),
        "empty": counts["empty"],
        "critical": counts["critical"],
        "low": counts["low"],
    }


@register.simple_tag
def inventory_notifications():

    return build_inventory_notifications()


@register.simple_tag
def stock_alerts():

    return Product.objects.filter(
        stock__lte=5
    ).order_by(
        "stock",
        "name",
        "pk",
    )

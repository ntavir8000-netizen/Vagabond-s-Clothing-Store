from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Exists, OuterRef

from .models import Product, ProductVariant

from .templatetags.stock_alerts import stock_severity


ZERO = Decimal("0.00")


def money(value):

    return Decimal(str(value)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


def percentage(value, total):

    if not total:
        return ZERO

    return money(
        Decimal(value)
        * Decimal("100")
        / Decimal(total)
    )


def summarize_inventory(
    standard_rows,
    variant_rows,
    categories=None,
):

    labels = dict(
        categories
        if categories is not None
        else Product.CATEGORY_CHOICES
    )

    groups = {

        key: {

            "key": key,

            "label": label,

            "units": 0,

            "value": ZERO,

            "records": 0,

        }

        for key, label in labels.items()

    }

    result = {

        "units": 0,

        "retail_value": ZERO,

        "standard_products": 0,

        "standard_units": 0,

        "variant_units": 0,

        "active_variants": 0,

        "inactive_variants": 0,

        "inactive_units": 0,

        "records": 0,

        "healthy": 0,

        "low": 0,

        "critical": 0,

        "empty": 0,

        "health_rate": ZERO,

        "categories": [],

    }

    def include(category, stock, price, threshold):

        stock = int(stock)

        threshold = int(threshold)

        retail_value = money(
            Decimal(str(price))
            * Decimal(stock)
        )

        result["units"] += stock

        result["retail_value"] += retail_value

        result["records"] += 1

        if stock <= threshold:

            severity = stock_severity(stock)

        else:

            severity = "healthy"

        result[severity] += 1

        group = groups.setdefault(

            category,

            {
                "key": category,
                "label": str(category or "Uncategorised"),
                "units": 0,
                "value": ZERO,
                "records": 0,
            },

        )

        group["units"] += stock

        group["value"] += retail_value

        group["records"] += 1

    for row in standard_rows:

        result["standard_products"] += 1

        result["standard_units"] += int(
            row["stock"]
        )

        include(

            row["category"],

            row["stock"],

            row["price"],

            5,

        )

    for row in variant_rows:

        if not row["is_active"]:

            result["inactive_variants"] += 1

            result["inactive_units"] += int(
                row["stock"]
            )

            continue

        result["active_variants"] += 1

        result["variant_units"] += int(
            row["stock"]
        )

        include(

            row["product__category"],

            row["stock"],

            row["product__price"],

            row["low_stock_threshold"],

        )

    result["health_rate"] = percentage(

        result["healthy"],

        result["records"],

    )

    result["alerts"] = (

        result["empty"]

        + result["critical"]

        + result["low"]

    )

    result["retail_value"] = money(
        result["retail_value"]
    )

    for group in groups.values():

        group["share"] = percentage(

            group["units"],

            result["units"],

        )

        group["value"] = money(
            group["value"]
        )

    result["categories"] = sorted(

        groups.values(),

        key=lambda item: (
            -item["units"],
            item["label"],
        ),

    )

    return result


def build_inventory_analytics(products):

    product_ids = products.order_by().values("pk")

    has_variants = ProductVariant.objects.filter(

        product_id=OuterRef("pk"),

    )

    standard_rows = (

        Product.objects.filter(

            pk__in=product_ids,

        ).filter(

            ~Exists(has_variants),

        ).order_by().values(

            "category",

            "price",

            "stock",

        )

    )

    variant_rows = (

        ProductVariant.objects.filter(

            product_id__in=product_ids,

        ).order_by().values(

            "product__category",

            "product__price",

            "stock",

            "low_stock_threshold",

            "is_active",

        )

    )

    return summarize_inventory(

        standard_rows.iterator(chunk_size=500),

        variant_rows.iterator(chunk_size=500),

    )

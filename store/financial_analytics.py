from decimal import Decimal, ROUND_HALF_UP

from django.db.models import (
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    Sum,
)

from .models import OrderItem


ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def money(value):

    return Decimal(
        str(value if value is not None else 0)
    ).quantize(
        CENT,
        rounding=ROUND_HALF_UP,
    )


def summarize_finances(groups):

    result = {

        "collected": ZERO,
        "merchandise_collected": ZERO,
        "delivered_sales": ZERO,
        "outstanding": ZERO,
        "cancelled_value": ZERO,
        "delivery_collected": ZERO,

        "paid_orders": 0,
        "outstanding_orders": 0,
        "active_orders": 0,
        "delivered_orders": 0,
        "cancelled_orders": 0,

        "cancelled_paid_orders": 0,
        "cancelled_paid_value": ZERO,

        "failed_orders": 0,
        "pending_payments": 0,
        "unpaid_orders": 0,

        "average_order": ZERO,
        "collection_rate": ZERO,

    }

    for group in groups:

        count = int(group["orders"])

        status = group["status"]

        payment = group["payment_status"]

        products = money(group["products"])

        delivery = money(group["delivery"])

        total = products + delivery

        if status == "cancelled":

            result["cancelled_orders"] += count

            result["cancelled_value"] += total

            if payment == "paid":

                result["cancelled_paid_orders"] += count

                result["cancelled_paid_value"] += total

            continue

        result["active_orders"] += count

        if status == "delivered":

            result["delivered_orders"] += count

            result["delivered_sales"] += products

        if payment == "paid":

            result["paid_orders"] += count

            result["collected"] += total

            result["merchandise_collected"] += products

            result["delivery_collected"] += delivery

        else:

            result["outstanding_orders"] += count

            result["outstanding"] += total

            if payment == "failed":

                result["failed_orders"] += count

            elif payment == "pending":

                result["pending_payments"] += count

            elif payment == "unpaid":

                result["unpaid_orders"] += count

    if result["paid_orders"]:

        result["average_order"] = money(
            result["collected"]
            / Decimal(result["paid_orders"])
        )

    if result["active_orders"]:

        result["collection_rate"] = money(
            Decimal(result["paid_orders"])
            * Decimal("100")
            / Decimal(result["active_orders"])
        )

    return result


def build_financial_overview(orders):

    orders = orders.order_by()

    order_groups = list(

        orders.values(
            "status",
            "payment_status",
        ).annotate(

            order_count=Count("pk"),

            delivery_total=Sum("delivery_fee"),

        )

    )

    line_value = ExpressionWrapper(

        F("price") * F("quantity"),

        output_field=DecimalField(
            max_digits=24,
            decimal_places=2,
        ),

    )

    item_groups = (

        OrderItem.objects.filter(

            order_id__in=orders.values("pk"),

        ).order_by().values(

            "order__status",

            "order__payment_status",

        ).annotate(

            merchandise_total=Sum(line_value),

        )

    )

    products_by_group = {

        (
            row["order__status"],
            row["order__payment_status"],
        ): money(row["merchandise_total"])

        for row in item_groups

    }

    groups = []

    for row in order_groups:

        key = (
            row["status"],
            row["payment_status"],
        )

        groups.append({

            "status": row["status"],

            "payment_status": row["payment_status"],

            "orders": row["order_count"],

            "delivery": money(
                row["delivery_total"]
            ),

            "products": products_by_group.get(
                key,
                ZERO,
            ),

        })

    return summarize_finances(groups)

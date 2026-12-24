from datetime import (
    datetime,
    timedelta,
    timezone,
)

from decimal import Decimal, ROUND_HALF_UP

from django.db.models import (
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    Sum,
)

from django.db.models.functions import TruncDate

from django.utils import timezone as django_timezone

from .models import OrderItem


BD_TIME = timezone(
    timedelta(hours=6),
    name="Asia/Dhaka",
)

ZERO = Decimal("0.00")


def money(value):

    return Decimal(
        str(value if value is not None else 0)
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


def shift_month(day, offset):

    index = day.year * 12 + day.month - 1 + offset

    return day.replace(
        year=index // 12,
        month=index % 12 + 1,
        day=1,
    )


def period_starts(today, mode):

    if mode == "daily":

        return [
            today - timedelta(days=i)
            for i in range(28, -1, -1)
        ][1:]

    if mode == "weekly":

        monday = today - timedelta(
            days=today.weekday()
        )

        return [
            monday - timedelta(weeks=i)
            for i in range(15, -1, -1)
        ]

    if mode == "monthly":

        return [
            shift_month(today, -i)
            for i in range(11, -1, -1)
        ]

    raise ValueError("Unknown chart period.")


def bucket_date(day, mode):

    if mode == "daily":
        return day

    if mode == "weekly":

        return day - timedelta(
            days=day.weekday()
        )

    return day.replace(day=1)


def label_for(day, mode):

    if mode == "monthly":
        return day.strftime("%b %y")

    return day.strftime("%d %b")


def build_series(records, today, mode):

    starts = period_starts(today, mode)

    buckets = {

        day: {
            "date": day.isoformat(),
            "label": label_for(day, mode),
            "revenue": ZERO,
            "orders": 0,
        }

        for day in starts

    }

    for day, values in records.items():

        if day > today:
            continue

        key = bucket_date(day, mode)

        if key not in buckets:
            continue

        buckets[key]["orders"] += values["orders"]

        buckets[key]["revenue"] += money(
            values["revenue"]
        )

    rows = list(buckets.values())

    midpoint = len(rows) // 2

    previous = rows[:midpoint]
    current = rows[midpoint:]

    def totals(items):

        return {

            "orders": sum(
                row["orders"] for row in items
            ),

            "revenue": str(
                money(
                    sum(
                        (
                            row["revenue"]
                            for row in items
                        ),
                        ZERO,
                    )
                )
            ),

        }

    current_total = totals(current)
    previous_total = totals(previous)

    output = []

    for index, row in enumerate(current):

        output.append({

            "date": row["date"],

            "label": row["label"],

            "orders": row["orders"],

            "revenue": str(
                money(row["revenue"])
            ),

            "previous_orders": (
                previous[index]["orders"]
            ),

            "previous_revenue": str(
                money(previous[index]["revenue"])
            ),

            "previous_date": (
                previous[index]["date"]
            ),

        })

    return {

        "rows": output,

        "current": current_total,

        "previous": previous_total,

        "start": current[0]["date"],

        "end": today.isoformat(),

        "previous_start": previous[0]["date"],

        "previous_end": (
            starts[midpoint] - timedelta(days=1)
        ).isoformat(),

    }


def build_sales_charts(orders, period=None):

    now = django_timezone.now().astimezone(BD_TIME)

    today = now.date()

    start_day = min(

        period_starts(today, "daily")[0],

        period_starts(today, "weekly")[0],

        period_starts(today, "monthly")[0],

    )

    if period and period["active"]:

        start_day = (
            period["start"]
            - timedelta(days=period["days"])
        )

    start_time = datetime.combine(
        start_day,
        datetime.min.time(),
        tzinfo=BD_TIME,
    )

    eligible = (

        orders.order_by()

        .exclude(status="cancelled")

        .filter(
            created_at__gte=start_time,
            created_at__lte=now,
        )

    )

    if period and period["active"]:

        eligible = eligible.filter(
            created_at__lt=period["end_time"]
        )

    daily_orders = (

        eligible.annotate(

            chart_day=TruncDate(
                "created_at",
                tzinfo=BD_TIME,
            ),

        ).values(

            "chart_day",

        ).annotate(

            order_count=Count("pk"),

        )

    )

    paid = eligible.filter(
        payment_status="paid"
    )

    daily_fees = (

        paid.annotate(

            chart_day=TruncDate(
                "created_at",
                tzinfo=BD_TIME,
            ),

        ).values(

            "chart_day",

        ).annotate(

            amount=Sum("delivery_fee"),

        )

    )

    line_value = ExpressionWrapper(

        F("price") * F("quantity"),

        output_field=DecimalField(

            max_digits=24,

            decimal_places=2,

        ),

    )

    daily_products = (

        OrderItem.objects.filter(

            order_id__in=paid.values("pk"),

        ).order_by().annotate(

            chart_day=TruncDate(
                "order__created_at",
                tzinfo=BD_TIME,
            ),

        ).values(

            "chart_day",

        ).annotate(

            amount=Sum(line_value),

        )

    )

    records = {}

    for row in daily_orders:

        records[row["chart_day"]] = {

            "orders": row["order_count"],

            "revenue": ZERO,

        }

    for queryset in [daily_fees, daily_products]:

        for row in queryset:

            day = row["chart_day"]

            values = records.setdefault(

                day,

                {
                    "orders": 0,
                    "revenue": ZERO,
                },

            )

            values["revenue"] += money(
                row["amount"]
            )

    if period and period["active"]:

        return {

            mode: build_filtered_series(

                records,

                period["start"],

                period["end"],

                mode,

            )

            for mode in [
                "daily",
                "weekly",
                "monthly",
            ]

        }

    return {

        mode: build_series(
            records,
            today,
            mode,
        )

        for mode in [
            "daily",
            "weekly",
            "monthly",
        ]

    }




def build_filtered_series(records, start, end, mode):

    days = (end - start).days + 1

    previous_start = start - timedelta(days=days)

    previous_end = start - timedelta(days=1)

    groups = []

    cursor = start

    while cursor <= end:

        if mode == "daily":

            finish = cursor

        elif mode == "weekly":

            finish = cursor + timedelta(
                days=6 - cursor.weekday()
            )

        elif mode == "monthly":

            finish = shift_month(
                cursor,
                1,
            ) - timedelta(days=1)

        else:

            raise ValueError("Unknown chart mode.")

        finish = min(finish, end)

        previous_cursor = cursor - timedelta(days=days)

        current_orders = 0
        previous_orders = 0

        current_revenue = ZERO
        previous_revenue = ZERO

        current_day = cursor

        while current_day <= finish:

            previous_day = (
                current_day - timedelta(days=days)
            )

            current_data = records.get(
                current_day,
                {},
            )

            old_data = records.get(
                previous_day,
                {},
            )

            current_orders += current_data.get(
                "orders",
                0,
            )

            previous_orders += old_data.get(
                "orders",
                0,
            )

            current_revenue += money(
                current_data.get("revenue", 0)
            )

            previous_revenue += money(
                old_data.get("revenue", 0)
            )

            current_day += timedelta(days=1)

        groups.append({

            "date": cursor.isoformat(),

            "label": label_for(cursor, mode),

            "orders": current_orders,

            "revenue": str(money(current_revenue)),

            "previous_orders": previous_orders,

            "previous_revenue": str(
                money(previous_revenue)
            ),

            "previous_date": (
                previous_cursor.isoformat()
            ),

        })

        cursor = finish + timedelta(days=1)

    return {

        "rows": groups,

        "current": {

            "orders": sum(
                row["orders"] for row in groups
            ),

            "revenue": str(

                money(

                    sum(

                        (
                            Decimal(row["revenue"])
                            for row in groups
                        ),

                        ZERO,

                    )

                )

            ),

        },

        "previous": {

            "orders": sum(

                row["previous_orders"]
                for row in groups

            ),

            "revenue": str(

                money(

                    sum(

                        (
                            Decimal(row["previous_revenue"])
                            for row in groups
                        ),

                        ZERO,

                    )

                )

            ),

        },

        "start": start.isoformat(),

        "end": end.isoformat(),

        "previous_start": previous_start.isoformat(),

        "previous_end": previous_end.isoformat(),

    }

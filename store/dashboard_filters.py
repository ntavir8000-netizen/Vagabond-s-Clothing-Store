from datetime import (
    date,
    datetime,
    time,
    timedelta,
)

from urllib.parse import urlencode

from django.utils import timezone

from .sales_charts import BD_TIME


PRESETS = [

    ("all", "All time"),

    ("today", "Today"),

    ("yesterday", "Yesterday"),

    ("7days", "Last 7 days"),

    ("30days", "Last 30 days"),

    ("month", "This month"),

    ("last_month", "Last month"),

    ("custom", "Custom range"),

]


def resolve_dashboard_filter(params, today=None):

    if today is None:

        today = timezone.now().astimezone(
            BD_TIME
        ).date()

    selected = params.get(
        "period",
        "all",
    )

    start = None

    end = None

    error = ""

    valid = dict(PRESETS)

    if selected not in valid:

        selected = "all"

        error = (
            "Unknown date filter. "
            "Showing all-time results."
        )

    if selected == "today":

        start = today

        end = today

    elif selected == "yesterday":

        start = today - timedelta(days=1)

        end = start

    elif selected == "7days":

        start = today - timedelta(days=6)

        end = today

    elif selected == "30days":

        start = today - timedelta(days=29)

        end = today

    elif selected == "month":

        start = today.replace(day=1)

        end = today

    elif selected == "last_month":

        end = today.replace(day=1) - timedelta(days=1)

        start = end.replace(day=1)

    elif selected == "custom":

        try:

            start = date.fromisoformat(
                params.get("start", "")
            )

            end = date.fromisoformat(
                params.get("end", "")
            )

            if start > end:

                raise ValueError(
                    "The starting date must be on "
                    "or before the ending date."
                )

            if end > today:

                raise ValueError(
                    "Future dates are not allowed."
                )

            if (end - start).days > 365:

                raise ValueError(
                    "Choose a maximum of 366 days "
                    "for interactive charts."
                )

            if start.year < 1900:

                raise ValueError(
                    "Choose a date from 1900 onwards."
                )

        except (ValueError, TypeError) as exc:

            message = str(exc)

            if (
                "isoformat" in message
                or "Invalid" in message
                or not message
            ):

                message = (
                    "Choose valid starting "
                    "and ending dates."
                )

            error = message + " Showing all-time results."

            selected = "all"

            start = None

            end = None

    start_time = None

    end_time = None

    query = ""

    if start is not None and end is not None:

        start_time = datetime.combine(

            start,

            time.min,

            tzinfo=BD_TIME,

        )

        end_time = datetime.combine(

            end + timedelta(days=1),

            time.min,

            tzinfo=BD_TIME,

        )

        query = urlencode({

            "created_at__gte": start_time.isoformat(),

            "created_at__lt": end_time.isoformat(),

        })

    return {

        "selected": selected,

        "label": valid[selected],

        "start": start,

        "end": end,

        "start_time": start_time,

        "end_time": end_time,

        "active": start is not None,

        "today": today,

        "error": error,

        "query": query,

        "presets": PRESETS,

        "days": (
            (end - start).days + 1
            if start is not None
            else None
        ),

    }


def filter_dashboard_orders(orders, period):

    if not period["active"]:

        return orders

    return orders.filter(

        created_at__gte=period["start_time"],

        created_at__lt=period["end_time"],

    )

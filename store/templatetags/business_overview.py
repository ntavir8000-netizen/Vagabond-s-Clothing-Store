from django import template
from django.contrib import admin
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from store.models import Order, Product


register = template.Library()


@register.inclusion_tag(
    "store/_business_overview.html",
    takes_context=True,
)
def business_overview(context):

    request = context.get("request")

    if request is None:
        return {"show_dashboard": False}

    user = request.user

    if not (
        user.is_authenticated
        and user.is_active
        and user.is_staff
    ):
        return {"show_dashboard": False}

    order_admin = admin.site.get_model_admin(Order)

    product_admin = admin.site.get_model_admin(Product)

    can_view_orders = (
        order_admin.has_view_or_change_permission(request)
    )

    can_view_products = (
        product_admin.has_view_or_change_permission(request)
    )

    if not can_view_orders and not can_view_products:

        return {"show_dashboard": False}

    result = {

        "show_dashboard": True,

        "can_view_orders": can_view_orders,

        "can_view_products": can_view_products,

        "dashboard_date": timezone.now(),

        "stats": {},

        "recent_orders": [],

        "available_products": 0,

    }

    if can_view_orders:

        all_orders = order_admin.get_queryset(request)

        from store.dashboard_filters import (
            resolve_dashboard_filter,
            filter_dashboard_orders,
        )

        period = resolve_dashboard_filter(
            request.GET
        )

        result["dashboard_filter"] = period

        result["dashboard_date"] = period["today"]

        orders = filter_dashboard_orders(
            all_orders,
            period,
        )

        from store.financial_analytics import build_financial_overview

        result["finance"] = build_financial_overview(orders)

        from store.sales_charts import build_sales_charts

        result["sales_charts"] = build_sales_charts(all_orders, period)

        result["stats"] = orders.aggregate(

            total=Count("pk"),

            pending=Count(
                "pk",
                filter=Q(status="pending"),
            ),

            confirmed=Count(
                "pk",
                filter=Q(status="confirmed"),
            ),

            shipped=Count(
                "pk",
                filter=Q(status="shipped"),
            ),

            delivered=Count(
                "pk",
                filter=Q(status="delivered"),
            ),

            cancelled=Count(
                "pk",
                filter=Q(status="cancelled"),
            ),

        )

        result["orders_url"] = reverse(
            "admin:store_order_changelist"
        )

        if period["active"]:

            result["orders_url"] += (
                "?" + period["query"]
            )

        latest = orders.only(
            "pk",
            "customer_name",
            "status",
            "created_at",
        ).order_by(
            "-created_at",
            "-pk",
        )[:5]

        for order in latest:

            if not order_admin.has_view_or_change_permission(
                request,
                order,
            ):
                continue

            result["recent_orders"].append({

                "id": order.pk,

                "customer": order.customer_name,

                "status": order.status,

                "status_label": order.get_status_display(),

                "created_at": order.created_at.astimezone(period["start_time"].tzinfo) if period["active"] else order.created_at,

                "url": reverse(
                    "admin:store_order_change",
                    args=[order.pk],
                ),

            })

        definitions = [

            (
                "pending",
                "Pending",
                "Awaiting confirmation",
                "clock",
            ),

            (
                "confirmed",
                "Confirmed",
                "Ready for processing",
                "check",
            ),

            (
                "shipped",
                "Shipped",
                "On the way",
                "truck",
            ),

            (
                "delivered",
                "Delivered",
                "Successfully delivered",
                "package",
            ),

            (
                "cancelled",
                "Cancelled",
                "Cancelled orders",
                "cancel",
            ),

        ]

        result["order_cards"] = [

            {
                "key": key,
                "label": label,
                "description": description,
                "icon": icon,
                "count": result["stats"][key],
                "url": (
                    result["orders_url"]
                    + ("&" if period["active"] else "?")
                    + "status__exact="
                    + key
                ),
            }

            for key, label, description, icon
            in definitions

        ]

    if can_view_products:

        products = product_admin.get_queryset(request)

        if (
            user.has_perm("store.view_productvariant")
            or user.has_perm("store.change_productvariant")
        ):

            from store.inventory_analytics import (
                build_inventory_analytics,
            )

            result["inventory_analytics"] = (
                build_inventory_analytics(products)
            )


        result["available_products"] = (
            products.filter(
                available=True
            ).count()
        )

        result["products_url"] = (

            reverse(
                "admin:store_product_changelist"
            )
            + "?available__exact=1"

        )

    return result

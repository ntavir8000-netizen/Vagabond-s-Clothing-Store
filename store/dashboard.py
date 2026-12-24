from decimal import Decimal

from django.contrib.auth.decorators import login_required

from django.db.models import Count, Q, Sum, F

from django.shortcuts import render

from django.views.decorators.cache import never_cache

from .models import (
    Order,
    OrderItem,
    CustomerProfile,
)


# ==========================================
# CUSTOMER DASHBOARD
# ==========================================

@never_cache
@login_required(login_url="sign_in")
def dashboard(request):

    customer = request.user

    # Retrieve only the current customer's orders.

    orders = Order.objects.filter(
        customer=customer
    )

    # Calculate order statistics.

    stats = orders.aggregate(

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

    # Only successfully paid and non-cancelled
    # orders contribute to the spending total.

    paid_orders = orders.filter(
        payment_status="paid"
    ).exclude(
        status="cancelled"
    )

    # Calculate delivery fees separately to avoid
    # counting the same delivery fee multiple times.

    delivery_total = paid_orders.aggregate(

        value=Sum("delivery_fee")

    )["value"] or Decimal("0.00")

    # Calculate purchased product totals.

    product_total = OrderItem.objects.filter(

        order__in=paid_orders

    ).aggregate(

        value=Sum(
            F("price") * F("quantity")
        )

    )["value"] or Decimal("0.00")

    total_spent = product_total + delivery_total

    # Retrieve saved customer information.

    profile = CustomerProfile.objects.filter(

        user=customer

    ).first()

    # Retrieve the latest five orders.

    recent_orders = orders.order_by(

        "-created_at",
        "-pk",

    ).prefetch_related(

        "items"

    )[:5]

    # Calculate profile completion.

    completed_fields = 0

    if profile:

        completed_fields = sum(

            bool(value)

            for value in [

                profile.name,
                profile.phone,
                profile.address,
                profile.delivery_area,

            ]

        )

    profile_completion = int(

        completed_fields / 4 * 100

    )

    # Calculate active orders.

    active_orders = (

        stats["pending"]
        + stats["confirmed"]
        + stats["shipped"]

    )

    from .shopping_history import shopping_history

    context = {
        "history": shopping_history(request),

        "member": customer,

        "profile": profile,

        "stats": stats,

        "total_spent": total_spent,

        "recent_orders": recent_orders,

        "profile_completion": profile_completion,

        "active_orders": active_orders,

    }

    return render(

        request,

        "store/dashboard.html",

        context,

    )
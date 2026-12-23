import re

from django.contrib.auth.decorators import login_required

from django.core.paginator import Paginator

from django.http import Http404

from django.shortcuts import get_object_or_404, render

from django.views.decorators.cache import never_cache

from .models import Order


# ==========================================
# CUSTOMER ORDER HISTORY AND ORDER DETAILS
# ==========================================

@never_cache
@login_required(login_url="sign_in")
def orders(request, pk=None):

    # Only retrieve orders belonging to
    # the currently logged-in customer.

    rows = Order.objects.filter(

        customer=request.user

    ).prefetch_related(

        "items__product"

    )

    # ======================================
    # INDIVIDUAL ORDER DETAILS
    # ======================================

    if pk is not None:

        if pk > 9223372036854775807:

            raise Http404

        order = get_object_or_404(

            rows,

            pk=pk,

        )

        subtotal = order.total - order.delivery_fee

        context = {

            "order": order,

            "subtotal": subtotal,

        }

        return render(

            request,

            "store/orders.html",

            context,

        )

    # ======================================
    # ORDER SEARCH AND FILTERING
    # ======================================

    q = request.GET.get(

        "q",

        "",

    ).strip()

    status = request.GET.get(

        "status",

        "",

    )

    choices = Order._meta.get_field(

        "status"

    ).choices

    error = ""

    # Validate selected order status.

    if status:

        if status in dict(choices):

            rows = rows.filter(

                status=status

            )

        else:

            error = "Choose a valid order status."

    # Search by order number.

    if q:

        number = q.removeprefix("#")

        if (

            re.fullmatch(
                "[0-9]{1,19}",
                number,
            )

            and 0 < int(number) <= 9223372036854775807

        ):

            rows = rows.filter(

                pk=int(number)

            )

        else:

            error = (
                "Enter an order number such as 12 or #12."
            )

    if error:

        rows = rows.none()

    # ======================================
    # PAGINATION
    # ======================================

    paginator = Paginator(

        rows.order_by(

            "-created_at",

            "-pk",

        ),

        10,

    )

    page = paginator.get_page(

        request.GET.get("page")

    )

    context = {

        "page": page,

        "q": q,

        "status": status,

        "choices": choices,

        "error": error,

    }

    return render(

        request,

        "store/orders.html",

        context,

    )
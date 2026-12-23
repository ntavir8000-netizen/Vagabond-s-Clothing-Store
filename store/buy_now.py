import copy
import secrets
import time

from django.contrib import messages
from django.core import signing
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
)

from .models import Product
from .outfits import (
    OUTFIT_SIGNATURE_SALT,
    OUTFIT_EXPIRY_SECONDS,
    options,
)
from . import views


BUY_NOW_SESSION_KEY = "vagabond_direct_checkout"

BUY_NOW_EXPIRY_SECONDS = 1800


def get_active_checkouts(request):

    checkouts = request.session.get(
        BUY_NOW_SESSION_KEY,
        {},
    )

    current_time = time.time()

    return {
        checkout_id: checkout
        for checkout_id, checkout in checkouts.items()
        if current_time - checkout["created_at"]
        < BUY_NOW_EXPIRY_SECONDS
    }


def buy_now_error(request, message):

    messages.error(request, message)

    return redirect("style_me")


@require_POST
def buy_now(request):

    token = request.POST.get(
        "outfit",
        "",
    )

    try:

        offer = signing.loads(
            token,
            salt=OUTFIT_SIGNATURE_SALT,
            max_age=OUTFIT_EXPIRY_SECONDS,
        )

    except signing.BadSignature:

        return buy_now_error(
            request,
            "This recommendation has expired. "
            "Please request a new recommendation.",
        )

    if not isinstance(offer, list) or not 1 <= len(offer) <= 3:

        return buy_now_error(
            request,
            "Invalid product selection.",
        )

    if any(
        not isinstance(row, list)
        or len(row) != 2
        or type(row[0]) is not int
        or not isinstance(row[1], str)
        for row in offer
    ):

        return buy_now_error(
            request,
            "Invalid recommendation details.",
        )

    product_ids = [
        product_id
        for product_id, price in offer
    ]

    if len(set(product_ids)) != len(product_ids):

        return buy_now_error(
            request,
            "Duplicate products are not allowed.",
        )

    products = Product.objects.filter(
        pk__in=product_ids,
        available=True,
        stock__gt=0,
    ).in_bulk()

    if len(products) != len(product_ids):

        return buy_now_error(
            request,
            "One or more products are no longer available.",
        )

    direct_items = []

    for product_id, quoted_price in offer:

        product = products[product_id]

        if str(product.price) != quoted_price:

            return buy_now_error(
                request,
                "A product price has changed. "
                "Please review your recommendations again.",
            )

        selected_size = request.POST.get(
            f"size_{product_id}",
            "",
        ).strip()

        selected_color = request.POST.get(
            f"color_{product_id}",
            "",
        ).strip()

        available_sizes = options(product.sizes)

        available_colors = options(product.colors)

        if selected_size not in (available_sizes or [""]):

            return buy_now_error(
                request,
                f"Please select a valid size for {product.name}.",
            )

        if selected_color not in (available_colors or [""]):

            return buy_now_error(
                request,
                f"Please select a valid colour for {product.name}.",
            )

        if product.stock < 1:

            return buy_now_error(
                request,
                f"{product.name} is currently out of stock.",
            )

        direct_items.append(
            {
                "product_id": product.pk,
                "size": selected_size,
                "color": selected_color,
                "quantity": 1,
                "quoted_price": str(product.price),
            }
        )

    checkout_id = secrets.token_urlsafe(24)

    checkouts = get_active_checkouts(request)

    # Limit the number of unfinished direct checkouts.

    while len(checkouts) >= 5:

        oldest = min(
            checkouts,
            key=lambda key: checkouts[key]["created_at"],
        )

        del checkouts[oldest]

    checkouts[checkout_id] = {
        "items": direct_items,
        "created_at": time.time(),
    }

    request.session[BUY_NOW_SESSION_KEY] = checkouts

    request.session.modified = True

    return redirect(
        "buy_now_checkout",
        checkout_id=checkout_id,
    )


@require_http_methods(["GET", "POST"])
def buy_now_checkout(request, checkout_id):

    checkouts = get_active_checkouts(request)

    checkout = checkouts.get(checkout_id)

    if not checkout:

        return buy_now_error(
            request,
            "Your direct checkout has expired or "
            "has already been completed.",
        )

    direct_items = checkout["items"]

    product_ids = [
        item["product_id"]
        for item in direct_items
    ]

    products = Product.objects.filter(
        pk__in=product_ids,
        available=True,
        stock__gt=0,
    ).in_bulk()

    if len(products) != len(product_ids):

        return buy_now_error(
            request,
            "A recommended product is no longer available.",
        )

    checkout_cart = []

    for item in direct_items:

        product = products[item["product_id"]]

        if str(product.price) != item["quoted_price"]:

            return buy_now_error(
                request,
                "A product price has changed. "
                "Please review the recommendation again.",
            )

        if product.stock < item["quantity"]:

            return buy_now_error(
                request,
                f"Insufficient stock for {product.name}.",
            )

        available_sizes = options(product.sizes)

        available_colors = options(product.colors)

        if item["size"] not in (available_sizes or [""]):

            return buy_now_error(
                request,
                f"The selected size of {product.name} "
                "is no longer available.",
            )

        if item["color"] not in (available_colors or [""]):

            return buy_now_error(
                request,
                f"The selected colour of {product.name} "
                "is no longer available.",
            )

        checkout_cart.append(
            {
                "product_id": item["product_id"],
                "size": item["size"],
                "color": item["color"],
                "quantity": item["quantity"],
            }
        )

    # Preserve the customer's original shopping cart.

    original_cart_exists = "cart" in request.session

    original_cart = copy.deepcopy(
        request.session.get("cart", [])
    )

    checkout_completed = False

    try:

        # Give the existing checkout view only the
        # directly selected products.

        request.session["cart"] = checkout_cart

        response = views.checkout(request)

        # The existing checkout view clears its cart
        # after COD confirmation or SSLCommerz initiation.

        if (
            request.method == "POST"
            and not request.session.get("cart")
        ):

            checkout_completed = True

    finally:

        # Always restore the original shopping cart.

        if original_cart_exists:

            request.session["cart"] = original_cart

        else:

            request.session.pop("cart", None)

        request.session.modified = True

    if checkout_completed:

        checkouts.pop(checkout_id, None)

        request.session[BUY_NOW_SESSION_KEY] = checkouts

        request.session.modified = True

    # Handle stock failure from the existing checkout view.

    if (
        response.status_code == 302
        and response.get("Location", "")
        == f"{reverse('cart')}?stock_error=1"
    ):

        return buy_now_error(
            request,
            "Stock has changed. "
            "Please review your recommended products.",
        )

    return response
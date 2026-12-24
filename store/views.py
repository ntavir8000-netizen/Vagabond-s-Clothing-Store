import json
import secrets
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import Order, OrderItem, Product


DELIVERY_FEES = {
    "inside_dhaka": Decimal("80.00"),
    "outside_dhaka": Decimal("130.00"),
}

SSLCOMMERZ_SESSION_URL = (
    "https://sandbox.sslcommerz.com/gwprocess/v4/api.php"
)
SSLCOMMERZ_VALIDATION_URL = (
    "https://sandbox.sslcommerz.com/validator/api/validationserverAPI.php"
)


class StockUnavailable(Exception):
    pass


class PaymentGatewayError(Exception):
    pass


def _sslcommerz_request(url, data, method="POST"):
    """Send a server-side request to SSLCOMMERZ and return its JSON response."""
    encoded_data = urlencode(data).encode("utf-8")

    if method == "GET":
        url = f"{url}?{encoded_data.decode('utf-8')}"
        request = Request(url, method="GET")
    else:
        request = Request(
            url,
            data=encoded_data,
            method="POST",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )

    try:
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except (
        HTTPError,
        URLError,
        TimeoutError,
        json.JSONDecodeError,
        OSError,
    ) as exc:
        raise PaymentGatewayError(
            "Could not contact the payment service. Please try again."
        ) from exc


def _restore_order_stock(order):
    """Restore reserved stock once when a pending online payment fails."""
    with transaction.atomic():
        locked_order = Order.objects.select_for_update().get(pk=order.pk)

        if (
            locked_order.payment_method != "sslcommerz"
            or locked_order.payment_status != "pending"
        ):
            return locked_order

        from .stock_transactions import restore_order_inventory

        restore_order_inventory(locked_order)

        from django.utils import timezone

        locked_order.payment_status = "failed"

        locked_order.status = "cancelled"

        locked_order.cancellation_reason = (
            "payment_issue"
        )

        locked_order.cancellation_note = (
            "Online payment failed, was cancelled, "
            "or could not be initiated."
        )

        locked_order.cancelled_at = timezone.now()

        locked_order.cancelled_by = "Payment system"

        locked_order.save(
            update_fields=[
                "payment_status",
                "status",
                "cancellation_reason",
                "cancellation_note",
                "cancelled_at",
                "cancelled_by",
            ]
        )

        return locked_order


def _verify_sslcommerz_payment(callback_data, order):
    """Validate the transaction directly with SSLCOMMERZ."""
    val_id = callback_data.get("val_id", "")
    callback_tran_id = callback_data.get("tran_id", "")

    if not val_id or callback_tran_id != order.transaction_id:
        return False, ""

    validation_data = _sslcommerz_request(
        SSLCOMMERZ_VALIDATION_URL,
        {
            "val_id": val_id,
            "store_id": settings.SSLCOMMERZ_STORE_ID,
            "store_passwd": settings.SSLCOMMERZ_STORE_PASS,
            "format": "json",
        },
        method="GET",
    )

    status = str(validation_data.get("status", "")).upper()
    tran_id = validation_data.get("tran_id", "")
    currency = str(validation_data.get("currency", "")).upper()

    try:
        paid_amount = Decimal(str(validation_data.get("amount", "0")))
    except Exception:
        return False, ""

    is_valid = (
        status in {"VALID", "VALIDATED"}
        and tran_id == order.transaction_id
        and currency == "BDT"
        and paid_amount == order.total
    )

    return is_valid, val_id


def _payment_result(request, order, success, message):
    return render(
        request,
        "store/payment_result.html",
        {
            "order": order,
            "payment_success": success,
            "message": message,
        },
    )



# ==========================================================
# PHASE 3.1 - PREMIUM STOREFRONT PHOTOGRAPHY
# ==========================================================

def build_storefront_gallery(products):

    from .models import ProductVariant

    from django.db.models import Prefetch

    products = list(
        products.prefetch_related(
            Prefetch(
                "variants",
                queryset=ProductVariant.objects.order_by("pk"),
                to_attr="storefront_variants",
            )
        )
    )

    gallery = []
    seen_images = set()

    def image_url(field):

        if not field:
            return ""

        try:
            return field.url
        except (ValueError, OSError):
            return ""

    for product in products:

        main_image = image_url(product.image)

        variants = product.storefront_variants

        available = [
            variant
            for variant in variants
            if variant.is_active
            and variant.stock > 0
            and product.stock > 0
        ]

        product.storefront_image = ""
        product.storefront_secondary_image = ""
        product.storefront_colors = []

        product.storefront_available = (
            product.stock > 0
            and (
                not variants
                or bool(available)
            )
        )

        photos = []
        colors_seen = set()

        for variant in available:

            color = variant.color.strip()

            if color and color.casefold() not in colors_seen:

                colors_seen.add(color.casefold())
                product.storefront_colors.append(color)

            url = image_url(variant.image)

            if not url:
                continue

            if any(photo["image"] == url for photo in photos):
                continue

            photos.append({
                "image": url,
                "color": color,
                "size": variant.size,
            })

        if photos:

            product.storefront_image = photos[0]["image"]

            if len(photos) > 1:
                product.storefront_secondary_image = (
                    photos[1]["image"]
                )

        elif not variants:

            product.storefront_image = main_image

            product.storefront_colors = [
                value.strip()
                for value in (product.colors or "").split(",")
                if value.strip()
            ]

            if main_image:

                photos.append({
                    "image": main_image,
                    "color": "",
                    "size": "",
                })


        # VGB-PHASE-3-3
        # Prepare colour-specific product information.

        card_options = []

        if variants:

            grouped_colours = {}

            for variant in variants:

                if not variant.is_active:
                    continue

                if variant.stock <= 0 or product.stock <= 0:
                    continue

                colour = (variant.color or "").strip()
                size = (variant.size or "").strip()

                key = colour.casefold()

                if key not in grouped_colours:

                    grouped_colours[key] = {
                        "color": colour or "Standard",
                        "image": "",
                        "sizes": [],
                        "stock": 0,
                        "low_stock": True,
                        "shared_image": False,
                    }

                option = grouped_colours[key]

                option["stock"] += variant.stock

                if not variant.is_low_stock:
                    option["low_stock"] = False

                if size and size not in option["sizes"]:
                    option["sizes"].append(size)

                photo = image_url(variant.image)

                if photo and not option["image"]:
                    option["image"] = photo

            card_options = list(grouped_colours.values())

            # Reuse photography from another active size
            # of the same colour when necessary.

            for option in card_options:

                if option["image"]:
                    continue

                for variant in variants:

                    if not variant.is_active:
                        continue

                    variant_colour = (
                        (variant.color or "").strip()
                        or "Standard"
                    )

                    if (
                        variant_colour.casefold()
                        != option["color"].casefold()
                    ):
                        continue

                    photo = image_url(variant.image)

                    if photo:
                        option["image"] = photo
                        break

            # Prefer an available colour with photography.

            card_options.sort(
                key=lambda option: not bool(option["image"])
            )

        elif product.stock > 0:

            standard_sizes = list(dict.fromkeys(
                value.strip()
                for value in (product.sizes or "").split(",")
                if value.strip()
            ))

            standard_colours = list(dict.fromkeys(
                value.strip()
                for value in (product.colors or "").split(",")
                if value.strip()
            ))

            if not standard_colours:
                standard_colours = ["Standard"]

            for colour in standard_colours:

                card_options.append({
                    "color": colour,
                    "image": main_image,
                    "sizes": standard_sizes,
                    "stock": product.stock,
                    "low_stock": False,
                    "shared_image": len(standard_colours) > 1,
                })

        product.card_options = card_options

        product.card_default = (
            card_options[0] if card_options else None
        )

        product.card_has_variants = bool(variants)

        product.card_sold_out_image = main_image

        if variants and not card_options:

            product.card_sold_out_image = next(
                (
                    image_url(variant.image)
                    for variant in variants
                    if variant.is_active and variant.image
                ),
                main_image,
            )


        if not product.storefront_available:
            continue

        for photo in photos:

            if photo["image"] in seen_images:
                continue

            if len(gallery) >= 6:
                break

            seen_images.add(photo["image"])

            gallery.append({
                "product": product,
                "image": photo["image"],
                "color": photo["color"],
                "size": photo["size"],
            })

    return products, gallery


def home(request, category_slug=None):

    from django.db.models import Count
    from django.urls import reverse

    from .storefront_filters import filter_storefront
    from .collections_data import get_collection

    collection = None

    queryset = Product.objects.filter(
        available=True
    ).order_by("id")

    params = request.GET.copy()

    if category_slug is not None:

        collection = get_collection(
            category_slug,
            Product.CATEGORY_CHOICES,
        )

        queryset = queryset.filter(
            category=category_slug
        )

        # Collection URLs determine their own category.
        # Query parameters cannot override the collection.

        params.pop("category", None)

    products, storefront_gallery = build_storefront_gallery(
        queryset
    )

    context = filter_storefront(
        products,
        params,
        Product.CATEGORY_CHOICES,
    )

    collection_url = (
        collection["url"]
        if collection
        else reverse("home")
    )

    context.update({

        "storefront_gallery": storefront_gallery,

        "storefront_cart_count": sum(
            item["quantity"]
            for item in request.session.get("cart", [])
        ),

        "categories": Product.CATEGORY_CHOICES,

        "collection": collection,

        "collection_url": collection_url,

        "collection_total": len(products),

        "collection_photo": (
            storefront_gallery[0]
            if storefront_gallery
            else None
        ),

    })

    if request.GET.get("_collection") == "1":

        return render(
            request,
            "store/_collection_results.html",
            context,
        )

    category_counts = {

        row["category"]: row["total"]

        for row in Product.objects.filter(
            available=True
        ).values(
            "category"
        ).annotate(
            total=Count("pk")
        )

    }

    context["collection_links"] = [

        {
            "slug": slug,
            "label": label,

            "url": reverse(
                "collection",
                kwargs={"category_slug": slug},
            ),

            "count": category_counts.get(slug, 0),

            "current": slug == category_slug,
        }

        for slug, label in Product.CATEGORY_CHOICES
    ]

    return render(
        request,
        "store/home.html",
        context,
    )


# =====================================================
# PHASE 2.7 - PREMIUM PRODUCT DETAILS
# =====================================================

def product_inventory_options(product):

    variants = list(
        product.variants.all().order_by("pk")
    )

    def unique_options(values):

        result = []
        seen = set()

        for value in values:

            value = value.strip()

            if value and value not in seen:

                seen.add(value)
                result.append(value)

        return result

    if variants:

        active = [
            variant
            for variant in variants
            if variant.is_active
        ]

        sizes = unique_options(
            variant.size for variant in active
        )

        colors = unique_options(
            variant.color for variant in active
        )

        combinations = [
            {
                "size": variant.size,
                "color": variant.color,
                "stock": min(
                    variant.stock,
                    product.stock,
                ),
                "threshold": variant.low_stock_threshold,
                "sku": variant.sku or "",
                "image": (
                    variant.image.url
                    if variant.image
                    else ""
                ),
            }
            for variant in active
        ]

    else:

        sizes = unique_options(
            product.sizes.split(",")
        )

        colors = unique_options(
            product.colors.split(",")
        )

        combinations = [
            {
                "size": size,
                "color": color,
                "stock": product.stock,
                "threshold": 5,
                "sku": "",
            }
            for size in (sizes or [""])
            for color in (colors or [""])
        ]

    return {
        "sizes": sizes,
        "colors": colors,
        "combinations": combinations,
        "has_variants": bool(variants),
        "default_image": (
            product.image.url
            if product.image
            else ""
        ),
    }


def product_detail(request, product_id, review_form=None):

    from .product_reviews import review_context

    product = get_object_or_404(
        Product,
        pk=product_id,
        available=True,
    )

    inventory = product_inventory_options(product)

    from .product_recommendations import (
        get_product_recommendations,
    )

    product_recommendations = get_product_recommendations(
        product,
        build_storefront_gallery,
    )

    if not any(
        item["stock"] > 0
        for item in inventory["combinations"]
    ):
        product_recommendations["complete_look"] = []


    return render(
        request,
        "store/product_detail.html",
        {
            "product": product,
            "inventory": inventory,
            "product_recommendations": product_recommendations,
            **review_context(request, product, review_form),
            "sizes": inventory["sizes"],
            "colors": inventory["colors"],
            "stock_error": (
                request.GET.get("stock_error") == "1"
            ),
            "delivery_inside": DELIVERY_FEES["inside_dhaka"],
            "delivery_outside": DELIVERY_FEES["outside_dhaka"],
            "cart_count": sum(
                item["quantity"]
                for item in request.session.get("cart", [])
            ),
        },
    )


@require_POST
def add_to_cart(request, product_id):

    import time

    from .buy_now import (
        BUY_NOW_SESSION_KEY,
        get_active_checkouts,
    )

    product = get_object_or_404(
        Product,
        pk=product_id,
        available=True,
    )

    def selection_error():

        return redirect(
            reverse(
                "product_detail",
                args=[product.pk],
            ) + "?stock_error=1"
        )

    inventory = product_inventory_options(product)

    size = request.POST.get("size", "").strip()

    color = request.POST.get("color", "").strip()

    try:
        quantity = int(
            request.POST.get("quantity", "1")
        )
    except (ValueError, TypeError):
        return selection_error()

    if quantity < 1:
        return selection_error()

    selected = next(
        (
            item for item in inventory["combinations"]
            if item["size"] == size
            and item["color"] == color
        ),
        None,
    )

    if not selected:
        return selection_error()

    if quantity > selected["stock"]:
        return selection_error()

    item = {
        "product_id": product.pk,
        "size": size,
        "color": color,
        "quantity": quantity,
    }

    if request.POST.get("action") == "buy_now":

        checkout_id = secrets.token_urlsafe(24)

        checkouts = get_active_checkouts(request)

        while len(checkouts) >= 5:

            oldest = min(
                checkouts,
                key=lambda key: checkouts[key]["created_at"],
            )

            del checkouts[oldest]

        item["quoted_price"] = str(product.price)

        checkouts[checkout_id] = {
            "items": [item],
            "created_at": time.time(),
        }

        request.session[BUY_NOW_SESSION_KEY] = checkouts

        request.session.modified = True

        return redirect(
            "buy_now_checkout",
            checkout_id=checkout_id,
        )

    cart = request.session.get("cart", [])

    product_quantity = sum(
        row["quantity"]
        for row in cart
        if row["product_id"] == product.pk
    )

    if product_quantity + quantity > product.stock:
        return selection_error()

    matching_quantity = sum(
        row["quantity"]
        for row in cart
        if row["product_id"] == product.pk
        and row["size"] == size
        and row["color"] == color
    )

    if matching_quantity + quantity > selected["stock"]:
        return selection_error()

    for row in cart:

        if (
            row["product_id"] == product.pk
            and row["size"] == size
            and row["color"] == color
        ):

            row["quantity"] += quantity
            break

    else:

        cart.append(item)

    request.session["cart"] = cart

    return redirect("cart")




# =====================================================
# PHASE 2.8.1 - VARIANT-AWARE SHOPPING CART
# =====================================================

def resolve_cart_variant(product, size, color):

    inventory = product_inventory_options(product)

    selected = next(
        (
            item
            for item in inventory["combinations"]
            if item["size"] == size
            and item["color"] == color
        ),
        None,
    )

    image = inventory.get("default_image", "")

    if inventory["has_variants"]:

        matching_image = next(
            (
                item.get("image")
                for item in inventory["combinations"]
                if item["color"].casefold() == color.casefold()
                and item.get("image")
            ),
            "",
        )

        image = (
            (selected or {}).get("image")
            or matching_image
            or image
        )

    if selected is None or not product.available:

        return {
            "valid": False,
            "stock": 0,
            "threshold": 0,
            "sku": "",
            "image": image,
        }

    return {
        "valid": True,
        "stock": selected["stock"],
        "threshold": selected["threshold"],
        "sku": selected.get("sku", ""),
        "image": image,
    }


def build_cart_summary(cart):

    from collections import Counter

    product_ids = {
        item["product_id"]
        for item in cart
    }

    products = (
        Product.objects
        .filter(pk__in=product_ids)
        .prefetch_related("variants")
        .in_bulk()
    )

    product_totals = Counter()

    variant_totals = Counter()

    for item in cart:

        key = (
            item["product_id"],
            item.get("size", ""),
            item.get("color", ""),
        )

        quantity = item["quantity"]

        product_totals[item["product_id"]] += quantity

        variant_totals[key] += quantity

    rows = []

    subtotal = Decimal("0.00")

    total_quantity = 0

    has_conflicts = False

    for index, item in enumerate(cart):

        product_id = item["product_id"]

        product = products.get(product_id)

        size = item.get("size", "")

        color = item.get("color", "")

        quantity = item["quantity"]

        if product is None:

            rows.append({
                "index": index,
                "product": None,
                "name": "Unavailable product",
                "quantity": quantity,
                "size": size,
                "color": color,
                "image": "",
                "sku": "",
                "stock": 0,
                "line_total": Decimal("0.00"),
                "can_increase": False,
                "conflict": True,
                "warning": (
                    "This product is no longer available. "
                    "Please remove it."
                ),
            })

            has_conflicts = True

            continue

        selection = resolve_cart_variant(
            product,
            size,
            color,
        )

        key = (product_id, size, color)

        selected_stock = selection["stock"]

        warning = ""

        conflict = False

        if not selection["valid"]:

            conflict = True

            warning = (
                "This selection is no longer available."
            )

        elif quantity < 1:

            conflict = True

            warning = "Invalid quantity."

        elif selected_stock <= 0:

            conflict = True

            warning = "Currently out of stock."

        elif variant_totals[key] > selected_stock:

            conflict = True

            warning = (
                f"Only {selected_stock} available "
                "for this selection."
            )

        elif product_totals[product_id] > product.stock:

            conflict = True

            warning = (
                f"Only {product.stock} available "
                "across this product."
            )

        elif selected_stock <= selection["threshold"]:

            warning = (
                f"Only {selected_stock} left in stock."
            )

        if conflict:
            has_conflicts = True

        line_total = product.price * quantity

        subtotal += line_total

        total_quantity += quantity

        can_increase = (
            not conflict
            and variant_totals[key] < selected_stock
            and product_totals[product_id] < product.stock
        )

        rows.append({
            "index": index,
            "product": product,
            "name": product.name,
            "size": size,
            "color": color,
            "quantity": quantity,
            "image": selection["image"],
            "sku": selection["sku"],
            "stock": selected_stock,
            "line_total": line_total,
            "warning": warning,
            "conflict": conflict,
            "can_increase": can_increase,
        })

    return {
        "cart_items": rows,
        "total": subtotal,
        "total_quantity": total_quantity,
        "has_conflicts": has_conflicts,
    }


def cart_view(request):

    cart = request.session.get("cart", [])

    context = build_cart_summary(cart)

    context["stock_error"] = (
        request.GET.get("stock_error") == "1"
    )

    return render(
        request,
        "store/cart.html",
        context,
    )


@require_POST
def update_cart_quantity(request, item_index):

    cart = request.session.get("cart", [])

    if not 0 <= item_index < len(cart):
        return redirect("cart")

    action = request.POST.get("action")

    if action == "increase":

        summary = build_cart_summary(cart)

        row = summary["cart_items"][item_index]

        if not row["can_increase"]:

            return redirect(
                reverse("cart") + "?stock_error=1"
            )

        cart[item_index]["quantity"] += 1

    elif action == "decrease":

        cart[item_index]["quantity"] -= 1

        if cart[item_index]["quantity"] <= 0:

            cart.pop(item_index)

    else:

        return redirect("cart")

    request.session["cart"] = cart

    request.session.modified = True

    return redirect("cart")




@require_POST
def remove_from_cart(request, item_index):
    cart = request.session.get("cart", [])

    if 0 <= item_index < len(cart):
        cart.pop(item_index)
        request.session["cart"] = cart

    return redirect("cart")


def checkout(request):

    # Phase 2.8.2 - Shared variant-aware checkout

    cart = request.session.get("cart", [])

    if not cart:
        return redirect("cart")

    inventory_check = build_cart_summary(cart)

    if inventory_check["has_conflicts"]:

        return redirect(
            reverse("cart") + "?stock_error=1"
        )

    cart_items = inventory_check["cart_items"]

    subtotal = inventory_check["total"]

    if not cart_items:
        return redirect("cart")

    error = ""
    customer_name = ""
    phone = ""
    address = ""
    delivery_area = "inside_dhaka"
    payment_method = "cod"

    # Phase 1.7 - initial delivery details only

    if request.method == "GET" and request.user.is_authenticated:

        from .models import CustomerProfile

        profile = CustomerProfile.objects.filter(
            user=request.user
        ).first()

        if profile:

            customer_name = (
                profile.name or customer_name
            )

            phone = (
                profile.phone or phone
            )

            address = (
                profile.address or address
            )

            if profile.delivery_area in DELIVERY_FEES:

                delivery_area = profile.delivery_area

    if request.method == "POST":
        customer_name = request.POST.get(
            "customer_name", ""
        ).strip()
        phone = request.POST.get("phone", "").strip()
        address = request.POST.get("address", "").strip()
        delivery_area = request.POST.get(
            "delivery_area",
            "inside_dhaka",
        )
        payment_method = request.POST.get("payment_method", "cod")

        if delivery_area not in DELIVERY_FEES:
            delivery_area = "inside_dhaka"
            error = "Please choose a valid delivery area."

        if payment_method not in {"cod", "sslcommerz"}:
            payment_method = "cod"
            error = "Please choose a valid payment method."

        if not customer_name or not phone or not address:
            error = "Please fill in your name, phone number, and address."

        if not error:
            delivery_fee = DELIVERY_FEES[delivery_area]

            try:
                with transaction.atomic():
                    order = Order.objects.create(
                        customer=request.user if request.user.is_authenticated else None,
                        customer_name=customer_name,
                        phone=phone,
                        address=address,
                        delivery_area=delivery_area,
                        delivery_fee=delivery_fee,
                        payment_method=payment_method,
                        payment_status=(
                            "pending"
                            if payment_method == "sslcommerz"
                            else "unpaid"
                        ),
                    )

                    order.transaction_id = (
                        f"VAG-{order.pk}-{secrets.token_hex(4).upper()}"
                    )
                    order.save(update_fields=["transaction_id"])

                    from .stock_transactions import (
                        reserve_order_inventory,
                        InventoryUnavailable,
                    )

                    try:

                        reserve_order_inventory(
                            order,
                            cart,
                        )

                    except InventoryUnavailable as exc:

                        raise StockUnavailable from exc

                    if not order.items.exists():
                        raise StockUnavailable

            except StockUnavailable:
                error_url = f"{reverse('cart')}?stock_error=1"
                return redirect(error_url)

            if payment_method == "cod":
                request.session["cart"] = []
                return render(
                    request,
                    "store/order_success.html",
                    {"order": order},
                )

            if (
                not settings.SSLCOMMERZ_STORE_ID
                or not settings.SSLCOMMERZ_STORE_PASS
            ):
                _restore_order_stock(order)
                error = (
                    "SSLCOMMERZ credentials are missing. "
                    "Check your .env file."
                )
            else:
                product_names = ", ".join(
                    item.product_name for item in order.items.all()
                )[:250]

                shipping_area = (
                    "Inside Dhaka"
                    if delivery_area == "inside_dhaka"
                    else "Outside Dhaka"
                )

                session_data = {
                    "store_id": settings.SSLCOMMERZ_STORE_ID,
                    "store_passwd": settings.SSLCOMMERZ_STORE_PASS,
                    "total_amount": str(order.total),
                    "currency": "BDT",
                    "tran_id": order.transaction_id,
                    "success_url": request.build_absolute_uri(
                        reverse("sslcommerz_success")
                    ),
                    "fail_url": request.build_absolute_uri(
                        reverse("sslcommerz_fail")
                    ),
                    "cancel_url": request.build_absolute_uri(
                        reverse("sslcommerz_cancel")
                    ),
                    "ipn_url": request.build_absolute_uri(
                        reverse("sslcommerz_ipn")
                    ),
                    "cus_name": customer_name,
                    "cus_email": "customer@example.com",
                    "cus_add1": address[:100],
                    "cus_city": "Dhaka",
                    "cus_postcode": "1200",
                    "cus_country": "Bangladesh",
                    "cus_phone": phone,
                    "shipping_method": "YES",
                    "ship_name": customer_name[:50],
                    "ship_add1": address[:50],
                    "ship_add2": address[50:100],
                    "ship_area": shipping_area,
                    "ship_city": "Dhaka",
                    "ship_sub_city": "Dhaka",
                    "ship_postcode": "1200",
                    "ship_country": "Bangladesh",
                    "product_name": product_names or "Clothing order",
                    "product_category": "Clothing",
                    "product_profile": "general",
                    "value_a": str(order.pk),
                }

                try:
                    gateway_response = _sslcommerz_request(
                        SSLCOMMERZ_SESSION_URL,
                        session_data,
                    )
                except PaymentGatewayError as exc:
                    _restore_order_stock(order)
                    error = str(exc)
                else:
                    gateway_url = gateway_response.get("GatewayPageURL")

                    if (
                        gateway_response.get("status") == "SUCCESS"
                        and gateway_url
                    ):
                        request.session["cart"] = []
                        return redirect(gateway_url)

                    _restore_order_stock(order)
                    error = (
                        gateway_response.get("failedreason")
                        or "SSLCOMMERZ could not start the payment. "
                        "Please try again."
                    )

    delivery_fee = DELIVERY_FEES[delivery_area]
    total = subtotal + delivery_fee

    delivery_options = [
        (
            "inside_dhaka",
            "Inside Dhaka",
            DELIVERY_FEES["inside_dhaka"],
        ),
        (
            "outside_dhaka",
            "Outside Dhaka",
            DELIVERY_FEES["outside_dhaka"],
        ),
    ]

    return render(
        request,
        "store/checkout.html",
        {
            "error": error,
            "customer_name": customer_name,
            "phone": phone,
            "address": address,
            "cart_items": cart_items,
            "subtotal": subtotal,
            "delivery_area": delivery_area,
            "delivery_fee": delivery_fee,
            "total": total,
            "delivery_options": delivery_options,
            "payment_method": payment_method,
        },
    )


@csrf_exempt
def sslcommerz_success(request):
    callback_data = request.POST if request.method == "POST" else request.GET
    tran_id = callback_data.get("tran_id", "")

    order = Order.objects.filter(
        transaction_id=tran_id,
        payment_method="sslcommerz",
    ).first()

    if order is None:
        return HttpResponse("Order not found.", status=404)

    try:
        is_valid, val_id = _verify_sslcommerz_payment(
            callback_data,
            order,
        )
    except PaymentGatewayError:
        return _payment_result(
            request,
            order,
            False,
            "We could not verify the payment yet. Please contact the store.",
        )

    if not is_valid:
        return _payment_result(
            request,
            order,
            False,
            "The payment could not be verified.",
        )

    with transaction.atomic():
        locked_order = Order.objects.select_for_update().get(pk=order.pk)

        # VGB_PAYMENT_GUARD_285
        if (
            locked_order.status == "cancelled"
            or locked_order.payment_status not in {
                "pending",
                "paid",
            }
        ):

            import logging

            logging.getLogger(__name__).warning(
                "Verified payment requires manual "
                "reconciliation for order %s",
                locked_order.pk,
            )

            return _payment_result(
                request,
                locked_order,
                False,
                "Your payment needs manual verification. "
                "Please contact the store before placing "
                "another order.",
            )

        if locked_order.payment_status != "paid":
            locked_order.payment_status = "paid"
            locked_order.sslcommerz_val_id = val_id
            locked_order.save(
                update_fields=[
                    "payment_status",
                    "sslcommerz_val_id",
                ]
            )

    return _payment_result(
        request,
        order,
        True,
        "Your payment was verified and your order is confirmed.",
    )


@csrf_exempt
def sslcommerz_fail(request):
    callback_data = request.POST if request.method == "POST" else request.GET
    tran_id = callback_data.get("tran_id", "")

    order = Order.objects.filter(
        transaction_id=tran_id,
        payment_method="sslcommerz",
    ).first()

    if order is None:
        return HttpResponse("Order not found.", status=404)

    order = _restore_order_stock(order)

    return _payment_result(
        request,
        order,
        False,
        "The payment failed. Your order was not completed.",
    )


@csrf_exempt
def sslcommerz_cancel(request):
    callback_data = request.POST if request.method == "POST" else request.GET
    tran_id = callback_data.get("tran_id", "")

    order = Order.objects.filter(
        transaction_id=tran_id,
        payment_method="sslcommerz",
    ).first()

    if order is None:
        return HttpResponse("Order not found.", status=404)

    order = _restore_order_stock(order)

    return _payment_result(
        request,
        order,
        False,
        "You cancelled the payment. Your order was not completed.",
    )


@csrf_exempt
@require_POST
def sslcommerz_ipn(request):
    callback_data = request.POST
    tran_id = callback_data.get("tran_id", "")

    order = Order.objects.filter(
        transaction_id=tran_id,
        payment_method="sslcommerz",
    ).first()

    if order is None:
        return HttpResponse("Order not found.", status=404)

    try:
        is_valid, val_id = _verify_sslcommerz_payment(
            callback_data,
            order,
        )
    except PaymentGatewayError:
        return HttpResponse("Could not verify payment.", status=502)

    if not is_valid:
        return HttpResponse("Invalid payment.", status=400)

    with transaction.atomic():
        locked_order = Order.objects.select_for_update().get(pk=order.pk)

        # VGB_PAYMENT_GUARD_285
        if (
            locked_order.status == "cancelled"
            or locked_order.payment_status not in {
                "pending",
                "paid",
            }
        ):

            import logging

            logging.getLogger(__name__).warning(
                "Verified IPN requires manual "
                "reconciliation for order %s",
                locked_order.pk,
            )

            return HttpResponse(
                "Manual payment reconciliation required.",
                status=409,
            )

        if locked_order.payment_status != "paid":
            locked_order.payment_status = "paid"
            locked_order.sslcommerz_val_id = val_id
            locked_order.save(
                update_fields=[
                    "payment_status",
                    "sslcommerz_val_id",
                ]
            )

    return HttpResponse("Payment validated.", status=200)
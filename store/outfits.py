import copy
import time
from decimal import Decimal, InvalidOperation

from django import forms
from django.core import signing
from django.shortcuts import redirect, render
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
)

from .models import Product
from .stylist import rank_pairs


OUTFIT_SIGNATURE_SALT = "vagabond-style-me-outfit"
OUTFIT_EXPIRY_SECONDS = 30 * 60


def options(value):
    """Turn comma-separated sizes or colours into a clean list."""
    return list(
        dict.fromkeys(
            item.strip()
            for item in value.split(",")
            if item.strip()
        )
    )


class StyleForm(forms.Form):
    occasion = forms.ChoiceField(
        label="Where are you going?",
        choices=[
            ("University", "University"),
            ("Casual outing", "Casual outing"),
            ("Date", "Date"),
            ("Party", "Party"),
        ],
    )

    style = forms.ChoiceField(
        label="Choose your style",
        choices=[
            ("Casual", "Casual"),
            ("Minimal", "Minimal"),
            ("Streetwear", "Streetwear"),
            ("Smart casual", "Smart casual"),
        ],
    )

    budget = forms.DecimalField(
        label="Clothing budget (৳)",
        min_value=1,
        max_value=999999,
        max_digits=8,
        decimal_places=2,
        initial=2000,
        help_text="Delivery charges are added at checkout.",
        widget=forms.NumberInput(
            attrs={
                "placeholder": "For example: 2000",
                "step": "0.01",
            }
        ),
    )

    top_size = forms.ChoiceField(
        label="Your top size",
    )

    pants_size = forms.ChoiceField(
        label="Your pants size",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        category_groups = {
            "top_size": ["t-shirts", "shirts", "hoodies"],
            "pants_size": ["pants"],
        }

        for field_name, categories in category_groups.items():
            available_sizes = set()

            products = Product.objects.filter(
                available=True,
                stock__gt=0,
                category__in=categories,
            )

            for size_text in products.values_list(
                "sizes",
                flat=True,
            ):
                available_sizes.update(options(size_text))

            size_choices = [
                (size, size)
                for size in sorted(available_sizes)
            ]

            self.fields[field_name].choices = [
                ("", "Choose your size"),
                *size_choices,
            ]


def candidates(data):
    """Find available top-and-pants combinations."""
    budget = data["budget"]

    def eligible_products(categories, requested_size):
        matching_products = []

        products = Product.objects.filter(
            available=True,
            stock__gt=0,
            price__lte=budget,
            category__in=categories,
        ).order_by("price", "id")

        for product in products.iterator(chunk_size=100):
            product_sizes = options(product.sizes)

            if requested_size in product_sizes:
                matching_products.append(product)

            # Keep the number of combinations manageable.
            if len(matching_products) >= 40:
                break

        return matching_products

    tops = eligible_products(
        ["t-shirts", "shirts", "hoodies"],
        data["top_size"],
    )

    pants = eligible_products(
        ["pants"],
        data["pants_size"],
    )

    matching_pairs = []

    for top in tops:
        for bottom in pants:
            total_price = top.price + bottom.price

            if total_price <= budget:
                matching_pairs.append((top, bottom))

    # Give suitable top categories an initial preference.
    if (
        data["style"] == "Smart casual"
        or data["occasion"] in ["Date", "Party"]
    ):
        preferred_category = "shirts"

    elif data["style"] == "Streetwear":
        preferred_category = "hoodies"

    else:
        preferred_category = "t-shirts"

    matching_pairs.sort(
        key=lambda pair: (
            pair[0].category != preferred_category,
            pair[0].price + pair[1].price,
            pair[0].id,
            pair[1].id,
        )
    )

    return matching_pairs[:30]


@require_http_methods(["GET", "POST"])
def style_me(request):
    """Display the form and generate outfit suggestions."""
    saved_preferences = request.session.get(
        "style_preferences",
        {},
    )

    form = StyleForm(
        request.POST if request.method == "POST" else None,
        initial=saved_preferences,
    )

    context = {
        "form": form,
        "outfits": [],
        "submitted": False,
        "ai_used": False,
        "error": "",
    }

    if request.method == "POST" and form.is_valid():
        context["submitted"] = True

        now = time.time()
        last_request = request.session.get(
            "style_last_request",
            0,
        )

        if now - last_request < 10:
            context["error"] = (
                "Please wait a few seconds before "
                "building another outfit."
            )

            return render(
                request,
                "store/style_me.html",
                context,
            )

        request.session["style_last_request"] = now

        data = form.cleaned_data

        # Store simple values that can be saved in the session.
        request.session["style_preferences"] = {
            name: str(value)
            for name, value in data.items()
        }

        pairs = candidates(data)

        if pairs:
            selected, ai_used = rank_pairs(pairs, data)
            context["ai_used"] = ai_used

            for index, reason in selected:
                top, bottom = pairs[index]

                sizes = [
                    data["top_size"],
                    data["pants_size"],
                ]

                total = top.price + bottom.price

                # Sign the selection so submitted product details
                # cannot be changed without detection.
                token = signing.dumps(
                    {
                        "ids": [top.id, bottom.id],
                        "sizes": sizes,
                        "prices": [
                            str(top.price),
                            str(bottom.price),
                        ],
                    },
                    salt=OUTFIT_SIGNATURE_SALT,
                    compress=True,
                )

                pieces = []

                for product, size in zip(
                    (top, bottom),
                    sizes,
                ):
                    pieces.append(
                        {
                            "product": product,
                            "size": size,
                            "colors": options(product.colors),
                        }
                    )

                context["outfits"].append(
                    {
                        "pieces": pieces,
                        "total": total,
                        "reason": reason,
                        "token": token,
                    }
                )

    return render(
        request,
        "store/style_me.html",
        context,
    )


def _outfit_error(request, message):
    """Show a helpful message without changing the cart."""
    form = StyleForm(
        initial=request.session.get(
            "style_preferences",
            {},
        )
    )

    return render(
        request,
        "store/style_me.html",
        {
            "form": form,
            "outfits": [],
            "submitted": False,
            "ai_used": False,
            "error": message,
        },
        status=400,
    )


@require_POST
def add_outfit(request):
    """Validate both pieces before adding them to the cart."""
    token = request.POST.get("outfit", "")

    try:
        offer = signing.loads(
            token,
            salt=OUTFIT_SIGNATURE_SALT,
            max_age=OUTFIT_EXPIRY_SECONDS,
        )

        product_ids = offer["ids"]
        sizes = offer["sizes"]
        quoted_prices = offer["prices"]

        if not (
            isinstance(product_ids, list)
            and isinstance(sizes, list)
            and isinstance(quoted_prices, list)
        ):
            raise ValueError("Invalid outfit format.")

        if not (
            len(product_ids) == 2
            and len(sizes) == 2
            and len(quoted_prices) == 2
        ):
            raise ValueError("An outfit must contain two pieces.")

        if any(type(product_id) is not int for product_id in product_ids):
            raise ValueError("Invalid product ID.")

        if len(set(product_ids)) != 2:
            raise ValueError("An outfit must contain different products.")

        if any(not isinstance(size, str) for size in sizes):
            raise ValueError("Invalid size.")

        quoted_prices = [
            Decimal(str(price))
            for price in quoted_prices
        ]

        if any(not price.is_finite() for price in quoted_prices):
            raise ValueError("Invalid price.")

    except (
        signing.BadSignature,
        KeyError,
        TypeError,
        ValueError,
        InvalidOperation,
    ):
        return _outfit_error(
            request,
            "This outfit has expired or could not be verified. "
            "Please build a fresh outfit.",
        )

    # Read current availability, stock and prices.
    products = Product.objects.filter(
        id__in=product_ids,
        available=True,
        stock__gt=0,
    ).in_bulk()

    if len(products) != 2:
        return _outfit_error(
            request,
            "One of these pieces is no longer available. "
            "Please build another outfit.",
        )

    for product_id, quoted_price in zip(
        product_ids,
        quoted_prices,
    ):
        if products[product_id].price != quoted_price:
            return _outfit_error(
                request,
                "A product price has changed. "
                "Please build a fresh outfit to review the new total.",
            )

    # Work on a copy so a failed check cannot add half an outfit.
    cart = copy.deepcopy(
        request.session.get("cart", [])
    )

    for product_id, size in zip(product_ids, sizes):
        product = products[product_id]

        available_sizes = options(product.sizes)
        available_colors = options(product.colors)

        selected_color = request.POST.get(
            f"color_{product_id}",
            "",
        )

        if size not in available_sizes:
            return _outfit_error(
                request,
                "A selected size is no longer listed. "
                "Please build a fresh outfit.",
            )

        if available_colors:
            if selected_color not in available_colors:
                return _outfit_error(
                    request,
                    "Please build the outfit again and choose "
                    "an available colour for each piece.",
                )

        elif selected_color:
            return _outfit_error(
                request,
                "A selected colour is no longer listed. "
                "Please build a fresh outfit.",
            )

        # Stock is shared across this product's sizes and colours
        # in the current Product model.
        quantity_in_cart = sum(
            item["quantity"]
            for item in cart
            if item["product_id"] == product_id
        )

        if quantity_in_cart + 1 > product.stock:
            return _outfit_error(
                request,
                f"There is not enough stock of {product.name} "
                "to add another one. Please review your cart.",
            )

        existing_item = next(
            (
                item
                for item in cart
                if (
                    item["product_id"] == product_id
                    and item["size"] == size
                    and item["color"] == selected_color
                )
            ),
            None,
        )

        if existing_item is not None:
            existing_item["quantity"] += 1

        else:
            cart.append(
                {
                    "product_id": product_id,
                    "size": size,
                    "color": selected_color,
                    "quantity": 1,
                }
            )

    # Save only after both products pass every check.
    request.session["cart"] = cart

    return redirect("cart")

"""Inventory-aware recommendations for product detail pages."""

from django.db.models import F
from django.db.models.functions import Abs
from django.urls import reverse

from .models import Product


COMPLEMENTARY_CATEGORIES = {

    "t-shirts": ("pants",),

    "shirts": ("pants",),

    "hoodies": ("pants",),

    "pants": (
        "t-shirts",
        "shirts",
        "hoodies",
    ),

    "other": (),

}


CANDIDATE_LIMIT = 24

DISPLAY_LIMIT = 4


def available_options(product):

    options = []

    for option in product.card_options:

        stock = int(option.get("stock", 0))

        if stock <= 0:
            continue

        options.append({

            "color": str(
                option.get("color") or "Standard"
            ),

            "sizes": [
                str(size)
                for size in option.get("sizes", [])
                if size
            ],

            "image": str(
                option.get("image") or ""
            ),

            "shared_image": bool(
                option.get("shared_image", False)
            ),

        })

    return options


def prepare_candidate(product, current):

    options = available_options(product)

    if not options:
        return None

    return {

        "id": product.pk,

        "name": product.name,

        "category": product.category,

        "category_label": str(
            product.get_category_display()
        ),

        "price": str(product.price),

        "combined_price": str(
            current.price + product.price
        ),

        "url": reverse(
            "product_detail",
            args=[product.pk],
        ),

        "options": options,

        "has_variants": bool(
            product.card_has_variants
        ),

    }


def recommendation_group(
    current,
    categories,
    gallery_builder,
    excluded_ids,
):

    if not categories:
        return []

    queryset = (

        Product.objects.filter(
            available=True,
            stock__gt=0,
            category__in=categories,
        )

        .exclude(
            pk__in=excluded_ids
        )

        .annotate(
            recommendation_distance=Abs(
                F("price") - current.price
            )
        )

        .order_by(
            "recommendation_distance",
            "pk",
        )

    )[:CANDIDATE_LIMIT]

    products, _ = gallery_builder(queryset)

    prepared = []

    for product in products:

        if product.pk in excluded_ids:
            continue

        if not product.storefront_available:
            continue

        candidate = prepare_candidate(
            product,
            current,
        )

        if candidate is None:
            continue

        prepared.append(candidate)

        excluded_ids.add(product.pk)

    return prepared


def get_product_recommendations(
    current,
    gallery_builder,
):

    excluded_ids = {current.pk}

    complementary = COMPLEMENTARY_CATEGORIES.get(
        current.category,
        (),
    )

    complete_look = []

    if current.stock > 0:

        complete_look = recommendation_group(
            current=current,
            categories=complementary,
            gallery_builder=gallery_builder,
            excluded_ids=excluded_ids,
        )

    similar = recommendation_group(
        current=current,
        categories=(current.category,),
        gallery_builder=gallery_builder,
        excluded_ids=excluded_ids,
    )

    return {

        "current_id": current.pk,

        "current_price": str(current.price),

        "current_category": current.category,

        "complete_look": complete_look,

        "similar": similar,

        "display_limit": DISPLAY_LIMIT,

    }

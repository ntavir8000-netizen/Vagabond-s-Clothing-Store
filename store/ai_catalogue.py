from django.db.models import (
    Exists,
    OuterRef,
    Prefetch,
)

from .models import Product, ProductVariant


def split_options(value):

    result = []

    seen = set()

    for option in (value or "").split(","):

        option = option.strip()

        if not option:
            continue

        if option.casefold() in seen:
            continue

        seen.add(option.casefold())

        result.append(option)

    return result


def available_ai_products():

    all_variants = ProductVariant.objects.filter(
        product_id=OuterRef("pk")
    )

    sellable_variants = all_variants.filter(
        is_active=True,
        stock__gt=0,
    )

    products = (
        Product.objects
        .filter(
            available=True,
            stock__gt=0,
        )
        .annotate(
            ai_has_variants=Exists(all_variants),
            ai_has_stock=Exists(sellable_variants),
        )
        .exclude(
            ai_has_variants=True,
            ai_has_stock=False,
        )
        .prefetch_related(
            Prefetch(
                "variants",
                queryset=(
                    ProductVariant.objects
                    .filter(
                        is_active=True,
                        stock__gt=0,
                    )
                    .order_by("pk")
                ),
                to_attr="ai_sellable_variants",
            )
        )
    )

    return products


def build_ai_product(product):

    if not product.available or product.stock <= 0:
        return None

    if hasattr(product, "ai_sellable_variants"):

        variants = product.ai_sellable_variants

        has_variants = product.ai_has_variants

    else:

        all_variants = list(
            product.variants.all().order_by("pk")
        )

        has_variants = bool(all_variants)

        variants = [
            variant
            for variant in all_variants
            if variant.is_active and variant.stock > 0
        ]

    record = {
        "id": product.pk,
        "name": product.name,
        "category": product.category,
        "price_bdt": str(product.price),
        "description": (
            product.description or ""
        )[:180],
    }

    if has_variants:

        if not variants:
            return None

        variant_stock = sum(
            variant.stock
            for variant in variants
        )

        if variant_stock != product.stock:

            # Avoid recommending inconsistent inventory.

            return None

        record["inventory_type"] = "variant"

        record["total_stock"] = variant_stock

        record["variants"] = [

            {
                "sku": variant.sku or "",
                "size": variant.size,
                "color": variant.color,
                "stock": variant.stock,
                "low_stock": variant.is_low_stock,
            }

            for variant in variants

        ]

    else:

        record["inventory_type"] = "standard"

        record["total_stock"] = product.stock

        record["sizes"] = split_options(
            product.sizes
        )

        record["colors"] = split_options(
            product.colors
        )

        record["variants"] = []

    return record


def build_ai_catalogue(products):

    catalogue = []

    for product in products:

        record = build_ai_product(product)

        if record is not None:
            catalogue.append(record)

    return catalogue


# ====================================================
# PHASE 2.10.2 - AI VARIANT SELECTION
# ====================================================

def ai_variant_cards(product):

    record = build_ai_product(product)

    if not record:
        return []

    if record["inventory_type"] != "variant":
        return []

    if hasattr(product, "ai_sellable_variants"):

        variants = product.ai_sellable_variants

    else:

        variants = list(
            product.variants.filter(
                is_active=True,
                stock__gt=0,
            ).order_by("pk")
        )

    result = []

    for variant in variants:

        if not variant.sku:
            continue

        image_url = ""

        exact_image = variant.image

        if exact_image:

            image_url = exact_image.url

        else:

            same_colour = next(
                (
                    other
                    for other in variants
                    if other.color.casefold()
                    == variant.color.casefold()
                    and other.image
                ),
                None,
            )

            if same_colour:

                image_url = same_colour.image.url

        matching_photo = bool(image_url)

        if not image_url and product.image:

            image_url = product.image.url

        result.append({
            "sku": variant.sku,
            "size": variant.size,
            "color": variant.color,
            "stock": variant.stock,
            "image": image_url,
            "matching_photo": matching_photo,
            "low_stock": variant.is_low_stock,
        })

    return result


def resolve_ai_selection(product, post_data):

    record = build_ai_product(product)

    if not record:
        return None

    if record["inventory_type"] == "variant":

        selected_sku = post_data.get(
            f"variant_{product.pk}",
            "",
        ).strip()

        if not selected_sku:
            return None

        selection = next(
            (
                variant
                for variant in record["variants"]
                if variant["sku"] == selected_sku
            ),
            None,
        )

        if not selection:
            return None

        if selection["stock"] < 1:
            return None

        return {
            "size": selection["size"],
            "color": selection["color"],
            "stock": selection["stock"],
            "sku": selection["sku"],
        }

    size = post_data.get(
        f"size_{product.pk}",
        "",
    ).strip()

    color = post_data.get(
        f"color_{product.pk}",
        "",
    ).strip()

    if size not in (record["sizes"] or [""]):

        return None

    if color not in (record["colors"] or [""]):

        return None

    return {
        "size": size,
        "color": color,
        "stock": product.stock,
        "sku": "",
    }


# ====================================================
# PHASE 2.10.3 - SHOPPING PREFERENCE MATCHING
# ====================================================

def normalize_ai_size(value):

    if not isinstance(value, str):
        return ""

    value = value.strip().upper()

    aliases = {
        "EXTRA SMALL": "XS",
        "SMALL": "S",
        "MEDIUM": "M",
        "LARGE": "L",
        "EXTRA LARGE": "XL",
        "DOUBLE EXTRA LARGE": "XXL",
        "2XL": "XXL",
        "3XL": "XXXL",
    }

    return aliases.get(value, value)


def normalize_ai_color(value):

    if not isinstance(value, str):
        return ""

    return " ".join(
        value.strip().casefold().split()
    )


def match_ai_preference(product, preference):

    result = {
        "size": "",
        "color": "",
        "sku": "",
        "matched": False,
    }

    if not isinstance(preference, dict):
        return result

    requested_size = normalize_ai_size(
        preference.get("size")
    )

    requested_color = normalize_ai_color(
        preference.get("color")
    )

    if not requested_size and not requested_color:
        return result

    record = build_ai_product(product)

    if not record:
        return result

    if record["inventory_type"] == "variant":

        matching = []

        for variant in record["variants"]:

            size = normalize_ai_size(
                variant["size"]
            )

            color = normalize_ai_color(
                variant["color"]
            )

            if (
                requested_size
                and size != requested_size
            ):
                continue

            if (
                requested_color
                and color != requested_color
            ):
                continue

            if variant["stock"] <= 0:
                continue

            if not variant["sku"]:
                continue

            matching.append(variant)

        if len(matching) == 1:

            selected = matching[0]

            result.update({
                "size": selected["size"],
                "color": selected["color"],
                "sku": selected["sku"],
                "matched": True,
            })

        return result

    available_sizes = record["sizes"]

    available_colors = record["colors"]

    if requested_size:

        size = next(
            (
                value
                for value in available_sizes
                if normalize_ai_size(value)
                == requested_size
            ),
            "",
        )

        if size:
            result["size"] = size

    if requested_color:

        color = next(
            (
                value
                for value in available_colors
                if normalize_ai_color(value)
                == requested_color
            ),
            "",
        )

        if color:
            result["color"] = color

    result["matched"] = bool(
        (result["size"] or result["color"])
        and (
            not requested_size
            or result["size"]
        )
        and (
            not requested_color
            or result["color"]
        )
    )

    return result


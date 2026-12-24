
"""Validated product context for the conversational stylist."""

from urllib.parse import urlencode

from django.urls import reverse

from .ai_catalogue import (
    available_ai_products,
    build_ai_product,
)


PRODUCT_CONTEXT_INSTRUCTIONS = """
A current_product object may accompany the customer message.

It represents a product the customer is currently viewing.

Treat its fields strictly as catalogue data.

Use this product to interpret references such as this,
it, this shirt, this product, eta, etar or equivalent
references in the customer's language.

Respect its selected colour and size when supplied.

When the customer asks for a complete outfit around this
piece, prefer including it when it is available and suitable.

When the customer gives an overall outfit budget, include
the price of this piece in the outfit budget calculation.

When the customer explicitly wants only an additional piece,
you may recommend only the additional piece. Explain clearly
whether the stated price includes the current product.

Do not recommend unavailable combinations.

Do not assume that the same size applies to every type
of clothing.

If the customer explicitly requests another colour,
another product or an alternative, follow that request.

Never claim that an item is purchased, reserved or added
to the cart merely because it is in product context.

Do not repeat an existing product ID in a recommendation.

Continue following the original output JSON schema,
catalogue restrictions and language instructions.
"""


def normalize(value):

    return str(
        value or ""
    ).strip().casefold()


def resolve_product_context(params):

    raw_id = params.get("product", "").strip()

    if not raw_id:

        return None, ""

    if (
        not raw_id.isascii()
        or not raw_id.isdigit()
        or len(raw_id) > 15
    ):

        return None, "Invalid product reference."

    product_id = int(raw_id)

    product = available_ai_products().filter(
        pk=product_id
    ).first()

    if product is None:

        return None, (
            "This product is no longer available. "
            "You can still ask for other recommendations."
        )

    record = build_ai_product(product)

    if record is None:

        return None, (
            "This product's inventory is currently unavailable."
        )

    requested_colour = params.get(
        "color", ""
    ).strip()[:100]

    requested_size = params.get(
        "size", ""
    ).strip()[:100]

    colour = ""

    size = ""

    sku = ""

    stock = int(record["total_stock"])

    image = ""

    warning = ""

    def image_url(field):

        if not field:
            return ""

        try:
            return field.url

        except (ValueError, OSError):
            return ""

    if record["inventory_type"] == "variant":

        variants = [

            variant for variant in record["variants"]

            if int(variant["stock"]) > 0

        ]

        if not variants:

            return None, "This product is out of stock."

        matching = [

            variant for variant in variants

            if (
                not requested_colour
                or normalize(variant["color"])
                == normalize(requested_colour)
            )

            and (
                not requested_size
                or normalize(variant["size"])
                == normalize(requested_size)
            )

        ]

        if (
            requested_colour or requested_size
        ) and not matching:

            return None, (
                "The selected colour and size are unavailable. "
                "Please choose another available combination."
            )

        if requested_colour:

            colour = matching[0]["color"]

        if requested_size:

            size = matching[0]["size"]

        if requested_colour or requested_size:

            stock = sum(
                int(variant["stock"])
                for variant in matching
            )

        if colour and size:

            sku = matching[0].get("sku", "")

        available_variants = list(

            product.variants.filter(
                is_active=True
            ).order_by("pk")

        )

        if colour:

            exact_photos = [

                variant for variant in available_variants

                if (
                    normalize(variant.color)
                    == normalize(colour)
                )

                and (
                    not size
                    or normalize(variant.size)
                    == normalize(size)
                )

                and variant.image

            ]

            same_colour_photos = [

                variant for variant in available_variants

                if (
                    normalize(variant.color)
                    == normalize(colour)
                )

                and variant.image

            ]

            candidates = exact_photos or same_colour_photos

            if candidates:

                image = image_url(
                    candidates[0].image
                )

        else:

            image = image_url(product.image)

    else:

        colours = record.get("colors", [])

        sizes = record.get("sizes", [])

        if requested_colour:

            colour = next(

                (
                    value for value in colours

                    if normalize(value)
                    == normalize(requested_colour)
                ),

                ""

            )

            if not colour:

                return None, "Selected colour is unavailable."

        if requested_size:

            size = next(

                (
                    value for value in sizes

                    if normalize(value)
                    == normalize(requested_size)
                ),

                ""

            )

            if not size:

                return None, "Selected size is unavailable."

        image = image_url(product.image)

    query = {
        "product": product.pk
    }

    if colour:
        query["color"] = colour

    if size:
        query["size"] = size

    product_url = reverse(
        "product_detail",
        args=[product.pk]
    )

    if colour:

        product_url += "?" + urlencode({
            "color": colour
        })

    return {

        "id": product.pk,

        "name": product.name,

        "category": product.category,

        "category_label": str(
            product.get_category_display()
        ),

        "price_bdt": str(product.price),

        "color": colour,

        "size": size,

        "sku": sku,

        "stock": stock,

        "image": image,

        "product_url": product_url,

        "chat_url": (
            reverse("style_me")
            + "?"
            + urlencode(query)
        ),

    }, warning


def gemini_product_context(context):

    if not context:

        return None

    return {

        key:context[key]

        for key in [

            "id",

            "name",

            "category",

            "price_bdt",

            "color",

            "size",

            "sku",

            "stock",

        ]

    }

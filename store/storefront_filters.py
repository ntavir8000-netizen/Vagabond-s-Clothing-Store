
"""Inventory-aware storefront filtering for Vagabond's."""

from decimal import Decimal, InvalidOperation
import re


SORT_OPTIONS = (
    ("default", "Featured"),
    ("newest", "Newest first"),
    ("price_asc", "Price: low to high"),
    ("price_desc", "Price: high to low"),
    ("name_asc", "Name: A to Z"),
    ("name_desc", "Name: Z to A"),
)


SIZE_ORDER = {
    "xxs": 0,
    "xs": 1,
    "s": 2,
    "m": 3,
    "l": 4,
    "xl": 5,
    "xxl": 6,
    "2xl": 6,
    "3xl": 7,
    "4xl": 8,
    "5xl": 9,
}


def parse_price(value):

    value = value.strip()

    if not value:
        return None

    if not re.fullmatch(
        r"[0-9]{1,10}(?:\.[0-9]{1,2})?",
        value
    ):
        return None

    try:
        number = Decimal(value)
    except InvalidOperation:
        return None

    return number if number.is_finite() else None


def size_sort_key(value):

    key = value.casefold()

    if key in SIZE_ORDER:
        return (0, SIZE_ORDER[key], key)

    if key.isdigit() and len(key) < 12:
        return (1, int(key), key)

    return (2, 0, key)


def catalogue_choices(products):

    colours = {}
    sizes = {}

    for product in products:

        for option in product.card_options:

            colour = option["color"].strip()

            if colour:
                colours.setdefault(
                    colour.casefold(),
                    colour
                )

            for size in option["sizes"]:

                size = size.strip()

                if size:
                    sizes.setdefault(
                        size.casefold(),
                        size
                    )

    return (
        sorted(colours.values(), key=str.casefold),
        sorted(sizes.values(), key=size_sort_key),
    )


def filter_storefront(products, params, categories):

    products = list(products)

    colours, sizes = catalogue_choices(products)

    category_map = dict(categories)

    query = params.get("q", "").strip()[:150]

    category = params.get("category", "").strip()

    if category not in category_map:
        category = ""

    requested_colour = params.get(
        "color", ""
    ).strip()[:80]

    requested_size = params.get(
        "size", ""
    ).strip()[:40]

    colour = next(
        (
            value for value in colours
            if value.casefold() == requested_colour.casefold()
        ),
        requested_colour
    )

    size = next(
        (
            value for value in sizes
            if value.casefold() == requested_size.casefold()
        ),
        requested_size
    )

    if colour and colour not in colours:
        colours.append(colour)

    if size and size not in sizes:
        sizes.append(size)

    minimum_raw = params.get(
        "min_price", ""
    ).strip()[:20]

    maximum_raw = params.get(
        "max_price", ""
    ).strip()[:20]

    minimum = parse_price(minimum_raw)
    maximum = parse_price(maximum_raw)

    in_stock = params.get("in_stock") == "1"

    sort = params.get("sort", "default")

    if sort not in dict(SORT_OPTIONS):
        sort = "default"

    error = ""

    if minimum_raw and minimum is None:
        error = "Enter a valid minimum price."

    elif maximum_raw and maximum is None:
        error = "Enter a valid maximum price."

    elif (
        minimum is not None
        and maximum is not None
        and minimum > maximum
    ):
        error = "Minimum price cannot exceed maximum price."

    matched = []

    for product in products:

        if error:
            break

        if category and product.category != category:
            continue

        if minimum is not None and product.price < minimum:
            continue

        if maximum is not None and product.price > maximum:
            continue

        if in_stock and not product.card_options:
            continue

        if query:

            searchable = " ".join([
                str(product.name or ""),
                str(product.description or ""),
                str(product.get_category_display()),
            ]).casefold()

            words = query.casefold().split()

            if not all(word in searchable for word in words):
                continue

        if colour or size:

            matching_options = []

            for option in product.card_options:

                if (
                    colour
                    and option["color"].casefold()
                    != colour.casefold()
                ):
                    continue

                if size and not any(
                    available.casefold() == size.casefold()
                    for available in option["sizes"]
                ):
                    continue

                matching_options.append(option)

            if not matching_options:
                continue

            # Keep only combinations matching active filters.
            # The first matching photograph becomes the preview.

            product.card_options = matching_options
            product.card_default = matching_options[0]

        matched.append(product)

    if sort == "newest":

        matched.sort(
            key=lambda product: product.pk,
            reverse=True
        )

    elif sort == "price_asc":

        matched.sort(
            key=lambda product: product.price
        )

    elif sort == "price_desc":

        matched.sort(
            key=lambda product: product.price,
            reverse=True
        )

    elif sort == "name_asc":

        matched.sort(
            key=lambda product: product.name.casefold()
        )

    elif sort == "name_desc":

        matched.sort(
            key=lambda product: product.name.casefold(),
            reverse=True
        )

    chips = []

    def add_chip(name, label):

        chips.append({
            "name": name,
            "label": label,
        })

    if query:
        add_chip("q", "Search: " + query)

    if category:
        add_chip("category", str(category_map[category]))

    if colour:
        add_chip("color", "Colour: " + colour)

    if size:
        add_chip("size", "Size: " + size)

    if minimum_raw:
        add_chip("min_price", "From BDT " + minimum_raw)

    if maximum_raw:
        add_chip("max_price", "Up to BDT " + maximum_raw)

    if in_stock:
        add_chip("in_stock", "In stock")

    if sort != "default":
        add_chip("sort", dict(SORT_OPTIONS)[sort])

    return {
        "products": matched,
        "result_count": len(matched),
        "catalogue_count": len(products),
        "search_query": query,
        "selected_category": category,
        "selected_colour": colour,
        "selected_size": size,
        "min_price": minimum_raw,
        "max_price": maximum_raw,
        "in_stock_only": in_stock,
        "selected_sort": sort,
        "sort_options": SORT_OPTIONS,
        "filter_colours": colours,
        "filter_sizes": sizes,
        "filter_chips": chips,
        "filter_error": error,
        "has_storefront_filters": bool(chips),
    }


"""Storefront collection presentation settings."""

from django.http import Http404
from django.urls import reverse


COLLECTIONS = {

    "t-shirts": {

        "number": "01",

        "title": "T-Shirts",

        "headline": "Everyday",

        "accent": "essentials.",

        "description": (
            "Easy silhouettes and everyday favourites. "
            "Discover T-shirts made for wherever the day takes you."
        ),

        "theme": "forest",

        "meta_description": (
            "Explore the Vagabond's T-shirt collection. "
            "Discover available colours, sizes and everyday styles."
        ),

    },

    "shirts": {

        "number": "02",

        "title": "Shirts",

        "headline": "Effortlessly",

        "accent": "refined.",

        "description": (
            "From relaxed afternoons to more considered occasions. "
            "Find the shirt that brings your look together."
        ),

        "theme": "olive",

        "meta_description": (
            "Browse men's and everyday shirts from Vagabond's. "
            "Explore colours, sizes and available styles."
        ),

    },

    "pants": {

        "number": "03",

        "title": "Pants",

        "headline": "Made to",

        "accent": "move.",

        "description": (
            "The foundation of a good outfit. "
            "Explore versatile pieces for your everyday rotation."
        ),

        "theme": "charcoal",

        "meta_description": (
            "Discover pants and everyday clothing at Vagabond's. "
            "Filter by available colours, prices and sizes."
        ),

    },

    "hoodies": {

        "number": "04",

        "title": "Hoodies",

        "headline": "Comfort",

        "accent": "in layers.",

        "description": (
            "Relaxed layers for slower mornings, cooler evenings "
            "and everything in between."
        ),

        "theme": "brown",

        "meta_description": (
            "Browse the Vagabond's hoodie collection. "
            "Find everyday layers in your preferred size and colour."
        ),

    },

    "other": {

        "number": "05",

        "title": "Other",

        "headline": "Beyond",

        "accent": "the basics.",

        "description": (
            "A little more to discover. "
            "Explore the pieces that complete your personal style."
        ),

        "theme": "sage",

        "meta_description": (
            "Explore additional clothing and everyday pieces "
            "from Vagabond's."
        ),

    },

}


def get_collection(slug, categories):

    valid = dict(categories)

    if slug not in valid:
        raise Http404("Collection not found.")

    details = COLLECTIONS.get(slug)

    if details is None:

        details = {
            "number": "00",
            "title": str(valid[slug]),
            "headline": "Discover",
            "accent": "your style.",
            "description": (
                "Explore our latest everyday pieces."
            ),
            "theme": "forest",
            "meta_description": (
                "Browse the Vagabond's collection."
            ),
        }

    return {
        **details,
        "slug": slug,
        "url": reverse(
            "collection",
            kwargs={"category_slug": slug}
        ),
    }

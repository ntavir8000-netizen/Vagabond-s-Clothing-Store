from django import template

from store.models import Product


register = template.Library()


@register.simple_tag
def stock_alerts():

    return Product.objects.filter(
        stock__lte=5
    ).only(
        "id",
        "name",
        "stock",
    ).order_by(
        "stock",
        "name",
        "pk",
    )

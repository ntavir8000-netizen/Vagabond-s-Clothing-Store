from django.core.paginator import Paginator
from .models import OrderItem
from .views import product_inventory_options


def shopping_history(request):
    rows = OrderItem.objects.filter(
        order__customer=request.user, order__status="delivered"
    ).select_related("product", "order").order_by("-order__created_at", "-pk")
    page = Paginator(rows, 6).get_page(request.GET.get("history"))
    inventory = {}
    for line in page:
        product = line.product
        line.can_repeat = False
        if not product or not product.available:
            continue
        if product.pk not in inventory:
            inventory[product.pk] = product_inventory_options(product)
        options = inventory[product.pk]
        match = next((v for v in options["combinations"]
                      if v["size"] == line.size and v["color"] == line.color
                      and (not line.variant_sku or line.variant_sku == v["sku"])), None)
        line.photo = (match or {}).get("image") or options["default_image"]
        line.can_repeat = bool(match and match["stock"] > 0)
    return page

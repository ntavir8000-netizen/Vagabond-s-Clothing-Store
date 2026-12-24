from django.shortcuts import render

from .store_details import EMAIL, WHATSAPP, HOURS, ADDRESS, POLICY


def store_info(request, page):
    titles = {"about": "About us", "contact": "Contact us", "returns": "Returns & exchanges"}
    return render(request, "store/store_info.html", {
        "page": page, "title": titles[page],
        "email": EMAIL, "whatsapp": WHATSAPP, "hours": HOURS,
        "address": ADDRESS, "policy": POLICY,
        "storefront_cart_count": sum(row["quantity"] for row in request.session.get("cart", [])),
    })

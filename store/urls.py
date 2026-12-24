from django.urls import path, include

from . import outfits, tracking, views, buy_now


from . import product_reviews

from .store_info import store_info

urlpatterns = [
    path("about/", store_info, {"page": "about"}, name="about_us"),
    path("contact/", store_info, {"page": "contact"}, name="contact_us"),
    path("returns/", store_info, {"page": "returns"}, name="returns_exchanges"),

    path(
        "product/<int:product_id>/review/",
        product_reviews.submit_product_review,
        name="submit_product_review",
    ),


    # Phase 3.5 - Dedicated category collections

    path(
        "collections/<slug:category_slug>/",
        views.home,
        name="collection",
    ),


    # Homepage

    path(
        "",
        views.home,
        name="home",
    ),

    # Customer account management

    path(
        "account/",
        include("store.accounts"),
    ),

    # AI Style Me

    path(
        "style-me/",
        outfits.style_me,
        name="style_me",
    ),

    path(
        "style-me/add/",
        outfits.add_outfit,
        name="add_outfit",
    ),

    # AI Buy Now

    path(
        "style-me/buy-now/",
        buy_now.buy_now,
        name="buy_now",
    ),

    path(
        "style-me/checkout/<str:checkout_id>/",
        buy_now.buy_now_checkout,
        name="buy_now_checkout",
    ),

    # Product details

    path(
        "product/<int:product_id>/",
        views.product_detail,
        name="product_detail",
    ),

    # Shopping cart

    path(
        "cart/",
        views.cart_view,
        name="cart",
    ),

    path(
        "cart/add/<int:product_id>/",
        views.add_to_cart,
        name="add_to_cart",
    ),

    path(
        "cart/update/<int:item_index>/",
        views.update_cart_quantity,
        name="update_cart_quantity",
    ),

    path(
        "cart/remove/<int:item_index>/",
        views.remove_from_cart,
        name="remove_from_cart",
    ),

    # Checkout

    path(
        "checkout/",
        views.checkout,
        name="checkout",
    ),

    # Order tracking

    path(
        "track-order/",
        tracking.track_order,
        name="track_order",
    ),

    # SSLCommerz payment callbacks

    path(
        "payment/sslcommerz/success/",
        views.sslcommerz_success,
        name="sslcommerz_success",
    ),

    path(
        "payment/sslcommerz/fail/",
        views.sslcommerz_fail,
        name="sslcommerz_fail",
    ),

    path(
        "payment/sslcommerz/cancel/",
        views.sslcommerz_cancel,
        name="sslcommerz_cancel",
    ),

    path(
        "payment/sslcommerz/ipn/",
        views.sslcommerz_ipn,
        name="sslcommerz_ipn",
    ),

]
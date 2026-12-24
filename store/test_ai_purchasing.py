from decimal import Decimal
from unittest.mock import patch
import time

from django.core import signing
from django.test import TestCase
from django.urls import reverse

from .models import Product, ProductVariant

from .outfits import (
    CHAT_SESSION_KEY,
    OUTFIT_SIGNATURE_SALT,
    OUTFIT_EXPIRY_SECONDS,
)

from .buy_now import BUY_NOW_SESSION_KEY


class AIPurchasingTests(TestCase):

    def setUp(self):

        self.network = patch(
            "requests.sessions.Session.request",
            side_effect=AssertionError(
                "External HTTP requests are disabled in AI tests."
            ),
        )

        self.network.start()
        self.addCleanup(self.network.stop)

        self.shirt = Product.objects.create(
            name="AI Premium T Shirt",
            category="t-shirts",
            description="AI purchasing test product",
            price=Decimal("700.00"),
            stock=10,
            sizes="M, XL",
            colors="Black, White",
            available=True,
        )

        self.black = ProductVariant.objects.create(
            product=self.shirt,
            size="M",
            color="Black",
            stock=6,
            low_stock_threshold=2,
            is_active=True,
        )

        self.white = ProductVariant.objects.create(
            product=self.shirt,
            size="XL",
            color="White",
            stock=4,
            low_stock_threshold=2,
            is_active=True,
        )

        self.shirt.refresh_from_db()

        self.pants = Product.objects.create(
            name="AI Casual Pants",
            category="pants",
            description="Standard inventory test",
            price=Decimal("500.00"),
            stock=9,
            sizes="S, M",
            colors="Black",
            available=True,
        )

        self.extra = Product.objects.create(
            name="Existing Cart Product",
            category="t-shirts",
            price=Decimal("350.00"),
            stock=12,
            sizes="M",
            colors="Red",
            available=True,
        )

        self.add_url = reverse("add_outfit")
        self.buy_url = reverse("buy_now")
        self.chat_url = reverse("style_me")

    def offer(self, products=None):

        if products is None:
            products = [self.shirt, self.pants]

        return signing.dumps(
            [
                [product.pk, str(product.price)]
                for product in products
            ],
            salt=OUTFIT_SIGNATURE_SALT,
        )

    def payload(self):

        return {
            "outfit": self.offer(),
            f"variant_{self.shirt.pk}": self.black.sku,
            f"size_{self.pants.pk}": "M",
            f"color_{self.pants.pk}": "Black",
        }

    def existing_cart(self):

        return [
            {
                "product_id": self.extra.pk,
                "size": "M",
                "color": "Red",
                "quantity": 2,
            }
        ]

    def set_cart(self, cart):

        session = self.client.session
        session["cart"] = cart
        session.save()

    def cart(self):

        return self.client.session.get(
            "cart",
            [],
        )

    def checkouts(self):

        return self.client.session.get(
            BUY_NOW_SESSION_KEY,
            {},
        )

    def latest_checkout(self):

        checkouts = self.checkouts()

        self.assertEqual(len(checkouts), 1)

        return next(iter(checkouts.values()))

    def create_chat(self):

        session = self.client.session

        session[CHAT_SESSION_KEY] = [
            {
                "customer": "Black outfit in medium",
                "reply": "Here is a matching outfit.",
                "ids": [
                    self.shirt.pk,
                    self.pants.pk,
                ],
                "selected": [
                    self.shirt.name,
                    self.pants.name,
                ],
                "budget": "1500.00",
                "language": "english",
                "preferences": {
                    str(self.shirt.pk): {
                        "size": "M",
                        "color": "Black",
                    },
                    str(self.pants.pk): {
                        "size": "M",
                        "color": "Black",
                    },
                },
            }
        ]

        session.save()

        return self.client.get(self.chat_url)

    def assert_rejected(self, payload):

        original_cart = self.existing_cart()

        self.set_cart(original_cart)

        for endpoint in (self.add_url, self.buy_url):

            with self.subTest(endpoint=endpoint):

                response = self.client.post(
                    endpoint,
                    payload,
                )

                self.assertRedirects(
                    response,
                    self.chat_url,
                    fetch_redirect_response=False,
                )

                self.assertEqual(
                    self.cart(),
                    original_cart,
                )

                self.assertEqual(
                    self.checkouts(),
                    {},
                )

    def test_01_recommendation_cards(self):

        response = self.create_chat()

        self.assertEqual(response.status_code, 200)

        cards = response.context["cards"]

        self.assertEqual(len(cards), 2)

        self.assertContains(
            response,
            self.shirt.name,
        )

        self.assertContains(
            response,
            self.pants.name,
        )

        self.assertEqual(
            response.context["total"],
            Decimal("1200.00"),
        )

    def test_02_signed_recommendation(self):

        response = self.create_chat()

        token = response.context["token"]

        offer = signing.loads(
            token,
            salt=OUTFIT_SIGNATURE_SALT,
            max_age=OUTFIT_EXPIRY_SECONDS,
        )

        self.assertEqual(
            offer,
            [
                [self.shirt.pk, "700.00"],
                [self.pants.pk, "500.00"],
            ],
        )

    def test_03_preferred_variant_selection(self):

        response = self.create_chat()

        card = response.context["cards"][0]

        self.assertTrue(card["has_variants"])

        self.assertTrue(
            card["preferred"]["matched"]
        )

        self.assertEqual(
            card["preferred"]["sku"],
            self.black.sku,
        )

        self.assertEqual(
            response.context["remaining_budget"],
            Decimal("300.00"),
        )

    def test_04_add_complete_outfit(self):

        response = self.create_chat()

        payload = self.payload()

        payload["outfit"] = response.context["token"]

        result = self.client.post(
            self.add_url,
            payload,
        )

        self.assertRedirects(
            result,
            reverse("cart"),
            fetch_redirect_response=False,
        )

        cart = self.cart()

        self.assertEqual(len(cart), 2)

        self.assertEqual(
            {row["product_id"] for row in cart},
            {self.shirt.pk, self.pants.pk},
        )

        self.assertEqual(
            sum(row["quantity"] for row in cart),
            2,
        )

    def test_05_correct_variant_added(self):

        self.client.post(
            self.add_url,
            self.payload(),
        )

        item = next(
            row for row in self.cart()
            if row["product_id"] == self.shirt.pk
        )

        self.assertEqual(item["size"], "M")
        self.assertEqual(item["color"], "Black")
        self.assertEqual(item["quantity"], 1)

    def test_06_existing_cart_preserved(self):

        original = self.existing_cart()

        self.set_cart(original)

        self.client.post(
            self.add_url,
            self.payload(),
        )

        cart = self.cart()

        self.assertEqual(len(cart), 3)

        self.assertIn(original[0], cart)

    def test_07_repeated_add_merges_quantity(self):

        self.client.post(
            self.add_url,
            self.payload(),
        )

        self.client.post(
            self.add_url,
            self.payload(),
        )

        cart = self.cart()

        self.assertEqual(len(cart), 2)

        for item in cart:
            self.assertEqual(item["quantity"], 2)

    def test_08_variant_quantity_limit(self):

        original = [
            {
                "product_id": self.shirt.pk,
                "size": "M",
                "color": "Black",
                "quantity": self.black.stock,
            }
        ]

        self.set_cart(original)

        response = self.client.post(
            self.add_url,
            self.payload(),
        )

        self.assertRedirects(
            response,
            self.chat_url,
            fetch_redirect_response=False,
        )

        self.assertEqual(self.cart(), original)

    def test_09_buy_now_complete_outfit(self):

        response = self.create_chat()

        payload = self.payload()

        payload["outfit"] = response.context["token"]

        result = self.client.post(
            self.buy_url,
            payload,
        )

        self.assertEqual(result.status_code, 302)

        checkouts = self.checkouts()

        self.assertEqual(len(checkouts), 1)

        checkout_id = next(iter(checkouts))

        self.assertRedirects(
            result,
            reverse(
                "buy_now_checkout",
                kwargs={"checkout_id": checkout_id},
            ),
            fetch_redirect_response=False,
        )

        checkout = self.latest_checkout()

        self.assertEqual(
            len(checkout["items"]),
            2,
        )

    def test_10_buy_now_preserves_cart(self):

        original = self.existing_cart()

        self.set_cart(original)

        response = self.client.post(
            self.buy_url,
            self.payload(),
        )

        self.assertEqual(len(self.checkouts()), 1)

        self.assertEqual(self.cart(), original)

        checkout = self.client.get(response.url)

        self.assertEqual(checkout.status_code, 200)

        self.assertEqual(self.cart(), original)

    def test_11_buy_now_variant_accuracy(self):

        payload = self.payload()

        payload[f"variant_{self.shirt.pk}"] = (
            self.white.sku
        )

        self.client.post(
            self.buy_url,
            payload,
        )

        checkout = self.latest_checkout()

        shirt = next(
            item for item in checkout["items"]
            if item["product_id"] == self.shirt.pk
        )

        self.assertEqual(shirt["size"], "XL")
        self.assertEqual(shirt["color"], "White")
        self.assertEqual(shirt["quantity"], 1)

    def test_12_buy_now_quantity_and_price(self):

        self.client.post(
            self.buy_url,
            self.payload(),
        )

        items = self.latest_checkout()["items"]

        total = sum(
            Decimal(item["quoted_price"])
            * item["quantity"]
            for item in items
        )

        self.assertEqual(total, Decimal("1200.00"))

        self.assertEqual(
            sum(item["quantity"] for item in items),
            2,
        )

    def test_13_invalid_variant_rejected(self):

        payload = self.payload()

        payload[f"variant_{self.shirt.pk}"] = (
            "INVALID-SKU-999"
        )

        self.assert_rejected(payload)

    def test_14_missing_variant_rejected(self):

        payload = self.payload()

        del payload[f"variant_{self.shirt.pk}"]

        self.assert_rejected(payload)

    def test_15_out_of_stock_variant_rejected(self):

        payload = self.payload()

        ProductVariant.objects.filter(
            pk=self.black.pk
        ).update(stock=0)

        Product.objects.filter(
            pk=self.shirt.pk
        ).update(stock=self.white.stock)

        self.assert_rejected(payload)

    def test_16_inactive_variant_rejected(self):

        payload = self.payload()

        ProductVariant.objects.filter(
            pk=self.black.pk
        ).update(is_active=False)

        Product.objects.filter(
            pk=self.shirt.pk
        ).update(stock=self.white.stock)

        self.assert_rejected(payload)

    def test_17_partial_outfit_prevention(self):

        payload = self.payload()

        payload[f"size_{self.pants.pk}"] = "XXXL"

        self.assert_rejected(payload)

    def test_18_price_change_rejected(self):

        payload = self.payload()

        Product.objects.filter(
            pk=self.pants.pk,
        ).update(
            price=Decimal("850.00")
        )

        self.assert_rejected(payload)

    def test_19_modified_recommendation_rejected(self):

        payload = self.payload()

        payload["outfit"] = (
            payload["outfit"] + "invalid"
        )

        self.assert_rejected(payload)

    def test_20_expired_recommendation_rejected(self):

        payload = self.payload()

        old_time = (
            time.time()
            - OUTFIT_EXPIRY_SECONDS
            - 60
        )

        with patch(
            "django.core.signing.time.time",
            return_value=old_time,
        ):

            payload["outfit"] = self.offer()

        self.assert_rejected(payload)

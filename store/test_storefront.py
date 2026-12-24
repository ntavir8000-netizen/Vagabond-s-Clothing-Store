from decimal import Decimal
from unittest.mock import patch
from urllib.parse import urlencode

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Product, ProductVariant

from .ai_product_context import (
    resolve_product_context,
    gemini_product_context,
)


@override_settings(
    CACHES={
        "default": {
            "BACKEND": (
                "django.core.cache.backends.locmem."
                "LocMemCache"
            ),
            "LOCATION": "vagabond-storefront-regression",
        }
    }
)
class StorefrontRegressionTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        Product.objects.update(available=False)

        cls.shirt = Product.objects.create(
            name="Vagabond Premium Cotton Tee",
            category="t-shirts",
            price=Decimal("700.00"),
            stock=10,
            sizes="M, XL",
            colors="Black, White",
            available=True,
        )

        cls.black = ProductVariant.objects.create(
            product=cls.shirt,
            size="M",
            color="Black",
            stock=6,
            low_stock_threshold=2,
            is_active=True,
        )

        cls.white = ProductVariant.objects.create(
            product=cls.shirt,
            size="XL",
            color="White",
            stock=4,
            low_stock_threshold=2,
            is_active=True,
        )

        cls.pants = Product.objects.create(
            name="Vagabond Classic Trousers",
            category="pants",
            price=Decimal("500.00"),
            stock=9,
            sizes="S, M",
            colors="Black",
            available=True,
        )

        cls.hidden = Product.objects.create(
            name="Hidden Catalogue Product",
            category="hoodies",
            price=Decimal("1200.00"),
            stock=5,
            sizes="M",
            colors="Black",
            available=False,
        )

    def setUp(self):

        network = patch(
            "requests.sessions.Session.request",
            side_effect=AssertionError(
                "External HTTP requests are disabled."
            ),
        )

        self.network = network.start()
        self.addCleanup(network.stop)

        self.home = reverse("home")

        self.detail = reverse(
            "product_detail",
            args=[self.shirt.pk],
        )

        self.stylist = reverse("style_me")

    def product_ids(self, response):
        return [
            product.pk
            for product in response.context["products"]
        ]

    def selection(self, **changes):

        params = {
            "product": str(self.shirt.pk),
            "color": "Black",
            "size": "M",
        }

        params.update(changes)
        return params

    # Homepage

    def test_homepage_accessible(self):

        response = self.client.get(self.home)

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            self.shirt.name,
        )

    def test_hidden_product_excluded(self):

        response = self.client.get(self.home)

        self.assertNotIn(
            self.hidden.pk,
            self.product_ids(response),
        )

    def test_homepage_single_navigation(self):

        response = self.client.get(self.home)

        self.assertContains(
            response,
            'id="vgb-header"',
            count=1,
        )

    # Collections

    def test_all_collection_pages_accessible(self):

        for slug in [
            "t-shirts",
            "shirts",
            "pants",
            "hoodies",
            "other",
        ]:

            with self.subTest(collection=slug):

                response = self.client.get(
                    reverse("collection", args=[slug])
                )

                self.assertEqual(
                    response.status_code,
                    200,
                )

    def test_collection_category_isolation(self):

        response = self.client.get(
            reverse("collection", args=["t-shirts"])
        )

        self.assertEqual(
            self.product_ids(response),
            [self.shirt.pk],
        )

    def test_collection_override_prevented(self):

        response = self.client.get(
            reverse("collection", args=["t-shirts"]),
            {"category": "pants"},
        )

        self.assertEqual(
            self.product_ids(response),
            [self.shirt.pk],
        )

    def test_empty_collection(self):

        response = self.client.get(
            reverse("collection", args=["hoodies"])
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            self.product_ids(response),
            [],
        )

    def test_unknown_collection_returns_404(self):

        response = self.client.get(
            reverse(
                "collection",
                args=["unknown-regression-category"],
            )
        )

        self.assertEqual(response.status_code, 404)

    # Search and filtering

    def test_product_search(self):

        response = self.client.get(
            self.home,
            {"q": "Premium Cotton"},
        )

        self.assertEqual(
            self.product_ids(response),
            [self.shirt.pk],
        )

    def test_empty_search_results(self):

        response = self.client.get(
            self.home,
            {"q": "ImpossibleProductXYZ987"},
        )

        self.assertEqual(
            self.product_ids(response),
            [],
        )

    def test_valid_black_medium(self):

        response = self.client.get(
            self.home,
            {
                "category": "t-shirts",
                "color": "Black",
                "size": "M",
            },
        )

        self.assertIn(
            self.shirt.pk,
            self.product_ids(response),
        )

    def test_invalid_black_extra_large(self):

        response = self.client.get(
            self.home,
            {
                "category": "t-shirts",
                "color": "Black",
                "size": "XL",
            },
        )

        self.assertNotIn(
            self.shirt.pk,
            self.product_ids(response),
        )

    def test_invalid_white_medium(self):

        response = self.client.get(
            self.home,
            {
                "color": "White",
                "size": "M",
            },
        )

        self.assertNotIn(
            self.shirt.pk,
            self.product_ids(response),
        )

    def test_valid_white_extra_large(self):

        response = self.client.get(
            self.home,
            {
                "color": "White",
                "size": "XL",
            },
        )

        self.assertIn(
            self.shirt.pk,
            self.product_ids(response),
        )

    def test_maximum_price(self):

        response = self.client.get(
            self.home,
            {"max_price": "600"},
        )

        self.assertEqual(
            self.product_ids(response),
            [self.pants.pk],
        )

    def test_exact_price_boundary(self):

        response = self.client.get(
            self.home,
            {
                "min_price": "700",
                "max_price": "700",
            },
        )

        self.assertEqual(
            self.product_ids(response),
            [self.shirt.pk],
        )

    def test_invalid_price_range(self):

        response = self.client.get(
            self.home,
            {
                "min_price": "900",
                "max_price": "400",
            },
        )

        self.assertTrue(
            response.context["filter_error"]
        )

    def test_ascending_price_sort(self):

        response = self.client.get(
            self.home,
            {"sort": "price_asc"},
        )

        self.assertEqual(
            self.product_ids(response),
            [self.pants.pk, self.shirt.pk],
        )

    def test_descending_price_sort(self):

        response = self.client.get(
            self.home,
            {"sort": "price_desc"},
        )

        self.assertEqual(
            self.product_ids(response),
            [self.shirt.pk, self.pants.pk],
        )

    def test_live_results_partial(self):

        response = self.client.get(
            self.home,
            {
                "_collection": "1",
                "q": "Cotton",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertTemplateUsed(
            response,
            "store/_collection_results.html",
        )

        self.assertNotContains(
            response,
            'id="vgb-header"',
        )

    # Product detail

    def test_product_detail_accessible(self):

        response = self.client.get(self.detail)

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            self.shirt.name,
        )

    def test_product_navigation(self):

        response = self.client.get(self.detail)

        self.assertContains(
            response,
            'id="vgb-header"',
            count=1,
        )

    def test_product_gallery(self):

        response = self.client.get(self.detail)

        for element in [
            "v363Gallery",
            "v363Open",
            "v363Close",
            "v363Zoom",
            "v363Previous",
            "v363Next",
        ]:

            with self.subTest(element=element):

                self.assertContains(
                    response,
                    'id="' + element + '"',
                    count=1,
                )

    def test_product_selectors(self):

        response = self.client.get(self.detail)

        for element in [
            "v364Summary",
            "v364Reset",
            "selectedColor",
            "selectedSize",
        ]:

            with self.subTest(element=element):

                self.assertContains(
                    response,
                    'id="' + element + '"',
                    count=1,
                )

    def test_product_purchase_controls(self):

        response = self.client.get(self.detail)

        for element in [
            "v365Subtotal",
            "minus",
            "plus",
            "selectedQuantity",
            "addCart",
            "buyNow",
        ]:

            with self.subTest(element=element):

                self.assertContains(
                    response,
                    'id="' + element + '"',
                    count=1,
                )

    def test_purchase_csrf_protection_rendered(self):

        response = self.client.get(self.detail)

        self.assertContains(
            response,
            "csrfmiddlewaretoken",
        )

    def test_mobile_purchase_bar(self):

        response = self.client.get(self.detail)

        self.assertContains(
            response,
            'id="v368Bar"',
            count=1,
        )

    def test_inventory_combinations(self):

        response = self.client.get(self.detail)

        combinations = response.context[
            "inventory"
        ]["combinations"]

        self.assertEqual(len(combinations), 2)

    def test_product_recommendations(self):

        response = self.client.get(self.detail)

        recommendations = response.context[
            "product_recommendations"
        ]

        ids = [
            item["id"]
            for item in recommendations["complete_look"]
        ]

        self.assertIn(self.pants.pk, ids)

        self.assertNotIn(self.shirt.pk, ids)

        self.assertNotIn(self.hidden.pk, ids)

    # AI stylist product context

    def test_stylist_product_button(self):

        response = self.client.get(self.detail)

        self.assertContains(
            response,
            'id="v369StyleProduct"',
            count=1,
        )

    def test_valid_stylist_product_context(self):

        context, warning = resolve_product_context(
            self.selection()
        )

        self.assertIsNotNone(context)
        self.assertFalse(warning)

        self.assertEqual(
            context["id"],
            self.shirt.pk,
        )

        self.assertEqual(context["color"], "Black")
        self.assertEqual(context["size"], "M")
        self.assertEqual(context["stock"], 6)

    def test_invalid_stylist_combination(self):

        context, warning = resolve_product_context(
            self.selection(size="XL")
        )

        self.assertIsNone(context)
        self.assertTrue(warning)

    def test_hidden_stylist_product_rejected(self):

        context, warning = resolve_product_context(
            self.selection(
                product=str(self.hidden.pk)
            )
        )

        self.assertIsNone(context)
        self.assertTrue(warning)

    def test_malformed_product_id_rejected(self):

        context, warning = resolve_product_context(
            self.selection(product="invalid-id")
        )

        self.assertIsNone(context)
        self.assertTrue(warning)

    def test_forged_price_and_stock_ignored(self):

        context, warning = resolve_product_context(
            self.selection(
                price="1",
                price_bdt="1",
                stock="99999",
            )
        )

        self.assertIsNotNone(context)

        self.assertEqual(
            Decimal(str(context["price_bdt"])),
            Decimal("700.00"),
        )

        self.assertEqual(context["stock"], 6)

    def test_sold_out_variant_rejected(self):

        ProductVariant.objects.filter(
            pk=self.black.pk
        ).update(stock=0)

        context, warning = resolve_product_context(
            self.selection()
        )

        self.assertIsNone(context)
        self.assertTrue(warning)

    def test_inactive_variant_rejected(self):

        ProductVariant.objects.filter(
            pk=self.black.pk
        ).update(is_active=False)

        context, warning = resolve_product_context(
            self.selection()
        )

        self.assertIsNone(context)
        self.assertTrue(warning)

    def test_stylist_without_product_context(self):

        context, warning = resolve_product_context({})

        self.assertIsNone(context)
        self.assertFalse(warning)

    def test_stylist_context_panel(self):

        response = self.client.get(
            self.stylist,
            self.selection(),
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            'id="v369Context"',
        )

        self.assertContains(
            response,
            self.shirt.name,
        )

    def test_invalid_stylist_warning(self):

        response = self.client.get(
            self.stylist,
            self.selection(size="XL"),
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            'id="v369Warning"',
        )

    def test_gemini_context_excludes_urls(self):

        context, warning = resolve_product_context(
            self.selection()
        )

        payload = gemini_product_context(context)

        self.assertNotIn("image", payload)
        self.assertNotIn("product_url", payload)
        self.assertNotIn("chat_url", payload)

    def test_invalid_context_prevents_ai_request(self):

        url = (
            self.stylist
            + "?"
            + urlencode(self.selection(size="XL"))
        )

        with patch("store.outfits.ask_gemini") as ai:

            response = self.client.post(
                url,
                {
                    "message": "Suggest matching trousers."
                },
            )

            ai.assert_not_called()

        self.network.assert_not_called()

    def test_product_page_does_not_change_stock(self):

        self.client.get(self.detail)

        self.black.refresh_from_db()
        self.white.refresh_from_db()

        self.assertEqual(self.black.stock, 6)
        self.assertEqual(self.white.stock, 4)

import json

from decimal import Decimal
from unittest.mock import patch, Mock

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Product, ProductVariant

from .ai_language import detect_language

from .ai_catalogue import (
    available_ai_products,
    build_ai_product,
    build_ai_catalogue,
    match_ai_preference,
    normalize_ai_size,
)

from .ai_alternatives import (
    budget_response,
    requests_alternative,
    previously_recommended,
    recommendation_guard,
)

from .outfits import (
    ask_gemini,
    CHAT_SESSION_KEY,
    MAX_CHAT_HISTORY,
)


@override_settings(
    CACHES={
        "default": {
            "BACKEND": (
                "django.core.cache.backends.locmem."
                "LocMemCache"
            ),
            "LOCATION": "vagabond-ai-intelligence-tests",
        }
    }
)
class AIIntelligenceTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.shirt = Product.objects.create(
            name="AI Intelligence Shirt",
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
            name="AI Intelligence Pants",
            category="pants",
            price=Decimal("500.00"),
            stock=9,
            sizes="S, M",
            colors="Black",
            available=True,
        )

    def setUp(self):

        network = patch(
            "requests.sessions.Session.request",
            side_effect=AssertionError(
                "External HTTP request attempted."
            ),
        )

        network.start()
        self.addCleanup(network.stop)

        self.url = reverse("style_me")

    def products(self):

        return {
            p.pk: p
            for p in available_ai_products().filter(
                pk__in=[
                    self.shirt.pk,
                    self.pants.pk,
                ]
            )
        }

    def preferences(self):

        return {
            str(self.shirt.pk): {
                "size": "M",
                "color": "Black",
            },
            str(self.pants.pk): {
                "size": "M",
                "color": "Black",
            },
        }

    def guard(self, budget):

        products = self.products()

        return recommendation_guard(
            language="english",
            message="Suggest an outfit",
            history=[],
            catalogue=build_ai_catalogue(
                products.values()
            ),
            product_ids=[
                self.shirt.pk,
                self.pants.pk,
            ],
            preferences=self.preferences(),
            budget=Decimal(str(budget)),
            total_price=Decimal("1200.00"),
        )

    def mock_gemini(self, result):

        response = Mock()

        response.raise_for_status.return_value = None

        response.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(result)
                            }
                        ]
                    }
                }
            ]
        }

        with patch(
            "store.outfits.config",
            return_value="test-configuration",
        ), patch(
            "store.outfits.requests.post",
            return_value=response,
        ) as mocked_post:

            answer = ask_gemini(
                [],
                "Suggest a black outfit",
                self.products(),
            )

            mocked_post.assert_called()

            return answer

    # LANGUAGE DETECTION

    def test_01_english_detection(self):

        self.assertEqual(
            detect_language(
                "I need a black shirt for university."
            ),
            "english",
        )

    def test_02_bangla_detection(self):

        self.assertEqual(
            detect_language(
                "আমার একটি কালো শার্ট লাগবে।"
            ),
            "bangla",
        )

    def test_03_banglish_detection(self):

        self.assertEqual(
            detect_language(
                "Amar jonno arekta outfit suggest koro"
            ),
            "banglish",
        )

    def test_04_explicit_language_preference(self):

        history = [
            {
                "customer": "Please reply in English",
                "language": "english",
            }
        ]

        self.assertEqual(
            detect_language(
                "Amar ekta shirt lagbe",
                history,
            ),
            "english",
        )

        self.assertEqual(
            detect_language(
                "Please reply in Bangla",
                history,
            ),
            "bangla",
        )

    def test_05_short_reply_language_memory(self):

        history = [
            {
                "customer": "Amar ekta shirt lagbe",
                "language": "banglish",
            }
        ]

        self.assertEqual(
            detect_language("Okay", history),
            "banglish",
        )

    # BUDGET INTELLIGENCE

    def test_06_budget_shortfall_calculation(self):

        reply = budget_response(
            "english",
            Decimal("1200.00"),
            Decimal("1000.00"),
        )

        self.assertIn("200.00", reply)
        self.assertIn("1,200.00", reply)
        self.assertIn("1,000.00", reply)

    def test_07_banglish_budget_response(self):

        reply = budget_response(
            "banglish",
            Decimal("1200"),
            Decimal("1000"),
        )

        self.assertIn("200.00", reply)
        self.assertIn("apnar", reply.lower())

    def test_08_exact_budget_accepted(self):

        self.assertIsNone(
            self.guard("1200.00")
        )

    def test_09_over_budget_rejected(self):

        result = self.guard("1000.00")

        self.assertIsNotNone(result)

        reply, ids, budget, preferences = result

        self.assertEqual(ids, [])
        self.assertEqual(preferences, {})
        self.assertEqual(Decimal(budget), Decimal("1000"))
        self.assertIn("200.00", reply)

    # ALTERNATIVE RECOMMENDATIONS

    def test_10_english_alternative_detection(self):

        self.assertTrue(
            requests_alternative(
                "Can you suggest another outfit?"
            )
        )

        self.assertFalse(
            requests_alternative(
                "I need a black shirt"
            )
        )

    def test_11_multilingual_alternative_detection(self):

        self.assertTrue(
            requests_alternative(
                "Amake arekta dekhao"
            )
        )

        self.assertTrue(
            requests_alternative(
                "আমাকে আরেকটা দেখাও"
            )
        )

    def test_12_duplicate_outfit_detection(self):

        history = [
            {
                "ids": [
                    self.shirt.pk,
                    self.pants.pk,
                ],
                "preferences": self.preferences(),
            }
        ]

        self.assertTrue(
            previously_recommended(
                history,
                [self.pants.pk, self.shirt.pk],
                self.preferences(),
            )
        )

    def test_13_different_variant_allowed(self):

        history = [
            {
                "ids": [self.shirt.pk],
                "preferences": self.preferences(),
            }
        ]

        self.assertFalse(
            previously_recommended(
                history,
                [self.shirt.pk],
                {
                    str(self.shirt.pk): {
                        "size": "XL",
                        "color": "White",
                    }
                },
            )
        )

    # INVENTORY INTELLIGENCE

    def test_14_size_aliases(self):

        self.assertEqual(
            normalize_ai_size("medium"),
            "M",
        )

        self.assertEqual(
            normalize_ai_size("extra large"),
            "XL",
        )

        self.assertEqual(
            normalize_ai_size("2XL"),
            "XXL",
        )

    def test_15_correct_variant_matching(self):

        result = match_ai_preference(
            self.shirt,
            {
                "size": "medium",
                "color": "black",
            },
        )

        self.assertTrue(result["matched"])
        self.assertEqual(result["sku"], self.black.sku)
        self.assertEqual(result["size"], "M")
        self.assertEqual(result["color"], "Black")

    def test_16_impossible_combination_rejected(self):

        result = match_ai_preference(
            self.shirt,
            {
                "size": "XL",
                "color": "Black",
            },
        )

        self.assertFalse(result["matched"])
        self.assertEqual(result["sku"], "")

    def test_17_out_of_stock_variant_filtered(self):

        ProductVariant.objects.filter(
            pk=self.black.pk
        ).update(stock=0)

        Product.objects.filter(
            pk=self.shirt.pk
        ).update(stock=4)

        product = self.products()[self.shirt.pk]

        record = build_ai_product(product)

        self.assertIsNotNone(record)

        self.assertEqual(
            len(record["variants"]),
            1,
        )

        self.assertEqual(
            record["variants"][0]["sku"],
            self.white.sku,
        )

    def test_18_inactive_variants_filtered(self):

        ProductVariant.objects.filter(
            product=self.shirt
        ).update(is_active=False)

        self.assertFalse(
            available_ai_products().filter(
                pk=self.shirt.pk
            ).exists()
        )

    def test_19_inventory_mismatch_protection(self):

        Product.objects.filter(
            pk=self.shirt.pk
        ).update(stock=999)

        self.shirt.refresh_from_db()

        self.assertIsNone(
            build_ai_product(self.shirt)
        )

    # MOCKED GEMINI RESPONSE VALIDATION

    def test_20_valid_gemini_recommendation(self):

        result = self.mock_gemini({
            "reply": "Here is a matching black outfit.",
            "ids": [self.shirt.pk, self.pants.pk],
            "budget": 1500,
            "preferences": self.preferences(),
        })

        reply, ids, budget, preferences = result

        self.assertEqual(
            ids,
            [self.shirt.pk, self.pants.pk],
        )

        self.assertEqual(
            Decimal(budget),
            Decimal("1500"),
        )

        self.assertEqual(
            preferences,
            self.preferences(),
        )

    def test_21_unknown_product_rejected(self):

        with self.assertRaises(ValueError):

            self.mock_gemini({
                "reply": "Here is a shirt.",
                "ids": [999999999],
                "budget": 1500,
                "preferences": {},
            })

    def test_22_duplicate_product_rejected(self):

        with self.assertRaises(ValueError):

            self.mock_gemini({
                "reply": "Here is your outfit.",
                "ids": [
                    self.shirt.pk,
                    self.shirt.pk,
                ],
                "budget": 1500,
                "preferences": {},
            })

    def test_23_invalid_gemini_budget_rejected(self):

        for budget in (
            -100,
            "1500",
            True,
            1000000000000,
        ):

            with self.subTest(budget=budget):

                with self.assertRaises(ValueError):

                    self.mock_gemini({
                        "reply": "Here is your outfit.",
                        "ids": [self.shirt.pk],
                        "budget": budget,
                        "preferences": {},
                    })

    # CONVERSATION MANAGEMENT

    def test_24_chat_reset_preserves_cart(self):

        session = self.client.session

        cart = [
            {
                "product_id": self.pants.pk,
                "size": "M",
                "color": "Black",
                "quantity": 1,
            }
        ]

        session["cart"] = cart

        session[CHAT_SESSION_KEY] = [
            {
                "customer": "Hello",
                "reply": "Welcome",
                "ids": [],
                "selected": [],
            }
        ]

        session.save()

        response = self.client.post(
            self.url,
            {"reset": "1"},
        )

        self.assertEqual(response.status_code, 302)

        self.assertNotIn(
            CHAT_SESSION_KEY,
            self.client.session,
        )

        self.assertEqual(
            self.client.session["cart"],
            cart,
        )

    def test_25_conversation_history_limit(self):

        session = self.client.session

        session[CHAT_SESSION_KEY] = [
            {
                "customer": f"Message {index}",
                "reply": f"Response {index}",
                "ids": [],
                "selected": [],
                "preferences": {},
                "language": "english",
                "budget": None,
            }
            for index in range(MAX_CHAT_HISTORY)
        ]

        session.save()

        with patch(
            "store.outfits.ask_gemini",
            return_value=(
                "Here is another suggestion.",
                [],
                None,
                {},
            ),
        ):

            response = self.client.post(
                self.url,
                {
                    "message": "Suggest a casual outfit"
                },
            )

        self.assertEqual(response.status_code, 302)

        history = self.client.session[CHAT_SESSION_KEY]

        self.assertEqual(
            len(history),
            MAX_CHAT_HISTORY,
        )

        self.assertEqual(
            history[0]["customer"],
            "Message 1",
        )

        self.assertEqual(
            history[-1]["customer"],
            "Suggest a casual outfit",
        )

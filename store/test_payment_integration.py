from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (
    Product,
    ProductVariant,
    Order,
)

from .stock_transactions import (
    reserve_order_inventory,
)

from .buy_now import (
    BUY_NOW_SESSION_KEY,
)


@override_settings(
    SSLCOMMERZ_STORE_ID="TEST_STORE",
    SSLCOMMERZ_STORE_PASS="TEST_PASSWORD",
)
class PaymentIntegrationTests(TestCase):

    def setUp(self):

        self.product = Product.objects.create(
            name="Payment Test T-Shirt",
            price=Decimal("700.00"),
            category="t-shirts",
            stock=14,
            sizes="XL, M",
            colors="White, Black",
            available=True,
        )

        self.white = ProductVariant.objects.create(
            product=self.product,
            size="XL",
            color="White",
            stock=6,
            is_active=True,
        )

        self.black = ProductVariant.objects.create(
            product=self.product,
            size="M",
            color="Black",
            stock=8,
            is_active=True,
        )

        self.original_cart = [
            {
                "product_id": self.product.pk,
                "size": "XL",
                "color": "White",
                "quantity": 2,
            }
        ]

        session = self.client.session

        session["cart"] = self.original_cart

        session.save()

        self.checkout_data = {
            "customer_name": "Payment Test Customer",
            "phone": "01700000000",
            "address": "Uttara, Dhaka",
            "delivery_area": "inside_dhaka",
            "payment_method": "cod",
        }

        self.gateway_patcher = patch(
            "store.views._sslcommerz_request",
            side_effect=AssertionError(
                "Unexpected external payment request."
            ),
        )

        self.gateway_mock = (
            self.gateway_patcher.start()
        )

        self.addCleanup(
            self.gateway_patcher.stop
        )

    def start_buy_now(
        self,
        quantity=3,
        size="M",
        color="Black",
    ):

        return self.client.post(
            reverse(
                "add_to_cart",
                args=[self.product.pk],
            ),
            {
                "action": "buy_now",
                "size": size,
                "color": color,
                "quantity": quantity,
            },
        )

    def create_online_order(self):

        order = Order.objects.create(
            customer_name="Payment Test Customer",
            phone="01700000000",
            address="Uttara, Dhaka",
            delivery_area="inside_dhaka",
            delivery_fee=Decimal("80.00"),
            payment_method="sslcommerz",
            payment_status="pending",
            status="pending",
        )

        order.transaction_id = (
            f"TEST-PAYMENT-{order.pk}"
        )

        order.save(
            update_fields=["transaction_id"]
        )

        reserve_order_inventory(
            order,
            [
                {
                    "product_id": self.product.pk,
                    "size": "M",
                    "color": "Black",
                    "quantity": 3,
                }
            ],
        )

        return order

    def callback_data(self, order):

        return {
            "tran_id": order.transaction_id,
            "val_id": "TEST-VALIDATION-001",
        }

    def configure_gateway(
        self,
        order,
        amount=None,
        currency="BDT",
    ):

        self.gateway_mock.side_effect = None

        self.gateway_mock.return_value = {
            "status": "VALID",
            "tran_id": order.transaction_id,
            "currency": currency,
            "amount": str(
                order.total
                if amount is None
                else amount
            ),
        }

    def check_stock(
        self,
        white,
        black,
        total,
    ):

        self.white.refresh_from_db()
        self.black.refresh_from_db()
        self.product.refresh_from_db()

        self.assertEqual(
            self.white.stock,
            white,
        )

        self.assertEqual(
            self.black.stock,
            black,
        )

        self.assertEqual(
            self.product.stock,
            total,
        )

    def test_01_buy_now_checkout_created(self):

        response = self.start_buy_now()

        self.assertEqual(
            response.status_code,
            302,
        )

        checkouts = self.client.session.get(
            BUY_NOW_SESSION_KEY,
            {},
        )

        self.assertEqual(
            len(checkouts),
            1,
        )

        checkout_id = next(iter(checkouts))

        self.assertEqual(
            response.url,
            reverse(
                "buy_now_checkout",
                args=[checkout_id],
            ),
        )

    def test_02_original_cart_preserved(self):

        start = self.start_buy_now()

        response = self.client.get(start.url)

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            self.client.session["cart"],
            self.original_cart,
        )

    def test_03_buy_now_quantity_preserved(self):

        start = self.start_buy_now(quantity=3)

        response = self.client.get(start.url)

        self.assertEqual(
            response.status_code,
            200,
        )

        items = response.context["cart_items"]

        self.assertEqual(len(items), 1)

        self.assertEqual(
            items[0]["quantity"],
            3,
        )

        self.assertEqual(
            items[0]["color"],
            "Black",
        )

        self.assertEqual(
            items[0]["size"],
            "M",
        )

        self.assertEqual(
            response.context["subtotal"],
            Decimal("2100.00"),
        )

    def test_04_buy_now_order_completion(self):

        start = self.start_buy_now(quantity=3)

        response = self.client.post(
            start.url,
            self.checkout_data,
        )

        self.assertIn(
            response.status_code,
            [200, 302],
        )

        self.check_stock(6, 5, 11)

        self.assertEqual(
            self.client.session["cart"],
            self.original_cart,
        )

        order = Order.objects.get(
            customer_name="Payment Test Customer"
        )

        self.assertEqual(
            order.items.count(),
            1,
        )

        self.assertEqual(
            order.items.get().variant_id,
            self.black.pk,
        )

        self.assertEqual(
            self.client.session.get(
                BUY_NOW_SESSION_KEY,
                {},
            ),
            {},
        )

    def test_05_invalid_variant_rejected(self):

        response = self.start_buy_now(
            size="XL",
            color="Black",
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        self.assertFalse(
            self.client.session.get(
                BUY_NOW_SESSION_KEY,
                {},
            )
        )

        self.check_stock(6, 8, 14)

    def test_06_excessive_quantity_rejected(self):

        response = self.start_buy_now(
            quantity=9
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        self.assertFalse(
            self.client.session.get(
                BUY_NOW_SESSION_KEY,
                {},
            )
        )

        self.check_stock(6, 8, 14)

    def test_07_price_change_detection(self):

        start = self.start_buy_now()

        self.product.price = Decimal("950.00")

        self.product.save(
            update_fields=["price"]
        )

        response = self.client.get(start.url)

        self.assertEqual(
            response.status_code,
            302,
        )

        self.assertFalse(
            Order.objects.filter(
                customer_name="Payment Test Customer"
            ).exists()
        )

        self.check_stock(6, 8, 14)

    def test_08_successful_payment(self):

        order = self.create_online_order()

        self.configure_gateway(order)

        response = self.client.post(
            reverse("sslcommerz_success"),
            self.callback_data(order),
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        order.refresh_from_db()

        self.assertEqual(
            order.payment_status,
            "paid",
        )

        self.assertEqual(
            order.sslcommerz_val_id,
            "TEST-VALIDATION-001",
        )

        self.check_stock(6, 5, 11)

    def test_09_duplicate_success_callback(self):

        order = self.create_online_order()

        self.configure_gateway(order)

        for _ in range(2):

            self.client.post(
                reverse("sslcommerz_success"),
                self.callback_data(order),
            )

        order.refresh_from_db()

        self.assertEqual(
            order.payment_status,
            "paid",
        )

        self.assertEqual(
            order.items.count(),
            1,
        )

        self.check_stock(6, 5, 11)

    def test_10_incorrect_amount_rejected(self):

        order = self.create_online_order()

        self.configure_gateway(
            order,
            amount="1.00",
        )

        self.client.post(
            reverse("sslcommerz_success"),
            self.callback_data(order),
        )

        order.refresh_from_db()

        self.assertEqual(
            order.payment_status,
            "pending",
        )

        self.check_stock(6, 5, 11)

    def test_11_incorrect_currency_rejected(self):

        order = self.create_online_order()

        self.configure_gateway(
            order,
            currency="USD",
        )

        self.client.post(
            reverse("sslcommerz_success"),
            self.callback_data(order),
        )

        order.refresh_from_db()

        self.assertEqual(
            order.payment_status,
            "pending",
        )

        self.check_stock(6, 5, 11)

    def test_12_payment_cancellation_restoration(self):

        order = self.create_online_order()

        self.client.post(
            reverse("sslcommerz_cancel"),
            {
                "tran_id": order.transaction_id,
            },
        )

        order.refresh_from_db()

        self.assertEqual(
            order.status,
            "cancelled",
        )

        self.assertEqual(
            order.payment_status,
            "failed",
        )

        self.check_stock(6, 8, 14)

    def test_13_payment_failure_restoration(self):

        order = self.create_online_order()

        self.client.post(
            reverse("sslcommerz_fail"),
            {
                "tran_id": order.transaction_id,
            },
        )

        order.refresh_from_db()

        self.assertEqual(
            order.payment_status,
            "failed",
        )

        self.assertEqual(
            order.status,
            "cancelled",
        )

        self.check_stock(6, 8, 14)

    def test_14_late_success_protection(self):

        order = self.create_online_order()

        self.client.post(
            reverse("sslcommerz_cancel"),
            {
                "tran_id": order.transaction_id,
            },
        )

        self.configure_gateway(order)

        with self.assertLogs(
            "store.views",
            level="WARNING",
        ):

            self.client.post(
                reverse("sslcommerz_success"),
                self.callback_data(order),
            )

        order.refresh_from_db()

        self.assertEqual(
            order.status,
            "cancelled",
        )

        self.assertEqual(
            order.payment_status,
            "failed",
        )

        self.check_stock(6, 8, 14)

    def test_15_late_ipn_protection(self):

        order = self.create_online_order()

        self.client.post(
            reverse("sslcommerz_fail"),
            {
                "tran_id": order.transaction_id,
            },
        )

        self.configure_gateway(order)

        with self.assertLogs(
            "store.views",
            level="WARNING",
        ):

            response = self.client.post(
                reverse("sslcommerz_ipn"),
                self.callback_data(order),
            )

        self.assertEqual(
            response.status_code,
            409,
        )

        order.refresh_from_db()

        self.assertEqual(
            order.status,
            "cancelled",
        )

        self.assertEqual(
            order.payment_status,
            "failed",
        )

        self.check_stock(6, 8, 14)

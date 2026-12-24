from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.db import transaction
from django.contrib import admin
from django.test import RequestFactory
from django.contrib.auth import get_user_model

from .models import (
    Product,
    ProductVariant,
    Order,
    OrderItem,
)

from .stock_transactions import (
    reserve_order_inventory,
    restore_order_inventory,
    InventoryUnavailable,
)

from .views import (
    _restore_order_stock,
    build_cart_summary,
)


class InventoryTransactionTests(TestCase):

    def setUp(self):

        self.product = Product.objects.create(
            name="Inventory Test T-Shirt",
            category="t-shirts",
            price=Decimal("700.00"),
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
            low_stock_threshold=5,
            is_active=True,
        )

        self.black = ProductVariant.objects.create(
            product=self.product,
            size="M",
            color="Black",
            stock=8,
            low_stock_threshold=5,
            is_active=True,
        )

        self.standard = Product.objects.create(
            name="Standard Test Pant",
            category="pants",
            price=Decimal("500.00"),
            stock=10,
            sizes="M, L",
            colors="Black",
            available=True,
        )

    def create_order(self, online=False):

        return Order.objects.create(
            customer_name="Inventory Test Customer",
            phone="01700000000",
            address="Uttara, Dhaka",
            delivery_area="inside_dhaka",
            delivery_fee=Decimal("80.00"),
            payment_method=(
                "sslcommerz" if online else "cod"
            ),
            payment_status=(
                "pending" if online else "unpaid"
            ),
            status="pending",
        )

    def item(self, variant, quantity=1):

        return {
            "product_id": variant.product_id,
            "size": variant.size,
            "color": variant.color,
            "quantity": quantity,
        }

    def check_stock(self, white, black, total):

        self.white.refresh_from_db()
        self.black.refresh_from_db()
        self.product.refresh_from_db()

        self.assertEqual(self.white.stock, white)
        self.assertEqual(self.black.stock, black)
        self.assertEqual(self.product.stock, total)

    def test_01_automatic_sku_generation(self):

        self.assertTrue(self.white.sku)
        self.assertTrue(self.black.sku)

        self.assertTrue(
            self.white.sku.startswith("VGB-")
        )

    def test_02_unique_variant_skus(self):

        self.assertNotEqual(
            self.white.sku,
            self.black.sku,
        )

    def test_03_white_variant_deduction(self):

        order = self.create_order()

        reserve_order_inventory(
            order,
            [self.item(self.white, 3)],
        )

        self.check_stock(3, 8, 11)

    def test_04_black_variant_deduction(self):

        order = self.create_order()

        reserve_order_inventory(
            order,
            [self.item(self.black, 4)],
        )

        self.check_stock(6, 4, 10)

    def test_05_multiple_variant_purchase(self):

        order = self.create_order()

        reserve_order_inventory(
            order,
            [
                self.item(self.white, 3),
                self.item(self.black, 3),
            ],
        )

        self.check_stock(3, 5, 8)

        self.assertEqual(
            order.items.count(),
            2,
        )

    def test_06_order_variant_relationship(self):

        order = self.create_order()

        reserve_order_inventory(
            order,
            [self.item(self.white, 2)],
        )

        line = order.items.get()

        self.assertEqual(
            line.variant_id,
            self.white.pk,
        )

        self.assertEqual(
            line.variant_sku,
            self.white.sku,
        )

    def test_07_insufficient_stock_rejected(self):

        order = self.create_order()

        with self.assertRaises(InventoryUnavailable):

            reserve_order_inventory(
                order,
                [self.item(self.white, 7)],
            )

        self.check_stock(6, 8, 14)

        self.assertFalse(
            order.items.exists()
        )

    def test_08_invalid_combination_rejected(self):

        order = self.create_order()

        invalid_item = {
            "product_id": self.product.pk,
            "size": "XL",
            "color": "Black",
            "quantity": 1,
        }

        with self.assertRaises(InventoryUnavailable):

            reserve_order_inventory(
                order,
                [invalid_item],
            )

        self.check_stock(6, 8, 14)

    def test_09_negative_quantity_rejected(self):

        order = self.create_order()

        with self.assertRaises(InventoryUnavailable):

            reserve_order_inventory(
                order,
                [self.item(self.white, -3)],
            )

        self.check_stock(6, 8, 14)

    def test_10_zero_quantity_rejected(self):

        order = self.create_order()

        with self.assertRaises(InventoryUnavailable):

            reserve_order_inventory(
                order,
                [self.item(self.black, 0)],
            )

        self.check_stock(6, 8, 14)

    def test_11_atomic_rollback(self):

        order = self.create_order()

        cart = [
            self.item(self.white, 2),
            self.item(self.black, 100),
        ]

        with self.assertRaises(InventoryUnavailable):

            reserve_order_inventory(
                order,
                cart,
            )

        self.check_stock(6, 8, 14)

        self.assertEqual(
            order.items.count(),
            0,
        )

    def test_12_inactive_variant_rejected(self):

        self.white.is_active = False

        self.white.save()

        self.product.stock = 8

        self.product.save(
            update_fields=["stock"]
        )

        order = self.create_order()

        with self.assertRaises(InventoryUnavailable):

            reserve_order_inventory(
                order,
                [self.item(self.white, 1)],
            )

        self.check_stock(6, 8, 8)

    def test_13_unavailable_product_rejected(self):

        self.product.available = False

        self.product.save(
            update_fields=["available"]
        )

        order = self.create_order()

        with self.assertRaises(InventoryUnavailable):

            reserve_order_inventory(
                order,
                [self.item(self.white, 1)],
            )

        self.check_stock(6, 8, 14)

    def test_14_failed_payment_restoration(self):

        order = self.create_order(online=True)

        reserve_order_inventory(
            order,
            [
                self.item(self.white, 3),
                self.item(self.black, 3),
            ],
        )

        self.check_stock(3, 5, 8)

        _restore_order_stock(order)

        self.check_stock(6, 8, 14)

        order.refresh_from_db()

        self.assertEqual(
            order.status,
            "cancelled",
        )

        self.assertEqual(
            order.payment_status,
            "failed",
        )

    def test_15_duplicate_payment_restoration(self):

        order = self.create_order(online=True)

        reserve_order_inventory(
            order,
            [self.item(self.white, 2)],
        )

        _restore_order_stock(order)

        _restore_order_stock(order)

        self.check_stock(6, 8, 14)

    def test_16_standard_product_purchase(self):

        order = self.create_order()

        reserve_order_inventory(
            order,
            [
                {
                    "product_id": self.standard.pk,
                    "size": "M",
                    "color": "Black",
                    "quantity": 3,
                }
            ],
        )

        self.standard.refresh_from_db()

        self.assertEqual(
            self.standard.stock,
            7,
        )

        line = order.items.get()

        self.assertIsNone(line.variant)

    def test_17_standard_product_restoration(self):

        order = self.create_order(online=True)

        reserve_order_inventory(
            order,
            [
                {
                    "product_id": self.standard.pk,
                    "size": "M",
                    "color": "Black",
                    "quantity": 3,
                }
            ],
        )

        _restore_order_stock(order)

        self.standard.refresh_from_db()

        self.assertEqual(
            self.standard.stock,
            10,
        )

    def test_18_cart_variant_quantity_limit(self):

        summary = build_cart_summary(
            [self.item(self.white, 6)]
        )

        self.assertFalse(
            summary["has_conflicts"]
        )

        self.assertFalse(
            summary["cart_items"][0]["can_increase"]
        )

        excessive = build_cart_summary(
            [self.item(self.white, 7)]
        )

        self.assertTrue(
            excessive["has_conflicts"]
        )

    def test_19_admin_cancellation_and_repeat(self):

        order = self.create_order()

        reserve_order_inventory(
            order,
            [
                self.item(self.white, 2),
                self.item(self.black, 3),
            ],
        )

        self.check_stock(4, 5, 9)

        request = RequestFactory().post(
            "/admin/store/order/"
        )

        request.user = get_user_model().objects.create_superuser(
            username="inventory_test_admin",
            email="inventoryadmin@example.com",
            password="TestAdmin#9284",
        )

        order_admin = admin.site._registry[Order]

        order.status = "cancelled"

        order_admin.save_model(
            request,
            order,
            None,
            True,
        )

        self.check_stock(6, 8, 14)

        order.refresh_from_db()

        self.assertEqual(
            order.status,
            "cancelled",
        )

        order_admin.save_model(
            request,
            order,
            None,
            True,
        )

        self.check_stock(6, 8, 14)

    def test_20_customer_checkout_integration(self):

        session = self.client.session

        session["cart"] = [
            self.item(self.white, 3),
            self.item(self.black, 3),
        ]

        session.save()

        response = self.client.post(
            reverse("checkout"),
            {
                "customer_name": "Inventory Test Customer",
                "phone": "01700000000",
                "address": "Uttara, Dhaka",
                "delivery_area": "inside_dhaka",
                "payment_method": "cod",
            },
        )

        self.assertIn(
            response.status_code,
            [200, 302],
        )

        self.check_stock(3, 5, 8)

        order = Order.objects.get(
            customer_name="Inventory Test Customer"
        )

        self.assertEqual(
            order.items.count(),
            2,
        )

        self.assertEqual(
            order.delivery_fee,
            Decimal("80.00"),
        )

        subtotal = sum(
            line.price * line.quantity
            for line in order.items.all()
        )

        self.assertEqual(
            subtotal,
            Decimal("4200.00"),
        )

        self.assertEqual(
            subtotal + order.delivery_fee,
            Decimal("4280.00"),
        )

        self.assertEqual(
            set(
                order.items.values_list(
                    "variant_id",
                    flat=True,
                )
            ),
            {
                self.white.pk,
                self.black.pk,
            },
        )

from decimal import Decimal

from django.test import TestCase, RequestFactory
from django.contrib import admin
from django.contrib.auth import get_user_model

from .models import (
    Product,
    ProductVariant,
    Order,
    OrderItem,
    Restock,
)

from .stock_transactions import (
    reserve_order_inventory,
    restore_order_inventory,
    resolve_restock,
    InventoryUnavailable,
)

from .cancellation import OrderCancellationForm

from .views import _restore_order_stock


class ReconciliationTests(TestCase):

    def setUp(self):

        self.product = Product.objects.create(
            name="Reconciliation Test Shirt",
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

    def create_order(self, online=False):

        return Order.objects.create(
            customer_name="Reconciliation Customer",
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

    def reserve(self, order, quantity=3):

        reserve_order_inventory(
            order,
            [
                {
                    "product_id": self.product.pk,
                    "size": "XL",
                    "color": "White",
                    "quantity": quantity,
                }
            ],
        )

    def create_historical_order(self):

        order = self.create_order()

        order.status = "cancelled"

        order.save(update_fields=["status"])

        line = OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name=self.product.name,
            size="M",
            color="Red",
            price=Decimal("700.00"),
            quantity=3,
        )

        restore_order_inventory(
            order,
            reason="Historical cancellation",
            actor="Test administrator",
        )

        return Restock.objects.get(item=line)

    def check_stock(self, white, black, total):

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

    def cancellation_data(self, reason="", note=""):

        return {
            "customer_name": "Reconciliation Customer",
            "phone": "01700000000",
            "address": "Uttara, Dhaka",
            "delivery_area": "inside_dhaka",
            "delivery_fee": "80.00",
            "payment_method": "cod",
            "payment_status": "unpaid",
            "status": "cancelled",
            "cancellation_reason": reason,
            "cancellation_note": note,
        }

    def test_01_restoration_history_created(self):

        order = self.create_order(online=True)

        self.reserve(order)

        _restore_order_stock(order)

        entry = Restock.objects.get(
            item__order=order
        )

        self.assertIsNotNone(entry.completed)

        self.assertEqual(
            entry.sku,
            self.white.sku,
        )

        self.assertEqual(
            entry.actor,
            "Payment handler",
        )

    def test_02_correct_restoration_quantity(self):

        order = self.create_order(online=True)

        self.reserve(order, quantity=4)

        self.check_stock(2, 8, 10)

        _restore_order_stock(order)

        self.check_stock(6, 8, 14)

        entry = Restock.objects.get(
            item__order=order
        )

        self.assertEqual(
            entry.item.quantity,
            4,
        )

    def test_03_duplicate_restoration_prevention(self):

        order = self.create_order(online=True)

        self.reserve(order)

        _restore_order_stock(order)

        restore_order_inventory(order)

        restore_order_inventory(order)

        self.check_stock(6, 8, 14)

        self.assertEqual(
            Restock.objects.filter(
                item__order=order
            ).count(),
            1,
        )

    def test_04_historical_order_review(self):

        entry = self.create_historical_order()

        self.assertTrue(entry.requires_review)

        self.assertIsNone(entry.completed)

        self.assertTrue(entry.issue)

        self.check_stock(6, 8, 14)

    def test_05_manual_reconciliation(self):

        entry = self.create_historical_order()

        resolve_restock(
            entry_id=entry.pk,
            variant_id=self.black.pk,
            actor="Test administrator",
            explanation=(
                "Physical inspection confirmed "
                "the returned black shirt."
            ),
        )

        entry.refresh_from_db()

        self.assertIsNotNone(entry.completed)

        self.assertFalse(entry.requires_review)

        self.assertEqual(
            entry.sku,
            self.black.sku,
        )

        self.assertIn(
            "Test administrator",
            entry.note,
        )

        self.check_stock(6, 11, 17)

    def test_06_wrong_product_variant_rejected(self):

        entry = self.create_historical_order()

        other_product = Product.objects.create(
            name="Different Product",
            price=Decimal("500.00"),
            stock=5,
            available=True,
        )

        other_variant = ProductVariant.objects.create(
            product=other_product,
            size="M",
            color="Black",
            stock=5,
        )

        with self.assertRaises(InventoryUnavailable):

            resolve_restock(
                entry_id=entry.pk,
                variant_id=other_variant.pk,
                actor="Test administrator",
                explanation="Incorrect product selection.",
            )

        self.check_stock(6, 8, 14)

        other_variant.refresh_from_db()

        self.assertEqual(other_variant.stock, 5)

    def test_07_duplicate_manual_resolution(self):

        entry = self.create_historical_order()

        resolve_restock(
            entry_id=entry.pk,
            variant_id=self.black.pk,
            actor="Test administrator",
            explanation="Verified returned stock manually.",
        )

        with self.assertRaises(InventoryUnavailable):

            resolve_restock(
                entry_id=entry.pk,
                variant_id=self.black.pk,
                actor="Test administrator",
                explanation="Repeated restoration attempt.",
            )

        self.check_stock(6, 11, 17)

    def test_08_short_explanation_rejected(self):

        entry = self.create_historical_order()

        with self.assertRaises(InventoryUnavailable):

            resolve_restock(
                entry_id=entry.pk,
                variant_id=self.white.pk,
                actor="Test administrator",
                explanation="OK",
            )

        entry.refresh_from_db()

        self.assertTrue(entry.requires_review)

        self.check_stock(6, 8, 14)

    def test_09_inactive_variant_restoration(self):

        order = self.create_order(online=True)

        self.reserve(order)

        self.white.refresh_from_db()

        self.white.is_active = False

        self.white.save()

        self.product.refresh_from_db()

        self.product.stock = 8

        self.product.save(
            update_fields=["stock"]
        )

        _restore_order_stock(order)

        self.check_stock(6, 8, 8)

        entry = Restock.objects.get(
            item__order=order
        )

        self.assertIsNotNone(entry.completed)

    def test_10_missing_product_detection(self):

        order = self.create_order()

        order.status = "cancelled"

        order.save(update_fields=["status"])

        line = OrderItem.objects.create(
            order=order,
            product=None,
            product_name="Deleted Product",
            size="M",
            color="Black",
            price=Decimal("500.00"),
            quantity=2,
        )

        restore_order_inventory(order)

        entry = Restock.objects.get(item=line)

        self.assertTrue(entry.requires_review)

        self.assertIn(
            "missing",
            entry.issue.lower(),
        )

    def test_11_changed_variant_detection(self):

        order = self.create_order(online=True)

        self.reserve(order)

        self.white.refresh_from_db()

        self.white.color = "Blue"

        self.white.save()

        _restore_order_stock(order)

        entry = Restock.objects.get(
            item__order=order
        )

        self.assertTrue(entry.requires_review)

        self.assertIsNone(entry.completed)

        self.check_stock(3, 8, 11)

    def test_12_cancellation_reason_required(self):

        order = self.create_order()

        form = OrderCancellationForm(
            data=self.cancellation_data(),
            instance=order,
        )

        self.assertFalse(form.is_valid())

        self.assertIn(
            "cancellation_reason",
            form.errors,
        )

    def test_13_other_explanation_required(self):

        order = self.create_order()

        form = OrderCancellationForm(
            data=self.cancellation_data(
                reason="other",
                note="Short",
            ),
            instance=order,
        )

        self.assertFalse(form.is_valid())

        self.assertIn(
            "cancellation_note",
            form.errors,
        )

    def test_14_payment_cancellation_tracking(self):

        order = self.create_order(online=True)

        self.reserve(order)

        _restore_order_stock(order)

        order.refresh_from_db()

        self.assertEqual(
            order.cancellation_reason,
            "payment_issue",
        )

        self.assertEqual(
            order.cancelled_by,
            "Payment system",
        )

        self.assertIsNotNone(
            order.cancelled_at
        )

        self.assertTrue(
            order.cancellation_note
        )

    def test_15_staff_permission_restriction(self):

        entry = self.create_historical_order()

        user = get_user_model().objects.create_user(
            username="restricted_staff",
            password="TestStaff#9284",
            is_staff=True,
        )

        request = RequestFactory().get(
            "/admin/store/restock/"
        )

        request.user = user

        restoration_admin = (
            admin.site._registry[Restock]
        )

        self.assertFalse(
            restoration_admin.has_change_permission(
                request,
                entry,
            )
        )

    def test_16_completed_record_protection(self):

        order = self.create_order(online=True)

        self.reserve(order)

        _restore_order_stock(order)

        entry = Restock.objects.get(
            item__order=order
        )

        user = (
            get_user_model().objects.create_superuser(
                username="reconciliation_admin",
                email="admin@example.com",
                password="TestAdmin#9284",
            )
        )

        request = RequestFactory().get(
            "/admin/store/restock/"
        )

        request.user = user

        restoration_admin = (
            admin.site._registry[Restock]
        )

        self.assertFalse(
            restoration_admin.has_change_permission(
                request,
                entry,
            )
        )

        self.assertFalse(
            restoration_admin.has_delete_permission(
                request,
                entry,
            )
        )

        self.assertFalse(
            restoration_admin.has_add_permission(
                request,
            )
        )

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless

from django.db import (
    connection,
    connections,
    transaction,
)

from django.test import TransactionTestCase

from .models import (
    Product,
    ProductVariant,
    Order,
    OrderItem,
)

from .stock_transactions import (
    reserve_order_inventory,
    InventoryUnavailable,
)


@skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL concurrency testing required.",
)
class InventoryConcurrencyTests(TransactionTestCase):

    def setUp(self):

        self.shirt = Product.objects.create(
            name="Concurrency Test Shirt",
            category="t-shirts",
            price=Decimal("700.00"),
            stock=1,
            sizes="M",
            colors="Black",
            available=True,
        )

        self.black = ProductVariant.objects.create(
            product=self.shirt,
            size="M",
            color="Black",
            stock=1,
            low_stock_threshold=1,
            is_active=True,
        )

        self.pants = Product.objects.create(
            name="Concurrency Test Pants",
            category="pants",
            price=Decimal("500.00"),
            stock=1,
            sizes="M",
            colors="Black",
            available=True,
        )

    def shirt_item(self):

        return {
            "product_id": self.shirt.pk,
            "size": "M",
            "color": "Black",
            "quantity": 1,
        }

    def pants_item(self):

        return {
            "product_id": self.pants.pk,
            "size": "M",
            "color": "Black",
            "quantity": 1,
        }

    def purchase(self, worker_id, cart, barrier):

        connections.close_all()

        try:

            connection.ensure_connection()

            with connection.cursor() as cursor:

                cursor.execute(
                    "SELECT pg_backend_pid()"
                )

                backend_id = cursor.fetchone()[0]

            barrier.wait(timeout=30)

            try:

                with transaction.atomic():

                    with connection.cursor() as cursor:

                        cursor.execute(
                            "SET LOCAL lock_timeout = '15s'"
                        )

                        cursor.execute(
                            "SET LOCAL statement_timeout = '25s'"
                        )

                    order = Order.objects.create(
                        customer_name=(
                            f"Concurrency Customer {worker_id}"
                        ),
                        phone="01700000000",
                        address="Dhaka",
                        delivery_area="inside_dhaka",
                        delivery_fee=Decimal("80.00"),
                        payment_method="cod",
                        payment_status="unpaid",
                        status="pending",
                    )

                    reserve_order_inventory(
                        order,
                        cart,
                    )

                return {
                    "status": "success",
                    "order_id": order.pk,
                    "backend": backend_id,
                }

            except InventoryUnavailable as exc:

                return {
                    "status": "rejected",
                    "reason": str(exc),
                    "backend": backend_id,
                }

        finally:

            connections.close_all()

    def run_race(self, carts):

        workers = len(carts)

        barrier = Barrier(workers)

        with ThreadPoolExecutor(
            max_workers=workers
        ) as executor:

            futures = [
                executor.submit(
                    self.purchase,
                    index,
                    cart,
                    barrier,
                )
                for index, cart in enumerate(carts)
            ]

            results = [
                future.result(timeout=60)
                for future in futures
            ]

        successful = [
            result for result in results
            if result["status"] == "success"
        ]

        rejected = [
            result for result in results
            if result["status"] == "rejected"
        ]

        backends = {
            result["backend"]
            for result in results
        }

        print()
        print("Concurrent customers:", workers)
        print("Independent connections:", len(backends))
        print("Successful purchases:", len(successful))
        print("Rejected purchases:", len(rejected))

        self.assertEqual(len(backends), workers)

        self.assertEqual(
            len(successful) + len(rejected),
            workers,
        )

        self.assertEqual(
            Order.objects.filter(
                customer_name__startswith=(
                    "Concurrency Customer"
                )
            ).count(),
            len(successful),
        )

        self.assertFalse(
            Product.objects.filter(
                stock__lt=0
            ).exists()
        )

        self.assertFalse(
            ProductVariant.objects.filter(
                stock__lt=0
            ).exists()
        )

        return successful, rejected

    def verify_shirt(self, expected):

        self.shirt.refresh_from_db()
        self.black.refresh_from_db()

        self.assertEqual(
            self.shirt.stock,
            expected,
        )

        self.assertEqual(
            self.black.stock,
            expected,
        )

        print("Remaining shirt stock:", self.shirt.stock)
        print("Remaining variant stock:", self.black.stock)

    def test_01_two_customers_last_variant(self):

        successful, rejected = self.run_race(
            [
                [self.shirt_item()]
                for _ in range(2)
            ]
        )

        self.assertEqual(len(successful), 1)
        self.assertEqual(len(rejected), 1)

        self.verify_shirt(0)

        self.assertEqual(
            OrderItem.objects.filter(
                variant=self.black
            ).count(),
            1,
        )

    def test_02_ten_customers_last_variant(self):

        successful, rejected = self.run_race(
            [
                [self.shirt_item()]
                for _ in range(10)
            ]
        )

        self.assertEqual(len(successful), 1)
        self.assertEqual(len(rejected), 9)

        self.verify_shirt(0)

        self.assertEqual(
            OrderItem.objects.filter(
                variant=self.black
            ).count(),
            1,
        )

    def test_03_ten_customers_five_units(self):

        ProductVariant.objects.filter(
            pk=self.black.pk
        ).update(stock=5)

        Product.objects.filter(
            pk=self.shirt.pk
        ).update(stock=5)

        successful, rejected = self.run_race(
            [
                [self.shirt_item()]
                for _ in range(10)
            ]
        )

        self.assertEqual(len(successful), 5)
        self.assertEqual(len(rejected), 5)

        self.verify_shirt(0)

        self.assertEqual(
            OrderItem.objects.filter(
                variant=self.black
            ).count(),
            5,
        )

    def test_04_independent_variants(self):

        white = ProductVariant.objects.create(
            product=self.shirt,
            size="XL",
            color="White",
            stock=1,
            low_stock_threshold=1,
            is_active=True,
        )

        Product.objects.filter(
            pk=self.shirt.pk
        ).update(
            stock=2,
            sizes="M, XL",
            colors="Black, White",
        )

        white_item = {
            "product_id": self.shirt.pk,
            "size": "XL",
            "color": "White",
            "quantity": 1,
        }

        successful, rejected = self.run_race(
            [
                [self.shirt_item()],
                [white_item],
            ]
        )

        self.assertEqual(len(successful), 2)
        self.assertEqual(len(rejected), 0)

        self.black.refresh_from_db()
        white.refresh_from_db()
        self.shirt.refresh_from_db()

        self.assertEqual(self.black.stock, 0)
        self.assertEqual(white.stock, 0)
        self.assertEqual(self.shirt.stock, 0)

        self.assertEqual(
            OrderItem.objects.filter(
                variant=white
            ).count(),
            1,
        )

        self.assertEqual(
            OrderItem.objects.filter(
                variant=self.black
            ).count(),
            1,
        )

    def test_05_standard_product_overselling(self):

        successful, rejected = self.run_race(
            [
                [self.pants_item()]
                for _ in range(10)
            ]
        )

        self.assertEqual(len(successful), 1)
        self.assertEqual(len(rejected), 9)

        self.pants.refresh_from_db()

        self.assertEqual(self.pants.stock, 0)

        self.assertEqual(
            OrderItem.objects.filter(
                product=self.pants
            ).count(),
            1,
        )

        print("Remaining pants stock:", self.pants.stock)

    def test_06_concurrent_outfits_atomic_rollback(self):

        ProductVariant.objects.filter(
            pk=self.black.pk
        ).update(stock=5)

        Product.objects.filter(
            pk=self.shirt.pk
        ).update(stock=5)

        successful, rejected = self.run_race(
            [
                [
                    self.shirt_item(),
                    self.pants_item(),
                ]
                for _ in range(5)
            ]
        )

        self.assertEqual(len(successful), 1)
        self.assertEqual(len(rejected), 4)

        self.verify_shirt(4)

        self.pants.refresh_from_db()

        self.assertEqual(self.pants.stock, 0)

        self.assertEqual(
            OrderItem.objects.filter(
                product=self.shirt
            ).count(),
            1,
        )

        self.assertEqual(
            OrderItem.objects.filter(
                product=self.pants
            ).count(),
            1,
        )

        winning_order = successful[0]["order_id"]

        self.assertEqual(
            OrderItem.objects.filter(
                order_id=winning_order
            ).count(),
            2,
        )

        print("Remaining pants stock:", self.pants.stock)
        print("Complete outfit orders:", len(successful))

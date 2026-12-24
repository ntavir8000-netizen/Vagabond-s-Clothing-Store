from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from unittest.mock import Mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase, RequestFactory
from django.urls import reverse

from .models import (
    Product,
    ProductVariant,
    Order,
    OrderItem,
)

from .financial_analytics import (
    build_financial_overview,
    summarize_finances,
    money,
)

from .inventory_analytics import (
    build_inventory_analytics,
    summarize_inventory,
)

from .dashboard_filters import (
    resolve_dashboard_filter,
    filter_dashboard_orders,
)

from .sales_charts import (
    BD_TIME,
    build_series,
    build_filtered_series,
    build_sales_charts,
    shift_month,
)

from .templatetags.business_overview import (
    business_overview,
)


class BusinessAnalyticsTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.admin_user = User.objects.create_superuser(
            username="analytics_test_admin",
            email="analytics@example.com",
            password="TemporaryTestPassword482!",
        )

        cls.product = Product.objects.create(
            name="Analytics Test Shirt",
            category="t-shirts",
            price=Decimal("700.00"),
            stock=100,
            available=True,
            colors="Black, White",
            sizes="M, XL",
        )

        cls.black = ProductVariant.objects.create(
            product=cls.product,
            color="Black",
            size="M",
            stock=8,
            low_stock_threshold=5,
            is_active=True,
        )

        cls.white = ProductVariant.objects.create(
            product=cls.product,
            color="White",
            size="XL",
            stock=2,
            low_stock_threshold=5,
            is_active=True,
        )

        cls.inactive = ProductVariant.objects.create(
            product=cls.product,
            color="Blue",
            size="L",
            stock=40,
            low_stock_threshold=5,
            is_active=False,
        )

        cls.pants = Product.objects.create(
            name="Analytics Test Pants",
            category="pants",
            price=Decimal("500.00"),
            stock=5,
            available=True,
        )

    def setUp(self):

        self.factory = RequestFactory()

    def create_order(
        self,
        status="pending",
        payment="unpaid",
        price="700.00",
        quantity=1,
        delivery="80.00",
        created=None,
    ):

        order = Order.objects.create(
            customer_name="Analytics Test Customer",
            phone="01700000000",
            address="Test address, Dhaka",
            delivery_fee=Decimal(delivery),
            payment_method="cod",
            payment_status=payment,
            status=status,
        )

        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name=self.product.name,
            price=Decimal(price),
            quantity=quantity,
        )

        if created is not None:

            Order.objects.filter(
                pk=order.pk
            ).update(
                created_at=created
            )

            order.refresh_from_db()

        return order

    def finance(self):

        return build_financial_overview(
            Order.objects.all()
        )

    def inventory(self):

        return build_inventory_analytics(
            Product.objects.filter(
                pk__in=[
                    self.product.pk,
                    self.pants.pk,
                ]
            )
        )

    def dashboard(self, user=None, params=None):

        request = self.factory.get(
            reverse("admin:index"),
            params or {},
        )

        request.user = (
            self.admin_user
            if user is None
            else user
        )

        return business_overview(
            {"request": request}
        )

    def staff(self, permissions):

        user = Mock()

        user.is_authenticated = True

        user.is_active = True

        user.is_staff = True

        user.is_superuser = False

        user.has_perm.side_effect = (
            lambda permission, *args, **kwargs:
            permission in permissions
        )

        return user

    # Dashboard access

    def test_admin_dashboard_accessible(self):

        self.client.force_login(self.admin_user)

        response = self.client.get(
            reverse("admin:index")
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            'id="v41BusinessDashboard"',
        )

    def test_complete_dashboard_rendered(self):

        self.client.force_login(self.admin_user)

        response = self.client.get(
            reverse("admin:index")
        )

        for element in [

            "v41BusinessDashboard",
            "v41TotalOrders",
            "v41RecentOrders",
            "v42FinancialOverview",
            "v43SalesChart",
            "v45InventoryAnalytics",
            "v48DateFilter",

        ]:

            with self.subTest(element=element):

                self.assertContains(
                    response,
                    'id="' + element + '"',
                    count=1,
                )

    def test_anonymous_admin_redirect(self):

        response = self.client.get(
            reverse("admin:index")
        )

        self.assertEqual(response.status_code, 302)

    def test_anonymous_dashboard_blocked(self):

        data = self.dashboard(AnonymousUser())

        self.assertFalse(data["show_dashboard"])

    def test_staff_without_permissions(self):

        data = self.dashboard(
            self.staff(set())
        )

        self.assertFalse(data["show_dashboard"])

    def test_order_staff_visibility(self):

        data = self.dashboard(
            self.staff({"store.view_order"})
        )

        self.assertIn("finance", data)

        self.assertIn("sales_charts", data)

        self.assertNotIn("inventory_analytics", data)

    def test_inventory_staff_visibility(self):

        data = self.dashboard(
            self.staff({
                "store.view_product",
                "store.view_productvariant",
            })
        )

        self.assertIn("inventory_analytics", data)

        self.assertNotIn("finance", data)

        self.assertNotIn("sales_charts", data)

        self.assertNotIn("dashboard_filter", data)

    def test_product_only_staff_restricted(self):

        data = self.dashboard(
            self.staff({"store.view_product"})
        )

        self.assertNotIn("inventory_analytics", data)

        self.assertNotIn("finance", data)

    # Financial analytics

    def test_empty_finances(self):

        result = summarize_finances([])

        self.assertEqual(result["collected"], 0)

        self.assertEqual(result["average_order"], 0)

        self.assertEqual(result["collection_rate"], 0)

    def test_paid_order_revenue(self):

        self.create_order(
            status="delivered",
            payment="paid",
        )

        data = self.finance()

        self.assertEqual(
            data["collected"],
            Decimal("780.00"),
        )

    def test_unpaid_order_excluded(self):

        self.create_order()

        data = self.finance()

        self.assertEqual(data["collected"], 0)

        self.assertEqual(
            data["outstanding"],
            Decimal("780.00"),
        )

    def test_pending_payment_excluded(self):

        self.create_order(payment="pending")

        data = self.finance()

        self.assertEqual(data["pending_payments"], 1)

        self.assertEqual(data["collected"], 0)

    def test_failed_payment_excluded(self):

        self.create_order(payment="failed")

        data = self.finance()

        self.assertEqual(data["failed_orders"], 1)

        self.assertEqual(data["collected"], 0)

    def test_cancelled_paid_order_excluded(self):

        self.create_order(
            status="cancelled",
            payment="paid",
        )

        data = self.finance()

        self.assertEqual(data["collected"], 0)

        self.assertEqual(
            data["cancelled_paid_orders"],
            1,
        )

        self.assertEqual(
            data["cancelled_paid_value"],
            Decimal("780.00"),
        )

    def test_cancelled_unpaid_excluded(self):

        self.create_order(status="cancelled")

        data = self.finance()

        self.assertEqual(data["outstanding"], 0)

        self.assertEqual(
            data["cancelled_value"],
            Decimal("780.00"),
        )

    def test_delivery_fee_counted_once(self):

        order = self.create_order(
            payment="paid",
        )

        OrderItem.objects.create(
            order=order,
            product=self.pants,
            product_name=self.pants.name,
            price=Decimal("500.00"),
            quantity=2,
        )

        data = self.finance()

        self.assertEqual(
            data["collected"],
            Decimal("1780.00"),
        )

        self.assertEqual(
            data["delivery_collected"],
            Decimal("80.00"),
        )

    def test_historical_product_prices(self):

        self.create_order(
            payment="paid",
            price="500.00",
        )

        Product.objects.filter(
            pk=self.product.pk
        ).update(
            price=Decimal("1500.00")
        )

        data = self.finance()

        self.assertEqual(
            data["collected"],
            Decimal("580.00"),
        )

    def test_multiple_quantity_revenue(self):

        self.create_order(
            payment="paid",
            quantity=3,
        )

        self.assertEqual(
            self.finance()["collected"],
            Decimal("2180.00"),
        )

    def test_average_order_value(self):

        self.create_order(
            payment="paid",
            price="700",
        )

        self.create_order(
            payment="paid",
            price="500",
        )

        self.assertEqual(
            self.finance()["average_order"],
            Decimal("680.00"),
        )

    def test_payment_collection_rate(self):

        self.create_order(payment="paid")

        self.create_order(payment="unpaid")

        self.create_order(
            payment="paid",
            status="cancelled",
        )

        self.assertEqual(
            self.finance()["collection_rate"],
            Decimal("50.00"),
        )

    def test_delivered_unpaid_cod(self):

        self.create_order(
            status="delivered",
            payment="unpaid",
        )

        data = self.finance()

        self.assertEqual(data["collected"], 0)

        self.assertEqual(
            data["delivered_sales"],
            Decimal("700.00"),
        )

    def test_decimal_rounding(self):

        self.assertEqual(
            money("10.555"),
            Decimal("10.56"),
        )

    # Inventory analytics

    def test_inventory_total_units(self):

        self.assertEqual(
            self.inventory()["units"],
            15,
        )

    def test_inventory_retail_value(self):

        self.assertEqual(
            self.inventory()["retail_value"],
            Decimal("9500.00"),
        )

    def test_parent_stock_not_double_counted(self):

        Product.objects.filter(
            pk=self.product.pk
        ).update(stock=999)

        self.assertEqual(
            self.inventory()["units"],
            15,
        )

    def test_inactive_variant_exclusion(self):

        data = self.inventory()

        self.assertEqual(data["inactive_units"], 40)

        self.assertEqual(data["variant_units"], 10)

    def test_inventory_record_counts(self):

        data = self.inventory()

        self.assertEqual(data["records"], 3)

        self.assertEqual(data["active_variants"], 2)

        self.assertEqual(data["standard_products"], 1)

    def test_inventory_alert_classification(self):

        data = self.inventory()

        self.assertEqual(data["healthy"], 1)

        self.assertEqual(data["critical"], 1)

        self.assertEqual(data["low"], 1)

        self.assertEqual(data["alerts"], 2)

    def test_out_of_stock_detection(self):

        ProductVariant.objects.filter(
            pk=self.black.pk
        ).update(stock=0)

        self.assertEqual(
            self.inventory()["empty"],
            1,
        )

    def test_custom_variant_threshold(self):

        ProductVariant.objects.filter(
            pk=self.black.pk
        ).update(low_stock_threshold=10)

        self.assertEqual(
            self.inventory()["low"],
            2,
        )

    def test_category_inventory_totals(self):

        data = self.inventory()

        total = sum(
            group["units"]
            for group in data["categories"]
        )

        self.assertEqual(total, data["units"])

    def test_empty_inventory(self):

        data = summarize_inventory([], [])

        self.assertEqual(data["units"], 0)

        self.assertEqual(data["retail_value"], 0)

        self.assertEqual(data["health_rate"], 0)

    # Date filtering

    def test_today_filter(self):

        fixed = date(2026, 12, 25)

        result = resolve_dashboard_filter(
            {"period": "today"},
            today=fixed,
        )

        self.assertEqual(result["start"], fixed)

        self.assertEqual(result["end"], fixed)

    def test_last_seven_days(self):

        result = resolve_dashboard_filter(
            {"period": "7days"},
            today=date(2026, 12, 25),
        )

        self.assertEqual(
            result["start"],
            date(2026, 12, 19),
        )

        self.assertEqual(result["days"], 7)

    def test_last_thirty_days(self):

        result = resolve_dashboard_filter(
            {"period": "30days"},
            today=date(2026, 12, 25),
        )

        self.assertEqual(result["days"], 30)

        self.assertEqual(
            result["start"],
            date(2026, 11, 26),
        )

    def test_leap_year_filter(self):

        result = resolve_dashboard_filter(
            {"period": "last_month"},
            today=date(2024, 3, 10),
        )

        self.assertEqual(
            result["end"],
            date(2024, 2, 29),
        )

    def test_year_boundary_filter(self):

        result = resolve_dashboard_filter(
            {"period": "last_month"},
            today=date(2026, 1, 10),
        )

        self.assertEqual(
            result["start"],
            date(2025, 12, 1),
        )

    def test_invalid_custom_range(self):

        result = resolve_dashboard_filter(
            {
                "period": "custom",
                "start": "2026-12-20",
                "end": "2026-12-01",
            },
            today=date(2026, 12, 25),
        )

        self.assertFalse(result["active"])

        self.assertTrue(result["error"])

    def test_future_date_rejected(self):

        result = resolve_dashboard_filter(
            {
                "period": "custom",
                "start": "2026-12-01",
                "end": "2027-01-01",
            },
            today=date(2026, 12, 25),
        )

        self.assertTrue(result["error"])

    def test_bangladesh_midnight_boundary(self):

        before = self.create_order(
            created=datetime(
                2026, 12, 24,
                17, 59, 59,
                tzinfo=timezone.utc,
            )
        )

        after = self.create_order(
            created=datetime(
                2026, 12, 24,
                18, 0, 0,
                tzinfo=timezone.utc,
            )
        )

        period = resolve_dashboard_filter(
            {"period": "today"},
            today=date(2026, 12, 25),
        )

        orders = filter_dashboard_orders(
            Order.objects.all(),
            period,
        )

        self.assertFalse(
            orders.filter(pk=before.pk).exists()
        )

        self.assertTrue(
            orders.filter(pk=after.pk).exists()
        )

    def test_end_date_last_second_included(self):

        order = self.create_order(
            created=datetime(
                2026, 12, 25,
                23, 59, 59,
                tzinfo=BD_TIME,
            )
        )

        period = resolve_dashboard_filter(
            {"period": "today"},
            today=date(2026, 12, 25),
        )

        orders = filter_dashboard_orders(
            Order.objects.all(),
            period,
        )

        self.assertTrue(
            orders.filter(pk=order.pk).exists()
        )

    def test_next_midnight_excluded(self):

        order = self.create_order(
            created=datetime(
                2026, 12, 26,
                0, 0, 0,
                tzinfo=BD_TIME,
            )
        )

        period = resolve_dashboard_filter(
            {"period": "today"},
            today=date(2026, 12, 25),
        )

        orders = filter_dashboard_orders(
            Order.objects.all(),
            period,
        )

        self.assertFalse(
            orders.filter(pk=order.pk).exists()
        )

    # Chart calculations

    def test_default_chart_lengths(self):

        today = date(2026, 12, 25)

        for mode, length in [
            ("daily", 14),
            ("weekly", 8),
            ("monthly", 6),
        ]:

            with self.subTest(mode=mode):

                data = build_series(
                    {},
                    today,
                    mode,
                )

                self.assertEqual(
                    len(data["rows"]),
                    length,
                )

    def test_chart_year_transition(self):

        self.assertEqual(
            shift_month(
                date(2026, 1, 1),
                -1,
            ),
            date(2025, 12, 1),
        )

    def test_filtered_chart_comparison(self):

        records = {

            date(2026, 12, 25): {
                "orders": 3,
                "revenue": Decimal("1500"),
            },

            date(2026, 12, 18): {
                "orders": 2,
                "revenue": Decimal("900"),
            },

        }

        for mode in [
            "daily",
            "weekly",
            "monthly",
        ]:

            with self.subTest(mode=mode):

                result = build_filtered_series(
                    records,
                    date(2026, 12, 19),
                    date(2026, 12, 25),
                    mode,
                )

                self.assertEqual(
                    result["current"]["orders"],
                    3,
                )

                self.assertEqual(
                    result["previous"]["orders"],
                    2,
                )

                self.assertEqual(
                    Decimal(
                        result["current"]["revenue"]
                    ),
                    Decimal("1500"),
                )

    def test_chart_paid_order_calculation(self):

        self.create_order(
            payment="paid",
            quantity=2,
        )

        charts = build_sales_charts(
            Order.objects.all()
        )

        for mode in [
            "daily",
            "weekly",
            "monthly",
        ]:

            with self.subTest(mode=mode):

                self.assertEqual(
                    Decimal(
                        charts[mode]["current"]["revenue"]
                    ),
                    Decimal("1480.00"),
                )

    def test_chart_cancelled_exclusion(self):

        self.create_order(
            status="cancelled",
            payment="paid",
        )

        charts = build_sales_charts(
            Order.objects.all()
        )

        self.assertEqual(
            charts["daily"]["current"]["orders"],
            0,
        )

    def test_chart_unpaid_orders_counted(self):

        self.create_order(payment="unpaid")

        charts = build_sales_charts(
            Order.objects.all()
        )

        self.assertEqual(
            charts["daily"]["current"]["orders"],
            1,
        )

        self.assertEqual(
            Decimal(
                charts["daily"]["current"]["revenue"]
            ),
            Decimal("0.00"),
        )

    # Dashboard integration

    def test_date_filter_inventory_independence(self):

        data_all = self.dashboard(
            params={"period": "all"}
        )

        data_today = self.dashboard(
            params={"period": "today"}
        )

        self.assertEqual(
            data_all["inventory_analytics"]["units"],
            data_today["inventory_analytics"]["units"],
        )

    def test_recent_orders_limit(self):

        for index in range(7):

            self.create_order()

        data = self.dashboard()

        self.assertEqual(
            len(data["recent_orders"]),
            5,
        )

    def test_filtered_order_links(self):

        data = self.dashboard(
            params={"period": "7days"}
        )

        for card in data["order_cards"]:

            self.assertIn(
                "created_at__gte=",
                card["url"],
            )

            self.assertIn(
                "created_at__lt=",
                card["url"],
            )

            self.assertIn(
                "status__exact=",
                card["url"],
            )

    def test_filter_pages_accessible(self):

        self.client.force_login(self.admin_user)

        for period in [

            "all",
            "today",
            "yesterday",
            "7days",
            "30days",
            "month",
            "last_month",

        ]:

            with self.subTest(period=period):

                response = self.client.get(
                    reverse("admin:index"),
                    {"period": period},
                )

                self.assertEqual(
                    response.status_code,
                    200,
                )

                self.assertContains(
                    response,
                    'id="v48DateFilter"',
                )

    def test_valid_custom_filter_page(self):

        self.client.force_login(self.admin_user)

        response = self.client.get(
            reverse("admin:index"),
            {
                "period": "custom",
                "start": "2024-01-01",
                "end": "2024-01-31",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            "01 Jan 2024",
        )

        self.assertContains(
            response,
            "31 Jan 2024",
        )

        normalized_html = " ".join(
            response.content.decode(
                response.charset
            ).split()
        )

        self.assertIn(
            "31 days",
            normalized_html,
        )

    def test_filtered_admin_order_destinations(self):

        self.client.force_login(self.admin_user)

        data = self.dashboard(
            params={"period": "7days"}
        )

        for card in data["order_cards"]:

            with self.subTest(status=card["key"]):

                response = self.client.get(
                    card["url"]
                )

                self.assertEqual(
                    response.status_code,
                    200,
                )

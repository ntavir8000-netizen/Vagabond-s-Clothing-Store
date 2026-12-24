from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import CustomerProfile, Product, Order


User = get_user_model()


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "customer-account-tests",
        }
    },
)
class CustomerAccountTests(TestCase):

    def setUp(self):

        cache.clear()

        self.password = "TestCustomer#9284"

        self.customer = User.objects.create_user(
            username="testcustomer",
            email="customer@example.com",
            password=self.password,
        )

        self.other_customer = User.objects.create_user(
            username="othercustomer",
            email="other@example.com",
            password=self.password,
        )

        self.profile, _ = CustomerProfile.objects.update_or_create(
            user=self.customer,
            defaults={
                "email": "customer@example.com",
                "name": "Test Customer",
                "phone": "01700000000",
                "address": "Uttara, Dhaka",
                "delivery_area": "outside_dhaka",
            },
        )

        self.product = Product.objects.create(
            name="Premium Test Shirt",
            price=700,
            stock=10,
            available=True,
            sizes="S, M, L",
            colors="Red, Black",
        )

        self.order = Order.objects.create(
            customer=self.customer,
            customer_name="Test Customer",
            phone="01700000000",
            address="Uttara, Dhaka",
            delivery_area="inside_dhaka",
            delivery_fee=80,
            payment_method="cod",
            status="pending",
        )

    def add_test_cart(self):

        session = self.client.session

        session["cart"] = [
            {
                "product_id": self.product.pk,
                "quantity": 1,
                "size": "M",
                "color": "Red",
            }
        ]

        session.save()

    def test_01_registration_page(self):

        response = self.client.get(reverse("register"))

        self.assertEqual(response.status_code, 200)

    def test_02_login_page(self):

        response = self.client.get(reverse("sign_in"))

        self.assertEqual(response.status_code, 200)

    def test_03_correct_login(self):

        response = self.client.post(
            reverse("sign_in"),
            {
                "username": "testcustomer",
                "password": self.password,
            },
        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(
            int(self.client.session["_auth_user_id"]),
            self.customer.pk,
        )

    def test_04_wrong_password(self):

        self.client.post(
            reverse("sign_in"),
            {
                "username": "testcustomer",
                "password": "IncorrectPassword123",
            },
        )

        self.assertNotIn(
            "_auth_user_id",
            self.client.session,
        )

    def test_05_guest_dashboard_restriction(self):

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 302)

    def test_06_customer_dashboard(self):

        self.client.force_login(self.customer)

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)

    def test_07_profile_access(self):

        self.client.force_login(self.customer)

        response = self.client.get(reverse("account"))

        self.assertEqual(response.status_code, 200)

        self.assertContains(response, "Test Customer")

    def test_08_guest_profile_restriction(self):

        response = self.client.get(reverse("account"))

        self.assertEqual(response.status_code, 302)

    def test_09_order_history(self):

        self.client.force_login(self.customer)

        response = self.client.get(reverse("my_orders"))

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            reverse("order_detail", args=[self.order.pk]),
        )

    def test_10_own_order_access(self):

        self.client.force_login(self.customer)

        response = self.client.get(
            reverse(
                "order_detail",
                args=[self.order.pk],
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_11_other_customer_order_protection(self):

        self.client.force_login(self.other_customer)

        response = self.client.get(
            reverse(
                "order_detail",
                args=[self.order.pk],
            )
        )

        self.assertIn(
            response.status_code,
            [403, 404],
        )

    def test_12_customer_checkout_autofill(self):

        self.client.force_login(self.customer)

        self.add_test_cart()

        response = self.client.get(reverse("checkout"))

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["customer_name"],
            self.profile.name,
        )

        self.assertEqual(
            response.context["phone"],
            self.profile.phone,
        )

        self.assertEqual(
            response.context["address"],
            self.profile.address,
        )

        self.assertEqual(
            response.context["delivery_area"],
            self.profile.delivery_area,
        )

    def test_13_guest_checkout_privacy(self):

        self.add_test_cart()

        response = self.client.get(reverse("checkout"))

        self.assertEqual(response.status_code, 200)

        self.assertNotContains(
            response,
            self.profile.phone,
        )

        self.assertNotContains(
            response,
            self.profile.address,
        )

    def test_14_password_reset_page(self):

        response = self.client.get(
            reverse("customer_reset")
        )

        self.assertEqual(response.status_code, 200)

    def test_15_registered_email_reset(self):

        response = self.client.post(
            reverse("customer_reset"),
            {"email": self.customer.email},
        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(len(mail.outbox), 1)

        self.assertEqual(
            mail.outbox[0].to,
            [self.customer.email],
        )

        self.assertIn(
            "/account/reset/",
            mail.outbox[0].body,
        )

    def test_16_unknown_email_privacy(self):

        response = self.client.post(
            reverse("customer_reset"),
            {"email": "unknown@example.com"},
        )

        self.assertRedirects(
            response,
            reverse("customer_reset_sent"),
        )

        self.assertEqual(len(mail.outbox), 0)

    def test_17_admin_reset_protection(self):

        admin = User.objects.create_superuser(
            username="testadmin",
            email="admin@example.com",
            password="TestAdmin#9284",
        )

        response = self.client.post(
            reverse("customer_reset"),
            {"email": admin.email},
        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(len(mail.outbox), 0)

    def test_18_reset_request_cooldown(self):

        for _ in range(2):

            self.client.post(
                reverse("customer_reset"),
                {"email": self.customer.email},
            )

        self.assertEqual(len(mail.outbox), 1)

    def test_19_logout(self):

        self.client.force_login(self.customer)

        response = self.client.post(
            reverse("sign_out")
        )

        self.assertEqual(response.status_code, 302)

        self.assertNotIn(
            "_auth_user_id",
            self.client.session,
        )

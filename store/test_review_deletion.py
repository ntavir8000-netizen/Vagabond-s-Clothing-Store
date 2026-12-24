from decimal import Decimal

from django.contrib import admin

from django.contrib.auth import get_user_model

from django.contrib.auth.models import Permission

from django.test import TestCase, RequestFactory

from django.urls import reverse

from .models import Product, ProductReview


class ReviewDeletionTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.admin_user = User.objects.create_superuser(

            username="deletion_test_admin",

            email="deletion@example.com",

            password="TemporaryAdmin123!",

        )

        cls.customer = User.objects.create_user(

            username="deletion_customer",

            password="TemporaryCustomer123!",

        )

        cls.restricted = User.objects.create_user(

            username="review_readonly_staff",

            password="TemporaryStaff123!",

            is_staff=True,

        )

        permission = Permission.objects.get(

            content_type__app_label="store",

            codename="view_productreview",

        )

        cls.restricted.user_permissions.add(permission)

        cls.product = Product.objects.create(

            name="Review Deletion Shirt",

            price=Decimal("700.00"),

            stock=10,

            available=True,

        )

        cls.own_review = ProductReview.objects.create(

            customer=cls.admin_user,

            product=cls.product,

            rating=5,

            comment="Administrator test review.",

        )

        cls.customer_review = ProductReview.objects.create(

            customer=cls.customer,

            product=cls.product,

            rating=4,

            comment="Customer test review.",

        )


    def setUp(self):

        self.client.force_login(self.admin_user)

        self.model_admin = admin.site.get_model_admin(
            ProductReview
        )

        self.list_url = reverse(
            "admin:store_productreview_changelist"
        )

        self.own_delete = reverse(

            "admin:store_productreview_delete",

            args=[self.own_review.pk],

        )

        self.customer_delete = reverse(

            "admin:store_productreview_delete",

            args=[self.customer_review.pk],

        )

        self.own_change = reverse(

            "admin:store_productreview_change",

            args=[self.own_review.pk],

        )


    def test_admin_can_delete_own_review(self):

        request = RequestFactory().get(self.own_delete)

        request.user = self.admin_user

        self.assertTrue(

            self.model_admin.has_delete_permission(

                request,

                self.own_review,

            )

        )


    def test_admin_can_delete_customer_review(self):

        request = RequestFactory().get(
            self.customer_delete
        )

        request.user = self.admin_user

        self.assertTrue(

            self.model_admin.has_delete_permission(

                request,

                self.customer_review,

            )

        )


    def test_own_review_delete_link_visible(self):

        response = self.client.get(self.own_change)

        self.assertEqual(response.status_code, 200)

        self.assertIn(

            self.own_delete,

            response.content.decode(response.charset),

        )


    def test_individual_confirmation_required(self):

        response = self.client.get(self.own_delete)

        self.assertEqual(response.status_code, 200)

        self.assertTrue(

            ProductReview.objects.filter(

                pk=self.own_review.pk

            ).exists()

        )


    def test_confirmed_own_review_deletion(self):

        response = self.client.post(

            self.own_delete,

            {"post": "yes"},

        )

        self.assertEqual(response.status_code, 302)

        self.assertFalse(

            ProductReview.objects.filter(

                pk=self.own_review.pk

            ).exists()

        )


    def test_confirmed_customer_review_deletion(self):

        response = self.client.post(

            self.customer_delete,

            {"post": "yes"},

        )

        self.assertEqual(response.status_code, 302)

        self.assertFalse(

            ProductReview.objects.filter(

                pk=self.customer_review.pk

            ).exists()

        )


    def test_bulk_deletion_available(self):

        request = RequestFactory().get(self.list_url)

        request.user = self.admin_user

        actions = self.model_admin.get_actions(request)

        self.assertIn("delete_selected", actions)

        self.assertIn("approve_reviews", actions)

        self.assertIn("reject_reviews", actions)

        self.assertIn("return_to_pending", actions)


    def test_bulk_confirmation_required(self):

        response = self.client.post(

            self.list_url,

            {

                "action": "delete_selected",

                "_selected_action": [

                    self.own_review.pk,

                    self.customer_review.pk,

                ],

                "index": "0",

            },

        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(

            ProductReview.objects.count(),

            2,

        )


    def test_confirmed_bulk_deletion(self):

        response = self.client.post(

            self.list_url,

            {

                "action": "delete_selected",

                "_selected_action": [

                    self.own_review.pk,

                    self.customer_review.pk,

                ],

                "post": "yes",

            },

        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(

            ProductReview.objects.count(),

            0,

        )


    def test_self_approval_still_blocked(self):

        request = RequestFactory().get(self.own_change)

        request.user = self.admin_user

        self.assertFalse(

            self.model_admin.has_change_permission(

                request,

                self.own_review,

            )

        )


    def test_restricted_staff_cannot_delete(self):

        self.client.force_login(self.restricted)

        response = self.client.post(

            self.customer_delete,

            {"post": "yes"},

        )

        self.assertEqual(response.status_code, 403)

        self.assertTrue(

            ProductReview.objects.filter(

                pk=self.customer_review.pk

            ).exists()

        )


    def test_bulk_deletion_permission_required(self):

        request = RequestFactory().get(self.list_url)

        request.user = self.restricted

        actions = self.model_admin.get_actions(request)

        self.assertNotIn("delete_selected", actions)


    def test_customer_cannot_delete_through_admin(self):

        self.client.force_login(self.customer)

        response = self.client.post(

            self.customer_delete,

            {"post": "yes"},

        )

        self.assertEqual(response.status_code, 302)

        self.assertTrue(

            ProductReview.objects.filter(

                pk=self.customer_review.pk

            ).exists()

        )


    def test_review_deletion_preserves_product(self):

        initial_stock = self.product.stock

        self.client.post(

            self.customer_delete,

            {"post": "yes"},

        )

        self.product.refresh_from_db()

        self.assertEqual(

            self.product.stock,

            initial_stock,

        )


    def test_review_deletion_preserves_customer(self):

        User = get_user_model()

        self.client.post(

            self.customer_delete,

            {"post": "yes"},

        )

        self.assertTrue(

            User.objects.filter(

                pk=self.customer.pk

            ).exists()

        )


    def test_other_review_preserved(self):

        self.client.post(

            self.own_delete,

            {"post": "yes"},

        )

        self.assertTrue(

            ProductReview.objects.filter(

                pk=self.customer_review.pk

            ).exists()

        )

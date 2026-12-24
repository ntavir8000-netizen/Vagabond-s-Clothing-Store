from decimal import Decimal

from django.contrib import admin

from django.contrib.auth import get_user_model

from django.test import TestCase, RequestFactory

from django.urls import reverse

from .models import Product, ProductReview


class ReviewModerationTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.admin_user = User.objects.create_superuser(
            username="moderation_admin",
            email="moderation@example.com",
            password="TemporaryAdmin123!",
        )

        cls.customer = User.objects.create_user(
            username="moderation_customer",
            password="TemporaryCustomer123!",
        )

        cls.restricted = User.objects.create_user(
            username="restricted_moderator",
            password="TemporaryStaff123!",
            is_staff=True,
        )

        cls.product = Product.objects.create(
            name="Moderation Test Shirt",
            price=Decimal("700.00"),
            stock=10,
            available=True,
        )

        cls.review = ProductReview.objects.create(
            customer=cls.customer,
            product=cls.product,
            rating=5,
            title="Excellent quality",
            comment="The fabric is comfortable and soft.",
        )


    def setUp(self):

        self.client.force_login(self.admin_user)

        self.list_url = reverse(
            "admin:store_productreview_changelist"
        )

        self.change_url = reverse(
            "admin:store_productreview_change",
            args=[self.review.pk],
        )

        self.model_admin = admin.site.get_model_admin(
            ProductReview
        )


    def action(self, name, reviews=None):

        if reviews is None:

            reviews = [self.review.pk]

        return self.client.post(

            self.list_url,

            {

                "action": name,

                "_selected_action": reviews,

                "index": "0",

            },

        )


    def test_review_admin_registered(self):

        self.assertTrue(
            admin.site.is_registered(ProductReview)
        )


    def test_admin_review_listing(self):

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            "Moderation Test Shirt",
        )


    def test_review_detail_accessible(self):

        response = self.client.get(self.change_url)

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            "Excellent quality",
        )


    def test_approve_review(self):

        response = self.client.post(

            self.change_url,

            {
                "status": "approved",
                "rejection_reason": "",
                "_save": "Save",
            },

        )

        self.assertEqual(response.status_code, 302)

        self.review.refresh_from_db()

        self.assertEqual(self.review.status, "approved")

        self.assertEqual(
            self.review.moderated_by,
            self.admin_user,
        )

        self.assertIsNotNone(self.review.moderated_at)


    def test_reject_review(self):

        response = self.client.post(

            self.change_url,

            {
                "status": "rejected",
                "rejection_reason": "Unrelated content.",
                "_save": "Save",
            },

        )

        self.assertEqual(response.status_code, 302)

        self.review.refresh_from_db()

        self.assertEqual(self.review.status, "rejected")

        self.assertEqual(
            self.review.rejection_reason,
            "Unrelated content.",
        )


    def test_rejection_reason_required(self):

        response = self.client.post(

            self.change_url,

            {
                "status": "rejected",
                "rejection_reason": "",
                "_save": "Save",
            },

        )

        self.assertEqual(response.status_code, 200)

        self.review.refresh_from_db()

        self.assertEqual(self.review.status, "pending")


    def test_original_comment_preserved(self):

        original = self.review.comment

        self.client.post(

            self.change_url,

            {

                "status": "approved",

                "rejection_reason": "",

                "comment": "Unauthorized replacement.",

                "rating": "1",

                "_save": "Save",

            },

        )

        self.review.refresh_from_db()

        self.assertEqual(self.review.comment, original)

        self.assertEqual(self.review.rating, 5)


    def test_bulk_approval(self):

        self.action("approve_reviews")

        self.review.refresh_from_db()

        self.assertEqual(self.review.status, "approved")


    def test_bulk_rejection(self):

        self.action("reject_reviews")

        self.review.refresh_from_db()

        self.assertEqual(self.review.status, "rejected")

        self.assertTrue(self.review.rejection_reason)


    def test_return_to_pending(self):

        self.action("approve_reviews")

        self.action("return_to_pending")

        self.review.refresh_from_db()

        self.assertEqual(self.review.status, "pending")


    def test_bulk_self_moderation_blocked(self):

        own = ProductReview.objects.create(

            customer=self.admin_user,

            product=self.product,

            rating=4,

            comment="My own testing review.",

        )

        self.action(
            "approve_reviews",
            [own.pk],
        )

        own.refresh_from_db()

        self.assertEqual(own.status, "pending")


    def test_self_moderation_permission(self):

        own = ProductReview.objects.create(

            customer=self.admin_user,

            product=self.product,

            rating=4,

            comment="My own testing review.",

        )

        request = RequestFactory().get(self.list_url)

        request.user = self.admin_user

        self.assertFalse(

            self.model_admin.has_change_permission(
                request,
                own,
            )

        )


    def test_customer_admin_access_blocked(self):

        self.client.force_login(self.customer)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 302)


    def test_restricted_staff_access_blocked(self):

        self.client.force_login(self.restricted)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 403)


    def test_admin_creation_disabled(self):

        request = RequestFactory().get(self.list_url)

        request.user = self.admin_user

        self.assertFalse(

            self.model_admin.has_add_permission(request)

        )


    def test_review_search(self):

        response = self.client.get(

            self.list_url,

            {"q": "Excellent quality"},

        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            "Moderation Test Shirt",
        )


    def test_pending_status_filter(self):

        response = self.client.get(

            self.list_url,

            {"status__exact": "pending"},

        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            "Moderation Test Shirt",
        )


    def test_rejected_review_stays_private(self):

        self.action("reject_reviews")

        self.assertFalse(

            ProductReview.objects.approved().filter(
                pk=self.review.pk
            ).exists()

        )


    def test_approval_does_not_change_stock(self):

        original = self.product.stock

        self.action("approve_reviews")

        self.product.refresh_from_db()

        self.assertEqual(
            self.product.stock,
            original,
        )

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from .models import Product, ProductReview


class ReviewSubmissionTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.customer = User.objects.create_user(
            username="submission_customer",
            password="TemporaryTest123!",
        )

        cls.other = User.objects.create_user(
            username="submission_other",
            password="TemporaryTest456!",
        )

        cls.product = Product.objects.create(
            name="Review Submission Shirt",
            category="t-shirts",
            price=Decimal("700.00"),
            stock=10,
            available=True,
        )


    def setUp(self):

        self.detail = reverse(
            "product_detail",
            args=[self.product.pk],
        )

        self.submit = reverse(
            "submit_product_review",
            args=[self.product.pk],
        )

        self.data = {

            "rating": "5",

            "title": "Excellent shirt",

            "comment": "The fabric is comfortable and soft.",

        }


    def test_guest_sees_login(self):

        response = self.client.get(self.detail)

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            'id="v652Guest"',
        )

        self.assertNotContains(
            response,
            'id="v652ReviewForm"',
        )


    def test_guest_submission_blocked(self):

        response = self.client.post(
            self.submit,
            self.data,
        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(ProductReview.objects.count(), 0)


    def test_form_visible_to_customer(self):

        self.client.force_login(self.customer)

        response = self.client.get(self.detail)

        self.assertContains(
            response,
            'id="v652ReviewForm"',
        )


    def test_five_stars_rendered(self):

        self.client.force_login(self.customer)

        response = self.client.get(self.detail)

        from html.parser import HTMLParser

        class RatingParser(HTMLParser):

            def __init__(self):
                super().__init__()
                self.ratings = []

            def handle_starttag(self, tag, attrs):

                attributes = dict(attrs)

                if (
                    tag == "input"
                    and attributes.get("type") == "radio"
                    and attributes.get("name") == "rating"
                ):
                    self.ratings.append(
                        attributes.get("value")
                    )

        parser = RatingParser()

        parser.feed(
            response.content.decode(response.charset)
        )

        self.assertEqual(
            parser.ratings,
            ["1", "2", "3", "4", "5"],
        )


    def test_successful_submission(self):

        self.client.force_login(self.customer)

        response = self.client.post(
            self.submit,
            self.data,
        )

        self.assertEqual(response.status_code, 302)

        review = ProductReview.objects.get()

        self.assertEqual(review.customer, self.customer)

        self.assertEqual(review.product, self.product)

        self.assertEqual(review.rating, 5)

        self.assertEqual(review.status, "pending")


    def test_duplicate_submission_prevented(self):

        self.client.force_login(self.customer)

        self.client.post(self.submit, self.data)

        self.client.post(self.submit, self.data)

        self.assertEqual(
            ProductReview.objects.count(),
            1,
        )


    def test_forged_approval_ignored(self):

        self.client.force_login(self.customer)

        data = dict(self.data)

        data["status"] = "approved"

        data["customer"] = self.other.pk

        data["moderated_by"] = self.other.pk

        self.client.post(self.submit, data)

        review = ProductReview.objects.get()

        self.assertEqual(review.status, "pending")

        self.assertEqual(review.customer, self.customer)

        self.assertIsNone(review.moderated_by)


    def test_invalid_rating(self):

        self.client.force_login(self.customer)

        data = dict(self.data)

        data["rating"] = "9"

        response = self.client.post(self.submit, data)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(ProductReview.objects.count(), 0)


    def test_short_comment(self):

        self.client.force_login(self.customer)

        data = dict(self.data)

        data["comment"] = "Nice"

        response = self.client.post(self.submit, data)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(ProductReview.objects.count(), 0)


    def test_long_comment(self):

        self.client.force_login(self.customer)

        data = dict(self.data)

        data["comment"] = "a" * 2001

        response = self.client.post(self.submit, data)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(ProductReview.objects.count(), 0)


    def test_pending_review_private(self):

        self.client.force_login(self.customer)

        self.client.post(self.submit, self.data)

        self.client.force_login(self.other)

        response = self.client.get(self.detail)

        self.assertNotContains(
            response,
            self.data["comment"],
        )


    def test_pending_confirmation(self):

        self.client.force_login(self.customer)

        self.client.post(self.submit, self.data)

        response = self.client.get(self.detail)

        self.assertContains(
            response,
            'id="v652ReviewStatus"',
        )

        self.assertNotContains(
            response,
            'id="v652ReviewForm"',
        )


    def test_submission_requires_post(self):

        self.client.force_login(self.customer)

        response = self.client.get(self.submit)

        self.assertEqual(response.status_code, 405)


    def test_csrf_protection(self):

        client = Client(enforce_csrf_checks=True)

        client.force_login(self.customer)

        response = client.post(
            self.submit,
            self.data,
        )

        self.assertEqual(response.status_code, 403)


    def test_unavailable_product_rejected(self):

        self.client.force_login(self.customer)

        Product.objects.filter(
            pk=self.product.pk
        ).update(available=False)

        response = self.client.post(
            self.submit,
            self.data,
        )

        self.assertEqual(response.status_code, 404)


    def test_customer_comment_escaped(self):

        self.client.force_login(self.customer)

        data = dict(self.data)

        data["comment"] = "<b>Very comfortable shirt</b>"

        self.client.post(self.submit, data)

        response = self.client.get(self.detail)

        self.assertContains(
            response,
            "&lt;b&gt;Very comfortable shirt&lt;/b&gt;",
        )


    def test_review_does_not_change_inventory(self):

        self.client.force_login(self.customer)

        stock = self.product.stock

        self.client.post(self.submit, self.data)

        self.product.refresh_from_db()

        self.assertEqual(self.product.stock, stock)

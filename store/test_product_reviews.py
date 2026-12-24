from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import Product, ProductReview


class ProductReviewDatabaseTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.customer = User.objects.create_user(
            username="review_test_customer",
            password="TemporaryReviewTest123!",
        )

        cls.second_customer = User.objects.create_user(
            username="review_test_customer_two",
            password="TemporaryReviewTest456!",
        )

        cls.product = Product.objects.create(
            name="Review Test Shirt",
            category="t-shirts",
            price=Decimal("700.00"),
            stock=10,
            available=True,
        )

        cls.second_product = Product.objects.create(
            name="Review Test Pants",
            category="pants",
            price=Decimal("500.00"),
            stock=8,
            available=True,
        )


    def review(self, **changes):

        values = {
            "customer": self.customer,
            "product": self.product,
            "rating": 5,
            "title": "Excellent quality",
            "comment": "The fabric is comfortable and soft.",
        }

        values.update(changes)

        return ProductReview(**values)


    def test_review_creation(self):

        review = self.review()

        review.full_clean()

        review.save()

        self.assertIsNotNone(review.pk)


    def test_default_pending(self):

        review = self.review()

        review.save()

        self.assertEqual(review.status, "pending")

        self.assertTrue(review.is_pending)


    def test_pending_not_public(self):

        self.review().save()

        self.assertEqual(
            ProductReview.objects.approved().count(),
            0,
        )


    def test_approved_review_query(self):

        self.review(status="approved").save()

        self.assertEqual(
            ProductReview.objects.approved().count(),
            1,
        )


    def test_rejected_not_public(self):

        self.review(status="rejected").save()

        self.assertEqual(
            ProductReview.objects.approved().count(),
            0,
        )


    def test_duplicate_review_blocked(self):

        self.review().save()

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self.review().save()


    def test_second_customer_allowed(self):

        self.review().save()

        self.review(
            customer=self.second_customer
        ).save()

        self.assertEqual(
            ProductReview.objects.for_product(
                self.product
            ).count(),
            2,
        )


    def test_second_product_allowed(self):

        self.review().save()

        self.review(
            product=self.second_product
        ).save()

        self.assertEqual(
            ProductReview.objects.for_customer(
                self.customer
            ).count(),
            2,
        )


    def test_rating_zero_validation(self):

        with self.assertRaises(ValidationError):

            self.review(rating=0).full_clean()


    def test_rating_six_validation(self):

        with self.assertRaises(ValidationError):

            self.review(rating=6).full_clean()


    def test_rating_database_constraint(self):

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self.review(rating=6).save()


    def test_status_database_constraint(self):

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self.review(status="unknown").save()


    def test_short_comment_rejected(self):

        with self.assertRaises(ValidationError):

            self.review(comment="Good").full_clean()


    def test_whitespace_comment_rejected(self):

        with self.assertRaises(ValidationError):

            self.review(comment=" " * 20).full_clean()


    def test_long_comment_rejected(self):

        with self.assertRaises(ValidationError) as error:

            self.review(comment="a" * 2001).full_clean()

        self.assertIn(
            "comment",
            error.exception.message_dict,
        )


    def test_exact_maximum_comment_accepted(self):

        review = self.review(
            comment="a" * 2000
        )

        review.full_clean()

        review.save()

        review.refresh_from_db()

        self.assertEqual(len(review.comment), 2000)


    def test_optional_title(self):

        review = self.review(title="")

        review.full_clean()

        review.save()

        self.assertEqual(review.title, "")


    def test_own_review_moderation_validation(self):

        with self.assertRaises(ValidationError):

            self.review(
                moderated_by=self.customer,
                status="approved",
            ).full_clean()


    def test_timestamps_created(self):

        review = self.review()

        review.save()

        self.assertIsNotNone(review.created_at)

        self.assertIsNotNone(review.updated_at)


    def test_customer_review_relationship(self):

        self.review().save()

        self.assertEqual(
            self.customer.product_reviews.count(),
            1,
        )


    def test_product_review_relationship(self):

        self.review().save()

        self.assertEqual(
            self.product.reviews.count(),
            1,
        )


    def test_review_does_not_change_stock(self):

        original_stock = self.product.stock

        self.review().save()

        self.product.refresh_from_db()

        self.assertEqual(
            self.product.stock,
            original_stock,
        )

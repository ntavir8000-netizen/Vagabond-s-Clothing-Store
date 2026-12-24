from django.core.validators import RegexValidator
from django.conf import settings
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


class Product(models.Model):
    CATEGORY_CHOICES = [
        ("t-shirts", "T-Shirts"),
        ("shirts", "Shirts"),
        ("pants", "Pants"),
        ("hoodies", "Hoodies"),
        ("other", "Other"),
    ]

    name = models.CharField(max_length=200)
    category = models.CharField(
        max_length=50,
        choices=CATEGORY_CHOICES,
        default="other",
    )
    description = models.TextField(blank=True)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    image = models.ImageField(
        upload_to="products/",
        blank=True,
        null=True,
    )
    sizes = models.CharField(
        max_length=100,
        blank=True,
        help_text="Enter sizes separated by commas, for example: S, M, L, XL",
    )
    colors = models.CharField(
        max_length=150,
        blank=True,
        help_text="Enter colors separated by commas, for example: Black, White",
    )
    stock = models.PositiveIntegerField(
        default=0,
        help_text="How many units are currently available?",
    )
    available = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Order(models.Model):



    CANCELLATION_REASONS = [

        ("customer_request", "Customer request"),

        ("incorrect_order", "Incorrect order"),

        ("duplicate_order", "Duplicate order"),

        ("payment_issue", "Payment issue"),

        ("inventory_issue", "Inventory issue"),

        ("delivery_issue", "Delivery issue"),

        ("suspicious_order", "Suspicious order"),

        ("other", "Other"),

    ]

    cancellation_reason = models.CharField(
        max_length=40,
        choices=CANCELLATION_REASONS,
        blank=True,
        default="",
        verbose_name="Cancellation reason",
    )

    cancellation_note = models.TextField(
        blank=True,
        default="",
        verbose_name="Cancellation explanation",
    )

    cancelled_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="Cancelled at",
    )

    cancelled_by = models.CharField(
        max_length=200,
        blank=True,
        default="",
        editable=False,
        verbose_name="Cancelled by",
    )

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        editable=False,
        related_name="store_orders",
    )

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("confirmed", "Confirmed"),
        ("shipped", "Shipped"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
    ]

    DELIVERY_AREA_CHOICES = [
        ("inside_dhaka", "Inside Dhaka"),
        ("outside_dhaka", "Outside Dhaka"),
    ]

    PAYMENT_METHOD_CHOICES = [
        ("cod", "Cash on Delivery"),
        ("sslcommerz", "SSLCOMMERZ"),
    ]

    PAYMENT_STATUS_CHOICES = [
        ("unpaid", "Unpaid"),
        ("pending", "Payment Pending"),
        ("paid", "Paid"),
        ("failed", "Payment Failed"),
    ]

    customer_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20)
    address = models.TextField()
    delivery_area = models.CharField(
        max_length=20,
        choices=DELIVERY_AREA_CHOICES,
        default="inside_dhaka",
    )
    delivery_fee = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default="cod",
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default="unpaid",
    )
    transaction_id = models.CharField(
        max_length=100,
        blank=True,
        null=True,
    )
    sslcommerz_val_id = models.CharField(
        max_length=100,
        blank=True,
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Order #{self.id} — {self.customer_name}"

    @property
    def total(self):
        items_total = sum(
            (item.line_total for item in self.items.all()),
            Decimal("0.00"),
        )
        return items_total + self.delivery_fee


class OrderItem(models.Model):

    variant = models.ForeignKey(
        "ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="order_items",
    )

    variant_sku = models.CharField(
        max_length=100,
        blank=True,
        default="",
        editable=False,
    )

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    product_name = models.CharField(max_length=200)
    size = models.CharField(max_length=50, blank=True)
    color = models.CharField(max_length=50, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.quantity} × {self.product_name}"

    @property
    def line_total(self):
        return self.price * self.quantity


class CustomerProfile(models.Model):

    """
    Stores additional customer information
    for registered shopping accounts.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )

    email = models.EmailField(
        max_length=254,
        unique=True,
        null=True,
        editable=False,
    )

    name = models.CharField(
        max_length=100,
        blank=True,
    )

    phone = models.CharField(
        max_length=11,
        blank=True,
        validators=[
            RegexValidator(
                regex=r"^01[3-9][0-9]{8}$",
                message=(
                    "Enter a valid 11-digit "
                    "Bangladeshi mobile number."
                ),
            )
        ],
    )

    address = models.TextField(
        max_length=500,
        blank=True,
    )

    delivery_area = models.CharField(
        max_length=20,
        choices=[
            ("inside_dhaka", "Inside Dhaka"),
            ("outside_dhaka", "Outside Dhaka"),
        ],
        default="inside_dhaka",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:

        verbose_name = "Customer Profile"

        verbose_name_plural = "Customer Profiles"

        ordering = ["-created_at"]

    def __str__(self):

        return self.name or self.user.username


# =====================================================
# PHASE 2.1 - PRODUCT VARIANT INVENTORY
# =====================================================

class ProductVariant(models.Model):

    """
    Maintains individual inventory for each
    product size and colour combination.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
    )

    sku = models.CharField(
        max_length=100,
        unique=True,
        blank=True,
        null=True,
        verbose_name="SKU",
        help_text="Unique stock keeping unit.",
    )

    size = models.CharField(
        max_length=50,
        help_text="Example: S, M, L, XL",
    )

    color = models.CharField(
        max_length=100,
        verbose_name="Colour",
        help_text="Example: Red, Black, White",
    )


    image = models.ImageField(
        upload_to="variant_images/",
        blank=True,
        null=True,
        verbose_name="Variant image",
        help_text=(
            "Upload an image matching this colour. "
            "Other sizes of the same colour can reuse it."
        ),
    )

    stock = models.PositiveIntegerField(
        default=0,
        help_text="Available quantity for this variant.",
    )

    low_stock_threshold = models.PositiveIntegerField(
        default=5,
        help_text="Stock level at which an alert is triggered.",
    )

    is_active = models.BooleanField(
        default=True,
        help_text="Controls whether this variant can be sold.",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:

        ordering = [
            "product",
            "color",
            "size",
        ]

        verbose_name = "Product Variant"

        verbose_name_plural = "Product Variants"

        constraints = [

            models.UniqueConstraint(
                models.F("product"),
                models.functions.Lower(
                    models.functions.Trim("size")
                ),
                models.functions.Lower(
                    models.functions.Trim("color")
                ),
                name="unique_product_size_color",
            ),

            models.CheckConstraint(
                condition=models.Q(stock__gte=0),
                name="variant_stock_non_negative",
            ),

            models.CheckConstraint(
                condition=models.Q(
                    low_stock_threshold__gte=0
                ),
                name="variant_threshold_non_negative",
            ),

        ]

    def clean(self):

        super().clean()

        from django.core.exceptions import ValidationError

        self.size = (self.size or "").strip().upper()

        self.color = (self.color or "").strip()

        self.sku = (
            self.sku.strip().upper()
            if self.sku and self.sku.strip()
            else None
        )

        errors = {}

        if not self.size:
            errors["size"] = "Size is required."

        if not self.color:
            errors["color"] = "Colour is required."

        if errors:
            raise ValidationError(errors)

    def generate_sku(self):

        if not self.pk or not self.product_id:
            raise ValueError(
                "Product and variant IDs are required."
            )

        return (
            f"VGB-{self.product_id:03d}-"
            f"{self.pk:03d}"
        )

    def save(self, *args, **kwargs):

        from django.db import router, transaction

        database = (
            kwargs.get("using")
            or router.db_for_write(
                type(self),
                instance=self,
            )
        )

        kwargs["using"] = database

        with transaction.atomic(using=database):

            if self._state.adding:

                self.sku = None

            else:

                previous = (
                    type(self)
                    .objects
                    .using(database)
                    .select_for_update()
                    .filter(pk=self.pk)
                    .values("sku")
                    .first()
                )

                if previous is not None:
                    self.sku = previous["sku"]

            self.full_clean()

            super().save(*args, **kwargs)

            if not self.sku:

                generated_sku = self.generate_sku()

                (
                    type(self)
                    .objects
                    .using(database)
                    .filter(pk=self.pk)
                    .update(sku=generated_sku)
                )

                self.sku = generated_sku

    @property
    def is_out_of_stock(self):

        return self.stock == 0

    @property
    def is_low_stock(self):

        return (
            self.is_active
            and 0 < self.stock <= self.low_stock_threshold
        )

    @property
    def is_available(self):

        return (
            self.is_active
            and self.product.available
            and self.stock > 0
        )

    @property
    def stock_status(self):

        if not self.is_active:
            return "Inactive"

        if self.stock == 0:
            return "Out of stock"

        if self.is_low_stock:
            return "Low stock"

        return "In stock"

    def __str__(self):

        return (
            f"{self.product.name} - "
            f"{self.size} / {self.color} "
            f"({self.stock} pcs)"
        )


# ====================================================
# PHASE 2.9.1 - INVENTORY RESTORATION HISTORY
# ====================================================

class Restock(models.Model):

    item = models.OneToOneField(
        OrderItem,
        on_delete=models.PROTECT,
        verbose_name="Order item",
    )

    reason = models.CharField(
        max_length=200,
        verbose_name="Restoration reason",
    )

    issue = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Reconciliation issue",
    )

    sku = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Restored SKU",
    )

    actor = models.CharField(
        max_length=200,
        verbose_name="Initiated by",
    )

    note = models.TextField(
        blank=True,
        verbose_name="Administrator notes",
    )

    created = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Created at",
    )

    completed = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Restored at",
    )

    class Meta:

        ordering = ["-created"]

        verbose_name = "Inventory Restoration"

        verbose_name_plural = (
            "Inventory Restorations"
        )

    @property
    def requires_review(self):

        return self.completed is None

    def __str__(self):

        return (
            f"Order #{self.item.order_id} - "
            f"{self.item.product_name}"
        )


# =====================================================
# PHASE 6.5.1 - PRODUCT REVIEW SYSTEM
# =====================================================

from django.core.exceptions import ValidationError

from django.core.validators import (
    MinLengthValidator,
    MaxLengthValidator,
    MinValueValidator,
    MaxValueValidator,
)

from django.db.models import Q


class ProductReviewQuerySet(models.QuerySet):

    def approved(self):
        return self.filter(status="approved")

    def pending(self):
        return self.filter(status="pending")

    def rejected(self):
        return self.filter(status="rejected")

    def for_product(self, product):
        return self.filter(product=product)

    def for_customer(self, customer):
        return self.filter(customer=customer)


class ProductReview(models.Model):

    class Status(models.TextChoices):

        PENDING = "pending", "Pending"

        APPROVED = "approved", "Approved"

        REJECTED = "rejected", "Rejected"


    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="product_reviews",
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="reviews",
    )

    rating = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(1),
            MaxValueValidator(5),
        ],
        help_text="Choose a rating between 1 and 5.",
    )

    title = models.CharField(
        max_length=150,
        blank=True,
        default="",
        help_text="Optional review heading.",
    )

    comment = models.TextField(
        max_length=2000,
        validators=[
            MinLengthValidator(10),
            MaxLengthValidator(2000),
        ],
        help_text="Write between 10 and 2000 characters.",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderated_product_reviews",
    )

    moderated_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    rejection_reason = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="Internal moderation explanation.",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    objects = ProductReviewQuerySet.as_manager()


    class Meta:

        ordering = [
            "-created_at",
            "-pk",
        ]

        verbose_name = "Product review"

        verbose_name_plural = "Product reviews"

        constraints = [

            models.UniqueConstraint(
                fields=["customer", "product"],
                name="vgb_unique_customer_review",
            ),

            models.CheckConstraint(
                condition=(
                    Q(rating__gte=1)
                    & Q(rating__lte=5)
                ),
                name="vgb_review_rating_1_to_5",
            ),

            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "pending",
                        "approved",
                        "rejected",
                    ]
                ),
                name="vgb_review_valid_status",
            ),

        ]

        indexes = [

            models.Index(
                fields=[
                    "product",
                    "status",
                    "-created_at",
                ],
                name="vgb_review_product_status",
            ),

            models.Index(
                fields=[
                    "status",
                    "-created_at",
                ],
                name="vgb_review_moderation",
            ),

        ]


    def clean(self):

        super().clean()

        self.title = (self.title or "").strip()

        self.comment = (self.comment or "").strip()

        self.rejection_reason = (
            self.rejection_reason or ""
        ).strip()

        errors = {}

        if len(self.comment) < 10:

            errors["comment"] = (
                "Please write at least 10 characters."
            )

        if (
            self.moderated_by_id
            and self.customer_id
            and self.moderated_by_id == self.customer_id
        ):

            errors["moderated_by"] = (
                "A customer cannot moderate their own review."
            )

        if errors:
            raise ValidationError(errors)


    @property
    def is_approved(self):
        return self.status == self.Status.APPROVED


    @property
    def is_pending(self):
        return self.status == self.Status.PENDING


    @property
    def is_rejected(self):
        return self.status == self.Status.REJECTED


    def __str__(self):

        return (
            f"{self.product.name} - "
            f"{self.rating}/5 - "
            f"{self.get_status_display()}"
        )

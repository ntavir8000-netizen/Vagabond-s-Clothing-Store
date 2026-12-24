from django import forms

from django.contrib import admin, messages

from django.core.exceptions import PermissionDenied

from django.db import transaction

from django.utils import timezone

from django.utils.html import format_html

from django.utils.text import Truncator

from .models import ProductReview


class ReviewModerationForm(forms.ModelForm):

    class Meta:

        model = ProductReview

        fields = [
            "status",
            "rejection_reason",
        ]

        widgets = {

            "rejection_reason": forms.Textarea(

                attrs={

                    "rows": 4,

                    "maxlength": 500,

                    "placeholder": (
                        "Internal reason for rejecting this review"
                    ),

                }

            ),

        }


    def clean(self):

        cleaned = super().clean()

        status = cleaned.get("status")

        reason = (
            cleaned.get("rejection_reason") or ""
        ).strip()

        if status == ProductReview.Status.REJECTED:

            if not reason:

                self.add_error(

                    "rejection_reason",

                    "Please provide a rejection reason.",

                )

        else:

            reason = ""

        cleaned["rejection_reason"] = reason

        return cleaned


@admin.register(ProductReview)
class ProductReviewAdmin(admin.ModelAdmin):

    form = ReviewModerationForm

    list_display = [

        "review_number",

        "product_label",

        "customer_label",

        "rating_display",

        "review_preview",

        "status_display",

        "created_at",

        "moderated_by",

    ]

    list_display_links = [

        "review_number",

        "product_label",

    ]

    list_filter = [

        "status",

        "rating",

        "created_at",

        "moderated_at",

    ]

    search_fields = [

        "product__name",

        "customer__username",

        "customer__email",

        "title",

        "comment",

    ]

    search_help_text = (
        "Search by product, customer, review title or comment."
    )

    ordering = [

        "-created_at",

        "-pk",

    ]

    list_per_page = 25

    date_hierarchy = "created_at"

    list_select_related = [

        "product",

        "customer",

        "moderated_by",

    ]

    readonly_fields = [

        "product",

        "customer",

        "rating_display",

        "title",

        "comment",

        "created_at",

        "updated_at",

        "moderated_by",

        "moderated_at",

    ]

    fieldsets = (

        (

            "Customer review",

            {

                "fields": (

                    "product",

                    "customer",

                    "rating_display",

                    "title",

                    "comment",

                    "created_at",

                ),

                "description": (

                    "Original customer feedback is read-only."

                ),

            },

        ),

        (

            "Review moderation",

            {

                "fields": (

                    "status",

                    "rejection_reason",

                ),

                "description": (

                    "Approve, reject or return the review "
                    "to pending moderation."

                ),

            },

        ),

        (

            "Moderation history",

            {

                "fields": (

                    "moderated_by",

                    "moderated_at",

                    "updated_at",

                ),

            },

        ),

    )

    actions = [

        "approve_reviews",

        "reject_reviews",

        "return_to_pending",

    ]


    def has_add_permission(self, request):

        return False


    def has_change_permission(
        self,
        request,
        obj=None,
    ):

        if not super().has_change_permission(
            request,
            obj,
        ):

            return False

        if obj is not None:

            if obj.customer_id == request.user.pk:

                return False

        return True






    @admin.display(
        description="Review",
        ordering="pk",
    )
    def review_number(self, obj):

        return format_html(

            '<strong style="color:#193e30">#{}</strong>',

            obj.pk,

        )


    @admin.display(
        description="Product",
        ordering="product__name",
    )
    def product_label(self, obj):

        return obj.product.name


    @admin.display(
        description="Customer",
        ordering="customer__username",
    )
    def customer_label(self, obj):

        return obj.customer.get_username()


    @admin.display(
        description="Rating",
        ordering="rating",
    )
    def rating_display(self, obj):

        filled = "\u2605" * obj.rating

        empty = "\u2606" * (5 - obj.rating)

        return format_html(

            '<span style="white-space:nowrap;'
            'font-size:18px;letter-spacing:1px;" '
            'aria-label="{} out of 5 stars">'
            '<span style="color:#b88930">{}</span>'
            '<span style="color:#9ba59a">{}</span>'
            '</span>'
            '<small style="display:block;'
            'color:#657568;margin-top:4px;">'
            '{}/5</small>',

            obj.rating,

            filled,

            empty,

            obj.rating,

        )


    @admin.display(description="Customer feedback")
    def review_preview(self, obj):

        heading = obj.title or "Untitled review"

        comment = Truncator(
            obj.comment
        ).chars(85)

        return format_html(

            '<div style="min-width:150px;'
            'max-width:310px;overflow-wrap:anywhere;">'
            '<strong style="display:block;'
            'color:#234735;margin-bottom:6px;">'
            '{}</strong>'
            '<span style="color:#627365;'
            'font-size:12px;line-height:1.6;">'
            '{}</span></div>',

            heading,

            comment,

        )


    @admin.display(
        description="Moderation",
        ordering="status",
    )
    def status_display(self, obj):

        styles = {

            "pending": (

                "#fcf1d8",

                "#875a13",

                "#efdfb8",

            ),

            "approved": (

                "#e8f4e7",

                "#24643c",

                "#d2e7cf",

            ),

            "rejected": (

                "#fceaea",

                "#a03b3e",

                "#f0d1d1",

            ),

        }

        background, colour, border = styles.get(

            obj.status,

            ("#eeeeee", "#444444", "#dddddd"),

        )

        return format_html(

            '<span style="display:inline-flex;'
            'align-items:center;'
            'white-space:nowrap;'
            'padding:7px 12px;'
            'border-radius:30px;'
            'font-size:11px;'
            'font-weight:600;'
            'background:{};'
            'color:{};'
            'border:1px solid {};">'
            '{}</span>',

            background,

            colour,

            border,

            obj.get_status_display(),

        )


    def save_model(
        self,
        request,
        obj,
        form,
        change,
    ):

        if not change:

            raise PermissionDenied

        if not self.has_change_permission(
            request,
            obj,
        ):

            raise PermissionDenied

        if (

            "status" in form.changed_data

            or "rejection_reason" in form.changed_data

        ):

            obj.moderated_by = request.user

            obj.moderated_at = timezone.now()

        if obj.status != ProductReview.Status.REJECTED:

            obj.rejection_reason = ""

        obj.full_clean()

        super().save_model(
            request,
            obj,
            form,
            change,
        )


    def moderate_queryset(
        self,
        request,
        queryset,
        status,
        reason="",
    ):

        if not self.has_change_permission(request):

            raise PermissionDenied

        changed = 0

        skipped = 0

        with transaction.atomic():

            reviews = (

                queryset

                .select_related(None)

                .select_for_update()

                .order_by("pk")

            )

            for review in reviews:

                if not self.has_change_permission(
                    request,
                    review,
                ):

                    skipped += 1

                    continue

                if review.status == status:

                    skipped += 1

                    continue

                review.status = status

                review.moderated_by = request.user

                review.moderated_at = timezone.now()

                review.rejection_reason = (

                    reason

                    if status == ProductReview.Status.REJECTED

                    else ""

                )

                review.full_clean()

                review.save(

                    update_fields=[

                        "status",

                        "moderated_by",

                        "moderated_at",

                        "rejection_reason",

                        "updated_at",

                    ]

                )

                self.log_change(

                    request,

                    review,

                    "Review status changed to "
                    + review.get_status_display(),

                )

                changed += 1

        if changed:

            self.message_user(

                request,

                f"{changed} review(s) successfully updated.",

                level=messages.SUCCESS,

            )

        if skipped:

            self.message_user(

                request,

                f"{skipped} review(s) skipped because "
                "the status was unchanged or "
                "moderation was not permitted.",

                level=messages.WARNING,

            )


    @admin.action(
        description="Approve selected reviews",
        permissions=["change"],
    )
    def approve_reviews(self, request, queryset):

        self.moderate_queryset(

            request,

            queryset,

            ProductReview.Status.APPROVED,

        )


    @admin.action(
        description="Reject selected reviews",
        permissions=["change"],
    )
    def reject_reviews(self, request, queryset):

        self.moderate_queryset(

            request,

            queryset,

            ProductReview.Status.REJECTED,

            reason="Rejected during bulk moderation.",

        )


    @admin.action(
        description="Return selected reviews to pending",
        permissions=["change"],
    )
    def return_to_pending(self, request, queryset):

        self.moderate_queryset(

            request,

            queryset,

            ProductReview.Status.PENDING,

        )

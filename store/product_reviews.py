from urllib.parse import urlencode

from django import forms

from django.contrib.auth.decorators import login_required

from django.db import IntegrityError, transaction

from django.shortcuts import get_object_or_404, redirect

from django.urls import reverse

from django.views.decorators.http import require_POST

from .models import Product, ProductReview


class ProductReviewForm(forms.ModelForm):

    rating = forms.TypedChoiceField(

        choices=[

            (1, "1 star"),

            (2, "2 stars"),

            (3, "3 stars"),

            (4, "4 stars"),

            (5, "5 stars"),

        ],

        coerce=int,

        required=True,

        error_messages={

            "required": "Please select a star rating.",

            "invalid_choice": "Choose a rating from 1 to 5.",

        },

    )

    title = forms.CharField(

        required=False,

        max_length=150,

        strip=True,

    )

    comment = forms.CharField(

        required=True,

        min_length=10,

        max_length=2000,

        strip=True,

        widget=forms.Textarea,

        error_messages={

            "required": "Please write your review.",

            "min_length": (
                "Please write at least 10 characters."
            ),

            "max_length": (
                "Your review cannot exceed 2000 characters."
            ),

        },

    )


    class Meta:

        model = ProductReview

        fields = [

            "rating",

            "title",

            "comment",

        ]


def review_context(request, product, form=None):

    existing = None

    if request.user.is_authenticated:

        existing = (

            ProductReview.objects.filter(

                customer=request.user,

                product=product,

            ).first()

        )

    product_url = reverse(

        "product_detail",

        args=[product.pk],

    )

    login_url = (

        reverse("sign_in")

        + "?"

        + urlencode({

            "next": product_url + "#customer-reviews",

        })

    )

    return {

        "customer_review": existing,

        "product_review_form": (

            form
            if form is not None
            else ProductReviewForm()

        ),

        "review_login_url": login_url,

    }


@require_POST
@login_required(login_url="sign_in")
def submit_product_review(request, product_id):

    product = get_object_or_404(

        Product,

        pk=product_id,

        available=True,

    )

    destination = (

        reverse(

            "product_detail",

            args=[product.pk],

        )

        + "#customer-reviews"

    )

    existing = ProductReview.objects.filter(

        customer=request.user,

        product=product,

    )

    if existing.exists():

        return redirect(destination)

    form = ProductReviewForm(request.POST)

    if not form.is_valid():

        from .views import product_detail

        return product_detail(

            request,

            product_id,

            review_form=form,

        )

    review = form.save(commit=False)

    review.customer = request.user

    review.product = product

    review.status = ProductReview.Status.PENDING

    review.moderated_by = None

    review.moderated_at = None

    review.rejection_reason = ""

    try:

        with transaction.atomic():

            review.full_clean(
                validate_constraints=False
            )

            review.save()

    except IntegrityError:

        if not existing.exists():

            raise

    return redirect(destination)

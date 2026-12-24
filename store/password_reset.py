from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import PasswordResetForm
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import redirect
from django.urls import path, reverse_lazy
from django.utils.crypto import salted_hmac


class CustomerResetForm(PasswordResetForm):

    def get_users(self, email):
        for user in super().get_users(email):
            if not user.is_staff and not user.is_superuser:
                yield user


class CustomerResetView(auth_views.PasswordResetView):

    template_name = "store/password_reset.html"
    email_template_name = "store/password_reset_email.txt"
    form_class = CustomerResetForm
    success_url = reverse_lazy("customer_reset_sent")

    extra_context = {
        "stage": "request",
    }

    def dispatch(self, request, *args, **kwargs):
        if not settings.CUSTOMER_RESET_ENABLED:
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):

        email = form.cleaned_data["email"].strip().lower()

        key = salted_hmac(
            "customer-password-reset",
            email,
        ).hexdigest()

        if not cache.add(
            "password-reset-" + key,
            True,
            timeout=60,
        ):
            return redirect("customer_reset_sent")

        return super().form_valid(form)


class CustomerResetDoneView(
    auth_views.PasswordResetDoneView
):

    template_name = "store/password_reset.html"

    extra_context = {
        "stage": "sent",
    }


class CustomerResetConfirmView(
    auth_views.PasswordResetConfirmView
):

    template_name = "store/password_reset.html"

    success_url = reverse_lazy(
        "customer_reset_complete"
    )

    extra_context = {
        "stage": "confirm",
    }

    def get_user(self, uidb64):
        user = super().get_user(uidb64)

        if user and (
            user.is_staff or
            user.is_superuser or
            not user.is_active
        ):
            return None

        return user


class CustomerResetCompleteView(
    auth_views.PasswordResetCompleteView
):

    template_name = "store/password_reset.html"

    extra_context = {
        "stage": "complete",
    }


reset_patterns = []

if settings.CUSTOMER_RESET_ENABLED:

    reset_patterns = [

        path(
            "forgot-password/",
            CustomerResetView.as_view(),
            name="customer_reset",
        ),

        path(
            "forgot-password/sent/",
            CustomerResetDoneView.as_view(),
            name="customer_reset_sent",
        ),

        path(
            "reset/<uidb64>/<token>/",
            CustomerResetConfirmView.as_view(),
            name="customer_reset_confirm",
        ),

        path(
            "reset/complete/",
            CustomerResetCompleteView.as_view(),
            name="customer_reset_complete",
        ),

    ]

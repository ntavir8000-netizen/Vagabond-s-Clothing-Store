from django import forms

from django.contrib.auth import (
    get_user_model,
    login,
    logout,
)

from django.contrib.auth.decorators import login_required

from django.contrib.auth.forms import (
    AuthenticationForm,
    UserCreationForm,
)

from django.db import IntegrityError, transaction

from django.shortcuts import redirect, render

from django.urls import path

from django.views.decorators.cache import never_cache

from django.views.decorators.http import require_POST

from .models import CustomerProfile


class Signup(UserCreationForm):

    email = forms.EmailField(
        max_length=254,
        required=True,
        label="Email address",
        widget=forms.EmailInput(
            attrs={
                "placeholder": "Enter your email address",
                "autocomplete": "email",
            }
        ),
    )

    password1 = forms.CharField(
        label="Password",
        min_length=8,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Create a password",
                "autocomplete": "new-password",
            }
        ),
    )

    password2 = forms.CharField(
        label="Confirm password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Confirm your password",
                "autocomplete": "new-password",
            }
        ),
    )

    class Meta:

        model = get_user_model()

        fields = [
            "username",
            "email",
        ]

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.fields["username"].widget.attrs.update(
            {
                "placeholder": "Choose a username",
                "autocomplete": "username",
            }
        )

    def clean_email(self):

        email = self.cleaned_data["email"].strip().lower()

        if get_user_model().objects.filter(
            email__iexact=email
        ).exists():

            raise forms.ValidationError(
                "This email address is already registered."
            )

        return email


class CustomerLoginForm(AuthenticationForm):

    username = forms.CharField(
        label="Username",
        widget=forms.TextInput(
            attrs={
                "placeholder": "Enter your username",
                "autocomplete": "username",
            }
        ),
    )

    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Enter your password",
                "autocomplete": "current-password",
            }
        ),
    )


@never_cache
def enter(request, register=False):

    if request.user.is_authenticated:

        return redirect("account")

    data = (
        request.POST
        if request.method == "POST"
        else None
    )

    if register:

        form = Signup(data)

    else:

        form = CustomerLoginForm(
            request,
            data=data,
        )

    if form.is_valid():

        if register:

            try:

                with transaction.atomic():

                    user = form.save(commit=False)

                    user.email = form.cleaned_data["email"]

                    user.save()

                    CustomerProfile.objects.create(
                        user=user,
                        email=user.email,
                    )

            except IntegrityError:

                form.add_error(
                    None,
                    "Could not register. Please check "
                    "your username and email address.",
                )

            else:

                login(request, user)

                return redirect("account")

        else:

            user = form.get_user()

            login(request, user)

            return redirect("account")

    context = {
        "form": form,
        "register": register,
        "title": (
            "Create account"
            if register
            else "Sign in"
        ),
    }

    return render(
        request,
        "store/account.html",
        context,
    )


@never_cache
@login_required(login_url="sign_in")
def account(request):

    context = {
        "title": "My account",
        "member": request.user,
    }

    return render(
        request,
        "store/account.html",
        context,
    )


@require_POST
def leave(request):

    logout(request)

    return redirect("home")


urlpatterns = [

    path(
        "",
        account,
        name="account",
    ),

    path(
        "register/",
        enter,
        {"register": True},
        name="register",
    ),

    path(
        "login/",
        enter,
        name="sign_in",
    ),

    path(
        "logout/",
        leave,
        name="sign_out",
    ),

]
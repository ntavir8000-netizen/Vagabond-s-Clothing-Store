from .history import orders
from .dashboard import dashboard
from django import forms

from django.contrib import messages

from django.contrib.auth import (
    get_user_model,
    login,
    logout,
    update_session_auth_hash,
)

from django.contrib.auth.decorators import login_required

from django.contrib.auth.forms import (
    AuthenticationForm,
    UserCreationForm,
    PasswordChangeForm,
)

from django.db import IntegrityError, transaction

from django.shortcuts import redirect, render

from django.urls import path

from django.views.decorators.cache import never_cache

from django.views.decorators.http import require_POST

from .models import CustomerProfile


# ==========================================
# CUSTOMER REGISTRATION FORM
# ==========================================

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


# ==========================================
# CUSTOMER LOGIN FORM
# ==========================================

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


# ==========================================
# CUSTOMER PROFILE FORM
# ==========================================

class ProfileForm(forms.ModelForm):

    class Meta:

        model = CustomerProfile

        fields = [
            "name",
            "phone",
            "address",
            "delivery_area",
        ]

        labels = {
            "name": "Full name",
            "phone": "Mobile number",
            "address": "Delivery address",
            "delivery_area": "Delivery area",
        }

        widgets = {

            "name": forms.TextInput(
                attrs={
                    "placeholder": "Enter your full name",
                    "autocomplete": "name",
                }
            ),

            "phone": forms.TextInput(
                attrs={
                    "placeholder": "01XXXXXXXXX",
                    "autocomplete": "tel",
                    "inputmode": "numeric",
                    "maxlength": "11",
                }
            ),

            "address": forms.Textarea(
                attrs={
                    "placeholder": (
                        "House number, road, area, "
                        "district and postal code"
                    ),
                    "rows": 4,
                    "autocomplete": "street-address",
                }
            ),

            "delivery_area": forms.Select(),

        }

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        for field in self.fields.values():

            field.required = True

    def clean_name(self):

        name = self.cleaned_data["name"].strip()

        if len(name) < 2:

            raise forms.ValidationError(
                "Please enter a valid full name."
            )

        return name

    def clean_address(self):

        address = self.cleaned_data["address"].strip()

        if len(address) < 8:

            raise forms.ValidationError(
                "Please enter a more detailed delivery address."
            )

        return address


# ==========================================
# CUSTOMER PASSWORD CHANGE FORM
# ==========================================

class CustomerPasswordChangeForm(PasswordChangeForm):

    def __init__(self, user, *args, **kwargs):

        super().__init__(user, *args, **kwargs)

        self.fields["old_password"].label = (
            "Current password"
        )

        self.fields["new_password1"].label = (
            "New password"
        )

        self.fields["new_password2"].label = (
            "Confirm new password"
        )

        self.fields["old_password"].widget.attrs.update(
            {
                "placeholder": "Enter current password",
                "autocomplete": "current-password",
            }
        )

        self.fields["new_password1"].widget.attrs.update(
            {
                "placeholder": "Enter new password",
                "autocomplete": "new-password",
            }
        )

        self.fields["new_password2"].widget.attrs.update(
            {
                "placeholder": "Confirm new password",
                "autocomplete": "new-password",
            }
        )

    def clean_new_password1(self):

        password = self.cleaned_data.get("new_password1")

        if password and len(password) < 8:

            raise forms.ValidationError(
                "Password must contain at least 8 characters."
            )

        if password and self.user.check_password(password):

            raise forms.ValidationError(
                "Your new password must be different "
                "from your current password."
            )

        return password


# ==========================================
# CUSTOMER REGISTRATION AND LOGIN
# ==========================================

@never_cache
def enter(request, register=False):

    if request.user.is_authenticated:

        return redirect("dashboard")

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

                return redirect("dashboard")

        else:

            user = form.get_user()

            login(request, user)

            return redirect("dashboard")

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


# ==========================================
# CUSTOMER PROFILE MANAGEMENT
# ==========================================

@never_cache
@login_required(login_url="sign_in")
def account(request):

    user = request.user

    profile = CustomerProfile.objects.filter(
        user=user
    ).first()

    profile_form = ProfileForm(
        instance=profile
    )

    password_form = CustomerPasswordChangeForm(
        user
    )

    active_section = "profile"

    if request.method == "POST":

        action = request.POST.get("action")

        # Update profile information

        if action == "profile":

            profile_form = ProfileForm(
                request.POST,
                instance=profile,
            )

            if profile_form.is_valid():

                with transaction.atomic():

                    updated_profile = profile_form.save(
                        commit=False
                    )

                    updated_profile.user = user

                    updated_profile.save()

                messages.success(
                    request,
                    "Your profile has been updated successfully."
                )

                return redirect("account")

            else:

                messages.error(
                    request,
                    "Please correct the highlighted information."
                )

        # Change account password

        elif action == "password":

            active_section = "password"

            password_form = CustomerPasswordChangeForm(
                user,
                request.POST,
            )

            if password_form.is_valid():

                updated_user = password_form.save()

                update_session_auth_hash(
                    request,
                    updated_user,
                )

                messages.success(
                    request,
                    "Your password has been changed successfully."
                )

                return redirect("account")

            else:

                messages.error(
                    request,
                    "Please check your password information."
                )

    # Read saved information for the profile summary.

    saved_profile = CustomerProfile.objects.filter(
        user=user
    ).first()

    completed_fields = 0

    if saved_profile:

        completed_fields = sum(
            bool(value)
            for value in [
                saved_profile.name,
                saved_profile.phone,
                saved_profile.address,
                saved_profile.delivery_area,
            ]
        )

    profile_completion = int(
        completed_fields / 4 * 100
    )

    context = {

        "member": user,

        "profile": saved_profile,

        "profile_form": profile_form,

        "password_form": password_form,

        "active_section": active_section,

        "profile_completion": profile_completion,

    }

    return render(
        request,
        "store/profile.html",
        context,
    )


# ==========================================
# CUSTOMER LOGOUT
# ==========================================

@require_POST
def leave(request):

    logout(request)

    return redirect("home")


# ==========================================
# CUSTOMER ACCOUNT URLS
# ==========================================

urlpatterns = [

    path(
        "orders/",
        orders,
        name="my_orders",
    ),

    path(
        "orders/<int:pk>/",
        orders,
        name="order_detail",
    ),


    path(
        "dashboard/",
        dashboard,
        name="dashboard",
    ),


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

# Customer password recovery
from .password_reset import reset_patterns

urlpatterns += reset_patterns

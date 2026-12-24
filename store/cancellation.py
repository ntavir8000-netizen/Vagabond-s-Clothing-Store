from django import forms

from .models import Order


class OrderCancellationForm(forms.ModelForm):

    class Meta:

        model = Order

        fields = "__all__"

        widgets = {

            "cancellation_reason": forms.Select(
                attrs={
                    "style": (
                        "width:100%;"
                        "max-width:480px;"
                        "height:auto;"
                        "padding:11px;"
                        "border-radius:8px;"
                    ),
                }
            ),

            "cancellation_note": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": (
                        "Enter additional details "
                        "about this cancellation..."
                    ),
                    "style": (
                        "width:100%;"
                        "max-width:550px;"
                        "padding:13px;"
                        "border-radius:8px;"
                        "box-sizing:border-box;"
                    ),
                }
            ),

        }

        help_texts = {

            "cancellation_reason": (
                "Required when cancelling an order."
            ),

            "cancellation_note": (
                "Mandatory when Other is selected."
            ),

        }

    def clean(self):

        cleaned = super().clean()

        new_status = cleaned.get("status")

        previous_status = (
            self.instance.status
            if self.instance.pk
            else None
        )

        reason = cleaned.get(
            "cancellation_reason",
            "",
        )

        note = (
            cleaned.get("cancellation_note", "")
            or ""
        ).strip()

        if previous_status == "cancelled":
            return cleaned

        if new_status == "cancelled":

            if not self.instance.pk:

                self.add_error(
                    "status",
                    "An order cannot be created "
                    "directly as cancelled.",
                )

            if not reason:

                self.add_error(
                    "cancellation_reason",
                    "Please select a cancellation reason.",
                )

            if reason == "other" and len(note) < 10:

                self.add_error(
                    "cancellation_note",
                    "Please provide an explanation "
                    "of at least 10 characters.",
                )

        elif new_status:

            cleaned["cancellation_reason"] = ""
            cleaned["cancellation_note"] = ""

        return cleaned

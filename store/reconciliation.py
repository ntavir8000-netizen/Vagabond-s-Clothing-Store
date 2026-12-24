from django import forms

from .models import (
    Restock,
    ProductVariant,
)


class VariantChoiceField(forms.ModelChoiceField):

    def label_from_instance(self, obj):

        status = (
            "Active"
            if obj.is_active
            else "Inactive"
        )

        return (
            f"{obj.sku} | "
            f"{obj.size} / {obj.color} | "
            f"Stock: {obj.stock} | "
            f"{status}"
        )


class ReconciliationForm(forms.ModelForm):

    target_variant = VariantChoiceField(

        queryset=ProductVariant.objects.none(),

        label="Restore inventory to",

        empty_label="Select the correct variant",

        required=True,

        help_text=(
            "Only variants belonging to the original "
            "product are available."
        ),

        widget=forms.Select(
            attrs={
                "style": (
                    "width:100%;"
                    "max-width:600px;"
                    "padding:12px;"
                    "height:auto;"
                    "border-radius:8px;"
                )
            }
        ),
    )

    explanation = forms.CharField(

        label="Reconciliation explanation",

        required=True,

        min_length=10,

        max_length=2000,

        help_text=(
            "Explain why this variant is receiving "
            "the returned inventory."
        ),

        widget=forms.Textarea(
            attrs={
                "rows": 5,
                "placeholder": (
                    "Enter the reason for selecting "
                    "this variant..."
                ),
                "style": (
                    "width:100%;"
                    "max-width:600px;"
                    "padding:14px;"
                    "border-radius:9px;"
                    "box-sizing:border-box;"
                ),
            }
        ),
    )

    confirmation = forms.BooleanField(

        required=True,

        label=(
            "I have verified the original order "
            "and selected the correct inventory variant."
        ),
    )

    class Meta:

        model = Restock

        fields = []

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        if not self.instance.pk:
            return

        if "target_variant" not in self.fields:
            return

        product_id = self.instance.item.product_id

        self.fields["target_variant"].queryset = (
            ProductVariant.objects
            .filter(product_id=product_id)
            .order_by("color", "size")
        )

    def clean(self):

        cleaned = super().clean()

        entry = self.instance

        if entry.pk and entry.completed:

            raise forms.ValidationError(
                "This inventory has already been restored."
            )

        if entry.pk and not entry.item.product_id:

            raise forms.ValidationError(
                "The original product is missing."
            )

        if (
            entry.pk
            and entry.item.order.status != "cancelled"
        ):

            raise forms.ValidationError(
                "The associated order is not cancelled."
            )

        target = cleaned.get("target_variant")

        if (
            target
            and target.product_id
            != entry.item.product_id
        ):

            raise forms.ValidationError(
                "Incorrect product variant."
            )

        return cleaned

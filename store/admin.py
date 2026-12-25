from django.contrib import admin
from django.db import router, transaction
from django.db.models import F, Sum

from .models import Order, OrderItem, Product


# =====================================================
# PHASE 2.2 - PRODUCT VARIANT MANAGEMENT
# =====================================================

from django import forms
from django.forms.models import BaseInlineFormSet
from django.db.models import Q
from django.utils.html import format_html

from .models import ProductVariant


class ProductVariantForm(forms.ModelForm):

    class Meta:

        model = ProductVariant

        fields = (
            "size",
            "color",
            "image",
            "stock",
            "low_stock_threshold",
            "is_active",
        )

        widgets = {

            "size": forms.TextInput(
                attrs={
                    "placeholder": "M",
                    "style": "width:80px;",
                }
            ),

            "color": forms.TextInput(
                attrs={
                    "placeholder": "Black",
                    "style": "width:130px;",
                }
            ),

            "stock": forms.NumberInput(
                attrs={
                    "min": 0,
                    "style": "width:80px;",
                }
            ),

            "low_stock_threshold": forms.NumberInput(
                attrs={
                    "min": 0,
                    "style": "width:80px;",
                }
            ),

        }

        labels = {
            "color": "Colour",
            "low_stock_threshold": "Alert at",
            "is_active": "Active",
        }

        help_texts = {
            "size": "",
            "color": "",
            "stock": "",
            "low_stock_threshold": "",
            "is_active": "",
        }

    def clean_size(self):

        size = self.cleaned_data.get("size", "")

        return size.strip().upper()

    def clean_color(self):

        color = self.cleaned_data.get("color", "")

        return color.strip()


class ProductVariantInlineFormSet(BaseInlineFormSet):

    def clean(self):

        super().clean()

        if any(self.errors):
            return

        combinations = set()

        for form in self.forms:

            if not hasattr(form, "cleaned_data"):
                continue

            data = form.cleaned_data

            if not data or data.get("DELETE"):
                continue

            size = data.get("size", "").strip()

            color = data.get("color", "").strip()

            if not size or not color:
                continue

            combination = (
                size.casefold(),
                color.casefold(),
            )

            if combination in combinations:

                raise forms.ValidationError(
                    f"Duplicate variant detected: "
                    f"{size} / {color}. "
                    "Each size and colour combination "
                    "must be unique."
                )

            combinations.add(combination)

            if self.instance.pk:

                existing = ProductVariant.objects.filter(
                    product=self.instance,
                    size__iexact=size,
                    color__iexact=color,
                )

                if form.instance.pk:

                    existing = existing.exclude(
                        pk=form.instance.pk
                    )

                if existing.exists():

                    raise forms.ValidationError(
                        f"The variant {size} / {color} "
                        "already exists for this product. "
                        "Please edit the existing variant."
                    )


class ProductVariantInline(admin.TabularInline):

    model = ProductVariant

    form = ProductVariantForm

    formset = ProductVariantInlineFormSet

    extra = 0

    can_delete = False

    show_change_link = False

    verbose_name = "Product Variant"

    verbose_name_plural = "Product Variants"

    fields = (
        "sku_display",
        "size",
        "color",
        "image_preview",
        "image",
        "stock",
        "low_stock_threshold",
        "is_active",
        "inventory_status",
    )

    readonly_fields = (
        "sku_display",
        "image_preview",
        "inventory_status",
    )

    @admin.display(description="Status")
    def inventory_status(self, obj):

        if not obj or not obj.pk:

            return format_html(
                '<span style="color:#888;">{}</span>',
                "New variant",
            )

        if not obj.is_active:

            background = "#e5e7eb"
            foreground = "#4b5563"
            label = "Inactive"

        elif obj.stock == 0:

            background = "#fee2e2"
            foreground = "#b91c1c"
            label = "Out of stock"

        elif obj.stock <= obj.low_stock_threshold:

            background = "#fef3c7"
            foreground = "#92400e"
            label = "Low stock"

        else:

            background = "#dcfce7"
            foreground = "#166534"
            label = "In stock"

        return format_html(
            '<span style="'
            'display:inline-block;'
            'padding:6px 11px;'
            'border-radius:20px;'
            'background:{};'
            'color:{};'
            'font-size:12px;'
            'font-weight:600;'
            'white-space:nowrap;'
            '">{}'
            '</span>',
            background,
            foreground,
            label,
        )


    @admin.display(description="SKU")
    def sku_display(self, obj):

        if not obj or not obj.pk or not obj.sku:

            return format_html(
                '<span style="'
                'color:#777;'
                'font-size:11px;'
                'white-space:nowrap;'
                '">{}</span>',
                "Auto-generated",
            )

        return format_html(
            '<span style="'
            'display:inline-block;'
            'background:#e8f1f7;'
            'color:#24536a;'
            'padding:6px 9px;'
            'border-radius:6px;'
            'font-family:monospace;'
            'font-size:12px;'
            'font-weight:600;'
            'white-space:nowrap;'
            '">{}</span>',
            obj.sku,
        )


    @admin.display(description="Preview")
    def image_preview(self, obj):

        if obj and obj.image:

            return format_html(
                '<a href="{}" target="_blank" '
                'rel="noopener noreferrer">'
                '<img src="{}" '
                'alt="Variant preview" '
                'style="width:65px;height:75px;'
                'object-fit:contain;'
                'background:#f5f4ee;'
                'border:1px solid #e1e6dc;'
                'border-radius:9px;'
                'padding:4px;">'
                '</a>',
                obj.image.url,
                obj.image.url,
            )

        return format_html(
            '<div style="'
            'width:65px;height:75px;'
            'background:#f3f5ef;'
            'border:1px dashed #cbd8cc;'
            'border-radius:9px;'
            'display:flex;'
            'align-items:center;'
            'justify-content:center;'
            'font-size:11px;'
            'color:#778479;'
            'text-align:center;">'
            '{}</div>',
            "No image",
        )



@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "category",
        "price",
        "stock_display",
        "variant_count",
        "available",
    )

    list_filter = (
        "category",
        "available",
    )

    search_fields = (
        "name",
        "variants__sku",
    )

    search_help_text = (
        "Search by product name or variant SKU."
    )

    inlines = [
        ProductVariantInline,
    ]

    def get_queryset(self, request):

        from django.db.models import Count

        queryset = super().get_queryset(request)

        return queryset.annotate(

            total_variants=Count(
                "variants",
                distinct=True,
            ),

            total_variant_stock=Sum(
                "variants__stock",
                filter=Q(
                    variants__is_active=True
                ),
                default=0,
            ),

        )

    @admin.display(
        description="Variants",
        ordering="total_variants",
    )
    def variant_count(self, obj):

        if obj.total_variants == 0:

            return format_html(
                '<span style="color:#888;">{}</span>',
                "Not configured",
            )

        return format_html(
            '<span style="'
            'font-weight:600;'
            'white-space:nowrap;'
            '">{}</span>',
            obj.total_variants,
        )

    @admin.display(
        description="Active variant stock",
        ordering="total_variant_stock",
    )
    def variant_stock(self, obj):

        if obj.total_variants == 0:
            return "-"

        quantity = obj.total_variant_stock or 0

        if quantity == 0:
            color = "#dc2626"
        else:
            color = "#16803c"

        return format_html(
            '<span style="'
            'color:{};'
            'font-size:13px;'
            'font-weight:600;'
            'white-space:nowrap;'
            '">{} pcs</span>',
            color,
            quantity,
        )


    def get_readonly_fields(self, request, obj=None):

        readonly = list(
            super().get_readonly_fields(request, obj)
        )

        if obj and obj.variants.exists():

            readonly.extend([
                "stock",
                "sizes",
                "colors",
                "inventory_overview",
            ])

        return tuple(dict.fromkeys(readonly))

    def get_object(
        self,
        request,
        object_id,
        from_field=None,
    ):

        obj = super().get_object(
            request,
            object_id,
            from_field,
        )

        if obj is not None and request.method == "POST":

            database = router.db_for_write(
                Product,
                instance=obj,
            )

            obj = (
                Product.objects
                .using(database)
                .select_for_update()
                .filter(pk=obj.pk)
                .first()
            )

        return obj

    def get_form(self, request, obj=None, **kwargs):

        from .inventory import calculate_variant_inventory

        base_form = super().get_form(
            request,
            obj,
            **kwargs,
        )

        class InventoryProductForm(base_form):

            def clean(self):

                cleaned_data = super().clean()

                if not self.instance.pk:
                    return cleaned_data

                inventory = calculate_variant_inventory(
                    self.instance
                )

                if inventory is None:
                    return cleaned_data

                if self.instance.stock != inventory["stock"]:

                    raise forms.ValidationError(
                        "Product stock and variant stock differ. "
                        "Inventory reconciliation is required "
                        "before saving this product."
                    )

                return cleaned_data

        return InventoryProductForm

    def save_related(
        self,
        request,
        form,
        formsets,
        change,
    ):

        from .inventory import synchronize_product_inventory

        variants_changed = any(
            formset.model is ProductVariant
            and formset.has_changed()
            for formset in formsets
        )

        super().save_related(
            request,
            form,
            formsets,
            change,
        )

        if variants_changed:

            product = form.instance

            inventory = synchronize_product_inventory(
                product
            )

            if inventory is not None:

                self.message_user(
                    request,
                    (
                        "Inventory synchronized successfully. "
                        f"Total stock: {inventory['stock']} pcs."
                    ),
                )


    class Media:
        js = ("store/js/product_inventory_mode.js",)

        css = {
            "all": (
                "store/css/inventory_admin.css",
            )
        }

    def get_fieldsets(self, request, obj=None):

        product_information = (
            "Product Information",
            {
                "fields": (
                    "name",
                    "category",
                    "description",
                    "price",
                    "image",
                    "available",
                ),
            },
        )

        if obj and obj.variants.exists():

            inventory = (
                "Inventory Overview",
                {
                    "fields": (
                        "inventory_overview",
                    ),
                    "classes": (
                        "inventory-overview-section",
                    ),
                },
            )

        else:

            inventory = (
                "Inventory Information",
                {
                    "classes": ("manual-new" if obj is None else "manual-existing",),
                    "fields": (
                        "stock",
                        "sizes",
                        "colors",
                    ),
                    "description": (
                        "These fields are managed manually "
                        "until product variants are added. "
                        "Once variants are configured, "
                        "inventory is calculated automatically."
                    ),
                },
            )

        return (
            product_information,
            inventory,
        )

    @admin.display(
        description="Stock",
        ordering="stock",
    )
    def stock_display(self, obj):

        quantity = obj.stock

        if (
            obj.total_variants
            and obj.stock != obj.total_variant_stock
        ):

            return format_html(
                '<span class="vgb-badge vgb-danger">'
                '{} pcs - Check inventory'
                '</span>',
                quantity,
            )

        if quantity == 0:

            style = "vgb-danger"

        elif quantity <= 5:

            style = "vgb-warning"

        else:

            style = "vgb-success"

        return format_html(
            '<span class="vgb-badge {}">'
            '{} pcs'
            '</span>',
            style,
            quantity,
        )

    @admin.display(description="")
    def inventory_overview(self, obj):

        variants = list(
            obj.variants.filter(
                is_active=True
            ).order_by("pk")
        )

        active_count = len(variants)

        total_stock = sum(
            variant.stock
            for variant in variants
        )

        low_stock = sum(
            1
            for variant in variants
            if variant.is_low_stock
        )

        out_of_stock = sum(
            1
            for variant in variants
            if variant.is_out_of_stock
        )

        inactive_count = obj.variants.filter(
            is_active=False
        ).count()

        sizes = obj.sizes or "None"

        colours = obj.colors or "None"

        warning = ""

        if obj.stock != total_stock:

            warning = format_html(
                '<div class="vgb-inventory-warning">'
                'Inventory mismatch: product stock is {} '
                'but active variant stock is {}. '
                'Reconciliation is required.'
                '</div>',
                obj.stock,
                total_stock,
            )

        return format_html(
            """
            <div class="vgb-inventory">

                {}

                <div class="vgb-inventory-grid">

                    <div class="vgb-card vgb-card-green">
                        <div class="vgb-card-title">
                            Total Stock
                        </div>
                        <div class="vgb-card-value">
                            {}
                        </div>
                        <div class="vgb-card-note">
                            Active variant units
                        </div>
                    </div>

                    <div class="vgb-card vgb-card-blue">
                        <div class="vgb-card-title">
                            Active Variants
                        </div>
                        <div class="vgb-card-value">
                            {}
                        </div>
                        <div class="vgb-card-note">
                            Enabled combinations
                        </div>
                    </div>

                    <div class="vgb-card vgb-card-yellow">
                        <div class="vgb-card-title">
                            Low Stock
                        </div>
                        <div class="vgb-card-value">
                            {}
                        </div>
                        <div class="vgb-card-note">
                            Need restocking
                        </div>
                    </div>

                    <div class="vgb-card vgb-card-red">
                        <div class="vgb-card-title">
                            Out of Stock
                        </div>
                        <div class="vgb-card-value">
                            {}
                        </div>
                        <div class="vgb-card-note">
                            Zero remaining
                        </div>
                    </div>

                </div>

                <div class="vgb-inventory-details">

                    <div>
                        <strong>Sizes</strong>
                        <span>{}</span>
                    </div>

                    <div>
                        <strong>Colours</strong>
                        <span>{}</span>
                    </div>

                    <div>
                        <strong>Inactive variants</strong>
                        <span>{}</span>
                    </div>

                </div>

                <div class="vgb-inventory-footer">
                    Inventory is calculated automatically
                    from active variants after saving.
                </div>

            </div>
            """,
            warning,
            total_stock,
            active_count,
            low_stock,
            out_of_stock,
            sizes,
            colours,
            inactive_count,
        )






class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False

    readonly_fields = (
        "product",
        "product_name",
        "size",
        "color",
        "price",
        "quantity",
    )

    def has_add_permission(self, request, obj=None):
        return False


from .cancellation import OrderCancellationForm


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):

    form = OrderCancellationForm

    list_display = (
        "id",
        "customer_name",
        "phone",
        "delivery_area",
        "delivery_fee",
        "status",
        "created_at",
    )

    list_filter = (
        "status",
        "delivery_area",
        "cancellation_reason",
        "created_at",
    )
    search_fields = ("customer_name", "phone")
    inlines = [OrderItemInline]

    readonly_fields = (
        "transaction_id",
        "sslcommerz_val_id",
        "created_at",
        "cancelled_at",
        "cancelled_by",
    )

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))

        if obj is not None:
            fields.append("payment_method")

            if obj.status == "cancelled":
                fields.extend([
                    "status",
                    "payment_status",
                    "cancellation_reason",
                    "cancellation_note",
                ])
            elif obj.payment_method == "sslcommerz":
                fields.append("payment_status")

        return fields

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)

        if obj is not None and request.method == "POST":
            # Django's admin wraps change-form POST requests in a transaction.
            # Lock before form validation so an old browser tab cannot overwrite
            # a cancellation or payment callback that has already completed.
            database = router.db_for_write(self.model, instance=obj)

            obj = (
                self.get_queryset(request)
                .using(database)
                .select_for_update()
                .filter(pk=obj.pk)
                .first()
            )

        return obj

    def save_model(self, request, obj, form, change):
        database = router.db_for_write(self.model, instance=obj)

        with transaction.atomic(using=database):
            if not change:
                super().save_model(request, obj, form, change)
                return

            saved_order = (
                Order.objects.using(database)
                .select_for_update()
                .get(pk=obj.pk)
            )

            # Preserve payment details recorded by checkout and the gateway.
            obj.payment_method = saved_order.payment_method
            obj.transaction_id = saved_order.transaction_id
            obj.sslcommerz_val_id = saved_order.sslcommerz_val_id

            if saved_order.payment_method == "sslcommerz":
                obj.payment_status = saved_order.payment_status

            # Cancelled orders cannot be reopened or restocked again.
            if saved_order.status == "cancelled":
                obj.status = "cancelled"
                obj.payment_status = saved_order.payment_status

                obj.cancellation_reason = (
                    saved_order.cancellation_reason
                )

                obj.cancellation_note = (
                    saved_order.cancellation_note
                )

                obj.cancelled_at = saved_order.cancelled_at

                obj.cancelled_by = saved_order.cancelled_by

            cancelling = (
                saved_order.status != "cancelled"
                and obj.status == "cancelled"
            )

            if cancelling:

                from django.utils import timezone

                if not obj.cancellation_reason:

                    obj.cancellation_reason = "other"

                    obj.cancellation_note = (
                        "Administrative cancellation "
                        "through an internal operation."
                    )

                obj.cancelled_at = timezone.now()

                obj.cancelled_by = (
                    request.user.get_username()
                )


            if (
                obj.status == "cancelled"
                and obj.payment_method == "sslcommerz"
                and obj.payment_status == "pending"
            ):
                # Existing payment failure/cancel callbacks restore only
                # pending payments. This prevents a second stock restoration.
                obj.payment_status = "failed"

            super().save_model(request, obj, form, change)

            if cancelling:

                from .stock_transactions import (
                    restore_order_inventory,
                )

                restore_order_inventory(
                    obj,
                    using=database,
                    reason=(
                        obj.get_cancellation_reason_display()
                        or "Administrative cancellation"
                    ),
                    actor=request.user.get_username(),
                )


# ====================================================
# PHASE 2.9.1 - INVENTORY RESTORATION HISTORY
# ====================================================

from .models import Restock


class RestorationStatusFilter(
    admin.SimpleListFilter
):

    title = "Restoration status"

    parameter_name = "restoration_status"

    def lookups(self, request, model_admin):

        return (
            ("completed", "Restored"),
            ("pending", "Requires review"),
        )

    def queryset(self, request, queryset):

        if self.value() == "completed":

            return queryset.filter(
                completed__isnull=False
            )

        if self.value() == "pending":

            return queryset.filter(
                completed__isnull=True
            )

        return queryset


from .reconciliation import ReconciliationForm


@admin.register(Restock)
class RestockAdmin(admin.ModelAdmin):

    form = ReconciliationForm


    list_display = (
        "order_number",
        "product_name",
        "variant_details",
        "restored_sku",
        "quantity",
        "restoration_status",
        "actor",
        "created",
    )

    list_filter = (
        RestorationStatusFilter,
        "created",
        "completed",
    )

    search_fields = (
        "item__product_name",
        "item__variant_sku",
        "sku",
        "actor",
        "reason",
    )

    list_per_page = 25

    ordering = ("-created",)

    readonly_fields = (
        "item",
        "order_number",
        "product_name",
        "variant_details",
        "original_sku",
        "restored_sku",
        "quantity",
        "restoration_status",
        "reason",
        "issue",
        "actor",
        "note",
        "created",
        "completed",
    )

    fieldsets = (
        (
            "Original Order Information",
            {
                "fields": (
                    "order_number",
                    "item",
                    "product_name",
                    "variant_details",
                    "original_sku",
                    "quantity",
                ),
            },
        ),
        (
            "Inventory Restoration",
            {
                "fields": (
                    "restoration_status",
                    "restored_sku",
                    "reason",
                    "issue",
                    "actor",
                    "note",
                    "created",
                    "completed",
                ),
            },
        ),
    )

    def get_queryset(self, request):

        return (
            super()
            .get_queryset(request)
            .select_related(
                "item",
                "item__order",
                "item__product",
            )
        )

    def has_add_permission(self, request):

        return False

    def has_delete_permission(
        self,
        request,
        obj=None,
    ):

        return False

    def has_change_permission(
        self,
        request,
        obj=None,
    ):

        if obj is not None and obj.completed:
            return False

        return (
            request.user.is_active
            and request.user.is_staff
            and request.user.has_perm(
                "store.change_restock"
            )
            and request.user.has_perm(
                "store.change_productvariant"
            )
            and request.user.has_perm(
                "store.change_product"
            )
        )

    @admin.display(
        description="Order",
        ordering="item__order_id",
    )
    def order_number(self, obj):

        return f"#{obj.item.order_id}"

    @admin.display(
        description="Product",
        ordering="item__product_name",
    )
    def product_name(self, obj):

        return obj.item.product_name

    @admin.display(description="Variant")
    def variant_details(self, obj):

        values = [
            value
            for value in (
                obj.item.size,
                obj.item.color,
            )
            if value
        ]

        return (
            " / ".join(values)
            if values
            else "Standard"
        )

    @admin.display(description="Original SKU")
    def original_sku(self, obj):

        return (
            obj.item.variant_sku
            or "Not recorded"
        )

    @admin.display(description="Restored SKU")
    def restored_sku(self, obj):

        return obj.sku or "-"

    @admin.display(description="Quantity")
    def quantity(self, obj):

        return format_html(
            '<strong>{}</strong> pcs',
            obj.item.quantity,
        )

    @admin.display(
        description="Status",
        ordering="completed",
    )
    def restoration_status(self, obj):

        if obj.completed:

            return format_html(
                '<span style="'
                'background:#e1f2e5;'
                'color:#20613a;'
                'padding:7px 12px;'
                'border-radius:20px;'
                'font-size:12px;'
                'font-weight:600;'
                'white-space:nowrap;'
                '">{}</span>',
                "Restored",
            )

        return format_html(
            '<span style="'
            'background:#fff0d8;'
            'color:#985510;'
            'padding:7px 12px;'
            'border-radius:20px;'
            'font-size:12px;'
            'font-weight:600;'
            'white-space:nowrap;'
            '">{}</span>',
            "Requires review",
        )


    def get_fieldsets(self, request, obj=None):

        original = super().get_fieldsets(
            request,
            obj,
        )

        if (
            obj
            and obj.completed is None
            and self.has_change_permission(request, obj)
        ):

            return original + (

                (
                    "Manual Inventory Reconciliation",
                    {
                        "description": (
                            "Review the original order "
                            "before confirming restoration. "
                            "The original purchased quantity "
                            "will be credited automatically."
                        ),
                        "fields": (
                            "target_variant",
                            "explanation",
                            "confirmation",
                        ),
                    },
                ),

            )

        return original

    def save_model(
        self,
        request,
        obj,
        form,
        change,
    ):

        from django.core.exceptions import PermissionDenied

        from .stock_transactions import (
            resolve_restock,
        )

        if (
            not change
            or not self.has_change_permission(
                request,
                obj,
            )
        ):

            raise PermissionDenied

        target = form.cleaned_data[
            "target_variant"
        ]

        explanation = form.cleaned_data[
            "explanation"
        ]

        database = router.db_for_write(
            self.model,
            instance=obj,
        )

        resolve_restock(
            entry_id=obj.pk,
            variant_id=target.pk,
            actor=request.user.get_username(),
            explanation=explanation,
            using=database,
        )

        obj.refresh_from_db(using=database)

        self.message_user(
            request,
            (
                f"Successfully restored "
                f"{obj.item.quantity} pieces "
                f"to {obj.sku}."
            ),
        )

    def changeform_view(
        self,
        request,
        object_id=None,
        form_url="",
        extra_context=None,
    ):

        from django.contrib import messages
        from django.shortcuts import redirect

        from .stock_transactions import (
            InventoryUnavailable,
        )

        try:

            return super().changeform_view(
                request,
                object_id,
                form_url,
                extra_context,
            )

        except InventoryUnavailable as exc:

            self.message_user(
                request,
                str(exc),
                level=messages.ERROR,
            )

            return redirect(
                "admin:store_restock_changelist"
            )


# =====================================================
# PHASE 6.5.3 - PRODUCT REVIEW MODERATION
# =====================================================

from . import review_admin

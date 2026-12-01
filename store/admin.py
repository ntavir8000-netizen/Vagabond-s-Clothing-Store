from django.contrib import admin
from django.db import router, transaction
from django.db.models import F, Sum

from .models import Order, OrderItem, Product


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "stock", "available")
    list_filter = ("category", "available")
    search_fields = ("name",)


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


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer_name",
        "phone",
        "delivery_area",
        "delivery_fee",
        "status",
        "created_at",
    )

    list_filter = ("status", "delivery_area", "created_at")
    search_fields = ("customer_name", "phone")
    inlines = [OrderItemInline]

    readonly_fields = (
        "transaction_id",
        "sslcommerz_val_id",
        "created_at",
    )

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))

        if obj is not None:
            fields.append("payment_method")

            if obj.status == "cancelled":
                fields.extend(["status", "payment_status"])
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

            cancelling = (
                saved_order.status != "cancelled"
                and obj.status == "cancelled"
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
                quantities = (
                    OrderItem.objects.using(database)
                    .filter(
                        order_id=obj.pk,
                        product_id__isnull=False,
                    )
                    .values("product_id")
                    .annotate(total_quantity=Sum("quantity"))
                    .order_by("product_id")
                )

                for item in quantities:
                    Product.objects.using(database).filter(
                        pk=item["product_id"]
                    ).update(
                        stock=F("stock") + item["total_quantity"]
                    )
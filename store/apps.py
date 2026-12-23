from django.apps import AppConfig


class StoreConfig(AppConfig):

    default_auto_field = "django.db.models.BigAutoField"

    name = "store"

    def ready(self):

        from django.contrib import admin

        admin.site.index_template = (
            "store/stock_dashboard.html"
        )
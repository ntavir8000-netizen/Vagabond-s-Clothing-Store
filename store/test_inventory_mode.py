from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import Product, ProductVariant


class InventoryModeTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(
            username="inventorytester", email="staff@example.com", password=None))
        self.product = Product.objects.create(name="Example", price=500, stock=4)
        self.change = reverse("admin:store_product_change", args=[self.product.pk])

    def test_new_product(self):
        response = self.client.get(reverse("admin:store_product_add"))
        for text in ("manual-new", "product_inventory_mode.js", 'id="variants-group"', 'id="id_stock"'):
            self.assertContains(response, text)

    def test_existing_manual(self):
        response = self.client.get(self.change)
        self.assertContains(response, "manual-existing")
        self.assertContains(response, 'id="id_stock"')

    def test_existing_variant(self):
        ProductVariant.objects.create(product=self.product, size="M", color="Black", stock=4)
        response = self.client.get(self.change)
        self.assertContains(response, "Inventory Overview")
        self.assertNotContains(response, 'id="id_stock"')

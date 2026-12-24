from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from .models import Product, ProductVariant, Order, OrderItem


class HistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="historycustomer")
        cls.product = Product.objects.create(name="Current shirt", price=700,
                                             sizes="M", colors="Black", stock=5)
        cls.order = Order.objects.create(customer=cls.user, status="delivered")
        cls.item = OrderItem.objects.create(order=cls.order, product=cls.product,
            product_name="Former shirt", quantity=3, price=600, size="M", color="Black")
        cls.url = reverse("dashboard")
        cls.cart_url = reverse("add_to_cart", args=[cls.product.pk])

    def setUp(self):
        self.client.force_login(self.user)

    def page(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode().split('id="shopping-history"')[1]

    def test_guest(self):
        self.assertEqual(Client().get(self.url).status_code, 302)

    def test_private(self):
        self.client.force_login(get_user_model().objects.create_user(username="another"))
        self.assertNotIn("Former shirt", self.page())

    def test_delivered_only(self):
        for state in ("cancelled", "pending", "shipped", "confirmed"):
            Order.objects.filter(pk=self.order.pk).update(status=state)
            self.assertIn("after delivery", self.page())

    def test_prices(self):
        page = self.page()
        for text in ("600.00", "700.00", "Qty 3", "Former shirt", self.cart_url,
                     "csrfmiddlewaretoken", 'name="quantity" value="1"', ">Buy Again<"):
            self.assertIn(text, page)

    def test_cart(self):
        response = self.client.post(self.cart_url, dict(size="M", color="Black", quantity=1))
        self.assertRedirects(response, reverse("cart"), fetch_redirect_response=False)
        self.assertEqual(self.client.session["cart"], [dict(product_id=self.product.pk,
                         size="M", color="Black", quantity=1)])
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    def test_missing(self):
        OrderItem.objects.filter(pk=self.item.pk).update(product=None)
        self.assertIn("Product unavailable", self.page())
        self.assertNotIn(self.cart_url, self.page())

    def test_hidden(self):
        Product.objects.filter(pk=self.product.pk).update(available=False)
        self.assertNotIn(self.cart_url, self.page())

    def test_stock_change(self):
        Product.objects.filter(pk=self.product.pk).update(stock=0)
        self.assertNotIn(self.cart_url, self.page())
        self.client.post(self.cart_url, dict(size="M", color="Black", quantity=1))
        self.assertFalse(self.client.session.get("cart"))

    def test_variant(self):
        variant = ProductVariant.objects.create(product=self.product, size="M", color="Black", stock=4)
        OrderItem.objects.filter(pk=self.item.pk).update(variant=variant, variant_sku=variant.sku)
        self.assertIn(self.cart_url, self.page())
        ProductVariant.objects.filter(pk=variant.pk).update(is_active=False)
        self.assertNotIn(self.cart_url, self.page())

    def test_removed_option(self):
        Product.objects.filter(pk=self.product.pk).update(sizes="XL")
        self.assertNotIn(self.cart_url, self.page())

    def test_pagination(self):
        for i in range(6):
            OrderItem.objects.create(order=self.order, product=self.product,
                                     product_name="Extra", price=500)
        self.assertIn("?history=2", self.page())
        self.assertContains(self.client.get(self.url, {"history":2}), "Former shirt")
        self.assertEqual(self.client.get(self.url, {"history":"bad"}).status_code, 200)

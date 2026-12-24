from django.test import TestCase
from django.urls import reverse
from .store_details import EMAIL, WHATSAPP, POLICY


class StoreInfoTests(TestCase):
    pages = ("contact_us", "about_us", "returns_exchanges")

    def test_links(self):
        for name in (*self.pages, "home"):
            response = self.client.get(reverse(name))
            for target in self.pages:
                self.assertContains(response, 'href="' + reverse(target) + '"')

    def test_contact(self):
        response = self.client.get(reverse("contact_us"))
        self.assertTrue(EMAIL or WHATSAPP)
        if EMAIL:
            self.assertContains(response, "mailto:" + EMAIL)
        if WHATSAPP:
            self.assertContains(response, "https://wa.me/" + WHATSAPP)
        self.assertContains(response, reverse("track_order"))

    def test_policy(self):
        response = self.client.get(reverse("returns_exchanges"))
        self.assertTrue(POLICY)
        for heading, text in POLICY:
            self.assertTrue(text.strip())
            self.assertContains(response, heading)

    def test_navigation(self):
        session = self.client.session
        session["cart"] = [{"quantity": 2, "product_id": 1, "color":"", "size":""}]
        session.save()
        for name in self.pages:
            response = self.client.get(reverse(name))
            self.assertEqual(response.context["storefront_cart_count"], 2)
            self.assertContains(response, 'id="vgb-header"', count=1)
            self.assertContains(response, reverse("style_me"))

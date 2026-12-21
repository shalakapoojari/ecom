from decimal import Decimal
from collections import Counter
import json
import re
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.test import RequestFactory
from django.urls import reverse
from apps.accounts.models import User
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product, ProductVariant
from apps.storefront.models import SearchQuery
from apps.storefront.search import search_products


class StorefrontQueryScalingTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Silk Scarves")
        self.product = self._create_product(1)
        self.user = User.objects.create_user(
            username="query-customer",
            email="query-customer@example.com",
            password="StrongPassword123!",
            role=User.Role.OWNER,
            email_verified=True,
        )
        self.client.force_login(self.user)
        self.cart = Cart.objects.create(user=self.user)
        CartItem.objects.create(cart=self.cart, variant=self.product.variants.first(), quantity=1)

    def _create_product(self, number):
        product = Product.objects.create(
            name=f"Silk Scarf {number}",
            category=self.category,
            base_price=Decimal("900.00"),
        )
        ProductVariant.objects.create(
            product=product,
            sku=f"SCARF-{number:03d}",
            name="Rose",
            price=Decimal("900.00"),
            stock_quantity=5,
        )
        return product

    def _query_count(self, url):
        cache.clear()
        from apps.core.models import SiteSettings

        SiteSettings.get_solo()
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return Counter(tuple(query["sql"].split()[:6]) for query in queries)

    def test_product_variant_json_script_contains_a_list(self):
        response = self.client.get(self.product.get_absolute_url())
        match = re.search(r'<script id="variants-data" type="application/json">(.*?)</script>', response.content.decode())
        self.assertIsNotNone(match)
        self.assertIsInstance(json.loads(match.group(1)), list)

    def test_storefront_and_dashboard_list_query_counts_do_not_grow_with_products(self):
        urls = [
            reverse("storefront:home"),
            reverse("storefront:shop"),
            self.category.get_absolute_url(),
            self.product.get_absolute_url(),
            reverse("cart:detail"),
            reverse("cart:checkout"),
            reverse("dashboard:product_list"),
        ]

        for number in range(2, 6):
            product = self._create_product(number)
            CartItem.objects.create(cart=self.cart, variant=product.variants.first(), quantity=1)
        baseline_queries = {url: self._query_count(url) for url in urls}
        for number in range(6, 10):
            product = self._create_product(number)
            CartItem.objects.create(cart=self.cart, variant=product.variants.first(), quantity=1)
        for url in urls:
            with self.subTest(url=url):
                expanded_queries = self._query_count(url)
                self.assertEqual(
                    expanded_queries,
                    baseline_queries[url],
                    msg=f"baseline={baseline_queries[url]} expanded={expanded_queries}",
                )


class SearchServiceTests(TestCase):
    def test_search_logs_result_count_and_zero_result_queries(self):
        category = Category.objects.create(name="Silk Scarves")
        Product.objects.create(name="Rose Silk Scarf", category=category, base_price=Decimal("900.00"))

        factory = RequestFactory()
        request = factory.get("/shop/?q=rose")
        request.session = type("Session", (), {"session_key": "test-session"})()
        self.assertEqual(search_products("rose", request=request).count(), 1)
        request = factory.get("/shop/?q=not-a-product")
        request.session = type("Session", (), {"session_key": "test-session"})()
        self.assertEqual(search_products("not-a-product", request=request).count(), 0)
        self.assertEqual(
            list(SearchQuery.objects.order_by("query").values_list("query", "result_count")),
            [("not-a-product", 0), ("rose", 1)],
        )

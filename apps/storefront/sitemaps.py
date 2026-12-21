from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from apps.catalog.models import Category, Product


class ProductSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return Product.objects.filter(is_active=True, is_archived=False)

    def lastmod(self, obj):
        return obj.updated_at


class CategorySitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return Category.objects.filter(is_active=True)

    def lastmod(self, obj):
        return obj.updated_at


class StaticPageSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.5
    pages = ("storefront:about", "storefront:contact")

    def items(self):
        return self.pages + tuple(f"policy:{slug}" for slug in ("privacy-policy", "terms", "shipping-policy", "returns-refunds", "grievance-officer"))

    def location(self, item):
        if item.startswith("policy:"):
            return reverse("storefront:content_page", kwargs={"slug": item.split(":", 1)[1]})
        return reverse(item)

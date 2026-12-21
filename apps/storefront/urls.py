from django.contrib.sitemaps.views import sitemap
from django.urls import path
from apps.storefront import views
from apps.storefront.sitemaps import CategorySitemap, ProductSitemap, StaticPageSitemap

app_name = "storefront"

sitemaps = {
    "products": ProductSitemap,
    "categories": CategorySitemap,
    "static": StaticPageSitemap,
}

urlpatterns = [
    path("", views.home, name="home"),
    path("shop/", views.shop, name="shop"),
    path("category/<slug:slug>/", views.category_detail, name="category_detail"),
    path("collection/<slug:slug>/", views.collection_detail, name="collection_detail"),
    path("product/<slug:slug>/", views.product_detail, name="product_detail"),
    path("about/", views.about_us, name="about"),
    path("contact/", views.contact_us, name="contact"),
    path("pages/<slug:slug>/", views.content_page, name="content_page"),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="django.contrib.sitemaps.views.sitemap"),
]

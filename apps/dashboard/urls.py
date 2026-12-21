from django.urls import path
from apps.dashboard import views

app_name = "dashboard"

urlpatterns = [
    path("", views.overview, name="overview"),
    # Products
    path("products/", views.product_list, name="product_list"),
    path("products/new/", views.product_create, name="product_create"),
    path("products/<int:pk>/edit/", views.product_edit, name="product_edit"),
    path("products/<int:pk>/notify/", views.product_notify_subscribers, name="product_notify_subscribers"),
    path("products/<int:pk>/archive/", views.product_archive_toggle, name="product_archive_toggle"),
    path("products/<int:pk>/variants/add/", views.variant_add, name="variant_add"),
    path("variants/<int:pk>/stock/", views.variant_stock_update, name="variant_stock_update"),
    path("variants/<int:pk>/edit/", views.variant_edit, name="variant_edit"),
    path("variants/<int:pk>/archive/", views.variant_archive_toggle, name="variant_archive_toggle"),
    path("coupons/", views.coupon_list, name="coupon_list"),
    path("coupons/new/", views.coupon_edit, name="coupon_create"),
    path("coupons/<int:pk>/edit/", views.coupon_edit, name="coupon_edit"),
    path("coupons/<int:pk>/deactivate/", views.coupon_deactivate, name="coupon_deactivate"),
    path("products/<int:pk>/images/upload/", views.product_images_upload, name="product_images_upload"),
    path("images/<int:pk>/primary/", views.product_image_set_primary, name="product_image_set_primary"),
    path("images/<int:pk>/delete/", views.product_image_delete, name="product_image_delete"),
    # Categories & Collections
    path("categories/", views.category_list, name="category_list"),
    path("categories/new/", views.category_edit, name="category_create"),
    path("categories/<int:pk>/edit/", views.category_edit, name="category_edit"),
    path("collections/", views.collection_list, name="collection_list"),
    path("collections/new/", views.collection_edit, name="collection_create"),
    path("collections/<int:pk>/edit/", views.collection_edit, name="collection_edit"),
    # Dynamic Attributes
    path("attributes/", views.attribute_list, name="attribute_list"),
    path("attributes/new/", views.attribute_edit, name="attribute_create"),
    path("attributes/<int:pk>/edit/", views.attribute_edit, name="attribute_edit"),
    # Orders & Fulfillment
    path("orders/", views.order_list, name="order_list"),
    path("orders/<str:order_number>/", views.order_detail, name="order_detail"),
    path("orders/<str:order_number>/transition/", views.order_transition, name="order_transition"),
    path("orders/<str:order_number>/refund/", views.order_refund, name="order_refund"),
    path("orders/<str:order_number>/cancel/", views.order_cancel, name="order_cancel"),
    path("orders/<str:order_number>/shipment/", views.shipment_create, name="shipment_create"),
    path("shipments/<int:pk>/event/", views.shipment_event_add, name="shipment_event_add"),
    # Homepage & Storefront Config
    path("homepage/", views.homepage_builder, name="homepage_builder"),
    path("instagram-tiles/new/", views.instagram_tile_edit, name="instagram_tile_create"),
    path("instagram-tiles/<int:pk>/edit/", views.instagram_tile_edit, name="instagram_tile_edit"),
    path("banners/new/", views.banner_edit, name="banner_create"),
    path("banners/<int:pk>/edit/", views.banner_edit, name="banner_edit"),
    path("sections/new/", views.section_edit, name="section_create"),
    path("sections/<int:pk>/edit/", views.section_edit, name="section_edit"),
    path("settings/", views.site_settings_edit, name="site_settings"),
    path("pages/", views.page_list, name="page_list"),
    path("inquiries/<int:pk>/resolve/", views.inquiry_resolve, name="inquiry_resolve"),
    path("pages/new/", views.page_edit, name="page_create"),
    path("pages/<int:pk>/edit/", views.page_edit, name="page_edit"),
    path("notifications/", views.notification_list, name="notification_list"),
    path("search-insights/", views.search_insights, name="search_insights"),
    path("notifications/retry/", views.notification_retry_all, name="notification_retry_all"),
    path("notifications/abandoned-carts/", views.notification_send_abandoned_carts, name="notification_send_abandoned_carts"),
]

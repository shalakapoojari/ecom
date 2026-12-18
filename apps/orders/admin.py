from django.contrib import admin
from apps.orders.models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product_name", "variant_name", "sku", "unit_price", "quantity", "line_total")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("order_number", "customer_name", "total_amount", "payment_status", "fulfillment_status", "status", "created_at")
    list_filter = ("payment_status", "fulfillment_status", "status")
    search_fields = ("order_number", "customer_name", "customer_email", "customer_phone")
    inlines = [OrderItemInline]

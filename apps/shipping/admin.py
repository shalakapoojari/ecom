from django.contrib import admin
from apps.shipping.models import Shipment, ShipmentEvent


class ShipmentEventInline(admin.TabularInline):
    model = ShipmentEvent
    extra = 0


@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    list_display = ("order", "courier_name", "tracking_number", "status", "shipped_at", "delivered_at")
    inlines = [ShipmentEventInline]

from django.contrib import admin
from apps.inventory.models import StockMovement


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("variant", "movement_type", "quantity_delta", "balance_after", "reference_id", "created_at")
    list_filter = ("movement_type",)
    readonly_fields = ("variant", "movement_type", "quantity_delta", "balance_after", "reference_type", "reference_id", "note", "created_by", "created_at")

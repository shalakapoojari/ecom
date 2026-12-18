from django.contrib import admin
from apps.catalog.models import (
    AttributeDefinition,
    AttributeOption,
    Category,
    CategoryAttribute,
    Collection,
    Product,
    ProductAttributeValue,
    ProductImage,
    ProductVariant,
)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "display_order", "is_active")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ("name", "display_order", "is_active")
    prepopulated_fields = {"slug": ("name",)}


class AttributeOptionInline(admin.TabularInline):
    model = AttributeOption
    extra = 1


@admin.register(AttributeDefinition)
class AttributeDefinitionAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "data_type", "is_filterable")
    inlines = [AttributeOptionInline]


admin.site.register(CategoryAttribute)
admin.site.register(Product)
admin.site.register(ProductAttributeValue)
admin.site.register(ProductVariant)
admin.site.register(ProductImage)

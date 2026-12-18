from decimal import Decimal
from django.test import TestCase
from apps.catalog.models import (
    AttributeDefinition,
    AttributeOption,
    Category,
    CategoryAttribute,
    Product,
    ProductAttributeValue,
    ProductVariant,
)


class CatalogModelTests(TestCase):
    def test_hierarchical_category_descendants(self):
        parent = Category.objects.create(name="Accessories")
        child = Category.objects.create(name="Clutches", parent=parent)
        grandchild = Category.objects.create(name="Bridal Clutches", parent=child)

        ids = parent.get_descendant_ids()
        self.assertEqual(set(ids), {parent.id, child.id, grandchild.id})

    def test_dynamic_typed_attributes(self):
        cat = Category.objects.create(name="Sarees")
        mat_attr = AttributeDefinition.objects.create(
            name="Material",
            data_type=AttributeDefinition.DataType.SELECT,
        )
        silk_opt = AttributeOption.objects.create(attribute=mat_attr, value="Pure Silk")
        CategoryAttribute.objects.create(category=cat, attribute=mat_attr)

        len_attr = AttributeDefinition.objects.create(
            name="Length",
            data_type=AttributeDefinition.DataType.NUMBER,
            unit="m",
        )
        CategoryAttribute.objects.create(category=cat, attribute=len_attr)

        product = Product.objects.create(
            name="Banarasi Drape",
            category=cat,
            base_price=Decimal("4500.00"),
        )
        pav1 = ProductAttributeValue.objects.create(
            product=product,
            attribute=mat_attr,
            selected_option=silk_opt,
        )
        pav2 = ProductAttributeValue.objects.create(
            product=product,
            attribute=len_attr,
            value_number=Decimal("5.5"),
        )
        self.assertEqual(pav1.display_value, "Pure Silk")
        self.assertEqual(pav2.display_value, "5.5 m")

    def test_variant_stock_and_archiving(self):
        cat = Category.objects.create(name="Jewelry")
        product = Product.objects.create(name="Kundan Earrings", category=cat, base_price=Decimal("1200.00"))
        variant = ProductVariant.objects.create(
            product=product,
            sku="SA-KUN-001",
            name="Gold / Ruby",
            price=Decimal("1200.00"),
            stock_quantity=5,
        )
        self.assertTrue(variant.is_in_stock)
        product.is_archived = True
        product.save()
        self.assertFalse(Product.objects.filter(is_archived=False).exists())

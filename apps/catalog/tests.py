from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from apps.catalog.models import (
    AttributeDefinition,
    AttributeOption,
    Category,
    CategoryAttribute,
    Product,
    ProductImage,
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

    def test_product_image_upload_generates_webp_derivatives(self):
        category = Category.objects.create(name="Scarves")
        product = Product.objects.create(name="Silk Scarf", category=category, base_price=Decimal("900.00"))
        buffer = BytesIO()
        Image.new("RGB", (900, 1200), color="#6B1D2F").save(buffer, format="JPEG")
        image_bytes = buffer.getvalue()

        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            image = ProductImage.objects.create(
                product=product,
                image=SimpleUploadedFile("scarf.jpg", image_bytes, content_type="image/jpeg"),
            )
            image.refresh_from_db()
            self.assertEqual((image.width, image.height), (900, 1200))
            self.assertTrue(image.derivative_400)
            self.assertTrue(image.derivative_800)
            self.assertTrue(image.derivative_1600)
            with image.derivative_400.open("rb") as derivative:
                self.assertEqual(Image.open(derivative).format, "WEBP")

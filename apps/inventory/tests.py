from decimal import Decimal
from django.test import TestCase
from apps.catalog.models import Category, Product, ProductVariant
from apps.inventory.models import StockMovement
from apps.inventory.services import InsufficientStockError, deduct_stock_for_order, restock_for_order
from apps.orders.models import Order, OrderItem


class InventoryServiceTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Bags")
        self.product = Product.objects.create(name="Velvet Potli", category=self.cat, base_price=Decimal("1800.00"))
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="SA-POT-01",
            name="Burgundy",
            price=Decimal("1800.00"),
            stock_quantity=3,
        )

    def _create_order(self, qty: int) -> Order:
        order = Order.objects.create(
            customer_name="Meera",
            customer_email="meera@example.com",
            customer_phone="9876543210",
            shipping_address_line_1="12 Marine Drive",
            shipping_city="Mumbai",
            shipping_state="Maharashtra",
            shipping_postal_code="400020",
            subtotal=Decimal("1800.00") * qty,
            total_amount=Decimal("1800.00") * qty,
        )
        OrderItem.objects.create(
            order=order,
            variant=self.variant,
            product_name=self.product.name,
            variant_name=self.variant.name,
            sku=self.variant.sku,
            unit_price=self.variant.price,
            quantity=qty,
            line_total=self.variant.price * qty,
        )
        return order

    def test_deduct_and_idempotency_and_restock(self):
        order = self._create_order(2)
        deduct_stock_for_order(order)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 1)
        self.assertTrue(order.stock_deducted)

        # Calling deduct again must be a no-op
        deduct_stock_for_order(order)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 1)

        # Restock restores quantity
        restock_for_order(order, reason="Test cancel")
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 3)
        self.assertFalse(order.stock_deducted)
        self.assertEqual(StockMovement.objects.count(), 2)

    def test_prevent_overselling(self):
        order = self._create_order(5)
        with self.assertRaises(InsufficientStockError):
            deduct_stock_for_order(order)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 3)

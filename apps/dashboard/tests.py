from decimal import Decimal
from django.core import mail
from django.test import TestCase, override_settings
from django.db.models.signals import post_migrate
from django.urls import reverse
from apps.accounts.models import User
from apps.catalog.models import Category, Product, ProductVariant
from apps.orders.models import Order, OrderItem
from apps.notifications.models import NotificationLog
from apps.notifications.services import send_pending_notifications
from apps.shipping.models import Shipment


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class DashboardAndStorefrontTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner",
            email="owner@shivaniarts.com",
            password="StrongPassword123!",
            role=User.Role.OWNER,
            email_verified=True,
        )
        self.customer = User.objects.create_user(
            username="cust",
            email="cust@example.com",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
        )
        self.support = User.objects.create_user(
            username="support",
            email="support@example.com",
            password="StrongPassword123!",
            role=User.Role.STAFF,
            email_verified=True,
        )
        self.cat = Category.objects.create(name="Clutches")
        self.product = Product.objects.create(
            name="Zari Clutch",
            category=self.cat,
            base_price=Decimal("2200.00"),
            is_new_arrival=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="SA-ZAR-01",
            name="Navy Gold",
            price=Decimal("2200.00"),
            stock_quantity=5,
        )

    def test_dashboard_access_control(self):
        resp_anon = self.client.get(reverse("dashboard:overview"))
        self.assertEqual(resp_anon.status_code, 302)

        self.client.force_login(self.customer)
        resp_cust = self.client.get(reverse("dashboard:overview"))
        self.assertEqual(resp_cust.status_code, 403)

        self.client.force_login(self.owner)
        self.assertTrue(self.owner.groups.filter(name="Owner").exists())
        self.assertTrue(
            self.owner.has_perm("core.access_dashboard"),
            list(self.owner.groups.filter(name="Owner").first().permissions.values_list("content_type__app_label", "codename")),
        )
        resp_owner = self.client.get(reverse("dashboard:overview"))
        self.assertEqual(resp_owner.status_code, 200)

    def test_post_migrate_dashboard_groups_have_access_permission(self):
        from django.apps import apps
        app_config = apps.get_app_config("dashboard")
        post_migrate.send(sender=app_config, app_config=app_config, using="default", verbosity=0, interactive=False)
        for group_name in ("Owner", "Support"):
            group = self.owner.groups.model.objects.get(name=group_name)
            self.assertTrue(group.permissions.filter(content_type__app_label="core", codename="access_dashboard").exists())

    def test_support_group_has_limited_dashboard_permissions(self):
        self.assertTrue(self.support.groups.filter(name="Support").exists())
        self.client.force_login(self.support)
        self.assertEqual(self.client.get(reverse("dashboard:overview")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:order_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:site_settings")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("dashboard:order_refund", args=["SA-unknown"])).status_code,
            403,
        )

    def test_shipment_creation_sends_tracking_email(self):
        order = Order.objects.create(
            customer_name="Ananya",
            customer_email="ananya@example.com",
            customer_phone="9876543210",
            shipping_address_line_1="10 MG Road",
            shipping_city="Pune",
            shipping_state="Maharashtra",
            shipping_postal_code="411001",
            subtotal=Decimal("2200.00"),
            total_amount=Decimal("2200.00"),
            payment_status=Order.PaymentStatus.PAID,
            status=Order.Status.CONFIRMED,
        )
        OrderItem.objects.create(
            order=order,
            variant=self.variant,
            product_name=self.product.name,
            variant_name=self.variant.name,
            sku=self.variant.sku,
            unit_price=self.variant.price,
            quantity=1,
            line_total=self.variant.price,
        )
        self.client.force_login(self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(
                reverse("dashboard:shipment_create", args=[order.order_number]),
                {
                    "courier_name": "BlueDart",
                    "tracking_number": "BD123456789",
                    "tracking_url": "https://bluedart.com/track/BD123456789",
                    "status": Shipment.Status.SHIPPED,
                    "location": "Mumbai Hub",
                    "description": "Dispatched",
                },
            )
        self.assertEqual(resp.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.fulfillment_status, Order.FulfillmentStatus.SHIPPED)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(
            NotificationLog.objects.filter(order=order, status=NotificationLog.Status.PENDING).count(),
            1,
        )
        self.assertEqual(send_pending_notifications(), (1, 0))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("BD123456789", mail.outbox[0].body)

    def test_storefront_pages_render(self):
        for url in [
            reverse("storefront:home"),
            reverse("storefront:shop"),
            self.cat.get_absolute_url(),
            self.product.get_absolute_url(),
            reverse("storefront:about"),
            reverse("storefront:contact"),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)

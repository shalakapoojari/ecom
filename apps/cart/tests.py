from django.test import SimpleTestCase
from apps.cart.forms import CheckoutForm


class CheckoutFormTests(SimpleTestCase):
    def test_indian_phone_validation_and_state_choices(self):
        payload = {
            "customer_name": "Riya Kapoor", "customer_email": "riya@example.com",
            "customer_phone": "9876543210", "shipping_address_line_1": "42 Pali Hill",
            "shipping_city": "Mumbai", "shipping_state": "Maharashtra",
            "shipping_postal_code": "400050", "shipping_country": "India",
            "accept_terms": "on",
        }
        self.assertTrue(CheckoutForm(data=payload).is_valid())
        payload["customer_phone"] = "12345"
        self.assertIn("customer_phone", CheckoutForm(data=payload).errors)

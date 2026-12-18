from django.urls import path
from apps.payments import views

app_name = "payments"

urlpatterns = [
    path("razorpay/callback/", views.razorpay_callback, name="razorpay_callback"),
    path("razorpay/failure/", views.razorpay_failure, name="razorpay_failure"),
    path("razorpay/webhook/", views.razorpay_webhook, name="razorpay_webhook"),
]

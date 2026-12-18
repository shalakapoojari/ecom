from django.urls import path
from apps.orders import views

app_name = "orders"

urlpatterns = [
    path("track/", views.order_track, name="track"),
    path("<str:order_number>/pay/", views.order_pay, name="pay"),
    path("<str:order_number>/confirmation/", views.order_confirmation, name="confirmation"),
]

"""URL routes for the SHOPY orders application."""

from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("checkout/", views.checkout, name="checkout"),
    path("checkout/review/", views.checkout_review, name="checkout_review"),
    path("checkout/place/", views.place_order, name="place_order"),
    path("my-orders/", views.order_list, name="order_list"),
    path("confirmation/<str:order_number>/", views.order_confirmation, name="confirmation"),

    path("payment/<str:order_number>/", views.payment_page, name="payment"),
    path("payment/<str:order_number>/initiate/", views.payment_initiate, name="payment_initiate"),
    path("payment/<str:order_number>/success/", views.payment_success, name="payment_success"),
    path("payment/<str:order_number>/cancel/", views.payment_cancel, name="payment_cancel"),

    # Stripe webhook (configured in Stripe dashboard)
    path("payment/stripe/webhook/", views.payment_webhook, name="payment_webhook"),
    # Backward-compatible path
    path("payment/webhook/", views.payment_webhook, name="payment_webhook_legacy"),

    path("<str:order_number>/", views.order_detail, name="order_detail"),
]

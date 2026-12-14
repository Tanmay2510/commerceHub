from django.urls import path
from rest_framework.routers import SimpleRouter

from apps.payments import views

router = SimpleRouter()
router.register("payments", views.PaymentViewSet, basename="payment")
router.register("admin/payments", views.AdminPaymentViewSet, basename="admin-payment")

urlpatterns = [
    # Before the router, which would read "webhook" as a payment id.
    path("payments/webhook/", views.WebhookView.as_view(), name="payment-webhook"),
    path("payments/simulate/<str:transaction_ref>/", views.SimulateView.as_view(), name="payment-simulate"),
    *router.urls,
]

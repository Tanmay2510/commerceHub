from django.urls import path
from rest_framework.routers import SimpleRouter

from apps.orders import views

router = SimpleRouter()
router.register("orders", views.OrderViewSet, basename="order")

urlpatterns = [
    path("checkout/", views.CheckoutView.as_view(), name="checkout"),
    *router.urls,
]

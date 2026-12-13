from django.urls import path
from rest_framework.routers import SimpleRouter

from apps.cart import views

router = SimpleRouter()
router.register("admin/coupons", views.AdminCouponViewSet, basename="admin-coupon")

urlpatterns = [
    path("cart/", views.CartView.as_view(), name="cart"),
    path("cart/items/", views.CartItemListView.as_view(), name="cart-items"),
    path("cart/items/<int:item_id>/", views.CartItemDetailView.as_view(), name="cart-item"),
    path("cart/coupon/", views.CartCouponView.as_view(), name="cart-coupon"),
    *router.urls,
]

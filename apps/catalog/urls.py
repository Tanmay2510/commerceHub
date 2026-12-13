from django.urls import path
from rest_framework.routers import SimpleRouter

from apps.catalog import views

router = SimpleRouter()
router.register("products", views.ProductViewSet, basename="product")
router.register("admin/products", views.AdminProductViewSet, basename="admin-product")
router.register("admin/categories", views.AdminCategoryViewSet, basename="admin-category")

urlpatterns = [
    path("categories/", views.CategoryTreeView.as_view(), name="category-tree"),
    *router.urls,
]

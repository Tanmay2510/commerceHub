from django.urls import path

from apps.inventory import views

urlpatterns = [
    path("admin/inventory/", views.InventoryListView.as_view(), name="inventory-list"),
    path(
        "admin/inventory/<int:product_id>/movements/",
        views.StockMovementListView.as_view(),
        name="inventory-movements",
    ),
    path("admin/inventory/<int:product_id>/adjust/", views.AdjustStockView.as_view(), name="inventory-adjust"),
]

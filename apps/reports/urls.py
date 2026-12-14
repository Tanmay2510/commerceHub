from django.urls import path

from apps.reports import views

urlpatterns = [
    path("admin/dashboard/", views.DashboardView.as_view(), name="admin-dashboard"),
    path("admin/reports/daily-sales/", views.DailySalesView.as_view(), name="report-daily-sales"),
    path("admin/reports/monthly-revenue/", views.MonthlyRevenueView.as_view(), name="report-monthly-revenue"),
    path("admin/reports/best-sellers/", views.BestSellersView.as_view(), name="report-best-sellers"),
    path("admin/reports/top-categories/", views.TopCategoriesView.as_view(), name="report-top-categories"),
    path("admin/reports/order-status/", views.OrderStatusView.as_view(), name="report-order-status"),
    path(
        "admin/reports/customers/<int:user_id>/purchases/",
        views.CustomerPurchasesView.as_view(),
        name="report-customer-purchases",
    ),
]

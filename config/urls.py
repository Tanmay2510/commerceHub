from django.urls import include, path

urlpatterns = [
    path("health/", include("apps.core.urls")),
    path("api/", include("apps.accounts.urls")),
]

# Used for errors that happen outside a DRF view, such as an unknown URL.
# With DEBUG on, Django shows its own debug pages instead.
handler400 = "apps.core.error_views.bad_request"
handler404 = "apps.core.error_views.not_found"
handler500 = "apps.core.error_views.server_error"

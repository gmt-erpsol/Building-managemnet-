from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def health(_request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("health/", health),
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema")),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/", include("apps.core.users_urls")),
    path("api/v1/", include("apps.core.sysadmin_urls")),
    path("api/v1/", include("apps.core.exports_urls")),
    path("api/v1/", include("apps.properties.urls")),
    path("api/v1/", include("apps.accounting.urls")),
    path("api/v1/", include("apps.leasing.urls")),
    path("api/v1/", include("apps.billing.urls")),
    path("api/v1/", include("apps.hotel.urls")),
    path("api/v1/", include("apps.hr.urls")),
    path("api/v1/", include("apps.utilities.urls")),
    path("api/v1/", include("apps.maintenance.urls")),
    path("api/v1/", include("apps.construction.urls")),
    path("api/v1/", include("apps.procurement.urls")),
    path("api/v1/", include("apps.assets.urls")),
    path("api/v1/", include("apps.sms.urls")),
    path("api/v1/", include("apps.portals.urls")),
    path("api/v1/", include("apps.reqs.urls")),
    path("api/v1/", include("apps.fnb.urls")),
]

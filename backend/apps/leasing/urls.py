from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("leasing/tenants", views.TenantViewSet)
router.register("leasing/leases", views.LeaseViewSet)
urlpatterns = router.urls

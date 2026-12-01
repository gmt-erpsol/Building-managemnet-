from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("properties", views.PropertyViewSet)
router.register("buildings", views.BuildingViewSet)
router.register("floors", views.FloorViewSet)
router.register("zones", views.ZoneViewSet)
router.register("units", views.UnitViewSet)
urlpatterns = router.urls

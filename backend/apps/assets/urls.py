from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("asset-classes", views.AssetCategoryViewSet)
router.register("assets", views.AssetViewSet)
urlpatterns = router.urls

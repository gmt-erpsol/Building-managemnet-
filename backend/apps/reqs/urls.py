from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("reqs/requests", views.RequestViewSet, basename="request")
urlpatterns = router.urls

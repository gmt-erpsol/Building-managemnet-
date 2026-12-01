from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("construction/projects", views.ProjectViewSet)
router.register("construction/cost-codes", views.CostCodeViewSet)
urlpatterns = router.urls

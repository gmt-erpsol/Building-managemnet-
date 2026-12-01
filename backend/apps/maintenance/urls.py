from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("maintenance/work-orders", views.WorkOrderViewSet)
router.register("maintenance/preventive", views.PreventiveViewSet)
urlpatterns = router.urls + [path("maintenance/technicians/", views.TechniciansView.as_view())]

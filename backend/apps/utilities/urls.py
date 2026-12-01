from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("utilities/meters", views.MeterViewSet)
router.register("utilities/readings", views.ReadingViewSet)
router.register("utilities/charges", views.ChargeViewSet)
router.register("utilities/pools", views.PoolViewSet)
urlpatterns = router.urls + [path("utilities/bill/", views.BillRecoveriesView.as_view())]

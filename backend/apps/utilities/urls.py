from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("utilities/meters", views.MeterViewSet)
router.register("utilities/readings", views.ReadingViewSet)
router.register("utilities/charges", views.ChargeViewSet)
router.register("utilities/bills", views.BillViewSet)
router.register("utilities/pools", views.PoolViewSet)
urlpatterns = [path("utilities/bills/sheet/", views.BillSheetView.as_view()), path("utilities/bills/bulk/", views.BillBulkView.as_view()),
               path("utilities/bills/import/", views.BillImportView.as_view()), path("utilities/bills/template/", views.BillTemplateView.as_view()),
               path("utilities/readings/sheet/", views.ReadingSheetView.as_view()),
               path("utilities/readings/bulk/", views.ReadingBulkView.as_view()),
               path("utilities/readings/import/", views.ReadingImportView.as_view()),
               path("utilities/readings/template/", views.ReadingTemplateView.as_view())] + router.urls + [path("utilities/bill/", views.BillRecoveriesView.as_view())]

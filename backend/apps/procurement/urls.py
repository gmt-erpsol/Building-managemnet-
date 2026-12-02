from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("procurement/suppliers", views.SupplierViewSet)
router.register("procurement/items", views.StockItemViewSet)
router.register("procurement/item-groups", views.ItemGroupViewSet)
router.register("procurement/warehouses", views.WarehouseViewSet)
router.register("procurement/orders", views.POViewSet)
router.register("procurement/bills", views.BillViewSet)
router.register("procurement/advances", views.AdvanceViewSet)
router.register("procurement/movements", views.MovementViewSet)
router.register("procurement/grns", views.GRNViewSet)
router.register("procurement/withholding", views.WithholdingViewSet)
urlpatterns = router.urls + [path("procurement/reports/<str:kind>/", views.ReportView.as_view())]

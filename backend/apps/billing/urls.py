from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("billing/invoices", views.InvoiceViewSet)
router.register("billing/payments", views.PaymentViewSet)
router.register("billing/penalty-policies", views.PenaltyPolicyViewSet)
router.register("billing/penalties", views.PenaltyViewSet)
urlpatterns = router.urls + [
    path("billing/run/", views.BillingRunView.as_view()),
    path("billing/statement/", views.StatementView.as_view()),
    path("billing/aging/", views.AgingView.as_view()),
    path("billing/tenant-withholding/", views.TenantWithholdingView.as_view()),
]

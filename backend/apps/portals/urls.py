from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("portals/accounts", views.AccountViewSet)
urlpatterns = router.urls + [
    path("portal/me/", views.MeView.as_view()), path("portal/invoices/", views.InvoicesView.as_view()),
    path("portal/payments/", views.PaymentsView.as_view()), path("portal/statement/", views.StatementView.as_view()),
    path("portal/leases/", views.LeasesView.as_view()), path("portal/requests/", views.RequestsView.as_view()),
    path("portal/home/", views.HomeView.as_view()), path("portal/service-requests/", views.ServiceRequestView.as_view()),
    path("portal/menu/", views.GuestMenuView.as_view()), path("portal/sales/", views.TenantSalesView.as_view()),
    path("portal/files/", views.FilesView.as_view()),
    path("portal/stays/", views.StaysView.as_view()), path("portal/folio/<int:pk>/", views.FolioView.as_view()),
]

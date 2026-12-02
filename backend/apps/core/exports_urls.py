from django.urls import path

from .exports import ExportView
from .insights import InsightsView, NotificationsView

urlpatterns = [
    path("export/<str:kind>/", ExportView.as_view()),
    path("dashboard/insights/", InsightsView.as_view()),
    path("notifications/", NotificationsView.as_view()),
]

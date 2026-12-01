from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .dashboard import DashboardSummary
from .attachments import AttachmentDetail, AttachmentList
from .views import MeView

urlpatterns = [
    path("auth/token/", TokenObtainPairView.as_view()),
    path("auth/refresh/", TokenRefreshView.as_view()),
    path("me/", MeView.as_view()),
    path("attachments/", AttachmentList.as_view()),
    path("attachments/<int:pk>/download/", AttachmentDetail.as_view()),
    path("attachments/<int:pk>/", AttachmentDetail.as_view()),
    path("dashboard/summary/", DashboardSummary.as_view()),
]

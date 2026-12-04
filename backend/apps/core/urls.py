from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .login import LoginView

from .dashboard import DashboardSummary
from .attachments import AttachmentDetail, AttachmentList
from .impersonation import StopImpersonation
from .platform import AppearanceCompanies, AppearanceEdit, AppearanceLooks, AppearancePublic, AppearanceSave, ChangeOwnPassword
from .options import OptionDetail, OptionList
from .views import MeView

urlpatterns = [
    path("auth/token/", LoginView.as_view()),
    path("auth/refresh/", TokenRefreshView.as_view()),
    path("me/", MeView.as_view()),
    path("options/", OptionList.as_view()),
    path("options/<int:pk>/", OptionDetail.as_view()),
    path("impersonate/stop/", StopImpersonation.as_view()),
    path("me/change-password/", ChangeOwnPassword.as_view()),
    path("platform/appearance/", AppearancePublic.as_view()),
    path("platform/appearance/looks/", AppearanceLooks.as_view()),
    path("platform/appearance/save/", AppearanceSave.as_view()),
    path("platform/appearance/edit/", AppearanceEdit.as_view()),
    path("platform/appearance/companies/", AppearanceCompanies.as_view()),
    path("attachments/", AttachmentList.as_view()),
    path("attachments/<int:pk>/download/", AttachmentDetail.as_view()),
    path("attachments/<int:pk>/", AttachmentDetail.as_view()),
    path("dashboard/summary/", DashboardSummary.as_view()),
]

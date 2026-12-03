from django.urls import path

from . import companies as co
from . import sysadmin as s

urlpatterns = [
    path("sysadmin/company/", s.CompanyView.as_view()),
    path("sysadmin/company/logo/", s.CompanyLogoView.as_view()),
    path("sysadmin/companies/", co.CompaniesView.as_view()),
    path("sysadmin/companies/<int:pk>/", co.CompanyDetailView.as_view()),
    path("sysadmin/overview/", s.Overview.as_view()),
    path("sysadmin/role-catalogue/", s.RoleCatalogue.as_view()),
    path("sysadmin/permissions/", s.PermissionView.as_view()),
    path("sysadmin/permission-matrix/", s.PermissionMatrix.as_view()),
    path("sysadmin/settings/", s.SettingsView.as_view()),
    path("sysadmin/audit/", s.AuditView.as_view()),
    path("sysadmin/demo/", s.DemoView.as_view()),
] + s.router.urls

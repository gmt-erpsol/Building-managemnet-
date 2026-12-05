from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("hr/departments", views.DepartmentViewSet)
router.register("hr/units", views.HrUnitViewSet)
router.register("hr/employees", views.EmployeeViewSet)
router.register("hr/components", views.PayComponentViewSet)
router.register("hr/leaves", views.LeaveViewSet)
router.register("hr/attendance", views.AttendanceViewSet)
router.register("hr/payroll", views.PayrollViewSet)
urlpatterns = router.urls + [
    path("hr/tax-brackets/", views.TaxBracketView.as_view()),
    path("hr/pension-settings/", views.PensionSettingsView.as_view()),
    path("hr/summary/", views.HrSummary.as_view()),
]

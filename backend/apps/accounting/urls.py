from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("accounting/accounts", views.AccountViewSet)
router.register("accounting/fiscal-years", views.FiscalYearViewSet)
router.register("accounting/periods", views.AccountingPeriodViewSet)
router.register("accounting/cost-centers", views.CostCenterViewSet)
router.register("accounting/bank-accounts", views.BankAccountViewSet)
router.register("accounting/mappings", views.AccountMappingViewSet)
router.register("accounting/tax-rates", views.TaxRateViewSet)
router.register("accounting/journals", views.JournalViewSet)
router.register("accounting/rules", views.PostingRuleViewSet)

urlpatterns = router.urls + [
    path("accounting/rule-events/", views.RuleEventsView.as_view()),
    path("accounting/transactions/", views.GeneralTransactionView.as_view()),
    path("accounting/simulate/", views.SimulateView.as_view()),
    path("accounting/settings/", views.AccountingSettingsView.as_view()),
    path("accounting/withholding-suggestion/", views.WithholdingSuggestionView.as_view()),
    path("accounting/setup-status/", views.SetupStatusView.as_view()),
    path("accounting/config-history/", views.ConfigHistoryView.as_view()),
    path("accounting/reports/trial-balance/", views.TrialBalanceView.as_view()),
    path("accounting/reports/income-statement/", views.IncomeStatementView.as_view()),
    path("accounting/reports/balance-sheet/", views.BalanceSheetView.as_view()),
]

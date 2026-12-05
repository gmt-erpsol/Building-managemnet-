from datetime import date

from django.core.exceptions import ValidationError
from apps.core.exceptions import DomainError
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import OrgScopedViewSet
from apps.core.models import Role, record_audit
from apps.core.permissions import FINANCE_READ, ModuleLicensed, OrgRolePermission

from . import rules
from . import serializers as s
from . import services
from .models import (Account, AccountingError, BankAccount, BankReconciliation, AccountingPeriod, AccountMapping, ConfigChange, CostCenter, FiscalYear, JournalEntry, PostingRule, TaxRate)

FIN = (Role.ACCOUNTANT, Role.FINANCE_MANAGER)


class _Fin(OrgScopedViewSet):
    module_key = "accounting"
    write_roles = FIN


def _snap(obj):
    return {f.name: (str(getattr(obj, f.attname)) if getattr(obj, f.attname) is not None else None) for f in obj._meta.concrete_fields if f.name != "organization"}


class _Logged(_Fin):
    """Every change to this configuration is written to the append-only configuration history."""
    kind = ""

    def perform_create(self, serializer):
        obj = serializer.save(organization=self.request.user.organization)
        rules.log_change(obj.organization, self.request.user, self.kind, str(obj), "create", after=_snap(obj))

    def perform_update(self, serializer):
        before = _snap(serializer.instance)
        obj = serializer.save()
        rules.log_change(obj.organization, self.request.user, self.kind, str(obj), "update", before, _snap(obj))

    def perform_destroy(self, instance):
        from apps.core.api import delete_snapshot, guard_delete
        guard_delete(instance)
        record_audit(self.request.user, "delete", instance, **delete_snapshot(instance))      # security audit trail
        rules.log_change(instance.organization, self.request.user, self.kind, str(instance), "delete", before=_snap(instance))   # accounting change history
        instance.delete()


class AccountViewSet(_Logged):
    kind = "account"
    queryset = Account.objects.all()
    serializer_class = s.AccountSerializer
    filterset_fields = ["type", "is_active", "is_postable"]
    search_fields = ["code", "name"]


class FiscalYearViewSet(_Logged):
    kind = "fiscal_year"
    queryset = FiscalYear.objects.all()
    serializer_class = s.FiscalYearSerializer
    action_roles = {"update": (Role.FINANCE_MANAGER,), "partial_update": (Role.FINANCE_MANAGER,), "destroy": (Role.FINANCE_MANAGER,),
                    "close": (Role.FINANCE_MANAGER,), "reopen": (Role.FINANCE_MANAGER,)}

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        """Year-end closing: posts the closing journal (profit to retained earnings) and locks the year and its periods."""
        fy = services.close_fiscal_year(self.get_object(), request.user)
        rules.log_change(fy.organization, request.user, self.kind, str(fy), "close")
        return Response(s.FiscalYearSerializer(fy).data)

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        fy = services.reopen_fiscal_year(self.get_object(), request.data.get("reason", ""), request.user)
        rules.log_change(fy.organization, request.user, self.kind, str(fy), "reopen")
        return Response(s.FiscalYearSerializer(fy).data)

    def perform_create(self, serializer):
        super().perform_create(serializer)
        if self.request.data.get("generate_periods"):
            import calendar
            from datetime import timedelta
            fy = serializer.instance
            cur, i = fy.start_date, 1
            while cur <= fy.end_date:
                last = cur.replace(day=calendar.monthrange(cur.year, cur.month)[1])
                end = min(last, fy.end_date)
                AccountingPeriod.objects.get_or_create(organization=fy.organization, fiscal_year=fy, name=f"{fy.name}-P{i:02d}",
                                                       defaults={"start_date": cur, "end_date": end})
                cur, i = end + timedelta(days=1), i + 1


class AccountingPeriodViewSet(_Logged):
    kind = "period"
    queryset = AccountingPeriod.objects.all()
    serializer_class = s.AccountingPeriodSerializer
    filterset_fields = ["fiscal_year", "is_closed"]
    write_roles = (Role.FINANCE_MANAGER,)


class BankAccountViewSet(_Logged):
    """The company's own bank / mobile-money accounts. Everyone who records a payment may read the list (to pick the account)."""
    kind = "bank_account"
    queryset = BankAccount.objects.select_related("account")
    serializer_class = s.BankAccountSerializer
    filterset_fields = ["is_active", "is_default"]

    def _fin_only(self):
        u = self.request.user
        if not (u.is_superuser or u.role in (Role.COMPANY_ADMIN, *FIN, Role.AUDITOR)):
            raise DomainError("Bank reconciliation is for finance and management.")

    @action(detail=True, methods=["get", "post", "delete"])
    def reconcile(self, request, pk=None):
        """GET ?date= : the open lines and balances. POST {date, statement_balance, lines:[ids], note}: save a balanced reconciliation. DELETE: undo the latest one."""
        from decimal import Decimal, InvalidOperation
        self._fin_only()
        ba = self.get_object()
        if request.method != "GET" and not (request.user.is_superuser or request.user.role in (Role.COMPANY_ADMIN, *FIN)):
            raise DomainError("Only finance can save or undo a reconciliation.")
        d = request.data if request.method == "POST" else request.query_params
        try:
            upto = date.fromisoformat(d.get("date") or str(date.today()))
        except ValueError:
            raise DomainError("Enter a valid statement date.")
        if request.method == "DELETE":
            services.reconcile_undo(ba, request.user)
            rules.log_change(ba.organization, request.user, "bank_reconciliation", str(ba), "undo")
            return Response(services.reconcile_state(ba, upto))
        if request.method == "POST":
            try:
                bal = Decimal(str(d.get("statement_balance")))
                ids = [int(i) for i in (d.get("lines") or [])]
            except (InvalidOperation, ValueError, TypeError):
                raise DomainError("Enter the statement balance as a number.")
            rec = services.reconcile_complete(ba, upto, bal, ids, d.get("note", ""), request.user)
            rules.log_change(ba.organization, request.user, "bank_reconciliation", str(rec), "create")
        return Response(services.reconcile_state(ba, upto))


class CostCenterViewSet(_Logged):
    kind = "cost_center"
    queryset = CostCenter.objects.all()
    serializer_class = s.CostCenterSerializer


class AccountMappingViewSet(_Fin):
    """Default accounts (e.g. 'tenant_receivable'). Changes affect future postings only and are written to the configuration history."""
    queryset = AccountMapping.objects.select_related("account")
    serializer_class = s.AccountMappingSerializer
    read_roles = FINANCE_READ

    def perform_create(self, serializer):
        d = serializer.validated_data
        rules.set_mapping(self.request.user.organization, d["key"], d["account"], self.request.user)

    def perform_update(self, serializer):
        d = serializer.validated_data
        rules.set_mapping(self.request.user.organization, serializer.instance.key, d.get("account", serializer.instance.account), self.request.user)

    def create(self, request, *a, **k):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        rules.set_mapping(request.user.organization, d["key"], d["account"], request.user)
        m = AccountMapping.objects.get(organization=request.user.organization, key=d["key"])
        return Response(self.get_serializer(m).data, status=201)

    def perform_destroy(self, instance):
        raise AccountingError("Default accounts cannot be deleted; point them to another account instead.")


class TaxRateViewSet(_Logged):
    kind = "tax_rate"
    queryset = TaxRate.objects.all()
    serializer_class = s.TaxRateSerializer


def _date(v):
    try:
        return date.fromisoformat(v) if v else date.today()
    except ValueError:
        raise AccountingError("Dates must be written YYYY-MM-DD.")


class PostingRuleViewSet(viewsets.ModelViewSet):
    """Accounting rules & transaction mapping: which accounts each kind of transaction hits."""
    queryset = PostingRule.objects.prefetch_related("lines__account")
    serializer_class = s.PostingRuleSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "accounting"
    read_roles = FINANCE_READ
    write_roles = rules.AUTHORS
    action_roles = {"approve": rules.APPROVERS, "reject": rules.APPROVERS, "retire": rules.APPROVERS}
    filterset_fields = ["event", "status"]
    search_fields = ["name", "event"]

    def get_queryset(self):
        oid = self.request.user.organization_id
        rules.get_settings(self.request.user.organization) if oid else None
        return super().get_queryset().filter(organization_id=oid) if oid else PostingRule.objects.none()

    def _payload(self, d):
        return dict(name=d.get("name"), lines=d.get("lines"), conditions=d.get("conditions"), priority=d.get("priority"),
                    effective_from=_date(d["effective_from"]) if d.get("effective_from") else None,
                    effective_to=_date(d["effective_to"]) if d.get("effective_to") else None, description=d.get("description"))

    def create(self, request, *a, **k):
        d = request.data
        p = self._payload(d)
        r = rules.create_rule(request.user.organization, request.user, event=d.get("event", ""), name=p["name"] or "", lines=p["lines"] or [],
                              conditions=p["conditions"], priority=p["priority"] or 0, effective_from=p["effective_from"], effective_to=p["effective_to"],
                              description=p["description"] or "")
        return Response(s.PostingRuleSerializer(r).data, status=201)

    def update(self, request, *a, **k):
        d = request.data
        kw = self._payload(d)
        for k in ("effective_from", "effective_to"):
            if k not in d:
                kw.pop(k)                                   # not sent: keep the stored date
        r = rules.update_rule(self.get_object(), request.user, **kw)
        return Response(s.PostingRuleSerializer(r).data)

    partial_update = update

    def perform_destroy(self, instance):
        rules.delete_rule(instance, self.request.user)

    def _out(self, r):
        return Response(s.PostingRuleSerializer(PostingRule.objects.prefetch_related("lines__account").get(pk=r.pk)).data)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self._out(rules.submit_rule(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._out(rules.approve_rule(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._out(rules.reject_rule(self.get_object(), request.user, request.data.get("reason", "")))

    @action(detail=True, methods=["post"])
    def retire(self, request, pk=None):
        return self._out(rules.retire_rule(self.get_object(), request.user))

    @action(detail=True, methods=["post"], url_path="new-version")
    def new_version(self, request, pk=None):
        ef = request.data.get("effective_from")
        return self._out(rules.new_version(self.get_object(), request.user, _date(ef) if ef else date.today()))

    @action(detail=True, methods=["get"])
    def check(self, request, pk=None):
        r = self.get_object()
        errors, warnings = rules.validate_rule(r)
        conflicts = rules.check_conflicts(r)
        return Response({"errors": errors, "warnings": warnings, "conflicts": conflicts})

    @action(detail=True, methods=["post"])
    def simulate(self, request, pk=None):
        d = request.data
        return Response(rules.simulate(request.user.organization, self.get_object().event, _date(d.get("date")), d.get("amounts") or {}, d.get("context"),
                                       d.get("accounts"), rule=self.get_object()))


class _OrgAPI(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "accounting"
    read_roles = FINANCE_READ
    write_roles = FIN


class RuleEventsView(_OrgAPI):
    def get(self, request):
        return Response({"events": [{"key": k, "module": e["module"], "label": e["label"], "required": e["required"], "sample": e["sample"],
                                     "roles": [{"key": rk, **rv} for rk, rv in e["roles"].items()]} for k, e in rules.EVENTS.items()],
                         "condition_keys": list(rules.CONDITION_KEYS)})


class SimulateView(_OrgAPI):
    def post(self, request):
        d = request.data
        return Response(rules.simulate(request.user.organization, d.get("event", ""), _date(d.get("date")), d.get("amounts") or {}, d.get("context"), d.get("accounts")))


class AccountingSettingsView(_OrgAPI):
    def get(self, request):
        return Response(s.AccountingSettingsSerializer(rules.get_settings(request.user.organization)).data)

    def patch(self, request):
        if request.user.role not in rules.APPROVERS and not request.user.is_superuser:
            raise AccountingError("Only a company administrator or finance manager can change accounting settings.")
        st = rules.get_settings(request.user.organization)
        before = s.AccountingSettingsSerializer(st).data
        ser = s.AccountingSettingsSerializer(st, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        vd = ser.validated_data
        org = st.organization
        if "prices_include_tax" in vd and vd["prices_include_tax"] != st.prices_include_tax:
            from apps.billing.models import Invoice
            if Invoice.objects.filter(organization=org).exists() or JournalEntry.objects.filter(organization=org, status="posted").exists():
                raise AccountingError("'Prices include tax' cannot be changed after invoices or journals have been posted: old and new documents would be calculated differently.")
        if vd.get("require_rule_approval") is False and st.require_rule_approval and request.user.role != Role.COMPANY_ADMIN and not request.user.is_superuser:
            raise AccountingError("Only the company administrator can switch off the approval of posting-rule changes.")
        new_method = ser.validated_data.get("inventory_valuation")
        ser.save()
        if new_method == "fifo" and before["inventory_valuation"] != "fifo":
            from apps.procurement.inventory import reseed_layers
            reseed_layers(st.organization)  # existing stock becomes opening FIFO layers; only future movements are layered by receipt
        rules.log_change(st.organization, request.user, "settings", "Accounting settings", "update", dict(before), dict(ser.data))
        return Response(ser.data)


class WithholdingSuggestionView(_OrgAPI):
    """Suggested withholding for an amount (excluding VAT), from the company's own withholding rates and thresholds."""
    def get(self, request):
        from .tax import suggest_withholding
        try:
            base, on = services.D(request.query_params.get("base", "0")), _date(request.query_params.get("date"))
        except Exception:
            raise AccountingError("Give a base amount and a date (YYYY-MM-DD).")
        r = suggest_withholding(request.user.organization, base, on, request.query_params.get("code") or None)
        return Response({"amount": r["amount"], "rate_percent": r["rate"].rate_percent if r["rate"] else None, "code": r["rate"].code if r["rate"] else None, "note": r["reason"]})


class SetupStatusView(_OrgAPI):
    def get(self, request):
        return Response(rules.setup_status(request.user.organization))


class ConfigHistoryView(_OrgAPI):
    def get(self, request):
        qs = ConfigChange.objects.filter(organization=request.user.organization).select_related("user")
        if request.query_params.get("kind"):
            qs = qs.filter(kind=request.query_params["kind"])
        return Response(s.ConfigChangeSerializer(qs[:300], many=True).data)


class JournalViewSet(mixins.CreateModelMixin, mixins.RetrieveModelMixin, mixins.ListModelMixin,
                     mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Journals: create draft, post, reverse. Posted journals can never be edited or deleted."""
    queryset = JournalEntry.objects.prefetch_related("lines")
    serializer_class = s.JournalEntrySerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "accounting"
    read_roles = FINANCE_READ
    write_roles = FIN
    filterset_fields = ["status", "source_type"]
    search_fields = ["number", "memo"]

    def get_queryset(self):
        qs = super().get_queryset()
        oid = self.request.user.organization_id
        return qs.filter(organization_id=oid) if oid else qs.none()

    def update(self, request, *a, **k):
        """Edit a draft journal (date, memo, lines). Posted journals are never edited."""
        entry = self.get_object()
        ser = self.get_serializer(entry, data=request.data, partial=False)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        entry = services.update_draft_journal(entry, date=v["date"], memo=v.get("memo", ""), lines=[{**l} for l in v["lines"]], user=request.user)
        return Response(s.JournalEntrySerializer(entry, context={"request": request}).data)

    partial_update = update

    @action(detail=True, methods=["post"], url_path="post")
    def post_journal(self, request, pk=None):
        from apps.core.approvals import gate
        entry = self.get_object()
        if entry.source_type in ("", "manual"):                          # a hand-written journal obeys the same approval limit as a cash payment
            from django.db.models import Sum
            total = entry.lines.aggregate(s=Sum("debit"))["s"] or 0
            blocked = gate(request, "general.payment", f"journal:{entry.pk}", total, f"Manual journal {entry.memo or entry.pk}".strip())
            if blocked:
                return blocked
        if entry.source_type in ("", "manual") and rules.get_settings(entry.organization).manual_journal_no_self_post \
                and entry.created_by_id == request.user.pk and not request.user.is_superuser:
            raise AccountingError("This company requires a second person to post a manual journal: ask a colleague to post the journal you wrote.")
        entry = services.post_entry(entry, request.user)
        return Response(s.JournalEntrySerializer(entry, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def reverse(self, request, pk=None):
        from django.db.models import Sum
        from apps.core.approvals import gate
        d = request.data.get("date")
        entry = self.get_object()
        blocked = gate(request, "journal.reverse", f"rev:{entry.pk}", entry.lines.aggregate(s=Sum("debit"))["s"] or 0, f"Reverse journal {entry.number or entry.pk}")
        if blocked:
            return blocked
        # Journals created by a document (invoice, receipt, bill, payroll, asset...) are corrected through that document
        # (credit note, return, cancellation); reversing only the journal would leave the document showing a balance that no longer exists.
        if entry.source_type not in ("", "manual", "opening", "year_end", "import"):
            raise DomainError("This journal was created by a document (%s). Correct it from that document (credit note, return, cancellation); reversing only the journal would leave the document out of step with the ledger." % entry.source_type)
        rev = services.reverse_entry(entry, request.user, date=date.fromisoformat(d) if d else None,
                                     memo=request.data.get("memo", ""))
        return Response(s.JournalEntrySerializer(rev, context={"request": request}).data, status=201)


class _Report(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "accounting"
    read_roles = FINANCE_READ

    def _org(self, request):
        if not request.user.organization_id:
            raise ValidationError("No organization.")
        return request.user.organization

    @staticmethod
    def _d(request, name, default=None):
        v = request.query_params.get(name)
        return date.fromisoformat(v) if v else default


class TrialBalanceView(_Report):
    def get(self, request):
        return Response(services.trial_balance(self._org(request), self._d(request, "as_of"),
                                               request.query_params.get("property"), request.query_params.get("building")))


class IncomeStatementView(_Report):
    def get(self, request):
        return Response(services.income_statement(self._org(request), self._d(request, "start"),
                                                  self._d(request, "end"), request.query_params.get("property"), request.query_params.get("building")))


class BalanceSheetView(_Report):
    def get(self, request):
        return Response(services.balance_sheet(self._org(request), self._d(request, "as_of", date.today()),
                                               request.query_params.get("property")))


class GeneralTransactionView(_OrgAPI):
    """Cash and bank receipts, payments, expenses and internal transfers. Posted through the rule for the chosen kind."""
    write_roles = FIN + (Role.CASHIER,)

    def post(self, request):
        from . import general
        from apps.properties.models import Building, Floor
        from apps.core.approvals import gate
        d, org = request.data, request.user.organization
        if d.get("kind") in ("payment", "expense", "transfer"):          # money leaving or moving: the same approval limit applies to every route
            blocked = gate(request, "general.payment", f"cash:{d.get('kind')}:{d.get('reference') or d.get('memo', '')}", d.get("amount", 0), f"{d.get('kind', '').title()}: {d.get('memo', '')}".strip(": "))
            if blocked:
                return blocked
        b = Building.objects.filter(organization=org, pk=d.get("building")).first() if d.get("building") else None
        f = Floor.objects.filter(organization=org, pk=d.get("floor")).first() if d.get("floor") else None
        je = general.post_general(org, d.get("kind", ""), _date(d.get("date")) or date.today(), d.get("amount", 0), method=d.get("method", "bank_transfer"),
                                  account=d.get("account"), to_account=d.get("to_account"), from_account=d.get("from_account"), vat=bool(d.get("vat")),
                                  inclusive=d.get("inclusive"), memo=d.get("memo", ""), building=b, floor=f, user=request.user, reference=d.get("reference", ""))
        return Response({"journal": je.id, "number": je.number, "rule": je.posting_trace["rule"]["name"]}, status=201)

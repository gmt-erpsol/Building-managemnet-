from datetime import date

from django.db.models import Count, Q, Sum
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import Role, record_audit
from apps.core.permissions import ModuleLicensed, OrgRolePermission

from . import serializers as s
from . import services
from .models import AttendanceRecord, Department, Employee, EmployeeComponent, HrUnit, LeaveRequest, PayComponent, PayrollLine, PayrollRun, TaxBracket

HR = (Role.HR_MANAGER,)
PAY = (Role.FINANCE_MANAGER, Role.ACCOUNTANT)
READERS = (Role.COMPANY_ADMIN, Role.HR_MANAGER, Role.FINANCE_MANAGER, Role.ACCOUNTANT, Role.MALL_MANAGER, Role.AUDITOR)


class HrReaders(BasePermission):
    """Personnel and pay data is private: only HR, finance, management and audit may even read it."""
    message = "Personnel and payroll records are restricted to HR, finance and management."

    def has_permission(self, request, view):
        u = request.user
        if u.is_superuser:
            return True
        base = u.custom_role.base_role if getattr(u, "custom_role_id", None) else u.role
        return u.role == Role.COMPANY_ADMIN or u.role in READERS or base in READERS


class _Hr(OrgScopedViewSet):
    module_key = "hr"
    permission_classes = OrgScopedViewSet.permission_classes + [HrReaders]
    write_roles = HR


class _Scoped:
    """Limits a register to the HR units the signed-in user manages (no units assigned = sees all)."""
    unit_field = "unit"

    def get_queryset(self):
        return services.unit_scope(self.request.user, super().get_queryset(), self.unit_field)


class HrUnitViewSet(_Hr):
    queryset = HrUnit.objects.annotate(_n=Count("employees", filter=~Q(employees__status="terminated")))
    serializer_class = s.HrUnitSerializer

    def perform_destroy(self, instance):
        if instance.employees.exists() or instance.runs.exists():
            raise DomainError("This unit has employees or payrolls. Move them first, or switch the unit off.")
        super().perform_destroy(instance)


class DepartmentViewSet(_Hr):
    queryset = Department.objects.annotate(_n=Count("employees", filter=~Q(employees__status="terminated")))
    serializer_class = s.DepartmentSerializer

    def perform_destroy(self, instance):
        if instance.employees.exists():
            raise DomainError("This department has employees. Move them first or switch the department off.")
        super().perform_destroy(instance)


class EmployeeViewSet(_Scoped, _Hr):
    queryset = Employee.objects.select_related("department", "unit").prefetch_related("leaves", "components__component")
    serializer_class = s.EmployeeSerializer
    filterset_fields = ["status", "department", "employment_type", "unit"]
    search_fields = ["full_name", "employee_no", "phone", "job_title"]

    def _check_unit(self, serializer):
        unit = serializer.validated_data.get("unit")
        mine = set(self.request.user.hr_units.values_list("pk", flat=True))
        if mine and (unit is None or unit.pk not in mine):
            raise DomainError("You manage HR for specific units. Choose one of them for this employee.")

    def perform_create(self, serializer):
        from django.db import transaction
        self._check_unit(serializer)
        with transaction.atomic():
            no = (serializer.validated_data.get("employee_no") or "").strip() or services.next_employee_no(self.request.user.organization)
            obj = serializer.save(organization=self.request.user.organization, employee_no=no)
            services.save_employee_components(obj, self.request.data.get("components"))
            services.give_defaults_to_employee(obj)
        record_audit(self.request.user, "create", obj)

    def perform_update(self, serializer):
        from django.db import transaction
        if "unit" in serializer.validated_data:
            self._check_unit(serializer)
        with transaction.atomic():
            obj = serializer.save()
            services.save_employee_components(obj, self.request.data.get("components"))
        record_audit(self.request.user, "update", obj)

    def perform_destroy(self, instance):
        """An employee who was never paid can be deleted (with the leave, attendance and pay components entered for them). Once a payroll
        includes the person the record stays for the books: set the status to 'Left the company' and enter the end date instead."""
        from django.db import transaction
        if instance.payslips.exists():
            raise DomainError("This employee is in a payroll, so the record must stay for the books. Set the status to ‘Left the company’ and enter the end date instead.")
        with transaction.atomic():
            record_audit(self.request.user, "delete", instance, name=instance.full_name, employee_no=instance.employee_no)
            instance.leaves.all().delete()
            instance.attendance.all().delete()
            instance.delete()


class PayComponentViewSet(_Hr):
    """The company's own salary components. HR and finance define them; every active one is added to the employee record and to each payroll."""
    queryset = PayComponent.objects.all()
    serializer_class = s.PayComponentSerializer
    write_roles = HR + PAY

    def perform_create(self, serializer):
        obj = serializer.save(organization=self.request.user.organization)
        services.give_component_to_everyone(obj)
        record_audit(self.request.user, "create", obj)

    def perform_destroy(self, instance):
        if services.component_used_in_payroll(instance):
            raise DomainError("This component was used in a payroll. Switch it off instead of deleting it: past payrolls keep their figures.")
        super().perform_destroy(instance)


class LeaveViewSet(_Scoped, _Hr):
    unit_field = "employee__unit"
    queryset = LeaveRequest.objects.select_related("employee")
    serializer_class = s.LeaveSerializer
    filterset_fields = ["status", "employee", "kind", "employee__unit"]
    action_roles = {"approve": HR, "reject": HR, "cancel": HR}

    def create(self, request, *a, **k):
        d = request.data
        emp = services.unit_scope(request.user, Employee.objects.filter(organization=request.user.organization)).filter(pk=d.get("employee")).first()
        if emp is None:
            raise DomainError("Choose an employee.")
        try:
            st, en = date.fromisoformat(d.get("start_date", "")), date.fromisoformat(d.get("end_date", ""))
        except ValueError:
            raise DomainError("Enter both dates.")
        lr = services.request_leave(request.user.organization, emp, d.get("kind") or "annual", st, en, d.get("days"), d.get("reason"), request.user)
        return Response(s.LeaveSerializer(lr).data, status=201)

    def update(self, request, *a, **k):
        raise DomainError("A leave request cannot be edited. Cancel it and enter a new one.")

    partial_update = update

    def perform_destroy(self, instance):
        raise DomainError("Leave records are kept. Use Cancel instead.")

    @action(detail=False, methods=["get"])
    def report(self, request):
        """Leave days per employee for a year, limited to the user's HR units and optionally to one unit: ?year=2026&unit=3"""
        try:
            year = int(request.query_params.get("year") or date.today().year)
        except ValueError:
            raise DomainError("Enter the year.")
        qs = self.filter_queryset(self.get_queryset()).filter(start_date__year=year, status__in=["pending", "approved"])
        unit = request.query_params.get("unit")
        if unit:
            qs = qs.filter(employee__unit_id=unit)
        rows = {}
        for r in qs.values("employee_id", "employee__full_name", "employee__unit__name", "status").annotate(days=Sum("days"), n=Count("id")):
            row = rows.setdefault(r["employee_id"], {"employee": r["employee_id"], "name": r["employee__full_name"], "unit": r["employee__unit__name"] or "", "approved_days": 0, "pending_days": 0, "requests": 0})
            row[r["status"] + "_days"] = r["days"] or 0
            row["requests"] += r["n"]
        out = sorted(rows.values(), key=lambda x: x["name"])
        return Response({"year": year, "unit": unit or None, "rows": out, "approved_days": sum(x["approved_days"] for x in out), "pending_days": sum(x["pending_days"] for x in out)})

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return Response(s.LeaveSerializer(services.decide_leave(self.get_object(), True, request.user)).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return Response(s.LeaveSerializer(services.decide_leave(self.get_object(), False, request.user)).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        lr = self.get_object()
        if lr.status not in ("pending", "approved"):
            raise DomainError("This request is already closed.")
        lr.status = "cancelled"
        lr.save(update_fields=["status"])
        record_audit(request.user, "leave.cancel", lr)
        return Response(s.LeaveSerializer(lr).data)


class AttendanceViewSet(_Scoped, _Hr):
    unit_field = "employee__unit"
    queryset = AttendanceRecord.objects.select_related("employee")
    serializer_class = s.AttendanceSerializer
    filterset_fields = ["employee", "status", "date", "employee__unit"]

    def create(self, request, *a, **k):
        d = request.data
        emp = services.unit_scope(request.user, Employee.objects.filter(organization=request.user.organization)).filter(pk=d.get("employee")).first()
        if emp is None:
            raise DomainError("Choose an employee.")
        try:
            day = date.fromisoformat(d.get("date", ""))
        except ValueError:
            raise DomainError("Enter the date.")
        if d.get("status") not in AttendanceRecord.Status.values:
            raise DomainError("Choose a status.")
        rec, _ = AttendanceRecord.objects.update_or_create(employee=emp, date=day, defaults={"organization": request.user.organization, "status": d["status"], "note": d.get("note", "")})
        return Response(s.AttendanceSerializer(rec).data, status=201)

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        """Mark every active employee for a day in one go (then correct the exceptions one by one)."""
        try:
            day = date.fromisoformat(request.data.get("date", ""))
        except ValueError:
            raise DomainError("Enter the date.")
        status = request.data.get("status", "present")
        if status not in AttendanceRecord.Status.values:
            raise DomainError("Choose a status.")
        n = 0
        emps = services.unit_scope(request.user, Employee.objects.filter(organization=request.user.organization, status="active", hire_date__lte=day))
        if request.data.get("unit"):
            emps = emps.filter(unit_id=request.data["unit"])             # mark just one unit's staff
        for e in emps:
            _, made = AttendanceRecord.objects.get_or_create(employee=e, date=day, defaults={"organization": request.user.organization, "status": status})
            n += made
        return Response({"created": n})

    def perform_destroy(self, instance):
        super().perform_destroy(instance)

    @action(detail=False, methods=["get"])
    def report(self, request):
        """Attendance for one month, one line per employee, limited to the user's HR units and optionally to one unit: ?month=2026-05&unit=3"""
        year, month = _month(request)
        qs = self.filter_queryset(self.get_queryset()).filter(date__year=year, date__month=month)
        unit = request.query_params.get("unit")
        if unit:
            qs = qs.filter(employee__unit_id=unit)
        rows = {}
        for r in qs.values("employee_id", "employee__full_name", "employee__unit__name", "status").annotate(n=Count("id")):
            row = rows.setdefault(r["employee_id"], {"employee": r["employee_id"], "name": r["employee__full_name"], "unit": r["employee__unit__name"] or "", "present": 0, "late": 0, "absent": 0, "leave": 0, "off": 0})
            row[r["status"]] = r["n"]
        out = sorted(rows.values(), key=lambda x: x["name"])
        tot = {k: sum(x[k] for x in out) for k in ("present", "late", "absent", "leave", "off")}
        return Response({"year": year, "month": month, "unit": unit or None, "rows": out, "totals": tot})


def _month(request):
    try:
        y, m = (request.query_params.get("month") or str(date.today())[:7]).split("-")[:2]
        y, m = int(y), int(m)
        if not 1 <= m <= 12:
            raise ValueError
        return y, m
    except ValueError:
        raise DomainError("Enter the month as YYYY-MM.")


class PensionSettingsView(APIView):
    """The company's pension rules (employee and employer share, and whether employee pension reduces taxable pay) and the accounts they post to."""
    permission_classes = _Hr.permission_classes
    module_key = "hr"
    write_roles = PAY

    KEYS = {"employee_percent": "hr.pension_employee_percent", "employer_percent": "hr.pension_employer_percent", "reduces_taxable": "hr.pension_reduces_taxable"}

    def get(self, request):
        from apps.accounting.models import AccountMapping
        from apps.core.settings_store import get_setting
        org = request.user.organization
        maps = {m.key: m.account for m in AccountMapping.objects.filter(organization=org, key__in=["pension_expense", "pension_employee_payable", "pension_employer_payable"]).select_related("account")}
        label = {"pension_expense": "Employer pension expense", "pension_employee_payable": "Employee pension payable", "pension_employer_payable": "Employer pension payable"}
        return Response({**{k: get_setting(org, v) for k, v in self.KEYS.items()},
                         "accounts": [{"key": k, "label": label[k], "code": a.code, "name": a.name} for k, a in maps.items()]})

    def put(self, request):
        from apps.core.settings_store import set_settings
        if request.user.role not in (Role.COMPANY_ADMIN, *PAY) and not request.user.is_superuser:
            raise DomainError("Only finance or the company administrator can change the pension settings.")
        vals = {self.KEYS[k]: request.data[k] for k in self.KEYS if k in request.data}
        if not vals:
            raise DomainError("Nothing to change.")
        changed = set_settings(request.user.organization, vals)
        if changed:
            record_audit(request.user, "settings.update", None, organization=request.user.organization, changes={k: {"from": a, "to": b} for k, (a, b) in changed.items()})
        return self.get(request)


class TaxBracketView(APIView):
    permission_classes = _Hr.permission_classes
    module_key = "hr"
    write_roles = PAY

    def get(self, request):
        org = request.user.organization
        on = request.query_params.get("on")
        if request.query_params.get("all"):
            services.ensure_brackets(org)
            return Response(s.BracketSerializer(TaxBracket.objects.filter(organization=org), many=True).data)
        return Response(s.BracketSerializer(services.ensure_brackets(org, date.fromisoformat(on) if on else None), many=True).data)

    def put(self, request):
        if request.user.role not in (Role.COMPANY_ADMIN, *PAY) and not request.user.is_superuser:
            raise DomainError("Only finance or the company administrator can change the tax table.")
        rows = request.data.get("brackets")
        if not isinstance(rows, list) or not rows:
            raise DomainError("Send at least one bracket.")
        clean, seen = [], set()
        for r in rows:
            try:
                lower, rate, ded = services.D(str(r["lower"])), services.D(str(r["rate"])), services.D(str(r.get("deduction", 0)))
            except Exception:
                raise DomainError("Every bracket needs numbers for lower limit, rate and deduction.")
            if lower < 0 or not (0 <= rate <= 100) or ded < 0 or lower in seen:
                raise DomainError("Lower limits must be unique and not negative; the rate must be between 0 and 100.")
            seen.add(lower)
            clean.append((lower, rate, ded))
        if 0 not in seen:
            raise DomainError("The first bracket must start at 0.")
        org = request.user.organization
        ef = request.data.get("effective_from")
        try:
            eff = date.fromisoformat(ef) if ef else None
        except ValueError:
            raise DomainError("The effective date is not a valid date.")
        current = services.ensure_brackets(org)
        if eff is None:
            eff = current[0].effective_from                   # no date given: edit the table in force today in place
        TaxBracket.objects.filter(organization=org, effective_from=eff).delete()
        TaxBracket.objects.bulk_create([TaxBracket(organization=org, lower=a, rate=b, deduction=c, effective_from=eff, is_default=False) for a, b, c in clean])
        record_audit(request.user, "payroll.tax_table", None, organization=org, brackets=len(clean), effective_from=str(eff))
        return Response(s.BracketSerializer(services.ensure_brackets(org), many=True).data)


class PayrollViewSet(_Scoped, _Hr):
    queryset = PayrollRun.objects.select_related("unit").annotate(_n=Count("lines"))
    serializer_class = s.RunSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    write_roles = HR + PAY
    action_roles = {"approve": PAY, "pay": PAY, "remit": PAY}

    def create(self, request, *a, **k):
        unit = None
        if request.data.get("unit"):
            unit = services.unit_scope(request.user, HrUnit.objects.filter(organization=request.user.organization, is_active=True), "pk").filter(pk=request.data.get("unit")).first()
            if unit is None:
                raise DomainError("Unknown unit, or you do not manage it.")
        elif request.user.hr_units.exists():
            raise DomainError("Choose the unit to run payroll for.")
        run = services.create_run(request.user.organization, request.data.get("year"), request.data.get("month"), request.user, unit)
        return Response(s.RunSerializer(run).data, status=201)

    def partial_update(self, request, *a, **k):
        raise DomainError("A payroll cannot be edited directly. Adjust a line, or delete the draft and make it again.")

    update = partial_update

    def retrieve(self, request, *a, **k):
        run = self.get_object()
        d = s.RunSerializer(run).data
        d["lines"] = s.LineSerializer(run.lines.all(), many=True).data
        return Response(d)

    def perform_destroy(self, instance):
        services.delete_run(instance, self.request.user)

    @action(detail=True, methods=["patch"], url_path=r"lines/(?P<line_id>\d+)")
    def line(self, request, pk=None, line_id=None):
        run = self.get_object()
        ln = PayrollLine.objects.filter(run=run, pk=line_id).select_related("employee").first()
        if ln is None:
            raise DomainError("Unknown line.")
        d = request.data
        ln = services.update_line(ln, d.get("overtime", ln.overtime), d.get("other_deduction", ln.other_deduction), request.user)
        return Response(s.LineSerializer(ln).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        from apps.core.approvals import gate
        run = self.get_object()
        blocked = gate(request, "payroll.approve", f"payroll:{run.pk}", run.net_pay, f"Approve payroll {run.number}")
        if blocked:
            return blocked
        return Response(s.RunSerializer(services.approve_run(run, request.user)).data)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        from apps.core.approvals import gate
        d = request.data
        run = self.get_object()
        blocked = gate(request, "payroll.pay", f"payrollpay:{run.pk}", run.net_pay, f"Pay payroll {run.number}")
        if blocked:
            return blocked
        return Response(s.RunSerializer(services.pay_run(run, d.get("method", "bank_transfer"), _day(d), request.user)).data)

    @action(detail=True, methods=["post"])
    def remit(self, request, pk=None):
        d = request.data
        return Response(s.RunSerializer(services.remit_run(self.get_object(), d.get("method", "bank_transfer"), _day(d), request.user)).data)


def _day(d):
    try:
        return date.fromisoformat(d.get("date") or str(date.today()))
    except ValueError:
        raise DomainError("Enter a valid date.")


class HrSummary(APIView):
    permission_classes = _Hr.permission_classes
    module_key = "hr"

    def get(self, request):
        org = request.user.organization
        unit = request.query_params.get("unit")
        emps = services.unit_scope(request.user, Employee.objects.filter(organization=org))
        if unit:
            emps = emps.filter(unit_id=unit)
        leaves = services.unit_scope(request.user, LeaveRequest.objects.filter(organization=org), "employee__unit")
        if unit:
            leaves = leaves.filter(employee__unit_id=unit)
        act = emps.exclude(status="terminated")
        by_dept = list(act.values("department__name").annotate(n=Count("id")).order_by("-n"))
        last = services.unit_scope(request.user, PayrollRun.objects.filter(organization=org)).first()
        return Response({
            "headcount": act.count(), "on_leave_today": leaves.filter(status="approved", start_date__lte=date.today(), end_date__gte=date.today()).count(),
            "pending_leave": leaves.filter(status="pending").count(),
            "left_this_year": emps.filter(end_date__year=date.today().year).count(),
            "by_department": [{"name": r["department__name"] or "No department", "count": r["n"]} for r in by_dept],
            "by_type": list(act.values("employment_type").annotate(n=Count("id"))),
            "monthly_basic": sum((e.basic_salary for e in act), services.ZERO),
            "last_payroll": s.RunSerializer(last).data if last else None,
        })

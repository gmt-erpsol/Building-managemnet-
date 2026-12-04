from datetime import date

from django.db.models import Count, Q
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
from .models import AttendanceRecord, Department, Employee, EmployeeComponent, LeaveRequest, PayComponent, PayrollLine, PayrollRun, TaxBracket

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


class DepartmentViewSet(_Hr):
    queryset = Department.objects.annotate(_n=Count("employees", filter=~Q(employees__status="terminated")))
    serializer_class = s.DepartmentSerializer

    def perform_destroy(self, instance):
        if instance.employees.exists():
            raise DomainError("This department has employees. Move them first or switch the department off.")
        super().perform_destroy(instance)


class EmployeeViewSet(_Hr):
    queryset = Employee.objects.select_related("department").prefetch_related("leaves", "components__component")
    serializer_class = s.EmployeeSerializer
    filterset_fields = ["status", "department", "employment_type"]
    search_fields = ["full_name", "employee_no", "phone", "job_title"]

    def perform_create(self, serializer):
        from django.db import transaction
        with transaction.atomic():
            no = (serializer.validated_data.get("employee_no") or "").strip() or services.next_employee_no(self.request.user.organization)
            obj = serializer.save(organization=self.request.user.organization, employee_no=no)
            services.save_employee_components(obj, self.request.data.get("components"))
            services.give_defaults_to_employee(obj)
        record_audit(self.request.user, "create", obj)

    def perform_update(self, serializer):
        from django.db import transaction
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


class LeaveViewSet(_Hr):
    queryset = LeaveRequest.objects.select_related("employee")
    serializer_class = s.LeaveSerializer
    filterset_fields = ["status", "employee", "kind"]
    action_roles = {"approve": HR, "reject": HR, "cancel": HR}

    def create(self, request, *a, **k):
        d = request.data
        emp = Employee.objects.filter(organization=request.user.organization, pk=d.get("employee")).first()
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


class AttendanceViewSet(_Hr):
    queryset = AttendanceRecord.objects.select_related("employee")
    serializer_class = s.AttendanceSerializer
    filterset_fields = ["employee", "status", "date"]

    def create(self, request, *a, **k):
        d = request.data
        emp = Employee.objects.filter(organization=request.user.organization, pk=d.get("employee")).first()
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
        for e in Employee.objects.filter(organization=request.user.organization, status="active", hire_date__lte=day):
            _, made = AttendanceRecord.objects.get_or_create(employee=e, date=day, defaults={"organization": request.user.organization, "status": status})
            n += made
        return Response({"created": n})

    def perform_destroy(self, instance):
        super().perform_destroy(instance)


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


class PayrollViewSet(_Hr):
    queryset = PayrollRun.objects.annotate(_n=Count("lines"))
    serializer_class = s.RunSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    write_roles = HR + PAY
    action_roles = {"approve": PAY, "pay": PAY, "remit": PAY}

    def create(self, request, *a, **k):
        run = services.create_run(request.user.organization, request.data.get("year"), request.data.get("month"), request.user)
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
        return Response(s.RunSerializer(services.approve_run(self.get_object(), request.user)).data)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        d = request.data
        return Response(s.RunSerializer(services.pay_run(self.get_object(), d.get("method", "bank_transfer"), _day(d), request.user)).data)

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
        emps = Employee.objects.filter(organization=org)
        act = emps.exclude(status="terminated")
        by_dept = list(act.values("department__name").annotate(n=Count("id")).order_by("-n"))
        last = PayrollRun.objects.filter(organization=org).first()
        return Response({
            "headcount": act.count(), "on_leave_today": LeaveRequest.objects.filter(organization=org, status="approved", start_date__lte=date.today(), end_date__gte=date.today()).count(),
            "pending_leave": LeaveRequest.objects.filter(organization=org, status="pending").count(),
            "left_this_year": emps.filter(end_date__year=date.today().year).count(),
            "by_department": [{"name": r["department__name"] or "No department", "count": r["n"]} for r in by_dept],
            "by_type": list(act.values("employment_type").annotate(n=Count("id"))),
            "monthly_basic": sum((e.basic_salary for e in act), services.ZERO),
            "last_payroll": s.RunSerializer(last).data if last else None,
        })

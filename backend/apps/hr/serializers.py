from rest_framework import serializers

from apps.core.api import OrgModelSerializer

from . import services
from .models import AttendanceRecord, Department, Employee, EmployeeComponent, LeaveRequest, PayComponent, PayrollLine, PayrollRun, TaxBracket


class DepartmentSerializer(OrgModelSerializer):
    employees = serializers.SerializerMethodField()

    class Meta:
        model = Department
        fields = ["id", "name", "is_active", "employees"]

    def get_employees(self, d):
        return d.employees.exclude(status="terminated").count()


class EmployeeSerializer(OrgModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True, default="")
    employee_no = serializers.CharField(required=False, allow_blank=True)
    leave = serializers.SerializerMethodField()
    component_values = serializers.SerializerMethodField()
    pension_preview = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = "__all__"
        read_only_fields = ("organization",)

    def get_leave(self, e):
        return services.leave_balance(e)

    def get_component_values(self, e):
        """Every active pay component of the company with this employee's amount (0 when none has been set): the extra fields of the employee record."""
        vals = {ec.component_id: ec.amount for ec in EmployeeComponent.objects.filter(employee=e)}
        return [{"component": c.id, "name": c.name, "kind": c.kind, "calc": c.calc, "taxable": c.taxable, "amount": vals.get(c.id, 0)}
                for c in PayComponent.objects.filter(organization_id=e.organization_id, is_active=True)]

    def get_pension_preview(self, e):
        """Monthly pension on a full month: employee share (withheld) and employer share (paid on top)."""
        from apps.core.settings_store import get_setting
        ee, er = services.D(get_setting(e.organization, "hr.pension_employee_percent")), services.D(get_setting(e.organization, "hr.pension_employer_percent"))
        base = services.D(e.basic_salary) + sum((a for c, a in services.component_amounts(e) if c.kind == "earning" and c.pension_applies), services.ZERO)
        on = e.pension_applies
        return {"applies": on, "employee_percent": ee, "employer_percent": er,
                "employee": services.q2(base * ee / 100) if on else services.ZERO, "employer": services.q2(base * er / 100) if on else services.ZERO}

    def validate(self, a):
        org = self.context["request"].user.organization
        d = a.get("department")
        if d is not None and d.organization_id != org.id:
            raise serializers.ValidationError("Unknown department.")
        for k in ("basic_salary", "allowance_taxable", "allowance_nontaxable"):
            if a.get(k) is not None and a[k] < 0:
                raise serializers.ValidationError({k: "Cannot be negative."})
        if a.get("end_date") and a.get("hire_date") and a["end_date"] < a["hire_date"]:
            raise serializers.ValidationError({"end_date": "Before the hire date."})
        return a


class LeaveSerializer(OrgModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    employee_no = serializers.CharField(source="employee.employee_no", read_only=True)

    class Meta:
        model = LeaveRequest
        fields = ["id", "employee", "employee_name", "employee_no", "kind", "start_date", "end_date", "days", "reason", "status", "decided_at", "created_at"]
        read_only_fields = ("status", "decided_at", "created_at", "days")


class AttendanceSerializer(OrgModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    employee_no = serializers.CharField(source="employee.employee_no", read_only=True)

    class Meta:
        model = AttendanceRecord
        fields = ["id", "employee", "employee_name", "employee_no", "date", "status", "note"]


class BracketSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaxBracket
        fields = ["lower", "rate", "deduction", "effective_from", "is_default"]


class LineSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayrollLine
        exclude = ["organization", "run"]


class RunSerializer(serializers.ModelSerializer):
    employees = serializers.SerializerMethodField()
    warnings = serializers.SerializerMethodField()

    class Meta:
        model = PayrollRun
        exclude = ["organization", "created_by"]

    def get_employees(self, r):
        return r.lines.count()

    def get_warnings(self, r):
        from calendar import monthrange
        from datetime import date
        from .services import table_warnings
        out = [f"{x['employee_no']} {x['name']} was left out: {x['reason']}" for x in (r.skipped or [])]
        if r.status == "draft":
            out += table_warnings(r.organization, date(r.year, r.month, monthrange(r.year, r.month)[1]))
        return out


class PayComponentSerializer(OrgModelSerializer):
    class Meta:
        model = PayComponent
        fields = ["id", "name", "kind", "calc", "taxable", "pension_applies", "default_amount", "is_active"]

    def validate(self, a):
        if a.get("default_amount") is not None and a["default_amount"] < 0:
            raise serializers.ValidationError({"default_amount": "Cannot be negative."})
        if a.get("calc") == "percent_basic" and (a.get("default_amount") or 0) > 100:
            raise serializers.ValidationError({"default_amount": "A percent cannot be more than 100."})
        if a.get("kind") == "deduction":
            a["pension_applies"] = False
        return a

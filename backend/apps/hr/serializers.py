from rest_framework import serializers

from apps.core.api import OrgModelSerializer

from . import services
from .models import AttendanceRecord, Department, Employee, LeaveRequest, PayrollLine, PayrollRun, TaxBracket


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

    class Meta:
        model = Employee
        fields = "__all__"
        read_only_fields = ("organization",)

    def get_leave(self, e):
        return services.leave_balance(e)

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

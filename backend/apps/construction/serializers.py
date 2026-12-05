from rest_framework import serializers

from apps.core.serializers_util import plain

from . import services
from .models import CostAllocation, CostCode, CostEntry, Project, ProgressUpdate

ProgressSerializer = plain(ProgressUpdate, read_only=("project",))
class CostCodeSerializer(plain(CostCode)):
    group = serializers.SerializerMethodField()
    group_code = serializers.SerializerMethodField()

    def get_group(self, o):
        g = o.parent or o
        return f"{g.code} {g.name}"

    def get_group_code(self, o):
        return (o.parent or o).code


AllocationSerializer = plain(CostAllocation, read_only=("cost",))
class CostSerializer(plain(CostEntry, read_only=("journal", "source", "created_by", "project", "paid", "retention_released"))):
    allocations = AllocationSerializer(many=True, read_only=True)
    outstanding = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    retention_held = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)


class ProjectSerializer(plain(Project, read_only=("status", "percent_complete", "capitalized_amount", "capitalized_at", "original_budget", "estimate_to_complete",
                                                 "capitalization_reviewed_by", "capitalization_reviewed_at"))):
    summary = serializers.SerializerMethodField()
    property_name = serializers.CharField(source="property.name", read_only=True)

    def get_summary(self, p):
        return services.summary(p)

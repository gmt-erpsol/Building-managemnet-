from rest_framework import serializers

from apps.core import approvals

from .models import Request, RequestEvent, RequestLine, RequestLink


class LineSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source="item.name", read_only=True, default="")

    class Meta:
        model = RequestLine
        fields = ["id", "item", "item_name", "description", "qty", "unit", "est_price", "fulfilled_qty"]


class LinkSerializer(serializers.ModelSerializer):
    class Meta:
        model = RequestLink
        fields = ["id", "kind", "ref_id", "ref_no", "note", "created_at"]


class EventSerializer(serializers.ModelSerializer):
    by_name = serializers.SerializerMethodField()

    class Meta:
        model = RequestEvent
        fields = ["id", "action", "by_name", "note", "at"]

    def get_by_name(self, o):
        return (o.by.get_full_name() or o.by.username) if o.by_id else ""


class RequestSerializer(serializers.ModelSerializer):
    requester_name = serializers.SerializerMethodField()
    approver_label = serializers.SerializerMethodField()
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    outlet_name = serializers.CharField(source="outlet.name", read_only=True, default="")
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True, default="")
    to_warehouse_name = serializers.CharField(source="to_warehouse.name", read_only=True, default="")
    can_decide = serializers.SerializerMethodField()
    lines = LineSerializer(many=True, read_only=True)
    links = LinkSerializer(many=True, read_only=True)
    events = EventSerializer(many=True, read_only=True)

    class Meta:
        model = Request
        fields = ["id", "number", "kind", "kind_label", "title", "status", "status_label", "source", "requester", "requester_name", "department", "outlet", "outlet_name",
                  "warehouse", "warehouse_name", "to_warehouse", "to_warehouse_name", "project", "unit", "needed_by", "justification", "amount", "approver_role",
                  "approver_label", "decided_at", "decision_note", "created_at", "can_decide", "lines", "links", "events"]
        read_only_fields = fields

    def get_requester_name(self, o):
        return (o.requester.get_full_name() or o.requester.username) if o.requester_id else ""

    def get_approver_label(self, o):
        return approvals.role_label(o.organization, o.approver_role) if o.approver_role else ""

    def get_can_decide(self, o):
        u = self.context["request"].user
        return o.status == Request.Status.SUBMITTED and approvals.is_approver(u, o.approver_role) and (o.requester_id != u.pk or u.role == "company_admin")


class RequestListSerializer(RequestSerializer):
    class Meta(RequestSerializer.Meta):
        fields = [f for f in RequestSerializer.Meta.fields if f not in ("lines", "links", "events")]
        read_only_fields = fields

from datetime import date

from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.models import Role
from apps.core.permissions import ModuleLicensed, OrgRolePermission
from rest_framework import serializers

from . import services
from .providers import provider_status
from .models import SmsMessage


class SmsSerializer(serializers.ModelSerializer):
    class Meta:
        model = SmsMessage
        fields = ["id", "to", "body", "status", "provider", "error", "kind", "created_at", "sent_at"]


class SmsViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = SmsMessage.objects.all()
    serializer_class = SmsSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "sms"
    write_roles = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER, Role.ACCOUNTANT, Role.FINANCE_MANAGER, Role.LEASING_OFFICER, Role.HOTEL_MANAGER, Role.RECEPTIONIST)
    action_roles = {"send": write_roles, "reminders": (Role.ACCOUNTANT, Role.FINANCE_MANAGER, Role.MALL_MANAGER, Role.PROPERTY_MANAGER)}
    filterset_fields = ["status", "kind"]
    search_fields = ["to", "body"]

    def get_queryset(self):
        oid = self.request.user.organization_id
        return super().get_queryset().filter(organization_id=oid) if oid else SmsMessage.objects.none()

    @action(detail=False, methods=["get"])
    def status(self, request):
        return Response(provider_status())

    @action(detail=False, methods=["post"])
    def send(self, request):
        m = services.send_sms(request.user.organization, request.data.get("to", ""), request.data.get("body", ""), request.user)
        return Response(SmsSerializer(m).data, status=201)

    @action(detail=False, methods=["post"])
    def reminders(self, request):
        as_of = date.fromisoformat(request.data["as_of"]) if request.data.get("as_of") else date.today()
        return Response(services.send_rent_reminders(request.user.organization, as_of, int(request.data.get("days_before", 3)), request.user), status=201)

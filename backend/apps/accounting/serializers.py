from rest_framework import serializers

from apps.core.api import OrgModelSerializer

from .models import (Account, AccountingPeriod, AccountingSettings, AccountMapping, BankAccount, ConfigChange, CostCenter, FiscalYear, JournalEntry,
                     JournalLine, PostingRule, PostingRuleLine, TaxRate)
from .services import create_journal


def _plain(model):
    class S(OrgModelSerializer):
        class Meta:
            fields = "__all__"
            read_only_fields = ("organization",)
    S.Meta.model = model
    S.__name__ = f"{model.__name__}Serializer"
    return S


class AccountSerializer(OrgModelSerializer):
    class Meta:
        model = Account
        fields = "__all__"
        read_only_fields = ("organization",)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        inst = self.instance
        if inst is None:
            return attrs
        if "type" in attrs and attrs["type"] != inst.type and JournalLine.objects.filter(account=inst).exists():
            raise serializers.ValidationError({"type": "This account has posted transactions; its type cannot change."})
        if ("is_active" in attrs and not attrs["is_active"]) or ("is_postable" in attrs and not attrs["is_postable"]):
            if AccountMapping.objects.filter(account=inst).exists() or PostingRuleLine.objects.filter(account=inst, rule__status__in=("active", "pending")).exists():
                raise serializers.ValidationError("This account is used by a default account or an active posting rule; point those elsewhere first.")
        return attrs


class FiscalYearSerializer(OrgModelSerializer):
    class Meta:
        model = FiscalYear
        fields = "__all__"
        read_only_fields = ("organization", "is_closed")          # closing and reopening go through the Close year / Reopen year actions

    def validate(self, attrs):
        attrs = super().validate(attrs)
        g = lambda k: attrs.get(k, getattr(self.instance, k, None))
        start, end = g("start_date"), g("end_date")
        if start and end:
            if end <= start:
                raise serializers.ValidationError({"end_date": "The year must end after it starts."})
            org = self.context["request"].user.organization
            clash = FiscalYear.objects.filter(organization=org, start_date__lte=end, end_date__gte=start)
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError("This fiscal year overlaps another one (%s)." % clash.first().name)
        return attrs


class AccountingPeriodSerializer(OrgModelSerializer):
    class Meta:
        model = AccountingPeriod
        fields = "__all__"
        read_only_fields = ("organization",)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        g = lambda k: attrs.get(k, getattr(self.instance, k, None))
        start, end, fy = g("start_date"), g("end_date"), g("fiscal_year")
        if start and end:
            if end < start:
                raise serializers.ValidationError({"end_date": "The period must end on or after its start."})
            if fy is not None and (start < fy.start_date or end > fy.end_date):
                raise serializers.ValidationError("The period must lie inside its fiscal year (%s to %s)." % (fy.start_date, fy.end_date))
            org = self.context["request"].user.organization
            clash = AccountingPeriod.objects.filter(organization=org, start_date__lte=end, end_date__gte=start)
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError("This period overlaps another period (%s)." % clash.first().name)
        if fy is not None and fy.is_closed and g("is_closed") is False:
            raise serializers.ValidationError("The fiscal year is closed; re-open the year first.")
        return attrs
CostCenterSerializer = _plain(CostCenter)
BankAccountSerializer = _plain(BankAccount)
AccountMappingSerializer = _plain(AccountMapping)
TaxRateSerializer = _plain(TaxRate)


class JournalLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = JournalLine
        fields = ["id", "account", "debit", "credit", "description", "cost_center", "property", "building", "floor"]


class JournalEntrySerializer(OrgModelSerializer):
    lines = JournalLineSerializer(many=True)

    class Meta:
        model = JournalEntry
        fields = ["id", "number", "date", "memo", "status", "source_type", "source_id", "idempotency_key",
                  "reversal_of", "posted_at", "created_at", "lines", "rule_id", "rule_version", "posting_trace"]
        # the origin of a journal is set by the system: a person typing a journal can never claim to be an invoice or reuse a system key
        read_only_fields = ["number", "status", "reversal_of", "posted_at", "created_at", "rule_id", "rule_version", "posting_trace",
                            "source_type", "source_id", "idempotency_key"]

    def validate_lines(self, lines):
        org_id = self.context["request"].user.organization_id
        for ln in lines:
            for fld in ("account", "cost_center", "property", "building", "floor"):
                obj = ln.get(fld)
                if obj is not None and getattr(obj, "organization_id", org_id) != org_id:
                    raise serializers.ValidationError("Invalid reference.")
            fl, bl = ln.get("floor"), ln.get("building")
            if fl is not None and bl is not None and fl.building_id != bl.id:
                raise serializers.ValidationError("The floor does not belong to the building.")
        return lines

    def create(self, validated):
        req = self.context["request"]
        lines = [{**l} for l in validated.pop("lines")]
        return create_journal(
            organization=req.user.organization, date=validated["date"], lines=lines,
            memo=validated.get("memo", ""), user=req.user, source_type="manual", source_id="", idempotency_key=None, post=False)


class PostingRuleLineSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source="account.code", read_only=True, default="")
    account_name = serializers.CharField(source="account.name", read_only=True, default="")

    class Meta:
        model = PostingRuleLine
        fields = ["id", "side", "role", "account", "account_key", "account_code", "account_name", "order"]


class PostingRuleSerializer(serializers.ModelSerializer):
    lines = PostingRuleLineSerializer(many=True, read_only=True)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True, default="")
    approved_by_name = serializers.CharField(source="approved_by.username", read_only=True, default="")

    class Meta:
        model = PostingRule
        fields = ["id", "event", "name", "description", "status", "priority", "conditions", "effective_from", "effective_to", "version", "supersedes",
                  "is_default", "created_by_name", "approved_by_name", "approved_at", "created_at", "lines"]


class AccountingSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccountingSettings
        fields = ["inventory_valuation", "require_rule_approval", "require_capitalization_review", "default_asset_life_months", "base_currency", "tin", "prices_include_tax", "rent_vat_absorbed", "vat_mode", "setup_completed",
                  "wht_mode", "wht_supplier_code", "wht_tenant_code", "wht_no_tin_percent", "wht_allow_override", "manual_journal_no_self_post"]


class ConfigChangeSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.username", read_only=True, default="")

    class Meta:
        model = ConfigChange
        fields = ["id", "kind", "target", "action", "before", "after", "user_name", "created_at"]

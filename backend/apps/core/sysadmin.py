"""System administration for the company administrator: custom roles, permission levels, approval workflows, settings, audit trail."""
from datetime import datetime

from django.db import transaction
from django.db.models import Q
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.routers import SimpleRouter
from rest_framework.views import APIView

from . import approvals
from .exceptions import DomainError
from .models import (MODULE_KEYS, PERMISSION_LEVELS, PORTAL_ROLES, ApprovalCase, ApprovalPolicy, ApprovalRequest, AuditLog, CustomRole, ModuleEntitlement,
                     Role, RolePermission, User, record_audit)
from .settings_store import OWNER_ONLY, SETTINGS, all_settings, set_settings
from .users_admin import STAFF_VALUES, IsCompanyAdmin

LEVELS = [v for v, _ in PERMISSION_LEVELS]
MODULE_LABELS = {m: m.replace("_", " ").title() for m in MODULE_KEYS}


def _org(request):
    return request.user.organization


class Admin(APIView):
    permission_classes = [IsAuthenticated, IsCompanyAdmin]


# ------------------------------------------------------------------ roles
class CustomRoleSerializer(serializers.ModelSerializer):
    user_count = serializers.SerializerMethodField()
    base_role_label = serializers.SerializerMethodField()

    class Meta:
        model = CustomRole
        fields = ["id", "code", "name", "description", "base_role", "base_role_label", "is_active", "user_count"]

    def get_user_count(self, r):
        return r.users.count()

    def get_base_role_label(self, r):
        return Role(r.base_role).label if r.base_role in Role.values else r.base_role

    def validate_code(self, v):
        if v in Role.values:
            raise serializers.ValidationError("This code is used by a built-in role. Choose another.")
        return v

    def validate_base_role(self, v):
        if v not in STAFF_VALUES or v == Role.COMPANY_ADMIN:
            raise serializers.ValidationError("Choose a staff role (other than Company Administrator) to start from.")
        return v


class CustomRoleViewSet(viewsets.ModelViewSet):
    queryset = CustomRole.objects.all()
    serializer_class = CustomRoleSerializer
    permission_classes = [IsAuthenticated, IsCompanyAdmin]

    def get_queryset(self):
        return CustomRole.objects.filter(organization=_org(self.request)).order_by("name")

    def perform_create(self, ser):
        org = _org(self.request)
        code = ser.validated_data["code"]
        if CustomRole.objects.filter(organization=org, code=code).exists():
            raise DomainError("A role with this code already exists.")
        obj = ser.save(organization=org)
        record_audit(self.request.user, "role.create", obj, code=obj.code)

    def perform_update(self, ser):
        if ser.validated_data.get("is_active") is False and ser.instance.users.exists():
            raise DomainError("Move the users of this role to another role before switching it off.")
        obj = ser.save()
        record_audit(self.request.user, "role.update", obj, code=obj.code)

    def perform_destroy(self, obj):
        if obj.users.exists():
            raise DomainError("Move the users of this role to another role before deleting it.")
        RolePermission.objects.filter(organization=obj.organization, role_code=obj.code).delete()
        ApprovalPolicy.objects.filter(organization=obj.organization, approver_role=obj.code).update(is_active=False)
        record_audit(self.request.user, "role.delete", obj, code=obj.code)
        obj.delete()


class RoleCatalogue(Admin):
    def get(self, request):
        org = _org(request)
        counts = {}
        for u in User.objects.filter(organization=org, custom_role__isnull=True).values_list("role", flat=True):
            counts[u] = counts.get(u, 0) + 1
        out = [{"code": v, "name": Role(v).label, "custom": False, "base_role": v, "user_count": counts.get(v, 0), "editable": v != Role.COMPANY_ADMIN}
               for v in Role.values if Role(v) not in PORTAL_ROLES]
        out += [{"id": r.id, "code": r.code, "name": r.name, "custom": True, "base_role": r.base_role, "user_count": r.users.count(), "editable": True, "is_active": r.is_active}
                for r in CustomRole.objects.filter(organization=org).order_by("name")]
        return Response(out)


# ------------------------------------------------------------------ permissions
def _check_role(org, code):
    if code == Role.COMPANY_ADMIN:
        raise DomainError("The company administrator always has full control and cannot be restricted.")
    if code in Role.values:
        if Role(code) in PORTAL_ROLES:
            raise DomainError("Tenant and guest logins use the portals, not this screen.")
    elif not CustomRole.objects.filter(organization=org, code=code).exists():
        raise DomainError("Unknown role.")


class PermissionView(Admin):
    def get(self, request):
        org = _org(request)
        code = request.query_params.get("role", "")
        _check_role(org, code)
        rows = {r.module: r.level for r in RolePermission.objects.filter(organization=org, role_code=code)}
        licensed = set(ModuleEntitlement.objects.filter(organization=org, enabled=True).values_list("module", flat=True))
        from .permissions import READ_DEFAULT
        cr = CustomRole.objects.filter(organization=org, code=code).first()
        base = cr.base_role if cr else code
        def standard(m):    # what "Standard" means for this role in this module: it can read it (or not); changes follow the role's own duties
            allowed = READ_DEFAULT.get(m, set())
            return "read" if base in {str(x.value) if hasattr(x, "value") else str(x) for x in allowed} else "none"
        return Response({"role": code, "modules": [{"module": m, "label": MODULE_LABELS[m], "licensed": m in licensed, "level": rows.get(m, "default"), "standard": standard(m)} for m in MODULE_KEYS],
                         "levels": [{"value": v, "label": l} for v, l in PERMISSION_LEVELS]})

    @transaction.atomic
    def put(self, request):
        org = _org(request)
        code = request.data.get("role", "")
        _check_role(org, code)
        levels = request.data.get("levels") or {}
        before = {r.module: r.level for r in RolePermission.objects.filter(organization=org, role_code=code)}
        for m, lv in levels.items():
            if m not in MODULE_KEYS:
                raise DomainError(f"Unknown module '{m}'.")
            if lv == "default":
                RolePermission.objects.filter(organization=org, role_code=code, module=m).delete()
            elif lv in LEVELS:
                RolePermission.objects.update_or_create(organization=org, role_code=code, module=m, defaults={"level": lv})
            else:
                raise DomainError(f"Unknown level '{lv}'.")
        after = {r.module: r.level for r in RolePermission.objects.filter(organization=org, role_code=code)}
        record_audit(request.user, "permissions.update", None, organization=org, role=code, before=before, after=after)
        return Response({"ok": True, "levels": after})


class PermissionMatrix(Admin):
    def get(self, request):
        org = _org(request)
        rows = {}
        for r in RolePermission.objects.filter(organization=org):
            rows.setdefault(r.role_code, {})[r.module] = r.level
        return Response({"modules": [{"module": m, "label": MODULE_LABELS[m]} for m in MODULE_KEYS], "roles": rows})


# ------------------------------------------------------------------ workflows
class PolicySerializer(serializers.ModelSerializer):
    event_label = serializers.SerializerMethodField()
    approver_label = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalPolicy
        fields = ["id", "name", "event", "event_label", "min_amount", "approver_role", "approver_label", "is_active"]

    def get_event_label(self, p):
        return approvals.event_label(p.organization, p.event)

    def get_approver_label(self, p):
        return approvals.role_label(p.organization, p.approver_role)

    def validate(self, d):
        org = _org(self.context["request"])
        ev = d.get("event", getattr(self.instance, "event", None))
        if ev not in approvals.all_events(org):
            raise serializers.ValidationError({"event": "Choose an action from the list."})
        role = d.get("approver_role", getattr(self.instance, "approver_role", None))
        if not approvals.valid_role_code(org, role):
            raise serializers.ValidationError({"approver_role": "Choose an existing role."})
        if d.get("min_amount") is not None and d["min_amount"] < 0:
            raise serializers.ValidationError({"min_amount": "The amount cannot be negative."})
        return d


class PolicyViewSet(viewsets.ModelViewSet):
    queryset = ApprovalPolicy.objects.all()
    serializer_class = PolicySerializer
    permission_classes = [IsAuthenticated, IsCompanyAdmin]

    def get_queryset(self):
        return ApprovalPolicy.objects.filter(organization=_org(self.request)).order_by("event", "min_amount")

    def perform_create(self, ser):
        obj = ser.save(organization=_org(self.request), created_by=self.request.user)
        record_audit(self.request.user, "workflow.create", obj, event=obj.event, min_amount=str(obj.min_amount), approver=obj.approver_role)

    def perform_update(self, ser):
        obj = ser.save()
        record_audit(self.request.user, "workflow.update", obj, event=obj.event, min_amount=str(obj.min_amount), approver=obj.approver_role, active=obj.is_active)

    def perform_destroy(self, obj):
        record_audit(self.request.user, "workflow.delete", obj, event=obj.event)
        obj.delete()

    @action(detail=False, methods=["get"])
    def events(self, request):
        return Response([{"value": k, "label": v[0], "module": v[1], "automatic": k in approvals.EVENTS or k.startswith("request.")} for k, v in approvals.all_events(_org(request)).items()])


class CaseSerializer(serializers.ModelSerializer):
    in_use = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalCase
        fields = ["id", "code", "name", "module", "is_active", "in_use"]
        read_only_fields = ["code"]

    def get_in_use(self, c):
        return ApprovalPolicy.objects.filter(organization=c.organization, event=c.code).exists() or ApprovalRequest.objects.filter(organization=c.organization, event=c.code).exists()

    def validate_name(self, v):
        v = (v or "").strip()
        if len(v) < 3:
            raise serializers.ValidationError("Give the case a clear name (at least 3 letters).")
        return v


class CaseViewSet(viewsets.ModelViewSet):
    """The company's own cases that need approval. They appear in the workflow list and in Approvals -> New request."""
    queryset = ApprovalCase.objects.all()
    serializer_class = CaseSerializer
    permission_classes = [IsAuthenticated, IsCompanyAdmin]

    def get_queryset(self):
        return ApprovalCase.objects.filter(organization=_org(self.request))

    def perform_create(self, ser):
        import re as _re
        org = _org(self.request)
        base = "custom." + (_re.sub(r"[^a-z0-9]+", "_", ser.validated_data["name"].lower()).strip("_") or "case")[:28]
        code, n = base, 1
        while ApprovalCase.objects.filter(organization=org, code=code).exists():
            n += 1
            code = f"{base}_{n}"
        obj = ser.save(organization=org, code=code)
        record_audit(self.request.user, "approval_case.create", obj, name=obj.name)

    def perform_destroy(self, obj):
        if self.get_serializer(obj).data["in_use"]:
            raise DomainError("This case is used by a workflow or a request. Switch it off instead of deleting it.")
        record_audit(self.request.user, "approval_case.delete", obj, name=obj.name)
        obj.delete()


class RequestSerializer(serializers.ModelSerializer):
    event_label = serializers.SerializerMethodField()
    requested_by_name = serializers.CharField(source="requested_by.username", read_only=True, default="")
    decided_by_name = serializers.CharField(source="decided_by.username", read_only=True, default="")
    approver_label = serializers.SerializerMethodField()
    can_decide = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalRequest
        fields = ["id", "event", "event_label", "subject", "amount", "summary", "status", "approver_role", "approver_label", "requested_by_name",
                  "decided_by_name", "decided_at", "note", "created_at", "can_decide"]

    def get_event_label(self, r):
        return approvals.event_label(r.organization, r.event)

    def get_approver_label(self, r):
        return approvals.role_label(r.organization, r.approver_role)

    def get_can_decide(self, r):
        u = self.context["request"].user
        return r.status == "pending" and approvals.is_approver(u, r.approver_role) and (r.requested_by_id != u.pk or u.role == Role.COMPANY_ADMIN)


class ApprovalViewSet(viewsets.ReadOnlyModelViewSet):
    """Open to any signed-in staff member: they see what they asked for and what waits for their role. The company admin sees everything."""
    queryset = ApprovalRequest.objects.all()
    serializer_class = RequestSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        u = self.request.user
        if not u.organization_id or u.role in PORTAL_ROLES:
            return ApprovalRequest.objects.none()
        qs = ApprovalRequest.objects.filter(organization_id=u.organization_id).select_related("requested_by", "decided_by")
        if u.role != Role.COMPANY_ADMIN:
            qs = qs.filter(Q(requested_by=u) | Q(approver_role=approvals.role_key(u)))
        scope = self.request.query_params.get("scope")
        if scope == "waiting":
            qs = qs.filter(status="pending")
        elif scope == "mine":
            qs = qs.filter(requested_by=u)
        return qs.order_by("-id")

    @action(detail=False, methods=["get"])
    def cases(self, request):
        """Cases a person can open a request for by hand."""
        org = request.user.organization
        return Response([{"value": k, "label": v[0], "module": v[1]} for k, v in approvals.all_events(org).items() if approvals.is_manual(k) and not k.startswith("request.")])

    @action(detail=False, methods=["post"], url_path="new")
    def new(self, request):
        if not request.user.organization_id or request.user.role in PORTAL_ROLES:
            raise DomainError("Requests are for staff.")
        d = request.data
        r = approvals.open_request(request.user, d.get("event"), d.get("amount") or 0, d.get("summary", ""))
        return Response(RequestSerializer(r, context={"request": request}).data, status=201)

    @action(detail=True, methods=["post"])
    def done(self, request, pk=None):
        """The requester marks an approved manual request as carried out (so it is not left open)."""
        r = self.get_object()
        if r.requested_by_id != request.user.pk and request.user.role != Role.COMPANY_ADMIN:
            raise DomainError("Only the person who asked can close it.")
        if r.status != "approved":
            raise DomainError("Only an approved request can be marked as done.")
        r.status = "used"
        r.save(update_fields=["status"])
        record_audit(request.user, "approval.used", r, event=r.event, subject=r.subject)
        return Response(RequestSerializer(r, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return Response(RequestSerializer(approvals.decide(self.get_object(), request.user, True, request.data.get("note", "")), context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return Response(RequestSerializer(approvals.decide(self.get_object(), request.user, False, request.data.get("note", "")), context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        r = self.get_object()
        if r.requested_by_id != request.user.pk and request.user.role != Role.COMPANY_ADMIN:
            raise DomainError("Only the person who asked can cancel a request.")
        if r.status != "pending":
            raise DomainError("Only waiting requests can be cancelled.")
        r.status = "cancelled"
        r.save(update_fields=["status"])
        record_audit(request.user, "approval.cancelled", r)
        return Response(RequestSerializer(r, context={"request": request}).data)


# ------------------------------------------------------------------ settings, audit, overview
COMPANY_FIELDS = ["name", "legal_name", "tin", "vat_number", "registration_no", "address", "city", "country", "phone", "email", "website",
                  "default_currency", "default_language"]


class CompanyView(Admin):
    """The company's own profile: the root of everything else (company -> property -> building -> floor -> unit)."""

    def _out(self, org):
        from .models import Language
        d = {k: getattr(org, k) for k in COMPANY_FIELDS}
        d["slug"] = org.slug
        d["logo"] = org.logo
        d["languages"] = [[c, l] for c, l in Language.choices]
        return d

    def get(self, request):
        return Response(self._out(_org(request)))

    def patch(self, request):
        org = _org(request)
        before = {k: getattr(org, k) for k in COMPANY_FIELDS}
        for k in COMPANY_FIELDS:
            if k in request.data:
                v = request.data[k]
                v = (v or "").strip() if isinstance(v, str) or v is None else v
                if k == "name" and not v:
                    raise DomainError("The company name cannot be empty.")
                if k == "default_currency":
                    v = (v or "").upper()
                    if len(v) != 3 or not v.isalpha():
                        raise DomainError("Currency must be a 3-letter code such as ETB or USD.")
                setattr(org, k, v)
        org.save()
        after = {k: getattr(org, k) for k in COMPANY_FIELDS}
        changes = {k: {"from": before[k], "to": after[k]} for k in COMPANY_FIELDS if before[k] != after[k]}
        if changes:
            record_audit(request.user, "company.update", None, organization=org, changes=changes)
        return Response(self._out(org))


LOGO_MAX_BYTES = 300 * 1024
_LOGO_MAGIC = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "image/gif": b"GIF8", "image/webp": b"RIFF"}


class CompanyLogoView(Admin):
    """Upload (PUT {logo: data URL}) or remove (DELETE) the company logo. Only small raster images: PNG, JPEG, WebP or GIF, up to 300 KB
    (SVG is refused because it can carry scripts)."""

    def put(self, request):
        import base64
        import binascii
        data = request.data.get("logo") or ""
        head, _, body = data.partition(",")
        mime = head[5:].split(";")[0] if head.startswith("data:") and ";base64" in head else ""
        if mime not in _LOGO_MAGIC:
            raise DomainError("The logo must be a PNG, JPEG, WebP or GIF picture.")
        try:
            raw = base64.b64decode(body, validate=True)
        except (binascii.Error, ValueError):
            raise DomainError("The logo file could not be read.")
        if len(raw) > LOGO_MAX_BYTES:
            raise DomainError("The logo is too large (%d KB). Use a picture of at most 300 KB." % (len(raw) // 1024))
        if not raw.startswith(_LOGO_MAGIC[mime]) or (mime == "image/webp" and raw[8:12] != b"WEBP"):
            raise DomainError("The file is not really a %s picture." % mime.split("/")[1].upper())
        org = _org(request)
        org.logo = data
        org.save(update_fields=["logo"])
        record_audit(request.user, "company.logo", None, organization=org, size=len(raw))
        return Response({"logo": org.logo})

    def delete(self, request):
        org = _org(request)
        org.logo = ""
        org.save(update_fields=["logo"])
        record_audit(request.user, "company.logo.remove", None, organization=org)
        return Response({"logo": ""})


class SettingsView(Admin):
    def get(self, request):
        vals = all_settings(_org(request))
        return Response([{"key": k, "group": g, "label": l, "type": t, "default": d, "help": h, "value": vals[k], "owner_only": k in OWNER_ONLY} for k, (g, l, t, d, h, _p) in SETTINGS.items()])

    def patch(self, request):
        locked = OWNER_ONLY & set((request.data.get("values") or {}).keys())
        if locked and not request.user.is_superuser:
            raise DomainError("Only the platform owner can change this setting.")
        changed = set_settings(_org(request), request.data.get("values") or {})
        if changed:
            record_audit(request.user, "settings.update", None, organization=_org(request), changes={k: {"from": a, "to": b} for k, (a, b) in changed.items()})
        return Response({"ok": True, "changed": list(changed)})


class AuditView(Admin):
    def get(self, request):
        org = _org(request)
        qs = AuditLog.objects.filter(organization=org).select_related("user").order_by("-id")
        q = request.query_params
        if q.get("action"):
            qs = qs.filter(action__icontains=q["action"])
        if q.get("user"):
            qs = qs.filter(user__username__icontains=q["user"])
        if q.get("model"):
            qs = qs.filter(model__icontains=q["model"])
        for key, lookup in (("from", "created_at__date__gte"), ("to", "created_at__date__lte")):
            if q.get(key):
                try:
                    qs = qs.filter(**{lookup: datetime.strptime(q[key], "%Y-%m-%d").date()})
                except ValueError:
                    raise DomainError("Dates must look like 2026-03-31.")
        try:
            limit = min(int(q.get("limit", 50)), 200)
            offset = max(int(q.get("offset", 0)), 0)
        except ValueError:
            raise DomainError("limit and offset must be numbers.")
        total = qs.count()
        return Response({"count": total, "results": [{"id": a.id, "when": a.created_at, "user": a.user.username if a.user else "system", "action": a.action,
                                                      "model": a.model, "object_id": a.object_id, "detail": a.detail} for a in qs[offset:offset + limit]]})


class Overview(Admin):
    def get(self, request):
        org = _org(request)
        users = User.objects.filter(organization=org).exclude(role__in=PORTAL_ROLES)
        ents = ModuleEntitlement.objects.filter(organization=org)
        return Response({
            "users_active": users.filter(is_active=True).count(), "users_disabled": users.filter(is_active=False).count(),
            "admins": users.filter(is_active=True, role=Role.COMPANY_ADMIN).count(),
            "custom_roles": CustomRole.objects.filter(organization=org).count(),
            "roles_with_overrides": RolePermission.objects.filter(organization=org).values("role_code").distinct().count(),
            "workflows_active": ApprovalPolicy.objects.filter(organization=org, is_active=True).count(),
            "approvals_waiting": ApprovalRequest.objects.filter(organization=org, status="pending").count(),
            "never_logged_in": users.filter(last_login__isnull=True, is_active=True).count(),
            "modules": [{"module": e.module, "label": MODULE_LABELS.get(e.module, e.module), "enabled": e.enabled, "valid_until": e.valid_until} for e in ents.order_by("module")],
            "recent": [{"when": a.created_at, "user": a.user.username if a.user else "system", "action": a.action} for a in AuditLog.objects.filter(organization=org).select_related("user").order_by("-id")[:8]],
        })


class DemoView(Admin):
    def get(self, request):
        from . import demo
        return Response(demo.status(_org(request)))

    def post(self, request):
        from . import demo
        act = request.data.get("action")
        if act == "generate":
            return Response(demo.generate(_org(request), request.user))
        if act == "clear":
            return Response(demo.clear(_org(request), request.user, request.data.get("confirm", "")))
        raise DomainError("Unknown action.")


router = SimpleRouter()
router.register("sysadmin/roles", CustomRoleViewSet, basename="sysadmin-roles")
router.register("sysadmin/workflows", PolicyViewSet, basename="sysadmin-workflows")
router.register("approvals", ApprovalViewSet, basename="approvals")
router.register("sysadmin/approval-cases", CaseViewSet, basename="sysadmin-approval-cases")

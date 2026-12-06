from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import mixins, viewsets

from apps.billing import services as billing
from apps.billing.models import Invoice, Payment
from apps.billing.serializers import InvoiceSerializer, PaymentSerializer
from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import PORTAL_ROLES, Role
from apps.core.permissions import ModuleLicensed, OrgRolePermission
from apps.hotel import services as hotel
from apps.hotel.models import Guest, Reservation
from apps.hotel.serializers import ReservationSerializer
from apps.leasing.models import Lease, Tenant
from apps.leasing.serializers import LeaseSerializer
from apps.maintenance import services as maint
from apps.maintenance.models import WorkOrder

from . import services
from .models import PortalAccount


class IsPortalUser(BasePermission):
    message = "Portal access only."

    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and u.role in PORTAL_ROLES and PortalAccount.objects.filter(user=u).exists())


class AccountSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    active = serializers.BooleanField(source="user.is_active", read_only=True)
    subject = serializers.SerializerMethodField()
    stay = serializers.CharField(source="reservation.number", read_only=True, default="")
    stay_password = serializers.SerializerMethodField()

    class Meta:
        model = PortalAccount
        fields = ["id", "username", "active", "tenant", "guest", "subject", "code", "must_change_password", "stay", "stay_password", "ended_at", "created_at"]

    def get_stay_password(self, a):
        """The stay password is history that the front desk may read and reprint; billing staff do not see guests' passwords."""
        req = self.context.get("request")
        u = getattr(req, "user", None)
        ok = u is not None and (u.role in (Role.COMPANY_ADMIN, Role.HOTEL_MANAGER, Role.RECEPTIONIST, Role.RESERVATION_OFFICER, Role.MALL_MANAGER) or u.is_superuser or u.custom_role_id)
        return a.stay_password if ok else ""

    def get_subject(self, a):
        return str(a.tenant) if a.tenant_id else a.guest.full_name


class AccountViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Staff-side management of portal logins."""
    queryset = PortalAccount.objects.select_related("user", "tenant", "guest", "reservation").order_by("-id")
    serializer_class = AccountSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "portals"
    # tenant logins: billing and leasing staff; guest logins: front desk. Managers do both. (_may_manage checks the kind per request)
    TENANT_ROLES = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER, Role.LEASING_OFFICER, Role.ACCOUNTANT, Role.FINANCE_MANAGER, Role.CASHIER)
    GUEST_ROLES = (Role.HOTEL_MANAGER, Role.RECEPTIONIST, Role.RESERVATION_OFFICER, Role.MALL_MANAGER)
    write_roles = tuple(dict.fromkeys(TENANT_ROLES + GUEST_ROLES))
    action_roles = {"create_account": write_roles, "deactivate": write_roles, "activate": write_roles, "set_password": write_roles, "reissue": write_roles, "stay_login": write_roles}

    def _may_manage(self, tenant_side):
        u = self.request.user
        if u.role == Role.COMPANY_ADMIN or u.is_superuser or u.custom_role_id:     # custom roles were already decided by the permission class
            return
        if u.role not in (self.TENANT_ROLES if tenant_side else self.GUEST_ROLES):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Tenant logins are handled by billing and leasing staff; guest logins by the front desk." if tenant_side
                                   else "Guest logins are handled by the front desk; tenant logins by billing and leasing staff.")

    def get_object(self):
        a = super().get_object()
        if self.action in ("set_password", "deactivate", "activate", "reissue", "destroy"):
            self._may_manage(bool(a.tenant_id))
        return a

    def get_queryset(self):
        oid = self.request.user.organization_id
        return super().get_queryset().filter(organization_id=oid) if oid else PortalAccount.objects.none()

    def perform_destroy(self, instance):
        services.delete_account(instance, self.request.user)

    @action(detail=False, methods=["post"], url_path="create")
    def create_account(self, request):
        org, d = request.user.organization, request.data
        tenant = Tenant.objects.filter(organization=org, pk=d.get("tenant")).first() if d.get("tenant") else None
        guest = Guest.objects.filter(organization=org, pk=d.get("guest")).first() if d.get("guest") else None
        if guest is not None:
            raise DomainError("Guest logins are made automatically at check-in, one for each stay. Open the reservation to print it.")
        self._may_manage(tenant is not None)
        a = services.create_account(org, d.get("username", ""), d.get("password", ""), tenant, guest, request.user)
        return Response({**AccountSerializer(a).data, "slip": services.slip(a, a.plain_password)}, status=201)

    @action(detail=True, methods=["post"])
    def reissue(self, request, pk=None):
        """New temporary password and a slip to print."""
        a = self.get_object()
        if a.reservation_id:                      # a stay login keeps its username and password: print the same slip again
            if a.ended_at:
                raise DomainError("This stay has ended, so its login is switched off.")
            return Response({**AccountSerializer(a, context={"request": request}).data, "slip": services.slip(a, a.stay_password)})
        a = services.reissue(a, request.user)
        return Response({**AccountSerializer(a).data, "slip": services.slip(a, a.plain_password)})

    @action(detail=False, methods=["post"], url_path="stay-login")
    def stay_login(self, request):
        """The login slip of a checked-in guest's stay (made now when the stay has none yet)."""
        want = request.data.get("reservation")
        qs = Reservation.objects.filter(organization_id=request.user.organization_id).select_related("hotel", "guest", "organization")
        res = (qs.filter(pk=want).first() if str(want).isdigit() else qs.filter(number=str(want)).first()) if want not in (None, "") else None
        if res is None:
            raise DomainError(f"Unknown reservation (received {want!r}).")
        self._may_manage(False)
        a = services.issue_stay_login(res, request.user)
        return Response({**AccountSerializer(a, context={"request": request}).data, "slip": services.slip(a, a.stay_password)})

    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request, pk=None):
        a = self.get_object()
        if a.ended_at:
            raise DomainError("This stay has ended, so its login is switched off.")
        services.reset_password(a, request.data.get("password", ""), request.user)
        if a.reservation_id:
            a.stay_password = request.data.get("password", "")
            a.save(update_fields=["stay_password"])
        return Response({"ok": True})

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        return Response(AccountSerializer(services.set_active(self.get_object(), False, request.user)).data)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        return Response(AccountSerializer(services.set_active(self.get_object(), True, request.user)).data)


class _P(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, IsPortalUser]
    module_key = "portals"

    @property
    def acct(self):
        return PortalAccount.objects.select_related("tenant", "guest").get(user=self.request.user)


class MeView(_P):
    def get(self, request):
        a = self.acct
        return Response({"kind": "tenant" if a.tenant_id else "guest", "name": str(a.tenant) if a.tenant_id else a.guest.full_name,
                         "must_change_password": a.must_change_password})


class InvoicesView(_P):
    def get(self, request):
        a = self.acct
        if not a.tenant_id:
            return Response([])
        return Response(InvoiceSerializer(Invoice.objects.filter(organization=a.organization, tenant=a.tenant).prefetch_related("lines"), many=True).data)


class PaymentsView(_P):
    def get(self, request):
        a = self.acct
        return Response(PaymentSerializer(Payment.objects.filter(organization=a.organization, tenant=a.tenant), many=True).data if a.tenant_id else [])


class StatementView(_P):
    def get(self, request):
        a = self.acct
        if not a.tenant_id:
            return Response({"rows": [], "closing_balance": 0})
        return Response(billing.tenant_statement(a.organization, a.tenant))


class _PortalLeaseSerializer(serializers.ModelSerializer):
    """What a tenant may see of his own lease. Internal notes, deposit bookkeeping and renewal links stay with the landlord."""
    unit_code = serializers.CharField(source="unit.code", read_only=True)

    class Meta:
        model = Lease
        fields = ["id", "contract_no", "unit", "unit_code", "start_date", "end_date", "monthly_rent", "service_charge", "security_deposit",
                  "payment_frequency", "status"]
        read_only_fields = fields


class LeasesView(_P):
    def get(self, request):
        a = self.acct
        if not a.tenant_id:
            return Response([])
        return Response(_PortalLeaseSerializer(Lease.objects.filter(organization=a.organization, tenant=a.tenant).exclude(status="draft").select_related("unit"), many=True).data)


class _WOSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkOrder
        fields = ["id", "number", "title", "description", "status", "priority", "unit", "created_at"]


class RequestsView(_P):
    def get(self, request):
        a = self.acct
        if not a.tenant_id:
            return Response([])
        # only the requests this login raised: never those of earlier or other tenants of the same unit
        return Response(_WOSerializer(WorkOrder.objects.filter(organization=a.organization, channel="portal", requested_by=request.user), many=True).data)

    def post(self, request):
        a = self.acct
        if not a.tenant_id:
            raise DomainError("Only tenants can submit maintenance requests.")
        lease = Lease.objects.filter(organization=a.organization, tenant=a.tenant, status="active", unit_id=request.data.get("unit")).select_related("unit__floor__building__property").first()
        if lease is None:
            raise DomainError("Choose one of your own leased units.")
        title = (request.data.get("title") or "").strip()
        if not title:
            raise DomainError("Please describe the problem.")
        wo = maint.create_work_order(org=a.organization, property=lease.unit.floor.building.property, unit=lease.unit, title=title[:200],
                                     description=request.data.get("description", ""), channel="portal", user=request.user)
        return Response(_WOSerializer(wo).data, status=201)


class StaysView(_P):
    def get(self, request):
        a = self.acct
        if not a.guest_id:
            return Response([])
        return Response(ReservationSerializer(Reservation.objects.filter(organization=a.organization, guest=a.guest), many=True, context={"request": request}).data)


class FolioView(_P):
    def get(self, request, pk):
        a = self.acct
        res = Reservation.objects.filter(organization=a.organization, guest_id=a.guest_id, pk=pk).first() if a.guest_id else None
        if res is None:
            raise DomainError("Reservation not found.")
        from apps.hotel import serializers as hs
        return Response({"charges": hs.ChargeSerializer(res.charges.all(), many=True).data,
                         "payments": hs.FolioPaymentSerializer(res.payments.all(), many=True).data, **hotel.folio(res)})


# ---------------------------------------------------------------------------------------------------------------
# Home cards, service requests through the Requests engine, guest food & drink orders, tenant sales declarations
def _pay_to(org):
    from apps.accounting.models import BankAccount
    return [{"name": b.name, "bank": b.bank_name, "number": b.account_number, "default": b.is_default}
            for b in BankAccount.objects.filter(organization=org, is_active=True, show_on_invoices=True).order_by("-is_default", "name")]


class HomeView(_P):
    """Everything the first screen needs, in one call: balance and how to pay, what is due, the lease or the stay."""
    def get(self, request):
        from datetime import date as _date
        a = self.acct
        org = a.organization
        from apps.reqs.models import Request as Rq
        mine = Rq.objects.filter(organization=org, requester=request.user)
        base = {"pay_to": _pay_to(org), "open_requests": mine.exclude(status__in=("closed", "cancelled", "fulfilled", "rejected")).count()}
        if a.tenant_id:
            st = billing.tenant_statement(org, a.tenant)
            inv = list(Invoice.objects.filter(organization=org, tenant=a.tenant).exclude(status__in=("paid", "void", "cancelled")).order_by("due_date"))
            leases = list(Lease.objects.filter(organization=org, tenant=a.tenant, status="active").select_related("unit"))
            from apps.hotel.models import Outlet
            outs = Outlet.objects.filter(organization=org, lease__tenant=a.tenant)
            return Response({**base, "kind": "tenant", "balance": st.get("closing_balance", 0),
                             "next_due": {"number": inv[0].number, "due_date": inv[0].due_date, "amount": inv[0].total - inv[0].amount_paid} if inv else None,
                             "open_invoices": len(inv), "overdue": sum(1 for i in inv if i.due_date < _date.today()),
                             "leases": [{"id": l.pk, "unit": l.unit.code, "end_date": l.end_date, "days_left": (l.end_date - _date.today()).days, "monthly_rent": l.monthly_rent} for l in leases],
                             "outlets": [{"id": o.pk, "name": o.name} for o in outs]})
        res = Reservation.objects.filter(organization=org, guest=a.guest, status="checked_in").select_related("room").first()
        if res is None:
            res = Reservation.objects.filter(organization=org, guest=a.guest, status="reserved").select_related("room").order_by("check_in").first()
        out = {**base, "kind": "guest", "stay": None, "balance": 0, "menu": False}
        if res:
            f = hotel.folio(res)
            out["stay"] = {"id": res.pk, "number": res.number, "status": res.status, "room": str(res.room) if res.room_id else "", "check_in": res.check_in, "check_out": res.check_out}
            out["balance"] = f.get("balance_due", 0)
            from apps.hotel.models import Outlet
            out["menu"] = res.status == "checked_in" and Outlet.objects.filter(organization=org, fnb_enabled=True, operator_type="owner", is_active=True).exists()
        return Response(out)


class ServiceRequestView(_P):
    """Tenant and guest requests that go through the Requests engine: lease renewal, notice to leave, payment notice, housekeeping, other."""
    TENANT = {"renewal": ("Lease renewal request", "property_manager", "custom"), "notice": ("Notice to vacate", "property_manager", "custom"),
              "payment": ("Payment notice", "finance_manager", "payment"), "other": ("Request", "property_manager", "custom")}
    GUEST = {"housekeeping": ("Housekeeping request", "housekeeping_supervisor", "service"), "other": ("Request", "receptionist", "custom")}

    def get(self, request):
        from apps.reqs.models import Request as Rq
        rows = Rq.objects.filter(organization=self.acct.organization, requester=request.user).order_by("-id")[:50]
        return Response([{"id": r.pk, "number": r.number, "title": r.title, "status": r.status, "status_label": r.get_status_display(), "note": r.decision_note,
                          "created_at": r.created_at} for r in rows])

    def post(self, request):
        from apps.reqs import services as rs
        a = self.acct
        d = request.data
        table = self.TENANT if a.tenant_id else self.GUEST
        kind = d.get("type") or "other"
        if kind not in table:
            raise DomainError("Choose what you need from the list.")
        label, approver, rtype = table[kind]
        text = (d.get("message") or "").strip()
        if kind in ("other", "housekeeping", "payment", "notice") and len(text) < 3:
            raise DomainError("Please write a few words about your request.")
        who = str(a.tenant) if a.tenant_id else a.guest.full_name
        extra = ""
        if kind == "payment":
            extra = f" Invoice {d.get('invoice', '')}, amount {d.get('amount', '')}, reference {d.get('reference', '')}."
        if kind in ("renewal", "notice") and d.get("lease"):
            lease = Lease.objects.filter(organization=a.organization, tenant=a.tenant, pk=d.get("lease")).first()
            if lease is None:
                raise DomainError("Choose one of your own leases.")
            extra = f" Lease {lease.contract_no}, unit {lease.unit.code}."
        req = rs.save_request(a.organization, request.user, {"kind": rtype, "title": f"{label} - {who}"[:200], "source": "portal", "justification": (text + extra).strip(),
                                                           "department": "Portal"})
        req.approver_role = approver
        req.status = "submitted"
        req.save(update_fields=["approver_role", "status"])
        rs.log(req, "submitted", request.user, "from the portal")
        return Response({"id": req.pk, "number": req.number}, status=201)


class GuestMenuView(_P):
    """Guest: what the company's cafes and restaurants offer, and place an order that is charged to the room."""
    def get(self, request):
        from apps.fnb.models import FnbOrder, MenuItem
        from apps.hotel.models import Outlet
        a = self.acct
        if not a.guest_id:
            return Response({"outlets": [], "orders": []})
        outs = Outlet.objects.filter(organization=a.organization, fnb_enabled=True, operator_type="owner", is_active=True)
        data = []
        for o in outs:
            items = MenuItem.objects.filter(outlet=o, available=True, guest_orderable=True).select_related("category")
            data.append({"id": o.pk, "name": o.name, "hours": o.opening_hours, "items": [{"id": i.pk, "name": i.name, "description": i.description, "price": i.price,
                                                                                           "category": i.category.name if i.category_id else ""} for i in items]})
        orders = FnbOrder.objects.filter(organization=a.organization, reservation__guest=a.guest, source="guest").prefetch_related("lines").order_by("-id")[:20]
        return Response({"outlets": [x for x in data if x["items"]], "orders": [{"number": o.number, "status": o.status, "total": o.total, "outlet": o.outlet.name,
                                                                                  "lines": [{"name": l.name, "qty": l.qty, "status": l.status} for l in o.lines.all()]} for o in orders]})

    def post(self, request):
        from apps.fnb import services as fs
        from apps.fnb.models import MenuItem
        from apps.hotel.models import Outlet
        a = self.acct
        d = request.data
        if not a.guest_id:
            raise DomainError("Only hotel guests can order food and drinks.")
        res = Reservation.objects.filter(organization=a.organization, guest=a.guest, status="checked_in").first()
        if res is None:
            raise DomainError("You can order once you have checked in.")
        o = Outlet.objects.filter(organization=a.organization, pk=d.get("outlet"), fnb_enabled=True, operator_type="owner", is_active=True).first()
        if o is None:
            raise DomainError("Choose a cafe or restaurant.")
        lines = [l for l in (d.get("lines") or []) if int(l.get("qty") or 0) > 0]
        if not lines:
            raise DomainError("Choose at least one item.")
        order = fs.open_order(o, request.user, "room", None, res, 1, (d.get("note") or "")[:200], source="guest")
        for l in lines:
            it = MenuItem.objects.filter(organization=a.organization, outlet=o, pk=l.get("item"), guest_orderable=True).first()
            if it is None:
                raise DomainError("One of the items is no longer on the menu.")
            fs.add_line(order, it, l.get("qty"), l.get("note", ""))
        fs.send_to_kitchen(order)
        return Response({"number": order.number, "total": order.total}, status=201)


class TenantSalesView(_P):
    """Tenant-run outlet: see the agreement, declare sales for a period, and see the rent worked out from them."""
    def _outlets(self, a):
        from apps.hotel.models import Outlet
        return Outlet.objects.filter(organization=a.organization, lease__tenant=a.tenant).select_related("terms") if a.tenant_id else Outlet.objects.none()

    def get(self, request):
        from apps.fnb.models import SalesDeclaration
        a = self.acct
        out = []
        for o in self._outlets(a):
            t = getattr(o, "terms", None)
            decl = SalesDeclaration.objects.filter(outlet=o)[:12]
            out.append({"id": o.pk, "name": o.name, "reporting": t.reporting if t else "monthly", "rent_model": t.rent_model if t else "",
                        "percent_rate": t.percent_rate if t else 0, "licence_expiry": t.licence_expiry if t else None,
                        "declarations": [{"id": x.pk, "period_start": x.period_start, "period_end": x.period_end, "gross_sales": x.gross_sales, "rent_due": x.rent_due,
                                          "fees_due": x.fees_due, "status": x.status} for x in decl]})
        return Response(out)

    def post(self, request):
        from datetime import date as _d
        from apps.fnb import services as fs
        a = self.acct
        d = request.data
        o = self._outlets(a).filter(pk=d.get("outlet")).first()
        if o is None:
            raise DomainError("Choose your outlet.")
        if not (d.get("period_start") and d.get("period_end")):
            raise DomainError("Give the first and last day of the period.")
        x = fs.declare_sales(o, _d.fromisoformat(d["period_start"]), _d.fromisoformat(d["period_end"]), d.get("gross_sales", 0), request.user, d.get("note", ""))
        return Response({"id": x.pk, "rent_due": x.rent_due, "fees_due": x.fees_due}, status=201)


class FilesView(_P):
    """Photos and slips the tenant or guest attaches to their OWN request (or maintenance report). PDF and images only, up to 10 MB."""
    from rest_framework.parsers import FormParser, MultiPartParser
    parser_classes = [MultiPartParser, FormParser]
    EXT = {"pdf", "png", "jpg", "jpeg", "webp", "gif"}

    def _own(self, a, target, pk):
        if target == "reqs.Request":
            from apps.reqs.models import Request as Rq
            return Rq.objects.filter(organization=a.organization, requester=self.request.user, pk=pk).first()
        if target == "maintenance.WorkOrder":
            return WorkOrder.objects.filter(organization=a.organization, channel="portal", requested_by=self.request.user, pk=pk).first()
        return None

    def get(self, request):
        from apps.core.models import Attachment
        a = self.acct
        t, i = request.query_params.get("target", ""), request.query_params.get("id", "")
        if not i.isdigit() or self._own(a, t, int(i)) is None:
            raise DomainError("Record not found.")
        return Response([{"id": x.id, "name": x.original_name, "size": x.size, "created_at": x.created_at}
                         for x in Attachment.objects.filter(organization=a.organization, target=t, object_id=int(i))])

    def post(self, request):
        import mimetypes, os
        from apps.core.models import Attachment, record_audit
        a = self.acct
        t, i = request.data.get("target", ""), request.data.get("id", "")
        if not str(i).isdigit() or self._own(a, t, int(i)) is None:
            raise DomainError("Record not found.")
        f = request.FILES.get("file")
        if not f:
            raise DomainError("Choose a file to attach.")
        ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""
        if ext not in self.EXT:
            raise DomainError("Send a photo (jpg, png, webp) or a PDF.")
        if f.size > 10 * 1024 * 1024:
            raise DomainError("The file is larger than 10 MB.")
        if Attachment.objects.filter(organization=a.organization, target=t, object_id=int(i)).count() >= 8:
            raise DomainError("At most 8 files can be attached to one request.")
        x = Attachment.objects.create(organization=a.organization, target=t, object_id=int(i), file=f, title=(request.data.get("title") or f.name)[:200],
                                      category=(request.data.get("category") or "Portal")[:60], original_name=os.path.basename(f.name)[:255], size=f.size,
                                      content_type=(mimetypes.guess_type(f.name)[0] or "")[:100], uploaded_by=request.user)
        record_audit(request.user, "attachment.add", x, target=t, object_id=int(i), name=x.original_name)
        return Response({"id": x.id, "name": x.original_name}, status=201)

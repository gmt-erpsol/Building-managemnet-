from datetime import date

from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.construction.models import Project
from apps.accounting.models import CostCenter
from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import Role, record_audit
from apps.core.permissions import PAYABLES_READ, ModuleLicensed, OrgRolePermission
from apps.properties.models import Property

from . import inventory
from . import serializers as s
from . import services
from .models import SupplierAdvance, PurchaseReturn, ItemGroup, Warehouse, GoodsReceipt, PurchaseOrder, StockItem, StockMovement, Supplier, SupplierBill, SupplierPayment, WithholdingRemittance

BUY = (Role.PROCUREMENT_OFFICER,)
STORE = (Role.STOREKEEPER, Role.PROCUREMENT_OFFICER, Role.MAINTENANCE_MANAGER, Role.CONSTRUCTION_MANAGER, Role.SITE_ENGINEER)
FIN = (Role.ACCOUNTANT, Role.FINANCE_MANAGER)
APPR = services.APPROVERS


def _d(v, default=None):
    return date.fromisoformat(v) if v else default


class _M:
    module_key = "procurement"


class _ReadCreate(_M, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]

    def get_queryset(self):
        oid = self.request.user.organization_id
        return super().get_queryset().filter(organization_id=oid) if oid else self.queryset.none()

    def _org_obj(self, model, pk, what):
        o = model.objects.filter(organization=self.request.user.organization, pk=pk).first()
        if o is None:
            raise DomainError(f"Unknown {what}.")
        return o


class SupplierViewSet(_M, OrgScopedViewSet):
    queryset = Supplier.objects.all()
    serializer_class = s.SupplierSerializer
    write_roles = BUY + FIN
    search_fields = ["name", "tin", "phone"]


class ItemGroupViewSet(_M, OrgScopedViewSet):
    queryset = ItemGroup.objects.all()
    serializer_class = s.ItemGroupSerializer
    write_roles = BUY + (Role.STOREKEEPER,) + FIN


class WarehouseViewSet(_M, OrgScopedViewSet):
    """Stores of the company, each optionally in a building and on a floor."""
    queryset = Warehouse.objects.select_related("building", "floor")
    serializer_class = s.WarehouseSerializer
    write_roles = BUY + (Role.STOREKEEPER,) + FIN
    filterset_fields = ["building", "floor", "is_active"]


class StockItemViewSet(_M, OrgScopedViewSet):
    queryset = StockItem.objects.all()
    serializer_class = s.StockItemSerializer
    write_roles = BUY + (Role.STOREKEEPER,)
    action_roles = {"issue": STORE, "stock_in": STORE + FIN, "transfer": STORE, "adjust": STORE + FIN, "write_off": STORE + FIN, "return_stock": STORE}
    search_fields = ["code", "name"]
    filterset_fields = ["group"]

    @action(detail=True, methods=["post"])
    def issue(self, request, pk=None):
        d = request.data
        project = self._org(Project, d.get("project")) if d.get("project") else None
        prop = self._org(Property, d.get("property")) if d.get("property") else None
        wh = self._org(Warehouse, d.get("warehouse")) if d.get("warehouse") else None
        it = services.issue_stock(self.get_object(), d.get("qty", 0), _d(d.get("date"), date.today()), d.get("reason", ""), project, prop,
                                  d.get("expense_key", "maintenance_expense"), request.user, warehouse=wh, purpose=d.get("purpose") or None,
                                  cost_center=self._org(CostCenter, d["cost_center"]) if d.get("cost_center") else None,
                                  event="stock.cogs" if d.get("purpose") == "sale" else "stock.issue")
        return Response(self.get_serializer(it).data)

    def _wh(self, d, key="warehouse"):
        return self._org(Warehouse, d[key]) if d.get(key) else inventory.default_warehouse(self.request.user.organization)

    @action(detail=True, methods=["post"])
    def transfer(self, request, pk=None):
        d = request.data
        r = inventory.transfer_stock(self.get_object(), d.get("qty", 0), self._wh(d, "from_warehouse"), self._wh(d, "to_warehouse"), _d(d.get("date"), date.today()),
                                     d.get("reason", ""), request.user)
        return Response({"item": self.get_serializer(r["item"]).data, "value": r["value"]}, status=201)

    @action(detail=True, methods=["post"])
    def adjust(self, request, pk=None):
        d = request.data
        self._finance_only_cost(d)
        r = inventory.adjust_stock(self.get_object(), self._wh(d), d.get("counted_qty", -1), _d(d.get("date"), date.today()), d.get("reason", ""), d.get("unit_cost"), request.user)
        return Response({"item": self.get_serializer(r["item"]).data, "difference": r["difference"], "value": r["value"]}, status=201)

    @action(detail=True, methods=["post"], url_path="write-off")
    def write_off(self, request, pk=None):
        d = request.data
        r = inventory.write_off_stock(self.get_object(), d.get("qty", 0), d.get("kind", "damaged"), self._wh(d), _d(d.get("date"), date.today()), d.get("reason", ""), request.user)
        return Response({"item": self.get_serializer(r["item"]).data, "value": r["value"]}, status=201)

    @action(detail=True, methods=["post"], url_path="return")
    def return_stock(self, request, pk=None):
        d = request.data
        project = self._org(Project, d.get("project")) if d.get("project") else None
        self._finance_only_cost(d)
        r = inventory.return_stock(self.get_object(), d.get("qty", 0), self._wh(d), _d(d.get("date"), date.today()), d.get("reason", ""), project,
                                   d.get("expense_key", "maintenance_expense"), d.get("unit_cost"), request.user)
        return Response({"item": self.get_serializer(r["item"]).data, "value": r["value"]}, status=201)

    @action(detail=True, methods=["post"], url_path="stock-in")
    def stock_in(self, request, pk=None):
        d = request.data
        kind = d.get("kind", "opening")
        self._finance_only_cost(d)
        if kind == "opening" and request.user.role not in FIN + (Role.COMPANY_ADMIN,):
            raise DomainError("Opening stock affects the opening balances and must be entered by finance.")
        it = services.stock_in(self.get_object(), d.get("qty", 0), d.get("unit_cost"), _d(d.get("date"), date.today()), kind,
                               d.get("reason", ""), d.get("reference", ""), request.user,
                               warehouse=self._org(Warehouse, d.get("warehouse")) if d.get("warehouse") else None)
        return Response(self.get_serializer(it).data)

    def _org(self, model, pk):
        o = model.objects.filter(organization=self.request.user.organization, pk=pk).first()
        if o is None:
            raise DomainError("Invalid reference.")
        return o

    def _finance_only_cost(self, d):
        """A free-typed unit cost creates value from nothing; only finance (or the administrator) may type one. Stores use the recorded average cost."""
        u = self.request.user
        if d.get("unit_cost") not in (None, "") and u.role not in FIN + (Role.COMPANY_ADMIN,) and not u.is_superuser:
            raise DomainError("Only finance can enter a unit cost by hand. Leave it empty to use the recorded average cost.")


class POViewSet(_ReadCreate, mixins.CreateModelMixin):
    queryset = PurchaseOrder.objects.select_related("supplier", "project").prefetch_related("lines__item", "receipts", "bills")
    serializer_class = s.POSerializer
    write_roles = BUY
    action_roles = {"approve": APPR, "receive": STORE, "cancel": BUY + APPR, "landed_cost": STORE + FIN, "return_goods": STORE + FIN}
    filterset_fields = ["status", "supplier", "project"]
    search_fields = ["number", "supplier__name"]

    def create(self, request, *a, **k):
        d, org = request.data, request.user.organization
        lines = []
        for l in d.get("lines", []):
            item = self._org_obj(StockItem, l["item"], "stock item") if l.get("item") else None
            lines.append({"item": item, "description": l.get("description", ""), "qty": l.get("qty", 0), "unit_price": l.get("unit_price", 0)})
        po = services.create_po(org=org, supplier=self._org_obj(Supplier, d.get("supplier"), "supplier"), date=_d(d.get("date"), date.today()),
                                lines=lines, expected_date=_d(d.get("expected_date")), memo=d.get("memo", ""), user=request.user,
                                project=self._org_obj(Project, d["project"], "project") if d.get("project") else None,
                                property=self._org_obj(Property, d["property"], "property") if d.get("property") else None,
                                expense_key=d.get("expense_key") or "maintenance_expense")
        return Response(s.POSerializer(po).data, status=201)

    def update(self, request, *a, **k):
        d, po = request.data, self.get_object()
        lines = []
        for l in d.get("lines", []):
            item = self._org_obj(StockItem, l["item"], "stock item") if l.get("item") else None
            lines.append({"item": item, "description": l.get("description", ""), "qty": l.get("qty", 0), "unit_price": l.get("unit_price", 0)})
        po = services.update_po(po, supplier=self._org_obj(Supplier, d.get("supplier") or po.supplier_id, "supplier"), date=_d(d.get("date"), po.date), lines=lines,
                                expected_date=_d(d.get("expected_date"), po.expected_date), memo=d.get("memo", po.memo), user=request.user,
                                project=self._org_obj(Project, d["project"], "project") if d.get("project") else None,
                                expense_key=d.get("expense_key") or None)
        return Response(s.POSerializer(po).data)

    partial_update = update

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        from apps.core.approvals import gate
        po = self.get_object()
        blocked = gate(request, "po.approve", f"po:{po.pk}", po.total, f"Approve purchase order {po.number}")
        if blocked:
            return blocked
        return Response(s.POSerializer(services.approve_po(po, request.user)).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return Response(s.POSerializer(services.cancel_po(self.get_object(), request.user)).data)

    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        po = self.get_object()
        lines = [{"line": l["line"], "qty": l["qty"]} for l in request.data.get("lines", [])]
        wh = self._org_obj(Warehouse, request.data["warehouse"], "warehouse") if request.data.get("warehouse") else None
        grn = services.receive(po, lines, _d(request.data.get("date"), date.today()), request.user, warehouse=wh)
        return Response(s.GRNSerializer(grn).data, status=201)

    @action(detail=True, methods=["post"], url_path="return")
    def return_goods(self, request, pk=None):
        po = self.get_object()
        lines = [{"line": l["line"], "qty": l["qty"]} for l in request.data.get("lines", [])]
        wh = self._org_obj(Warehouse, request.data["warehouse"], "warehouse") if request.data.get("warehouse") else None
        pr = services.return_goods(po, lines, _d(request.data.get("date"), date.today()), request.data.get("reason", ""), request.user, warehouse=wh)
        return Response(s.PurchaseReturnSerializer(pr).data, status=201)

    @action(detail=False, methods=["post"], url_path="landed-cost")
    def landed_cost(self, request):
        d = request.data
        grn = self._org_obj(GoodsReceipt, d.get("grn"), "goods receipt")
        lc = inventory.add_landed_cost(grn, d.get("amount", 0), d.get("description", ""), _d(d.get("date"), date.today()), request.user)
        return Response(s.LandedCostSerializer(lc).data, status=201)


class BillViewSet(_ReadCreate, mixins.CreateModelMixin):
    queryset = SupplierBill.objects.select_related("supplier", "po").prefetch_related("payments", "po__lines__item")
    serializer_class = s.BillSerializer
    read_roles = PAYABLES_READ
    write_roles = FIN
    action_roles = {"pay": FIN, "void_payment": FIN}
    filterset_fields = ["status", "supplier"]
    search_fields = ["number", "supplier_ref", "supplier__name"]

    def create(self, request, *a, **k):
        from apps.core.approvals import gate
        d = request.data
        blocked = gate(request, "supplier.bill", f"bill:{d.get('supplier')}:{d.get('supplier_ref', '')}", d.get("amount", 0), f"Supplier bill {d.get('supplier_ref', '')}".strip())
        if blocked:
            return blocked
        bill = services.create_bill(
            org=request.user.organization, supplier=self._org_obj(Supplier, d.get("supplier"), "supplier"), date=_d(d.get("date"), date.today()),
            due_date=_d(d.get("due_date"), _d(d.get("date"), date.today())), amount=d.get("amount", 0), supplier_ref=d.get("supplier_ref", ""),
            po=self._org_obj(PurchaseOrder, d["po"], "order") if d.get("po") else None,
            project=self._org_obj(Project, d["project"], "project") if d.get("project") else None,
            expense_key=d.get("expense_key") or None, memo=d.get("memo", ""), user=request.user, input_vat=d.get("input_vat") or 0)
        return Response(s.BillSerializer(bill).data, status=201)

    def partial_update(self, request, *a, **k):
        """A posted bill's amounts cannot be edited (they are in the books). The supplier's invoice number, the due date and the note can."""
        bill, d = self.get_object(), request.data
        extra = set(d.keys()) - {"supplier_ref", "due_date", "memo"}
        if extra:
            raise DomainError("Only the supplier's invoice number, the due date and the note can be changed on a posted bill. To correct amounts, return the goods or ask finance.")
        ref = (d.get("supplier_ref", bill.supplier_ref) or "").strip()
        if ref and SupplierBill.objects.filter(organization=bill.organization, supplier=bill.supplier, supplier_ref=ref).exclude(pk=bill.pk).exists():
            raise DomainError(f"Bill {ref} from {bill.supplier} was already entered.")
        due = _d(d.get("due_date"), bill.due_date)
        if due < bill.date:
            raise DomainError("Due date cannot be before the bill date.")
        before = (bill.supplier_ref, bill.due_date, bill.memo)
        bill.supplier_ref, bill.due_date, bill.memo = ref, due, str(d.get("memo", bill.memo))[:300]
        bill.save(update_fields=["supplier_ref", "due_date", "memo"])
        record_audit(request.user, "bill.update", bill, was=[str(x) for x in before])
        return Response(s.BillSerializer(bill).data)

    update = partial_update

    @action(detail=True, methods=["get"], url_path="withholding-due")
    def withholding_due(self, request, pk=None):
        r = services.withholding_due(self.get_object(), request.query_params.get("amount") or 0, _d(request.query_params.get("date"), date.today()))
        return Response({k: (str(v) if not isinstance(v, (bool, str)) else v) for k, v in r.items()})

    @action(detail=True, methods=["post"], url_path="void-payment")
    def void_payment(self, request, pk=None):
        bill = self.get_object()
        sp = bill.payments.filter(pk=request.data.get("payment"), voided=False).first()
        if sp is None:
            raise DomainError("Choose a payment of this bill that is not already void.")
        sp = services.void_supplier_payment(sp, request.data.get("reason", ""), _d(request.data.get("date")), request.user)
        return Response(s.SupplierPaymentSerializer(sp).data)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        from apps.core.approvals import gate
        d = request.data
        bill0 = self.get_object()
        blocked = gate(request, "supplier.payment", f"billpay:{bill0.pk}", d.get("amount", 0), f"Pay supplier bill {bill0.pk}")
        if blocked:
            return blocked
        p = services.pay_bill(bill0, d.get("amount", 0), d.get("method", "bank_transfer"), _d(d.get("date"), date.today()),
                              d.get("reference", ""), request.user, withholding=d.get("withholding"))
        return Response(s.SupplierPaymentSerializer(p).data, status=201)


class AdvanceViewSet(_ReadCreate, mixins.CreateModelMixin):
    queryset = SupplierAdvance.objects.select_related("supplier")
    serializer_class = s.SupplierAdvanceSerializer
    read_roles = PAYABLES_READ
    write_roles = FIN
    action_roles = {"apply": FIN}
    filterset_fields = ["supplier"]

    def create(self, request, *a, **k):
        d = request.data
        a = services.pay_advance(request.user.organization, self._org_obj(Supplier, d.get("supplier"), "supplier"), d.get("amount", 0),
                                 d.get("method", "bank_transfer"), _d(d.get("date"), date.today()), d.get("reference", ""), request.user)
        return Response(s.SupplierAdvanceSerializer(a).data, status=201)

    @action(detail=True, methods=["post"])
    def apply(self, request, pk=None):
        d = request.data
        bill = self._org_obj(SupplierBill, d.get("bill"), "bill")
        services.apply_advance(self.get_object(), bill, d.get("amount", 0), _d(d.get("date"), date.today()), request.user)
        return Response(s.SupplierAdvanceSerializer(self.get_object()).data)


class MovementViewSet(_ReadCreate):
    queryset = StockMovement.objects.select_related("item")
    serializer_class = s.MovementSerializer
    filterset_fields = ["item", "kind"]


class GRNViewSet(_ReadCreate):
    """Goods received notes, made when a purchase order is received."""
    queryset = GoodsReceipt.objects.select_related("po", "po__supplier")
    serializer_class = s.GRNSerializer
    http_method_names = ["get", "head", "options"]


class WithholdingViewSet(_ReadCreate, mixins.CreateModelMixin):
    queryset = WithholdingRemittance.objects.all()
    serializer_class = s.RemittanceSerializer
    read_roles = PAYABLES_READ
    write_roles = FIN

    def create(self, request, *a, **k):
        d = request.data
        r = services.remit_withholding(request.user.organization, d.get("amount", 0), d.get("method", "bank_transfer"), _d(d.get("date"), date.today()),
                                       d.get("reference", ""), request.user)
        return Response(s.RemittanceSerializer(r).data, status=201)


class ReportView(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "procurement"

    def get(self, request, kind):
        org = request.user.organization
        if kind in ("payables-aging", "tax"):       # what the company owes and its tax: finance, buyers, management and audit only
            from apps.core.permissions import can_read
            if not can_read(request.user, "procurement", PAYABLES_READ):
                raise PermissionDenied("Only finance, purchasing, management and audit can read this report.")
        if kind == "payables-aging":
            return Response(services.payables_aging(org, _d(request.query_params.get("as_of"), date.today())))
        if kind == "stock":
            return Response(services.stock_valuation(org))
        if kind == "stock-by-warehouse":
            return Response({"rows": inventory.stock_by_warehouse(org)})
        if kind == "tax":
            y = date.today()
            return Response(services.tax_summary(org, _d(request.query_params.get("start"), date(y.year, 1, 1)), _d(request.query_params.get("end"), y)))
        raise DomainError("Unknown report.")

from collections import defaultdict
from datetime import date as Date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.models import AccountMapping
from apps.accounting.services import D, ZERO
from apps.construction import services as construction
from apps.core.exceptions import DomainError
from apps.core.models import Role, record_audit
from apps.core.numbering import next_number

from . import inventory as inv
from .models import (GoodsReceipt, POLine, PurchaseOrder, StockItem, StockMovement, SupplierBill, SupplierPayment, WithholdingRemittance)

PO = PurchaseOrder.Status
Q3 = Decimal("0.001")


def q3(v):
    return Decimal(str(v)).quantize(Q3)


def _year(d):
    return d.year


def _is_capital(je, org):
    """A project cost is capital when its posting debited Construction WIP (the posting rule decides, so the cost flag follows the ledger)."""
    if je is None:
        return True
    wip = acc.mapped_account(org, "construction_wip")
    return je.lines.filter(debit__gt=0, account=wip).exists()


@transaction.atomic
def create_po(*, org, supplier, date, lines, project=None, property=None, expense_key="maintenance_expense", expected_date=None, memo="", user=None):
    if supplier.organization_id != org.id or (project and project.organization_id != org.id) or (property and property.organization_id != org.id):
        raise DomainError("Invalid supplier, project or property.")
    if not AccountMapping.objects.filter(organization=org, key=expense_key).exists():
        raise DomainError(f"Unknown expense account key '{expense_key}'.")
    if not lines:
        raise DomainError("A purchase order needs at least one line.")
    po = PurchaseOrder.objects.create(organization=org, number=next_number(org, PurchaseOrder, "number", "PO", _year(date)),
                                      supplier=supplier, date=date, expected_date=expected_date, project=project, property=property,
                                      expense_key=expense_key, memo=memo, created_by=user if getattr(user, "pk", None) else None)
    for l in lines:
        qty, price = q3(l["qty"]), Decimal(str(l["unit_price"]))
        item = l.get("item")
        if qty <= 0 or price < 0:
            raise DomainError("Quantity must be positive and price cannot be negative.")
        if item is not None and item.organization_id != org.id:
            raise DomainError("Invalid stock item.")
        desc = l.get("description") or (item.name if item else "")
        if not desc:
            raise DomainError("Every line needs a description or a stock item.")
        POLine.objects.create(organization=org, po=po, item=item, description=desc, qty=qty, unit_price=price)
    record_audit(user, "po.create", po, number=po.number)
    return po


@transaction.atomic
def update_po(po, *, supplier, date, lines, project=None, expected_date=None, memo="", expense_key=None, user=None):
    """A purchase order can be changed freely only while it is a draft (nothing has been approved, received or billed). After that the order is a commitment:
    cancel it and raise a new one."""
    if po.status != PO.DRAFT:
        raise DomainError("Only a draft order can be edited. An approved order is a commitment to the supplier: cancel it and raise a new one.")
    org = po.organization
    if supplier.organization_id != org.id or (project and project.organization_id != org.id):
        raise DomainError("Invalid supplier or project.")
    expense_key = expense_key or po.expense_key
    if not AccountMapping.objects.filter(organization=org, key=expense_key).exists():
        raise DomainError(f"Unknown expense account key '{expense_key}'.")
    if not lines:
        raise DomainError("A purchase order needs at least one line.")
    clean = []
    for l in lines:
        qty, price = q3(l["qty"]), Decimal(str(l["unit_price"]))
        item = l.get("item")
        if qty <= 0 or price < 0:
            raise DomainError("Quantity must be positive and price cannot be negative.")
        if item is not None and item.organization_id != org.id:
            raise DomainError("Invalid stock item.")
        desc = l.get("description") or (item.name if item else "")
        if not desc:
            raise DomainError("Every line needs a description or a stock item.")
        clean.append((item, desc, qty, price))
    po.supplier, po.date, po.project, po.expected_date, po.memo, po.expense_key = supplier, date, project, expected_date, memo, expense_key
    po.save(update_fields=["supplier", "date", "project", "expected_date", "memo", "expense_key"])
    po.lines.all().delete()
    for item, desc, qty, price in clean:
        POLine.objects.create(organization=org, po=po, item=item, description=desc, qty=qty, unit_price=price)
    record_audit(user, "po.update", po, number=po.number)
    return po


APPROVERS = (Role.COMPANY_ADMIN, Role.FINANCE_MANAGER, Role.PROPERTY_MANAGER, Role.MALL_MANAGER, Role.CONSTRUCTION_MANAGER,
             Role.HOTEL_MANAGER, Role.MAINTENANCE_MANAGER, Role.PROJECT_MANAGER)


@transaction.atomic
def approve_po(po, user):
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status != PO.DRAFT:
        raise DomainError("Only draft orders can be approved.")
    if user.role not in APPROVERS:
        raise DomainError("Your role cannot approve purchase orders.")
    if po.created_by_id == user.pk and user.role != Role.COMPANY_ADMIN:
        raise DomainError("A different person must approve this order (separation of duties).")
    if po.total <= 0:
        raise DomainError("The order total must be greater than zero.")
    po.status, po.approved_by = PO.APPROVED, user
    po.save(update_fields=["status", "approved_by"])
    record_audit(user, "po.approve", po)
    return po


@transaction.atomic
def cancel_po(po, user=None):
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status not in (PO.DRAFT, PO.APPROVED) or po.receipts.exists():
        raise DomainError("Only orders with no goods received can be cancelled.")
    po.status = PO.CANCELLED
    po.save(update_fields=["status"])
    record_audit(user, "po.cancel", po)
    return po


@transaction.atomic
def receive(po, lines, date, user=None, warehouse=None):
    """lines: [{line: POLine|id, qty}] -> stock-in / expense accrual. Dr inventory or expense/WIP, Cr accrued expenses (goods received not invoiced)."""
    po = PurchaseOrder.objects.select_for_update().select_related("project", "property").get(pk=po.pk)
    if po.status not in (PO.APPROVED, PO.PART):
        raise DomainError("Goods can only be received against approved orders.")
    org = po.organization
    stock_dr = ZERO
    other_dr = ZERO
    project_costs = []
    total = ZERO
    todo = []
    for l in lines:
        pl = POLine.objects.select_for_update().select_related("item").filter(po=po, pk=getattr(l["line"], "pk", l["line"])).first()
        qty = q3(l["qty"])
        if pl is None:
            raise DomainError("A received line does not belong to this order.")
        if qty <= 0:
            continue
        if pl.received_qty + qty > pl.qty:
            raise DomainError(f"Cannot receive {qty} of '{pl.description}': only {pl.qty - pl.received_qty} still outstanding.")
        value = D(qty * pl.unit_price)
        total += value
        if pl.item_id:
            stock_dr += value
        else:
            other_dr += value
            project_costs.append((pl, value))
        todo.append((pl, qty, value))
    if not todo:
        raise DomainError("Enter a quantity to receive.")
    check_wh = warehouse or po.warehouse or inv.default_warehouse(org)
    grn_no = next_number(org, GoodsReceipt, "number", "GRN", _year(date))
    comps = []
    if stock_dr:
        comps.append({"role": "stock", "amount": stock_dr})
    if other_dr:
        comps.append({"role": "other", "amount": other_dr, "account": po.expense_key})
    comps.append({"role": "total", "amount": total, "description": f"GRN {po.number}"})
    groups = {pl.item.group_id for pl, _q, _v in todo if pl.item_id}
    project = po.project
    ctx = {"warehouse": check_wh, "building": po.building or (project.building if project and project.building_id else None) or check_wh.building,
           "floor": check_wh.floor, "project": project, "purpose": "construction" if project else None,
           "item_group": next(iter(groups)) if len(groups) == 1 and None not in groups else None}
    ctx = {k: v for k, v in ctx.items() if v is not None}
    dims = {k: ctx[k] for k in ("building", "floor") if k in ctx}
    prop = po.property or (project.property if project else None)
    if prop is not None:
        dims["property"] = prop
    je = rules.post_event(org, "purchase.receipt", date, comps, ctx=ctx, dims=dims, memo=f"{grn_no} {po.supplier}", user=user, source_type="grn",
                          source_id=po.pk, idempotency_key=f"grn-{grn_no}")
    grn = GoodsReceipt.objects.create(organization=org, number=grn_no, po=po, date=date, value=total, journal=je,
                                      received_by=user if getattr(user, "pk", None) else None)
    for pl, qty, value in todo:
        pl.received_qty += qty
        pl.save(update_fields=["received_qty"])
        if pl.item_id:
            it = StockItem.objects.select_for_update().get(pk=pl.item_id)
            inv.heal(it)
            inv.add_stock(it, check_wh, qty, value)
            StockMovement.objects.create(organization=org, item=it, warehouse=check_wh, date=date, kind="receipt", qty=qty, value=value, reference=grn_no,
                                         journal=je, created_by=user if getattr(user, "pk", None) else None)
    if po.project_id:
        for pl, value in project_costs:
            construction.record_cost(po.project, date, f"{po.number}: {pl.description}", value, category="materials", supplier=po.supplier.name,
                                     user=user, journal=je, source="procurement", capitalizable=_is_capital(je, org))
    po.received_value += total
    done = not po.lines.filter(received_qty__lt=models_F_qty()).exists()
    po.status = PO.RECEIVED if done else PO.PART
    po.save(update_fields=["received_value", "status"])
    record_audit(user, "po.receive", po, grn=grn_no, value=str(total))
    return grn


def models_F_qty():
    from django.db.models import F
    return F("qty")


@transaction.atomic
def create_bill(*, org, supplier, date, due_date, amount, po=None, supplier_ref="", expense_key=None, project=None, memo="", user=None, input_vat=0):
    """Supplier invoice. 'amount' is the total payable to the supplier; 'input_vat' is the part of it that is reclaimable VAT.
    Against a PO it clears goods-received-not-invoiced (Dr accrued / Cr payable) and the goods part can never exceed what was
    received. Without a PO it books the expense directly (utilities, services) - to a project's WIP when a project is given.
    Input VAT is debited to the VAT payable account (so that account shows output VAT minus input VAT)."""
    amount, vat = D(amount), D(input_vat or 0)
    if amount <= 0:
        raise DomainError("Bill amount must be greater than zero.")
    if vat < 0 or vat >= amount:
        raise DomainError("Input VAT must be zero or more and less than the bill amount.")
    goods = amount - vat
    if supplier.organization_id != org.id:
        raise DomainError("Invalid supplier.")
    if due_date < date:
        raise DomainError("Due date cannot be before the bill date.")
    if supplier_ref and SupplierBill.objects.filter(organization=org, supplier=supplier, supplier_ref=supplier_ref).exists():
        raise DomainError(f"Bill {supplier_ref} from {supplier} was already entered.")
    number = next_number(org, SupplierBill, "number", "BILL", _year(date))
    ctx = {"purpose": "project" if (project is not None and po is None) else "po" if po is not None else "direct"}

    def post(expense_account, goods_amount, memo_text, key, src="supplier_bill"):
        comps = [{"role": "expense", "amount": goods_amount, "account": expense_account, "description": memo_text},
                 {"role": "tax", "amount": vat, "description": "Input VAT"},
                 {"role": "payable", "amount": goods_amount + vat, "description": supplier_ref}]
        return rules.post_event(org, "supplier.bill", date, comps, ctx=ctx, memo=memo_text, user=user, source_type=src, source_id=number, idempotency_key=key)

    if po is not None:
        po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
        if po.supplier_id != supplier.id:
            raise DomainError("This order belongs to a different supplier.")
        unbilled = po.received_value - po.billed_value
        if goods > unbilled:
            raise DomainError(f"Bill goods value ({goods}, excluding VAT) is more than the goods received and not yet billed on {po.number} ({unbilled}). "
                              "Receive the goods first, or check the amount and VAT.")
        je = post("accrued_expenses", goods, f"{number} {supplier}", f"bill-{number}")
        po.billed_value += goods
        po.save(update_fields=["billed_value"])
    elif project is not None:
        c = construction.record_cost(project, date, memo or f"Bill {supplier_ref or number}", goods, category="contractor", supplier=supplier.name,
                                     user=user, source="procurement")  # paid through the supplier bill, not from the project screen
        je = c.journal
        if vat > 0:
            rules.post_event(org, "supplier.bill", date, [{"role": "tax", "amount": vat, "description": "Input VAT"}, {"role": "payable", "amount": vat, "description": supplier_ref}],
                             ctx=ctx, memo=f"{number} input VAT", user=user, source_type="supplier_bill_vat", source_id=number, idempotency_key=f"billvat-{number}")
    else:
        je = post(expense_key or "maintenance_expense", goods, f"{number} {supplier}", f"bill-{number}")
    bill = SupplierBill.objects.create(organization=org, number=number, supplier=supplier, supplier_ref=supplier_ref, po=po, date=date,
                                       due_date=due_date, amount=amount, input_vat=vat, memo=memo, journal=je)
    record_audit(user, "bill.create", bill, number=number, amount=str(amount), input_vat=str(vat))
    return bill


def withholding_due(bill, amount, on):
    """What the system would withhold on paying `amount` of this bill today, and whether the company works in automatic mode."""
    org = bill.organization
    st = rules.get_settings(org)
    amount = D(amount)
    base = D(amount * (bill.amount - bill.input_vat) / bill.amount) if bill.amount > 0 else ZERO
    from apps.accounting.tax import withholding_for_supplier
    return {"mode": st.wht_mode, "allow_override": st.wht_allow_override, "base": base,
            "amount": withholding_for_supplier(org, bill.supplier, base, on) if st.wht_mode == "automatic" else ZERO,
            "no_tin": not (bill.supplier.tin or "").strip(), "no_tin_percent": st.wht_no_tin_percent}


@transaction.atomic
def pay_bill(bill, amount, method, date, reference="", user=None, withholding=None):
    """Settle `amount` of the bill. If tax is withheld from the supplier, `withholding` of that amount is NOT paid to them: it is kept as
    Withholding tax payable and later remitted to the tax authority (remit_withholding)."""
    bill = SupplierBill.objects.select_for_update().get(pk=bill.pk)
    org = bill.organization
    amount = D(amount)
    if amount <= 0:
        raise DomainError("Payment amount must be greater than zero.")
    st = rules.get_settings(org)
    typed = None if withholding in (None, "") else D(withholding)
    if st.wht_mode == "automatic":            # the company lets the system apply its withholding rules
        from apps.accounting.tax import withholding_for_supplier
        ex_vat_base = D(amount * (bill.amount - bill.input_vat) / bill.amount) if bill.amount > 0 else ZERO
        due = withholding_for_supplier(org, bill.supplier, ex_vat_base, date)
        if typed is not None and typed != due and not st.wht_allow_override:
            raise DomainError(f"Withholding tax is worked out by the system for this company: {due} is due on this payment. "
                              "Leave the amount empty, or ask the company administrator to allow manual changes (Accounting rules → Settings).")
        wht = typed if (typed is not None and st.wht_allow_override) else due
    else:
        wht = typed or ZERO
    if wht < 0 or wht >= amount:
        raise DomainError("Withholding tax must be zero or more and less than the amount settled.")
    if amount > bill.balance:
        raise DomainError(f"Payment ({amount}) is more than the balance of this bill ({bill.balance}).")
    if wht and bill.amount > 0:                              # withholding is taken on the price EXCLUDING VAT, never on the VAT part
        ex_vat = D(amount * (bill.amount - bill.input_vat) / bill.amount)
        if wht > ex_vat:
            raise DomainError(f"Withholding ({wht}) cannot be more than the part of this payment that excludes VAT ({ex_vat}).")
    if reference and SupplierPayment.objects.filter(organization=org, method=method, reference=reference).exists():
        raise DomainError(f"Reference {reference} was already used for a {method} payment (duplicate).")
    number = next_number(org, SupplierPayment, "number", "SPAY", _year(date))
    je = rules.post_event(org, "supplier.payment", date,
                          [{"role": "payable", "amount": amount}, {"role": "settlement", "amount": amount - wht, "account": rules.method_account(org, method), "description": reference},
                           {"role": "withholding", "amount": wht, "description": f"Withheld from {bill.supplier}"}],
                          memo=f"{number} {bill.supplier}", user=user, source_type="supplier_payment", source_id=number, idempotency_key=f"spay-{number}")
    p = SupplierPayment.objects.create(organization=org, number=number, bill=bill, date=date, amount=amount, withholding=wht, method=method, reference=reference,
                                       journal=je, created_by=user if getattr(user, "pk", None) else None)
    bill.amount_paid += amount
    if bill.amount_paid >= bill.amount:
        bill.status = SupplierBill.Status.PAID
    bill.save(update_fields=["amount_paid", "status"])
    record_audit(user, "bill.pay", bill, amount=str(amount), withholding=str(wht))
    return p


@transaction.atomic
def void_supplier_payment(payment, reason, on=None, user=None):
    """Cancel a supplier payment: the journal is reversed, the bill is open (or owes more) again, and the payment is kept as void.
    Tax that was withheld and has already been paid over to the tax authority must be un-remitted first."""
    sp = SupplierPayment.objects.select_for_update().select_related("bill").get(pk=payment.pk)
    reason = (reason or "").strip()[:300]
    if not reason:
        raise DomainError("A reason is required to void a supplier payment.")
    if sp.voided:
        raise DomainError("This payment is already void.")
    if sp.withholding > 0 and withholding_balance(sp.organization) < sp.withholding:
        raise DomainError("The tax withheld on this payment has already been paid to the tax authority; it cannot be voided.")
    if sp.journal_id:
        acc.reverse_entry(sp.journal, user, date=on, memo=f"Void {sp.number}: {reason}")
    bill = SupplierBill.objects.select_for_update().get(pk=sp.bill_id)
    bill.amount_paid -= sp.amount
    bill.status = SupplierBill.Status.OPEN
    bill.save(update_fields=["amount_paid", "status"])
    SupplierPayment.objects.filter(pk=sp.pk).update(voided=True, void_reason=reason)
    record_audit(user, "bill.payment.void", sp, reason=reason, bill=bill.number)
    sp.refresh_from_db()
    return sp


@transaction.atomic
def issue_stock(item, qty, date, reason="", project=None, property=None, expense_key="maintenance_expense", user=None, warehouse=None, purpose=None, cost_center=None, event="stock.issue"):
    """Use stock at the warehouse's average cost. The accounts come from the posting rule for the purpose (construction, maintenance ...)."""
    item = StockItem.objects.select_for_update().get(pk=item.pk)
    inv.heal(item)
    org = item.organization
    inv.check_valuation(org)
    qty = q3(qty)
    if qty <= 0:
        raise DomainError("Quantity must be greater than zero.")
    inv.check_expense_key(org, expense_key)
    wh = warehouse or inv.pick_warehouse(item, qty)
    value = inv.take_stock(item, wh, qty)
    purpose = purpose or ("construction" if project else "maintenance")
    ctx = inv.stock_context(item, wh, project, purpose, cost_center)
    je = inv._post(org, event if event in ("stock.issue", "stock.cogs") else "stock.issue", date, value, ctx, f"Issue {item.code}: {reason}", user, "stock_issue", item.pk, expense_key=expense_key, project=project,
                   property=property, reason=reason) if value > 0 else None
    griv = next_number(org, StockMovement, "reference", "GRIV", _year(date))      # goods issue voucher number
    StockMovement.objects.create(organization=org, item=item, warehouse=wh, date=date, kind="issue", qty=-qty, value=-value, reason=reason, journal=je, reference=griv,
                                 project=project, created_by=user if getattr(user, "pk", None) else None)
    if project and value > 0:
        construction.record_cost(project, date, f"Stock issue {item.code}: {reason}", value, category="materials", user=user, journal=je, source="procurement",
                                 capitalizable=_is_capital(je, org))
    record_audit(user, "stock.issue", item, qty=str(qty), value=str(value))
    return item


@transaction.atomic
def stock_in(item, qty, unit_cost, date, kind="opening", reason="", reference="", user=None, warehouse=None):
    """Put stock on hand without a purchase order.
    opening: first stock when starting to use the system.   gain: stock-count surplus; unit cost defaults to the warehouse average.
    The accounts come from the posting rules 'stock.opening' / 'stock.adjust.gain'."""
    if kind not in ("opening", "gain"):
        raise DomainError("Stock entry type must be 'opening' or 'gain'.")
    item = StockItem.objects.select_for_update().get(pk=item.pk)
    inv.heal(item)
    org = item.organization
    inv.check_valuation(org)
    wh = warehouse or inv.default_warehouse(org)
    qty = q3(qty)
    if qty <= 0:
        raise DomainError("Quantity must be greater than zero.")
    if unit_cost in (None, ""):
        avg = inv.avg_cost_at(item, wh)
        if kind == "opening" or avg is None:
            raise DomainError("Enter the unit cost.")
        value = D(qty * avg)
    else:
        if Decimal(str(unit_cost)) < 0:
            raise DomainError("Unit cost cannot be negative.")
        value = D(qty * Decimal(str(unit_cost)))
    je = None
    if value > 0:
        ctx = inv.stock_context(item, wh)
        je = inv._post(org, "stock.opening" if kind == "opening" else "stock.adjust.gain", date, value, ctx, f"Stock {kind} {item.code}: {reason}".strip(), user,
                       "stock_in", item.pk, reason=reason)
    inv.add_stock(item, wh, qty, value)
    StockMovement.objects.create(organization=org, item=item, warehouse=wh, date=date, kind="opening" if kind == "opening" else "gain", qty=qty, value=value,
                                 reference=reference, reason=reason, journal=je, created_by=user if getattr(user, "pk", None) else None)
    record_audit(user, "stock.in", item, kind=kind, qty=str(qty), value=str(value))
    return item


def withholding_balance(org):
    """Withheld tax still owed to the tax authority (credit balance of the withholding account), straight from the ledger."""
    a = rules._acct(org, "withholding_payable")
    row = next((r for r in acc.trial_balance(org)["rows"] if r["account_id"] == a.id), None)
    return D(row["credit"] - row["debit"]) if row else ZERO


@transaction.atomic
def remit_withholding(org, amount, method, date, reference="", user=None):
    amount = D(amount)
    if amount <= 0:
        raise DomainError("Amount must be greater than zero.")
    owed = withholding_balance(org)
    if amount > owed:
        raise DomainError(f"Only {owed} of withholding tax is owed; cannot remit {amount}.")
    if reference and WithholdingRemittance.objects.filter(organization=org, method=method, reference=reference).exists():
        raise DomainError(f"Reference {reference} was already used (duplicate).")
    number = next_number(org, WithholdingRemittance, "number", "WHT", _year(date))
    je = rules.post_event(org, "supplier.wht.remit", date,
                          [{"role": "withholding", "amount": amount}, {"role": "settlement", "amount": amount, "account": rules.method_account(org, method), "description": reference}],
                          memo=f"{number} withholding tax remitted", user=user, source_type="wht_remittance", source_id=number, idempotency_key=f"whtrem-{number}")
    r = WithholdingRemittance.objects.create(organization=org, number=number, date=date, amount=amount, method=method, reference=reference, journal=je,
                                             created_by=user if getattr(user, "pk", None) else None)
    record_audit(user, "wht.remit", r, amount=str(amount))
    return r


def tax_summary(org, start, end):
    """Input VAT claimed on supplier bills and withholding tax movements in the period."""
    bills = SupplierBill.objects.filter(organization=org, date__gte=start, date__lte=end)
    pays = SupplierPayment.objects.filter(organization=org, date__gte=start, date__lte=end, voided=False)
    rem = WithholdingRemittance.objects.filter(organization=org, date__gte=start, date__lte=end)
    return {"start": start, "end": end, "input_vat": D(bills.aggregate(s=Sum("input_vat"))["s"]), "withheld": D(pays.aggregate(s=Sum("withholding"))["s"]),
            "remitted": D(rem.aggregate(s=Sum("amount"))["s"]), "withholding_owed_now": withholding_balance(org)}


BUCKETS = ["current", "1_30", "31_60", "61_90", "over_90"]


def payables_aging(org, as_of):
    per = {}
    for b in SupplierBill.objects.filter(organization=org, date__lte=as_of).select_related("supplier").prefetch_related("payments"):
        pays = [x for x in b.payments.all() if not x.voided]
        other = b.amount_paid - sum((p.amount for p in pays), ZERO)             # settled by advances (no separate date)
        bal = b.amount - sum((p.amount for p in pays if p.date <= as_of), ZERO) - max(other, ZERO)
        if bal <= 0:
            continue
        days = (as_of - b.due_date).days
        k = "current" if days <= 0 else "1_30" if days <= 30 else "31_60" if days <= 60 else "61_90" if days <= 90 else "over_90"
        row = per.setdefault(b.supplier_id, {"supplier_id": b.supplier_id, "supplier": b.supplier.name, **{x: ZERO for x in BUCKETS}, "total": ZERO})
        row[k] += bal
        row["total"] += bal
    totals = {k: sum((r[k] for r in per.values()), ZERO) for k in BUCKETS + ["total"]}
    return {"as_of": as_of, "rows": sorted(per.values(), key=lambda r: -r["total"]), "totals": totals}


def stock_valuation(org):
    items = list(StockItem.objects.filter(organization=org))
    return {"items": [{"id": i.id, "code": i.code, "name": i.name, "uom": i.uom, "qty": i.qty_on_hand, "value": i.stock_value,
                       "avg_cost": D(i.avg_cost), "below_reorder": i.qty_on_hand <= i.reorder_level} for i in items],
            "total_value": sum((i.stock_value for i in items), ZERO)}


# ---------------------------------------------------------------- supplier advances and purchase returns
@transaction.atomic
def pay_advance(org, supplier, amount, method, date, reference="", user=None):
    from .models import SupplierAdvance
    amount = D(amount)
    if supplier.organization_id != org.id:
        raise DomainError("Invalid supplier.")
    if amount <= 0:
        raise DomainError("Advance must be greater than zero.")
    number = next_number(org, SupplierAdvance, "number", "SADV", _year(date))
    je = rules.post_event(org, "supplier.advance", date, [{"role": "advance", "amount": amount, "description": f"Advance {supplier}"},
                                                          {"role": "settlement", "amount": amount, "account": rules.method_account(org, method), "description": reference}],
                          memo=f"{number} advance to {supplier}", user=user, source_type="supplier_advance", source_id=number, idempotency_key=f"sadv-{number}")
    a = SupplierAdvance.objects.create(organization=org, number=number, supplier=supplier, date=date, amount=amount, method=method, reference=reference, journal=je)
    record_audit(user, "supplier.advance", a, amount=str(amount))
    return a


@transaction.atomic
def apply_advance(advance, bill, amount, date, user=None):
    from .models import SupplierAdvance
    advance = SupplierAdvance.objects.select_for_update().get(pk=advance.pk)
    bill = SupplierBill.objects.select_for_update().get(pk=bill.pk)
    org = bill.organization
    amount = D(amount)
    if advance.supplier_id != bill.supplier_id or advance.organization_id != org.id:
        raise DomainError("The advance and the bill must be for the same supplier.")
    if amount <= 0 or amount > advance.balance or amount > bill.balance:
        raise DomainError(f"Amount must be positive and not more than the advance balance ({advance.balance}) or the bill balance ({bill.balance}).")
    rules.post_event(org, "supplier.advance.apply", date, [{"role": "payable", "amount": amount}, {"role": "advance", "amount": amount}],
                     memo=f"{advance.number} applied to {bill.number}", user=user, source_type="supplier_advance_apply", source_id=f"{advance.pk}-{bill.pk}-{advance.applied}")
    advance.applied += amount
    advance.save(update_fields=["applied"])
    bill.amount_paid += amount
    if bill.amount_paid >= bill.amount:
        bill.status = SupplierBill.Status.PAID
    bill.save(update_fields=["amount_paid", "status"])
    record_audit(user, "supplier.advance.apply", bill, amount=str(amount), advance=advance.number)
    return bill


@transaction.atomic
def return_goods(po, lines, date, reason="", user=None, warehouse=None):
    """Send received goods back. Stock leaves at its current average cost; the ledger follows the 'purchase.return' rule
    (default: Dr goods received not invoiced / Cr inventory). Cannot return goods that have already been billed."""
    from .models import PurchaseReturn
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    org = po.organization
    stock_cr, other_cr = ZERO, ZERO
    todo = []
    for l in lines:
        pl = POLine.objects.select_for_update().select_related("item").filter(po=po, pk=getattr(l["line"], "pk", l["line"])).first()
        qty = q3(l["qty"])
        if pl is None:
            raise DomainError("A returned line does not belong to this order.")
        if qty <= 0:
            continue
        if qty > pl.received_qty:
            raise DomainError(f"Cannot return {qty} of '{pl.description}': only {pl.received_qty} received.")
        todo.append((pl, qty))
    if not todo:
        raise DomainError("Enter a quantity to return.")
    wh = warehouse or po.warehouse or inv.default_warehouse(org)
    values = []
    for pl, qty in todo:
        if pl.item_id:
            it = StockItem.objects.select_for_update().get(pk=pl.item_id)
            inv.heal(it)
            v = inv.take_stock(it, wh, qty, value_override=D(qty * pl.unit_price))   # back at the price they were received for
            stock_cr += v
        else:
            v = D(qty * pl.unit_price)
            other_cr += v
        values.append(v)
    total = stock_cr + other_cr
    if po.received_value - total < po.billed_value:
        raise DomainError("Part of these goods has already been billed. Cancel or reduce the supplier bill first.")
    comps = [{"role": "total", "amount": total, "description": f"Return {po.number}"}]
    if stock_cr:
        comps.append({"role": "stock", "amount": stock_cr})
    if other_cr:
        comps.append({"role": "other", "amount": other_cr, "account": po.expense_key})
    ctx = {"warehouse": wh, "purpose": "construction" if po.project_id else None, "project": po.project}
    ctx = {k: v for k, v in ctx.items() if v is not None}
    number = next_number(org, PurchaseReturn, "number", "PRET", _year(date))
    je = rules.post_event(org, "purchase.return", date, comps, ctx=ctx, memo=f"{number} {po.supplier}", user=user, source_type="purchase_return", source_id=number,
                          idempotency_key=f"pret-{number}")
    for (pl, qty), v in zip(todo, values):
        pl.received_qty -= qty
        pl.save(update_fields=["received_qty"])
        if pl.item_id:
            StockMovement.objects.create(organization=org, item=pl.item, warehouse=wh, date=date, kind="return_supplier", qty=-qty, value=-v, reference=number,
                                         reason=reason, journal=je, created_by=user if getattr(user, "pk", None) else None)
    po.received_value -= total
    po.status = PO.PART if po.lines.filter(received_qty__gt=0).exists() else PO.APPROVED
    po.save(update_fields=["received_value", "status"])
    pr = PurchaseReturn.objects.create(organization=org, number=number, po=po, date=date, value=total, reason=reason, journal=je)
    record_audit(user, "po.return", po, value=str(total))
    return pr

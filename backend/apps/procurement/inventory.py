"""Warehouses and stock operations. Every accounting effect goes through the posting engine (apps.accounting.rules);
nothing here chooses an account. Valuation: weighted average (default) or FIFO, chosen per company in Accounting rules -> Settings."""
from decimal import Decimal

from django.db import transaction

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.services import D, ZERO
from apps.construction import services as construction
from apps.core.exceptions import DomainError
from apps.core.models import record_audit

from datetime import date as _Date

from .models import GoodsReceipt, LandedCost, StockItem, StockLayer, StockLevel, StockMovement, Warehouse

Q3 = Decimal("0.001")


def q3(v):
    return Decimal(str(v)).quantize(Q3)


def _uid(user):
    return user if getattr(user, "pk", None) else None


def default_warehouse(org) -> Warehouse:
    w = Warehouse.objects.filter(organization=org, is_default=True).first()
    if w is None:
        w = Warehouse.objects.filter(organization=org).order_by("id").first()
    if w is None:
        w = Warehouse.objects.create(organization=org, code="MAIN", name="Main store", is_default=True)
    return w


def valuation(org):
    return rules.get_settings(org).inventory_valuation


def check_expense_key(org, key):
    """Stock may only be charged to an EXPENSE account of the company's own default accounts, never to a liability, equity or revenue account."""
    from apps.accounting.models import AccountMapping, AccountType
    m = AccountMapping.objects.filter(organization=org, key=key).select_related("account").first()
    if m is None:
        raise DomainError(f"Unknown expense account key '{key}'.")
    if m.account.type != AccountType.EXPENSE:
        raise DomainError(f"'{key}' is not an expense account; stock can only be charged to an expense account.")


def check_valuation(org):
    if valuation(org) not in ("weighted_average", "fifo"):
        raise DomainError("Unknown stock valuation method. Choose weighted average or FIFO in Accounting rules -> Settings.")


def reseed_layers(org):
    """Called when a company switches to FIFO: existing stock becomes one opening layer per item and warehouse, at its current average cost."""
    StockLayer.objects.filter(organization=org).delete()
    for lv in StockLevel.objects.filter(organization=org, qty__gt=0):
        StockLayer.objects.create(organization=org, item=lv.item, warehouse=lv.warehouse, received_on=_Date.today(), qty_left=lv.qty, value_left=lv.value, source="opening")


def _sync_layers(lv):
    """Make the FIFO layers of a level add up to the level (stock that arrived while weighted average was in use, or was healed)."""
    layers = list(StockLayer.objects.select_for_update().filter(item=lv.item, warehouse=lv.warehouse, qty_left__gt=0).order_by("received_on", "id"))
    q = sum((l.qty_left for l in layers), ZERO)
    v = sum((l.value_left for l in layers), ZERO)
    if q < lv.qty:
        StockLayer.objects.create(organization=lv.organization, item=lv.item, warehouse=lv.warehouse, received_on=_Date.today(), qty_left=lv.qty - q,
                                  value_left=lv.value - v, source="sync")
    elif q > lv.qty:  # remove the excess from the newest layers
        extra = q - lv.qty
        for l in reversed(layers):
            if extra <= 0:
                break
            cut = min(extra, l.qty_left)
            val = l.value_left if cut == l.qty_left else D(l.value_left * cut / l.qty_left)
            l.qty_left -= cut
            l.value_left -= val
            l.save(update_fields=["qty_left", "value_left"])
            extra -= cut


def _spread_on_layers(item, wh, value):
    """Add `value` to the open FIFO layers of an item/warehouse in proportion to the quantity each still holds."""
    layers = list(StockLayer.objects.select_for_update().filter(item=item, warehouse=wh, qty_left__gt=0).order_by("received_on", "id"))
    q = sum((l.qty_left for l in layers), ZERO)
    if not layers or q <= 0:
        return
    left = value
    for i, l in enumerate(layers):
        part = left if i == len(layers) - 1 else D(value * l.qty_left / q)
        l.value_left += part
        l.save(update_fields=["value_left"])
        left -= part


def heal(item):
    """Stock recorded before warehouses existed lives in the default warehouse. Call with the item locked."""
    if item.qty_on_hand > 0 and not item.levels.exists():
        StockLevel.objects.create(organization=item.organization, item=item, warehouse=default_warehouse(item.organization),
                                  qty=item.qty_on_hand, value=item.stock_value)


def level_for(item, wh, create=True):
    lv = StockLevel.objects.select_for_update().filter(item=item, warehouse=wh).first()
    if lv is None and create:
        lv = StockLevel.objects.create(organization=item.organization, item=item, warehouse=wh)
    return lv


def add_stock(item, wh, qty, value):
    """Put qty/value into a warehouse; keeps the item totals equal to the sum of its levels."""
    lv = level_for(item, wh)
    lv.qty += qty
    lv.value += value
    lv.save(update_fields=["qty", "value"])
    if qty > 0 and valuation(item.organization) == "fifo":
        StockLayer.objects.create(organization=item.organization, item=item, warehouse=wh, received_on=_Date.today(), qty_left=qty, value_left=value, source="receipt")
    item.qty_on_hand += qty
    item.stock_value += value
    item.save(update_fields=["qty_on_hand", "stock_value"])


def take_stock(item, wh, qty, value_override=None):
    """Remove qty from a warehouse at its weighted-average cost; returns the value removed.
    `value_override` (weighted average only): remove exactly this value (a supplier return goes back at what the goods were received for)."""
    lv = level_for(item, wh, create=False)
    have = lv.qty if lv else ZERO
    if qty > have:
        where = "" if wh.is_default else f" in {wh.name}"
        raise DomainError(f"Only {have} {item.uom} of {item.name} in stock{where}.")
    if valuation(item.organization) == "fifo":
        _sync_layers(lv)
        need, value = qty, ZERO
        for l in StockLayer.objects.select_for_update().filter(item=item, warehouse=wh, qty_left__gt=0).order_by("received_on", "id"):
            if need <= 0:
                break
            take = min(need, l.qty_left)
            v = l.value_left if take == l.qty_left else D(l.value_left * take / l.qty_left)
            l.qty_left -= take
            l.value_left -= v
            l.save(update_fields=["qty_left", "value_left"])
            need -= take
            value += v
        if qty == lv.qty:
            value = lv.value  # clears any rounding residue when the store empties
    else:
        value = lv.value if qty == lv.qty else D(lv.value * qty / lv.qty)
        if value_override is not None and qty != lv.qty:
            value = min(D(value_override), lv.value)
    lv.qty -= qty
    lv.value -= value
    lv.save(update_fields=["qty", "value"])
    item.qty_on_hand -= qty
    item.stock_value -= value
    item.save(update_fields=["qty_on_hand", "stock_value"])
    return value


def pick_warehouse(item, qty):
    """The default warehouse if it holds enough; otherwise the only warehouse that does."""
    d = default_warehouse(item.organization)
    lv = StockLevel.objects.filter(item=item, warehouse=d).first()
    if lv and lv.qty >= qty:
        return d
    others = [l for l in StockLevel.objects.filter(item=item, qty__gte=qty).select_related("warehouse")]
    return others[0].warehouse if len(others) == 1 else d


def avg_cost_at(item, wh):
    lv = StockLevel.objects.filter(item=item, warehouse=wh).first()
    return (lv.value / lv.qty) if lv and lv.qty else None


def _locked(item):
    it = StockItem.objects.select_for_update().get(pk=item.pk)
    heal(it)
    return it


def stock_context(item, wh, project=None, purpose=None, cost_center=None):
    ctx = {"warehouse": wh, "item_group": item.group_id, "building": (project.building if project and project.building_id else None) or wh.building,
           "floor": wh.floor, "project": project, "purpose": purpose, "cost_center": cost_center}
    return {k: v for k, v in ctx.items() if v is not None}


def _dims(ctx, project=None, property=None):
    d = {k: ctx.get(k) for k in ("building", "floor", "cost_center") if ctx.get(k) is not None}
    prop = property or (project.property if project is not None else None)
    if prop is not None:
        d["property"] = prop
    return d


def _move(item, wh, date, kind, qty, value, reason="", reference="", journal=None, project=None, user=None):
    return StockMovement.objects.create(organization=item.organization, item=item, warehouse=wh, date=date, kind=kind, qty=qty, value=value,
                                        reference=reference, reason=reason, journal=journal, project=project, created_by=_uid(user))


def _post(org, event, date, value, ctx, memo, user, source_type, source_id, expense_key=None, project=None, property=None, reason=""):
    comp = {"role": "value", "amount": value, "description": reason}
    if expense_key:
        comp["account"] = expense_key
    return rules.post_event(org, event, date, [comp], ctx=ctx, dims=_dims(ctx, project, property), memo=memo, user=user, source_type=source_type, source_id=source_id)


@transaction.atomic
def transfer_stock(item, qty, from_wh, to_wh, date, reason="", user=None):
    """Move stock between warehouses at the source's average cost. Posts two entries through the in-transit clearing account."""
    check_valuation(item.organization)
    item = _locked(item)
    org = item.organization
    qty = q3(qty)
    if qty <= 0:
        raise DomainError("Quantity must be greater than zero.")
    if from_wh.pk == to_wh.pk:
        raise DomainError("Choose two different warehouses.")
    if from_wh.organization_id != org.id or to_wh.organization_id != org.id:
        raise DomainError("Invalid warehouse.")
    value = take_stock(item, from_wh, qty)
    add_stock(item, to_wh, qty, value)
    out_j = in_j = None
    if value > 0:
        out_j = _post(org, "stock.transfer.out", date, value, stock_context(item, from_wh), f"Transfer {item.code} out of {from_wh.code}", user, "stock_transfer", item.pk, reason=reason)
        in_j = _post(org, "stock.transfer.in", date, value, stock_context(item, to_wh), f"Transfer {item.code} into {to_wh.code}", user, "stock_transfer", item.pk, reason=reason)
    _move(item, from_wh, date, "transfer_out", -qty, -value, reason, journal=out_j, user=user)
    _move(item, to_wh, date, "transfer_in", qty, value, reason, journal=in_j, user=user)
    record_audit(user, "stock.transfer", item, qty=str(qty), value=str(value), frm=from_wh.code, to=to_wh.code)
    return {"item": item, "qty": qty, "value": value, "out_journal": out_j, "in_journal": in_j}


@transaction.atomic
def adjust_stock(item, warehouse, counted_qty, date, reason="", unit_cost=None, user=None):
    """Stock count reconciliation: books the difference between the counted and recorded quantity as a gain or a loss."""
    check_valuation(item.organization)
    item = _locked(item)
    org = item.organization
    counted = q3(counted_qty)
    if counted < 0:
        raise DomainError("The counted quantity cannot be negative.")
    lv = level_for(item, warehouse)
    diff = counted - lv.qty
    if diff == 0:
        raise DomainError("The count equals the recorded quantity; nothing to adjust.")
    if diff > 0:
        cost = Decimal(str(unit_cost)) if unit_cost not in (None, "") else (lv.value / lv.qty if lv.qty else None)
        if cost is None:
            raise DomainError("Enter the unit cost for stock that was not on record.")
        if cost < 0:
            raise DomainError("Unit cost cannot be negative.")
        value = D(diff * cost)
        add_stock(item, warehouse, diff, value)
        je = _post(org, "stock.adjust.gain", date, value, stock_context(item, warehouse), f"Stock count surplus {item.code}", user, "stock_adjust", item.pk, reason=reason) if value > 0 else None
        _move(item, warehouse, date, "gain", diff, value, reason or "Stock count", journal=je, user=user)
    else:
        value = take_stock(item, warehouse, -diff)
        je = _post(org, "stock.adjust.loss", date, value, stock_context(item, warehouse), f"Stock count shortage {item.code}", user, "stock_adjust", item.pk, reason=reason) if value > 0 else None
        _move(item, warehouse, date, "loss", diff, -value, reason or "Stock count", journal=je, user=user)
    record_audit(user, "stock.adjust", item, diff=str(diff), value=str(value))
    return {"item": item, "difference": diff, "value": value, "journal": je}


@transaction.atomic
def write_off_stock(item, qty, kind, warehouse, date, reason="", user=None):
    """Damaged or expired stock leaves inventory and is expensed."""
    if kind not in ("damaged", "expired"):
        raise DomainError("Write-off kind must be 'damaged' or 'expired'.")
    check_valuation(item.organization)
    item = _locked(item)
    qty = q3(qty)
    if qty <= 0:
        raise DomainError("Quantity must be greater than zero.")
    value = take_stock(item, warehouse, qty)
    je = _post(item.organization, f"stock.writeoff.{kind}", date, value, stock_context(item, warehouse), f"Write-off {kind} {item.code}", user, "stock_writeoff", item.pk, reason=reason) if value > 0 else None
    _move(item, warehouse, date, kind, -qty, -value, reason, journal=je, user=user)
    record_audit(user, "stock.writeoff", item, kind=kind, qty=str(qty), value=str(value))
    return {"item": item, "value": value, "journal": je}


@transaction.atomic
def return_stock(item, qty, warehouse, date, reason="", project=None, expense_key="maintenance_expense", unit_cost=None, user=None):
    """Unused material comes back to the store: inventory is restored and the project (or expense) that consumed it is credited."""
    check_valuation(item.organization)
    item = _locked(item)
    org = item.organization
    qty = q3(qty)
    if qty <= 0:
        raise DomainError("Quantity must be greater than zero.")
    check_expense_key(org, expense_key)
    if project is not None:                                  # a return is tied to what was issued to that project
        issued = sum((-m.qty for m in StockMovement.objects.filter(organization=org, item=item, project=project, kind="issue")), ZERO)
        back = sum((m.qty for m in StockMovement.objects.filter(organization=org, item=item, project=project, kind="return")), ZERO)
        if qty > issued - back:
            raise DomainError(f"Only {issued - back} of {item.name} is out on {project.code}; a return cannot be more than was issued.")
    cost = Decimal(str(unit_cost)) if unit_cost not in (None, "") else avg_cost_at(item, warehouse)
    if cost is None:
        raise DomainError("Enter the unit cost of the returned material.")
    if cost < 0:
        raise DomainError("Unit cost cannot be negative.")
    value = D(qty * cost)
    purpose = "construction" if project else "maintenance"
    ctx = stock_context(item, warehouse, project, purpose)
    je = _post(org, "stock.return", date, value, ctx, f"Return {item.code}: {reason}".strip(), user, "stock_return", item.pk, expense_key=expense_key, project=project, reason=reason) if value > 0 else None
    add_stock(item, warehouse, qty, value)
    _move(item, warehouse, date, "return", qty, value, reason, journal=je, project=project, user=user)
    if project and value > 0:
        construction.record_credit(project, date, f"Material return {item.code}: {reason}".strip(), value, user=user, journal=je)
    record_audit(user, "stock.return", item, qty=str(qty), value=str(value))
    return {"item": item, "value": value, "journal": je}


@transaction.atomic
def add_landed_cost(grn, amount, description, date, user=None):
    """Spread freight / duty / handling over the stock items of a goods receipt by their value."""
    check_valuation(grn.organization)
    org = grn.organization
    grn = GoodsReceipt.objects.select_for_update().get(pk=grn.pk)
    amount = D(amount)
    if amount <= 0:
        raise DomainError("Amount must be greater than zero.")
    if not (description or "").strip():
        raise DomainError("Describe the cost (e.g. freight).")
    moves = list(StockMovement.objects.filter(organization=org, kind="receipt", reference=grn.number, item__isnull=False).select_related("item", "warehouse"))
    base = sum((m.value for m in moves), ZERO)
    if not moves or base <= 0:
        raise DomainError("This receipt has no stock items to add the cost to.")
    left = amount
    for i, m in enumerate(moves):
        share = left if i == len(moves) - 1 else D(amount * m.value / base)
        left -= share
        item = StockItem.objects.select_for_update().get(pk=m.item_id)
        heal(item)
        wh_ = m.warehouse or default_warehouse(org)
        add_stock(item, wh_, ZERO, share)
        if valuation(org) == "fifo":
            _spread_on_layers(item, wh_, share)             # the layers must add up to the stock value, or later issues are costed wrongly
        _move(item, m.warehouse, date, "landed", ZERO, share, description, reference=grn.number, user=user)
    first = moves[0]
    ctx = stock_context(first.item, first.warehouse or default_warehouse(org))
    je = rules.post_event(org, "stock.landed_cost", date, [{"role": "value", "amount": amount, "description": description}, {"role": "payable", "amount": amount, "description": description}],
                          ctx=ctx, dims=_dims(ctx), memo=f"Landed cost {grn.number}: {description}", user=user, source_type="landed_cost", source_id=grn.pk)
    lc = LandedCost.objects.create(organization=org, grn=grn, date=date, description=description.strip(), amount=amount, journal=je, created_by=_uid(user))
    record_audit(user, "stock.landed_cost", grn, amount=str(amount))
    return lc


def stock_by_warehouse(org):
    rows = []
    for lv in StockLevel.objects.filter(organization=org).select_related("item", "warehouse"):
        rows.append({"item_id": lv.item_id, "item": lv.item.name, "code": lv.item.code, "uom": lv.item.uom, "warehouse_id": lv.warehouse_id,
                     "warehouse": lv.warehouse.name, "qty": lv.qty, "value": lv.value, "avg_cost": D(lv.value / lv.qty) if lv.qty else ZERO})
    return rows

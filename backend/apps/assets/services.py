import calendar
from datetime import date
from decimal import Decimal

from django.db import transaction

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.services import D, ZERO
from apps.accounting.models import AccountingPeriod, AccountType
from apps.core.exceptions import DomainError
from apps.core.ledger_util import ensure_mapped_account
from apps.core.models import record_audit

from .models import DepreciationEntry, FixedAsset


def month_end(d):
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def month_index(asset, period_end):
    """1-based month number of `period_end` within the asset's life (1 = in-service month)."""
    s = asset.in_service_date
    return (period_end.year - s.year) * 12 + period_end.month - s.month + 1


def schedule_amount(asset, k):
    """Depreciation for month k (1..life). Last month takes the rounding remainder."""
    if k < 1 or k > asset.life_months:
        return ZERO
    base = asset.cost - asset.salvage_value
    monthly = D(base / asset.life_months)
    return D(base - monthly * (asset.life_months - 1)) if k == asset.life_months else monthly


def accumulated_through(asset, period_end):
    last = min(month_index(asset, period_end), asset.life_months)
    return sum((schedule_amount(asset, k) for k in range(1, last + 1)), ZERO) if last >= 1 else ZERO


@transaction.atomic
def register_asset(org, code, name, cost, life_months, in_service_date, salvage_value=0, property=None, project=None, category="",
                   opening=False, depreciated_through=None, user=None, building=None, floor=None, purchase_method=None):
    """Register an asset.
    purchase_method="bank_transfer"/"cash"/"payable": the asset is bought now - posts the 'asset.purchase' rule.
    opening=False: the cost is ALREADY in the ledger (e.g. capitalized from a construction project); nothing is posted now and
                   depreciation starts from the in-service month.
    opening=True : first entry of an existing asset - posts Dr fixed assets / Cr accumulated depreciation (computed from the schedule
                   up to `depreciated_through`) / Cr retained earnings (net book value)."""
    cost, salvage = D(cost), D(salvage_value or 0)
    if not (code or "").strip() or not (name or "").strip():
        raise DomainError("Code and name are required.")
    if cost <= 0 or salvage < 0 or salvage >= cost:
        raise DomainError("Cost must be positive and the salvage value must be less than the cost.")
    life_months = int(life_months or 0)
    if life_months <= 0 or life_months > 1200:
        raise DomainError("Useful life must be between 1 and 1200 months.")
    if FixedAsset.objects.filter(organization=org, code=code.strip()).exists():
        raise DomainError(f"Asset code {code} already exists.")
    if project is not None:
        if project.organization_id != org.id:
            raise DomainError("Invalid project.")
        project.refresh_from_db()  # the caller's copy may predate capitalization
        if project.status != "capitalized":
            raise DomainError("Only capitalized projects can be turned into assets.")
        used = sum((a.cost for a in FixedAsset.objects.filter(project=project)), ZERO)
        if cost + used > project.capitalized_amount:
            raise DomainError(f"Only {project.capitalized_amount - used} of the capitalized cost of {project.code} is left to register as assets.")
        if opening:
            raise DomainError("A project asset is already in the ledger; do not register it as opening.")
    if property is not None and property.organization_id != org.id:
        raise DomainError("Invalid property.")
    a = FixedAsset(organization=org, code=code.strip(), name=name.strip(), property=property, project=project, building=building, floor=floor, category=category, cost=cost,
                   salvage_value=salvage, life_months=life_months, in_service_date=in_service_date)
    if opening:
        if depreciated_through is not None:
            if depreciated_through < in_service_date:
                raise DomainError("'Depreciated through' cannot be before the in-service date.")
            a.last_period_end = month_end(depreciated_through)
            a.accumulated = accumulated_through(a, a.last_period_end)
        ctx, dims = rules.place_context(building, floor, property)
        comps = [{"role": "cost", "amount": cost, "description": f"Opening asset {a.code}"}, {"role": "accumulated", "amount": a.accumulated},
                 {"role": "equity", "amount": cost - a.accumulated}]
        on = depreciated_through or in_service_date
        if not AccountingPeriod.objects.filter(organization=org, start_date__lte=on, end_date__gte=on).exists():
            first = AccountingPeriod.objects.filter(organization=org).order_by("start_date").first()
            if first and on < first.start_date:
                on = first.start_date          # opening balances before the first accounting period go in on the day the books start
        rules.post_event(org, "asset.opening", on, comps, ctx=ctx, dims=dims, memo=f"Opening asset {a.code} {a.name}", user=user,
                         source_type="asset_opening", source_id=a.code, idempotency_key=f"assetopen-{org.id}-{a.code}")
    elif purchase_method and project is None:
        ctx, dims = rules.place_context(building, floor, property)
        comps = [{"role": "cost", "amount": cost, "description": f"Purchase {a.code}"}]
        if purchase_method == "payable":
            comps.append({"role": "payable", "amount": cost})
        else:
            comps.append({"role": "settlement", "amount": cost, "account": rules.method_account(org, purchase_method)})
        rules.post_event(org, "asset.purchase", in_service_date, comps, ctx=ctx, dims=dims, memo=f"Asset purchase {a.code} {a.name}", user=user,
                         source_type="asset_purchase", source_id=a.code, idempotency_key=f"assetbuy-{org.id}-{a.code}")
    a.save()
    record_audit(user, "asset.register", a, cost=str(cost), opening=opening)
    return a


def _book(a, org, as_of, user):
    booked, total = 0, ZERO
    done = set(a.entries.values_list("period_end", flat=True))
    for kk in range(1, a.life_months + 1):
        y, m = divmod(a.in_service_date.month - 1 + kk - 1, 12)
        pe = month_end(date(a.in_service_date.year + y, m + 1, 1))
        if pe > as_of:
            break  # month not finished yet
        if pe in done or (a.last_period_end and pe <= a.last_period_end):
            continue
        amt = schedule_amount(a, kk)
        if amt <= 0:
            continue
        ctx, dims = rules.place_context(a.building, a.floor, a.property)
        je = rules.post_event(org, "asset.depreciation", pe, [{"role": "amount", "amount": amt}], ctx=ctx, dims=dims, memo=f"Depreciation {a.code} {pe:%Y-%m}", user=user,
                              source_type="depreciation", source_id=a.pk, idempotency_key=f"dep-{a.pk}-{pe}")
        DepreciationEntry.objects.create(organization=org, asset=a, period_end=pe, amount=amt, journal=je)
        a.accumulated += amt
        booked += 1
        total += amt
    a.save(update_fields=["accumulated"])
    return booked, total


@transaction.atomic
def run_depreciation(org, as_of, user=None):
    """Book depreciation for every COMPLETED month up to `as_of` that is not yet booked. Idempotent; one journal per asset per month."""
    booked, total = 0, ZERO
    for a in FixedAsset.objects.select_for_update().filter(organization=org, is_active=True).select_related("property"):
        n, t = _book(a, org, as_of, user)
        booked += n
        total += t
    return {"as_of": as_of, "entries": booked, "total": total}


@transaction.atomic
def dispose_asset(asset, date_, proceeds=0, method="bank_transfer", reference="", user=None):
    """Sell or scrap an asset. Depreciation is first brought up to the last completed month before the disposal date (full-month
    convention: no depreciation in the month of disposal), then Dr cash/bank (proceeds) + Dr accumulated depreciation, Cr fixed assets (cost),
    with the difference to net book value booked as gain or loss on disposal."""
    a = FixedAsset.objects.select_for_update().select_related("property").get(pk=asset.pk)
    org = a.organization
    if not a.is_active:
        raise DomainError("This asset is already disposed of or inactive.")
    proceeds = D(proceeds or 0)
    if proceeds < 0:
        raise DomainError("Proceeds cannot be negative.")
    if date_ < a.in_service_date:
        raise DomainError("Disposal date cannot be before the in-service date.")
    first = date_.replace(day=1)
    prev_end = first - __import__("datetime").timedelta(days=1)
    _book(a, org, prev_end, user)
    nbv = a.cost - a.accumulated
    gain = proceeds - nbv
    ctx, dims = rules.place_context(a.building, a.floor, a.property)
    comps = [{"role": "cost", "amount": a.cost, "description": f"Dispose {a.code}"}, {"role": "accumulated", "amount": a.accumulated},
             {"role": "loss", "amount": -gain if gain < 0 else 0}, {"role": "gain", "amount": gain if gain > 0 else 0}]
    if proceeds > 0:
        comps.append({"role": "settlement", "amount": proceeds, "account": rules.method_account(org, method), "description": reference})
    rules.post_event(org, "asset.disposal", date_, comps, ctx=ctx, dims=dims, memo=f"Disposal {a.code} {a.name}", user=user, source_type="asset_disposal",
                     source_id=a.pk, idempotency_key=f"assetdisp-{a.pk}")
    a.is_active, a.disposed_on, a.disposal_proceeds, a.disposal_gain = False, date_, proceeds, gain
    a.save(update_fields=["is_active", "disposed_on", "disposal_proceeds", "disposal_gain"])
    record_audit(user, "asset.dispose", a, proceeds=str(proceeds), gain=str(gain))
    return a


def register(org):
    rows = []
    for a in FixedAsset.objects.filter(organization=org).select_related("property"):
        rows.append({"id": a.id, "active": a.is_active, "code": a.code, "name": a.name, "property": a.property.name if a.property else "", "cost": a.cost,
                     "accumulated": a.accumulated, "net_book_value": a.net_book_value, "life_months": a.life_months, "in_service_date": a.in_service_date})
    live = [r for r in rows if r["active"]]  # disposed assets stay in the list for the record but not in the totals
    return {"rows": rows, "total_cost": sum((r["cost"] for r in live), ZERO), "total_accumulated": sum((r["accumulated"] for r in live), ZERO),
            "total_nbv": sum((r["net_book_value"] for r in live), ZERO)}

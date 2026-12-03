import calendar
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.services import D, ZERO
from apps.accounting.models import AccountingPeriod, AccountType
from apps.core.exceptions import DomainError
from apps.core.ledger_util import ensure_mapped_account
from apps.core.models import record_audit

from .models import AssetCategory, DepreciationEntry, DepreciationMethod, FixedAsset


def month_end(d):
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def month_index(asset, period_end):
    """1-based month number of `period_end` within the asset's life (1 = in-service month)."""
    s = asset.in_service_date
    return (period_end.year - s.year) * 12 + period_end.month - s.month + 1


def build_schedule(cost, salvage, life_months, method="straight_line", rate_percent=None):
    """The whole depreciation schedule: a list with one amount per month of the asset's life (month 1 = in-service month).
    straight_line      : (cost - salvage) / life every month
    declining_balance  : opening net book value x annual rate / 12, never below salvage (no catch-up: a fixed rate does not reach salvage by itself)
    double_declining   : opening NBV x 2 / life, switching to straight-line over the remaining months when that is larger; ends exactly at salvage
    sum_of_years       : (cost - salvage) x (life - k + 1) / (1 + 2 + ... + life)   (month based)
    none               : nothing (land, work in progress)
    Rounded to cents; the final month absorbs the rounding so the total is exactly cost - salvage (except declining_balance and none)."""
    cost, salvage = D(cost), D(salvage)
    base, n = cost - salvage, int(life_months)
    if method == "none" or n <= 0:
        return [ZERO] * max(n, 0)
    out = []
    if method == "straight_line":
        monthly = D(base / n)
        out = [monthly] * (n - 1) + [D(base - monthly * (n - 1))]
    elif method == "declining_balance":
        r = D4(rate_percent) / 1200
        nbv = cost
        for _ in range(n):
            amt = min(D(nbv * r), nbv - salvage)
            amt = max(amt, ZERO)
            out.append(amt)
            nbv -= amt
    elif method == "double_declining":
        r = Decimal(2) / n
        nbv = cost
        for k in range(1, n + 1):
            remaining = n - k + 1
            amt = max(D(nbv * r), D((nbv - salvage) / remaining))
            amt = (nbv - salvage) if k == n else min(amt, nbv - salvage)
            amt = max(amt, ZERO)
            out.append(amt)
            nbv -= amt
    elif method == "sum_of_years":
        syd = Decimal(n * (n + 1) // 2)
        out = [D(base * (n - k + 1) / syd) for k in range(1, n + 1)]
        out[-1] = D(base - sum(out[:-1], ZERO))
    else:
        raise DomainError(f"Unknown depreciation method {method}.")
    return out


def D4(v):
    return Decimal(str(v or 0))


def schedule_for(asset):
    """Month-by-month amounts from the in-service month. After a revision of the estimate the months already depreciated are left at zero here
    (they are in the ledger and are never booked again) and the remaining net book value is spread over the remaining months."""
    k0 = asset.revised_months or 0
    if k0 and asset.revised_base is not None:
        return [ZERO] * k0 + build_schedule(asset.revised_base, asset.salvage_value, asset.life_months - k0, asset.method, asset.rate_percent)
    return build_schedule(asset.cost, asset.salvage_value, asset.life_months, asset.method, asset.rate_percent)


def schedule_amount(asset, k, _sched=None):
    """Depreciation for month k (1..life)."""
    if k < 1 or k > asset.life_months:
        return ZERO
    return (_sched or schedule_for(asset))[k - 1]


def accumulated_through(asset, period_end):
    last = min(month_index(asset, period_end), asset.life_months)
    return sum(schedule_for(asset)[:last], ZERO) if last >= 1 else ZERO


def validate_method(method, life_months, rate_percent):
    if method not in {m.value for m in DepreciationMethod}:
        raise DomainError("Unknown depreciation method.")
    if method == "declining_balance" and not (rate_percent and Decimal(str(rate_percent)) > 0 and Decimal(str(rate_percent)) <= 100):
        raise DomainError("Declining balance needs an annual rate between 0 and 100 %.")
    if method == "straight_line" and rate_percent and not (0 < Decimal(str(rate_percent)) <= 100):
        raise DomainError("The annual rate must be between 0 and 100 %.")


@transaction.atomic
def register_asset(org, code, name, cost, life_months, in_service_date, salvage_value=0, property=None, project=None, category="",
                   opening=False, depreciated_through=None, user=None, building=None, floor=None, purchase_method=None,
                   asset_category=None, method=None, rate_percent=None, in_ledger=False):
    """Register an asset.
    purchase_method="bank_transfer"/"cash"/"payable": the asset is bought now - posts the 'asset.purchase' rule.
    opening=False: the cost is ALREADY in the ledger (e.g. capitalized from a construction project); nothing is posted now and
                   depreciation starts from the in-service month.
    opening=True : first entry of an existing asset - posts Dr fixed assets / Cr accumulated depreciation (computed from the schedule
                   up to `depreciated_through`) / Cr retained earnings (net book value)."""
    cost = D(cost)
    cat = None
    if asset_category is not None:                        # the asset takes the method, life/rate and residual % from its class (setup screen)
        cat = asset_category if isinstance(asset_category, AssetCategory) else AssetCategory.objects.filter(organization=org, pk=asset_category).first()
        if cat is None or cat.organization_id != org.id or not cat.is_active:
            raise DomainError("Unknown or inactive asset class.")
        method = method or cat.method
        life_months = life_months or cat.life_months
        rate_percent = rate_percent or cat.rate_percent
        if not salvage_value:
            salvage_value = D(cost * cat.salvage_percent / 100)
        category = category or cat.name
    method = method or "straight_line"
    validate_method(method, life_months, rate_percent)
    salvage = D(salvage_value or 0)
    if not (code or "").strip() or not (name or "").strip():
        raise DomainError("Code and name are required.")
    if cost <= 0 or salvage < 0 or salvage >= cost:
        raise DomainError("Cost must be positive and the salvage value must be less than the cost.")
    if not life_months:                                    # derive a life when only a rate (or nothing, for non-depreciated assets) is known
        if method == "straight_line" and rate_percent:
            life_months = round(1200 / float(rate_percent))
        elif method == "declining_balance":
            life_months = 600
        elif method == "none":
            life_months = 12
    life_months = int(life_months or 0)
    if life_months <= 0 or life_months > 1200:
        raise DomainError("Useful life must be between 1 and 1200 months.")
    if not opening and project is None and not purchase_method and not in_ledger:
        raise DomainError("Say how the asset was bought (bank, cash, cheque or owed to the supplier), or tick 'already in the books' / register it as an opening asset. "
                          "Otherwise the cost would never reach the ledger.")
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
                   salvage_value=salvage, life_months=life_months, in_service_date=in_service_date,
                   asset_category=cat, method=method, rate_percent=rate_percent or None)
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


_DESCRIPTIVE = ("name", "category")
_TERMS = ("method", "rate_percent", "life_months", "salvage_value")


@transaction.atomic
def update_asset(asset, user=None, **data):
    """Edit a registered asset.
    Always allowed: name, category label, property, building, floor (they only affect where FUTURE depreciation is reported).
    Depreciation terms (method, annual rate, total useful life in months, residual value, or an asset class to take them from):
      * nothing booked yet  -> the asset is simply re-set up with the new terms;
      * depreciation booked -> a change of ESTIMATE applied from the next unbooked month (what accounting standards require): the months already
        booked stay as they are, and the remaining net book value less the new residual is spread over the remaining months by the new method.
    Never editable: code, cost, in-service date and the project link (the cost is already in the ledger; correct a wrong cost with a journal)."""
    a = FixedAsset.objects.select_for_update().select_related("property").get(pk=asset.pk)
    org = a.organization
    before = {k: str(getattr(a, k)) for k in ("name", "method", "rate_percent", "life_months", "salvage_value", "revised_months")}
    if "cost" in data and data["cost"] not in (None, "") and D(data["cost"]) != a.cost:
        raise DomainError("The cost cannot be changed here: it is already in the ledger. Correct it with a journal.")
    if "code" in data and data["code"] not in (None, "") and str(data["code"]) != a.code:
        raise DomainError("The asset code cannot be changed.")
    if "in_service_date" in data and data["in_service_date"] not in (None, "") and str(data["in_service_date"]) != str(a.in_service_date):
        raise DomainError("The in-service date cannot be changed here: depreciation and the purchase entry are dated from it.")
    if "name" in data:
        if not (data["name"] or "").strip():
            raise DomainError("Name is required.")
        a.name = data["name"].strip()
    if "category" in data:
        a.category = (data["category"] or "")[:40]
    for k, model in (("property", None), ("building", None), ("floor", None)):
        if k in data:
            ref = data[k]
            if ref in (None, ""):
                setattr(a, k, None)
            else:
                from apps.properties.models import Building, Floor, Property
                m = {"property": Property, "building": Building, "floor": Floor}[k]
                obj = ref if isinstance(ref, m) else m.objects.filter(organization=org, pk=ref).first()
                if obj is None or obj.organization_id != org.id:
                    raise DomainError(f"Unknown {k}.")
                setattr(a, k, obj)
    cat = data.get("asset_category")
    if cat not in (None, "") or any(data.get(k) not in (None, "") for k in _TERMS):
        if not a.is_active:
            raise DomainError("A disposed asset cannot be re-estimated.")
        method, life, rate, salv = a.method, a.life_months, a.rate_percent, a.salvage_value
        if cat not in (None, ""):
            c = cat if isinstance(cat, AssetCategory) else AssetCategory.objects.filter(organization=org, pk=cat).first()
            if c is None or c.organization_id != org.id or not c.is_active:
                raise DomainError("Unknown or inactive asset class.")
            a.asset_category = c
            method, rate = c.method, c.rate_percent
            if c.life_months:
                life = c.life_months
            salv = D(a.cost * c.salvage_percent / 100)
        if data.get("method"):
            method = data["method"]
        if data.get("rate_percent") not in (None, ""):
            rate = D4(data["rate_percent"])
        if data.get("life_months") not in (None, ""):
            life = int(data["life_months"])
        if data.get("salvage_value") not in (None, ""):
            salv = D(data["salvage_value"])
        validate_method(method, life, rate)
        if not life or life <= 0 or life > 1200:
            raise DomainError("Useful life must be between 1 and 1200 months.")
        salv = D(salv or 0)
        changed = (method, int(life), D4(rate), salv) != (a.method, a.life_months, D4(a.rate_percent), a.salvage_value)
        if changed:
            latest = a.entries.order_by("-period_end").values_list("period_end", flat=True).first()
            if a.last_period_end and (latest is None or a.last_period_end > latest):
                latest = a.last_period_end
            if salv < 0 or salv >= a.cost:
                raise DomainError("The residual value must be below the cost.")
            if latest is None and a.accumulated == 0:                       # nothing booked: simply new terms from the start
                a.method, a.life_months, a.rate_percent, a.salvage_value = method, int(life), rate or None, salv
                a.revised_months, a.revised_base = 0, None
            else:
                k0 = month_index(a, latest) if latest else 0
                base = a.cost - a.accumulated
                if int(life) <= k0:
                    raise DomainError(f"The asset has already been depreciated for {k0} months; the new total life must be longer than that.")
                if salv >= base:
                    raise DomainError(f"The residual value must be below the current net book value ({base}).")
                a.method, a.life_months, a.rate_percent, a.salvage_value = method, int(life), rate or None, salv
                a.revised_months, a.revised_base = k0, base
    a.save()
    after = {k: str(getattr(a, k)) for k in before}
    record_audit(user, "asset.update", a, before=before, after=after)
    return a


@transaction.atomic
def delete_asset(asset, user=None):
    """Delete a registered asset, keeping the books correct: every journal the asset created (purchase or opening entry and each month of
    depreciation) is REVERSED with a dated reversal entry (the original stays visible as reversed), then the asset and its schedule are removed.
    A disposed asset is part of the company's history and cannot be deleted. A cost that came from a construction project stays in the ledger
    (only the asset record goes, so the cost can be registered again)."""
    from apps.accounting.models import JournalEntry
    a = FixedAsset.objects.select_for_update().get(pk=asset.pk)
    org = a.organization
    if a.disposed_on or not a.is_active:
        raise DomainError("A disposed asset is part of your history and cannot be deleted.")
    keys = Q(source_type="depreciation", source_id=str(a.pk)) | Q(source_type__in=("asset_purchase", "asset_opening"), source_id=a.code)
    reversed_n = 0
    for je in JournalEntry.objects.filter(organization=org, status=JournalEntry.Status.POSTED).filter(keys).order_by("date", "id"):
        acc.reverse_entry(je, user, memo=f"Asset {a.code} deleted")
        reversed_n += 1
    a.entries.all().delete()
    record_audit(user, "asset.delete", a, code=a.code, reversed=reversed_n)
    a.delete()
    return reversed_n


def _book(a, org, as_of, user):
    booked, total = 0, ZERO
    sched = schedule_for(a)
    done = set(a.entries.values_list("period_end", flat=True))
    for kk in range(1, a.life_months + 1):
        y, m = divmod(a.in_service_date.month - 1 + kk - 1, 12)
        pe = month_end(date(a.in_service_date.year + y, m + 1, 1))
        if pe > as_of:
            break  # month not finished yet
        if pe in done or (a.last_period_end and pe <= a.last_period_end):
            continue
        amt = sched[kk - 1]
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
    later = a.entries.filter(period_end__gte=first).order_by("-period_end").first()
    if later is not None:
        raise DomainError(f"Depreciation is already booked up to {later.period_end:%d %b %Y}, which is after this disposal date. Dispose of the asset on a later date "
                          "(the month after the last booked depreciation) so the books stay consistent.")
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
                     "accumulated": a.accumulated, "net_book_value": a.net_book_value, "life_months": a.life_months, "method": a.method, "in_service_date": a.in_service_date})
    live = [r for r in rows if r["active"]]  # disposed assets stay in the list for the record but not in the totals
    return {"rows": rows, "total_cost": sum((r["cost"] for r in live), ZERO), "total_accumulated": sum((r["accumulated"] for r in live), ZERO),
            "total_nbv": sum((r["net_book_value"] for r in live), ZERO)}

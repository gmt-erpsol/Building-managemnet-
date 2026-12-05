from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.services import D, ZERO
from apps.core.exceptions import DomainError
from apps.core.models import record_audit
from apps.properties.models import Floor, Unit

from .models import CostAllocation, CostCode, CostEntry, Milestone, Project, ProgressUpdate, WorkPackage

P = Project.Status


def _lock(project):
    return Project.objects.select_for_update().get(pk=project.pk)


def spent(project) -> Decimal:
    return D(project.costs.aggregate(s=Sum("amount"))["s"])


def summary(project) -> dict:
    costs = list(project.costs.all())                     # one read (prefetched on lists); totals are added up here, not asked of the database again
    s = sum((c.amount for c in costs), ZERO)
    cap = sum((c.amount for c in costs if c.capitalizable), ZERO)
    by_cat = {}
    for c in costs:
        by_cat[c.category] = by_cat.get(c.category, ZERO) + c.amount
    return {"budget": project.budget, "spent": s, "remaining": project.budget - s, "capital_costs": cap, "expensed_costs": s - cap,
            "payable_outstanding": sum((c.outstanding for c in costs), ZERO), "retention_held": sum((c.retention_held for c in costs), ZERO),
            "by_category": by_cat,
            "percent_budget_used": round(float(s * 100 / project.budget), 1) if project.budget else 0,
            "over_budget": s > project.budget, "percent_complete": project.percent_complete}


@transaction.atomic
def start_project(project, user=None):
    project = _lock(project)
    if project.status != P.PLANNED:
        raise DomainError("Only planned projects can be started.")
    project.status = P.ACTIVE
    project.save(update_fields=["status"])
    record_audit(user, "project.start", project)
    return project


def project_context(project, purpose, cost_code=None, category=None, cost_center=None):
    ctx = {"project": project, "building": project.building if project.building_id else None, "floor": project.floor if project.floor_id else None,
           "purpose": purpose, "cost_code": cost_code, "category": category, "cost_center": cost_center}
    return {k: v for k, v in ctx.items() if v is not None}


def _dims(project, ctx=None):
    d = {"property": project.property}
    for k in ("building", "floor", "cost_center"):
        if ctx and ctx.get(k) is not None:
            d[k] = ctx[k]
    return d


@transaction.atomic
def record_cost(project, date, description, amount, category=None, retention_percent=0, capitalizable=None, supplier="",
                settled_by="payable", user=None, journal=None, source="direct", cost_code=None, work_package=None, cost_center=None) -> CostEntry:
    """Direct project cost, posted through the 'construction.cost' posting rule (capital -> CWIP, non-capital -> expense by default).
    A cost code supplies the default category and capitalisation policy. Costs coming from procurement pass `journal` (already posted)
    and are only registered here."""
    project = _lock(project)
    amount = D(amount)
    if amount <= 0:
        raise DomainError("Cost amount must be greater than zero.")
    if project.status != P.ACTIVE:
        raise DomainError("Costs can only be recorded on active projects.")
    if cost_code is not None:
        if cost_code.organization_id != project.organization_id or not cost_code.is_active:
            raise DomainError("Invalid cost code.")
        category = category or cost_code.category
        capitalizable = cost_code.capitalizable if capitalizable is None else capitalizable
    category = category or "other"
    capitalizable = True if capitalizable is None else bool(capitalizable)
    if work_package is not None and work_package.project_id != project.id:
        raise DomainError("The work package belongs to another project.")
    if spent(project) + amount > project.budget and not project.allow_overrun:
        raise DomainError(f"This cost would exceed the project budget ({project.budget}). A manager must allow overrun first.")
    ret = D(retention_percent)
    if not 0 <= ret <= 100:
        raise DomainError("Retention must be between 0 and 100 percent.")
    if ret and settled_by != "payable":
        raise DomainError("Retention only applies to costs payable to a contractor.")
    if settled_by not in ("payable", "cash", "bank"):
        raise DomainError("Settlement must be payable, cash or bank.")
    org = project.organization
    je = journal
    if je is None:
        retention = D(amount * ret / 100)
        comps = [{"role": "cost", "amount": amount, "description": description}]
        if settled_by == "payable":
            comps += [{"role": "payable", "amount": amount - retention}, {"role": "retention", "amount": retention}]
        else:
            comps.append({"role": "settlement", "amount": amount, "account": rules.method_account(project.organization, settled_by)})
        ctx = project_context(project, "capital" if capitalizable else "expense", cost_code, category, cost_center)
        je = rules.post_event(org, "construction.cost", date, comps, ctx=ctx, dims=_dims(project, ctx), memo=f"{project.code}: {description}", user=user,
                              source_type="project_cost", source_id=project.pk)
    c = CostEntry.objects.create(organization=org, project=project, date=date, description=description, category=category,
                                 amount=amount, retention_percent=ret, capitalizable=capitalizable, supplier=supplier,
                                 settled_by=settled_by, source=source, journal=je, created_by=user if getattr(user, "pk", None) else None,
                                 cost_code=cost_code, work_package=work_package, cost_center=cost_center)
    record_audit(user, "project.cost", c, project=project.code, amount=str(amount))
    return c


@transaction.atomic
def record_credit(project, date, description, amount, user=None, journal=None, category="materials") -> CostEntry:
    """A credit to a project (e.g. unused material returned to stock). The journal is already posted by the caller."""
    project = _lock(project)
    amount = D(amount)
    if amount <= 0:
        raise DomainError("Credit amount must be greater than zero.")
    if project.status != P.ACTIVE:
        raise DomainError("Credits can only be recorded on active projects.")
    if amount > spent(project):
        raise DomainError("A credit cannot be larger than the costs recorded on the project.")
    c = CostEntry.objects.create(organization=project.organization, project=project, date=date, description=description, category=category, amount=-amount,
                                 retention_percent=0, capitalizable=True, settled_by="bank", source="procurement", journal=journal,
                                 created_by=user if getattr(user, "pk", None) else None)
    record_audit(user, "project.credit", c, project=project.code, amount=str(amount))
    return c


@transaction.atomic
def record_progress(project, date, percent, note="", user=None):
    project = _lock(project)
    if project.status != P.ACTIVE:
        raise DomainError("Progress can only be recorded on active projects.")
    if not 0 <= percent <= 100:
        raise DomainError("Progress must be between 0 and 100.")
    if percent < project.percent_complete:
        raise DomainError(f"Progress cannot go backwards (currently {project.percent_complete}%).")
    pu = ProgressUpdate.objects.create(organization=project.organization, project=project, date=date, percent=percent, note=note,
                                       created_by=user if getattr(user, "pk", None) else None)
    project.percent_complete = percent
    project.save(update_fields=["percent_complete"])
    return pu


@transaction.atomic
def complete_project(project, user=None):
    project = _lock(project)
    if project.status != P.ACTIVE:
        raise DomainError("Only active projects can be completed.")
    if project.percent_complete < 100:
        raise DomainError("Record 100% progress before completing the project.")
    project.status = P.COMPLETED
    project.save(update_fields=["status"])
    record_audit(user, "project.complete", project)
    return project


@transaction.atomic
def review_capitalization(project, user):
    """An authorised person confirms which costs are capital before they are moved from CWIP to fixed assets."""
    project = _lock(project)
    if project.status != P.COMPLETED:
        raise DomainError("Only completed projects can be reviewed for capitalisation.")
    from apps.core.models import Role
    if not getattr(user, "is_superuser", False) and getattr(user, "role", None) not in (Role.COMPANY_ADMIN, Role.FINANCE_MANAGER, Role.ACCOUNTANT):
        raise DomainError("Your role cannot review capitalisation.")
    from django.utils import timezone
    project.capitalization_reviewed_by, project.capitalization_reviewed_at = user, timezone.now()
    project.save(update_fields=["capitalization_reviewed_by", "capitalization_reviewed_at"])
    record_audit(user, "project.capitalization_review", project, capital=str(D(project.costs.filter(capitalizable=True).aggregate(s=Sum("amount"))["s"])))
    return project


@transaction.atomic
def capitalize(project, date, user=None, allocations=None):
    """Move the capital costs from Construction WIP to fixed assets through the 'construction.capitalize' posting rule.
    Costs flagged non-capital stay expensed. With `allocations` ([{building|floor|unit, percent, life_months?, code?, name?}], percentages
    adding to 100) the capitalised cost is also registered as fixed assets per building / floor / unit so depreciation can start."""
    project = _lock(project)
    if project.status != P.COMPLETED:
        raise DomainError("Only completed projects can be capitalized.")
    org = project.organization
    if rules.get_settings(org).require_capitalization_review and project.capitalization_reviewed_by_id is None:
        raise DomainError("This company requires an authorised review before capitalisation. Review the project's capital costs first.")
    amount = D(project.costs.filter(capitalizable=True).aggregate(s=Sum("amount"))["s"])
    if amount <= 0:
        raise DomainError("There are no capital costs to capitalize.")
    plan = _asset_plan(project, amount, allocations)
    ctx = project_context(project, "capital")
    rules.post_event(org, "construction.capitalize", date, [{"role": "amount", "amount": amount}], ctx=ctx, dims=_dims(project, ctx),
                     memo=f"Capitalize {project.code}", user=user, source_type="capitalize", source_id=project.pk, idempotency_key=f"capitalize-{project.pk}")
    project.status, project.capitalized_amount, project.capitalized_at = P.CAPITALIZED, amount, date
    project.save(update_fields=["status", "capitalized_amount", "capitalized_at"])
    if plan:
        from apps.assets import services as asset_services
        settings = rules.get_settings(org)
        for i, row in enumerate(plan, 1):
            asset_services.register_asset(org, row["code"] or f"{project.code}-A{i}", row["name"] or f"{project.name} ({row['label']})", row["amount"],
                                          row["life_months"] or settings.default_asset_life_months, row["in_service"] or date, property=project.property,
                                          project=project, category="building", user=user, **_asset_place(row["target"]))
    record_audit(user, "project.capitalize", project, amount=str(amount), assets=len(plan))
    return project


def _asset_plan(project, amount, allocations):
    if not allocations:
        return []
    total = sum((D(a.get("percent")) for a in allocations), ZERO)
    if total != D(100):
        raise DomainError("Capitalisation percentages must add up to 100.")
    rows, left = [], amount
    for i, a in enumerate(allocations):
        target = _target(project.organization, a)
        label = target["label"]
        share = left if i == len(allocations) - 1 else D(amount * D(a.get("percent")) / 100)
        left -= share
        rows.append({"amount": share, "label": label, "code": a.get("code", ""), "name": a.get("name", ""), "life_months": int(a.get("life_months") or 0),
                     "in_service": a.get("in_service"), "target": target})
    return rows


def _asset_place(t):
    o, k = t["obj"], t["key"]
    if k == "building":
        return {"building": o}
    if k == "floor":
        return {"building": o.building, "floor": o}
    return {"building": o.floor.building, "floor": o.floor}


def _target(org, a):
    from apps.properties.models import Building, Floor, Unit
    for key, model in (("unit", Unit), ("floor", Floor), ("building", Building)):
        if a.get(key):
            obj = model.objects.filter(organization=org, pk=a[key]).first()
            if obj is None:
                raise DomainError(f"Unknown {key}.")
            return {"key": key, "obj": obj, "label": str(obj)}
    raise DomainError("Each allocation needs a building, floor or unit.")


@transaction.atomic
def handover_floor(project, level, name, usage, units, user=None):
    """Turn a finished construction project into rentable space: creates (or activates a planned) floor and its units.
    units: [{code, area_sqm, base_rate_per_sqm?, unit_type?}]"""
    project = _lock(project)
    if project.status not in (P.COMPLETED, P.CAPITALIZED):
        raise DomainError("Complete the project before handing over space.")
    if project.building_id is None:
        raise DomainError("Set the project's building first.")
    if not units:
        raise DomainError("Add at least one unit.")
    floor = Floor.objects.filter(building=project.building, level=level).first()
    if floor is None:
        floor = Floor.objects.create(organization=project.organization, building=project.building, level=level, name=name,
                                     intended_usage=usage, status="operational")
    else:
        if floor.status not in ("planned", "under_construction"):
            raise DomainError(f"Floor {level} already exists and is operational.")
        if Unit.objects.filter(floor=floor).exists():
            raise DomainError(f"Floor {level} already has units.")
        floor.status, floor.intended_usage = "operational", usage
        if name:
            floor.name = name
        floor.save()
    codes = [u["code"] for u in units]
    if len(set(codes)) != len(codes):
        raise DomainError("Unit codes must be unique.")
    for u in units:
        if D(u.get("area_sqm")) <= 0:
            raise DomainError(f"Unit {u['code']}: area must be greater than zero.")
        Unit.objects.create(organization=project.organization, floor=floor, code=u["code"], unit_type=u.get("unit_type", "shop"),
                            area_sqm=D(u["area_sqm"]), base_rate_per_sqm=D(u.get("base_rate_per_sqm")), status="available")
    record_audit(user, "project.handover", project, floor=level, units=len(units))
    return floor


def _cash_account(org, method):
    if method not in ("cash", "bank_transfer", "cheque"):
        raise DomainError("Payment method must be cash, bank_transfer or cheque.")
    return rules.method_account(org, method)


@transaction.atomic
def pay_cost(cost, amount, method, date, reference="", user=None):
    """Pay a contractor / supplier cost that was recorded as payable (Dr accounts payable / Cr cash|bank). Retention is paid separately."""
    cost = CostEntry.objects.select_for_update().select_related("project").get(pk=cost.pk)
    org = cost.organization
    amount = D(amount)
    if cost.source != "direct":
        raise DomainError("This cost came from a supplier bill: pay it under Supplier Bills.")
    if cost.settled_by != "payable":
        raise DomainError("This cost was already paid when it was recorded.")
    if amount <= 0:
        raise DomainError("Payment amount must be greater than zero.")
    if amount > cost.outstanding:
        raise DomainError(f"Payment ({amount}) is more than what is still owed on this cost ({cost.outstanding}).")
    ctx = project_context(cost.project, "capital" if cost.capitalizable else "expense", cost.cost_code, cost.category, cost.cost_center)
    rules.post_event(org, "construction.payment", date, [{"role": "payable", "amount": amount}, {"role": "settlement", "amount": amount, "account": _cash_account(org, method),
                                                                                              "description": reference}],
                     ctx=ctx, dims=_dims(cost.project, ctx), memo=f"{cost.project.code}: payment for {cost.description}", user=user, source_type="project_payment", source_id=cost.pk)
    cost.paid += amount
    cost.save(update_fields=["paid"])
    record_audit(user, "project.pay", cost, amount=str(amount))
    return cost


@transaction.atomic
def release_retention(cost, amount, method, date, reference="", user=None):
    """Pay out retention that was held back from a contractor (Dr retention payable / Cr cash|bank)."""
    cost = CostEntry.objects.select_for_update().select_related("project").get(pk=cost.pk)
    org = cost.organization
    amount = D(amount)
    if amount <= 0:
        raise DomainError("Amount must be greater than zero.")
    if amount > cost.retention_held:
        raise DomainError(f"Only {cost.retention_held} of retention is held on this cost.")
    ctx = project_context(cost.project, "capital" if cost.capitalizable else "expense", cost.cost_code, cost.category, cost.cost_center)
    rules.post_event(org, "construction.retention.release", date, [{"role": "retention", "amount": amount}, {"role": "settlement", "amount": amount,
                                                                                                           "account": _cash_account(org, method), "description": reference}],
                     ctx=ctx, dims=_dims(cost.project, ctx), memo=f"{cost.project.code}: retention released for {cost.description}", user=user,
                     source_type="project_retention", source_id=cost.pk)
    cost.retention_released += amount
    cost.save(update_fields=["retention_released"])
    record_audit(user, "project.retention", cost, amount=str(amount))
    return cost


def _cash_account_name(method):
    return "cash" if method == "cash" else "bank"


@transaction.atomic
def allocate_cost(cost, allocations, method="direct", user=None):
    """Share one cost over buildings, floors, units and cost centres. allocations: [{building|floor|unit|cost_center, percent | quantity}].
    method: direct (one target, 100%), percent (percentages add to 100), quantity (shares follow `quantity`), area (shares follow floor / unit area)."""
    cost = CostEntry.objects.select_for_update().select_related("project").get(pk=cost.pk)
    org = cost.organization
    if method not in ("direct", "percent", "quantity", "area"):
        raise DomainError("Method must be direct, percent, quantity or area.")
    if not allocations:
        raise DomainError("Add at least one target.")
    from apps.accounting.models import CostCenter
    from apps.properties.models import Building, Floor, Unit
    targets = []
    for a in allocations:
        t = {"building": None, "floor": None, "unit": None, "cost_center": None, "weight": ZERO}
        found = 0
        for key, model in (("building", Building), ("floor", Floor), ("unit", Unit), ("cost_center", CostCenter)):
            if a.get(key):
                obj = model.objects.filter(organization=org, pk=a[key]).first()
                if obj is None:
                    raise DomainError(f"Unknown {key.replace('_', ' ')}.")
                t[key] = obj
                found += 1
        if not found:
            raise DomainError("Each target needs a building, floor, unit or cost centre.")
        if method == "percent":
            t["weight"] = D(a.get("percent"))
        elif method == "quantity":
            t["weight"] = D(a.get("quantity"))
        elif method == "area":
            obj = t["unit"] or t["floor"]
            area = getattr(obj, "area_sqm", None) or getattr(obj, "gross_area_sqm", None)
            if not area:
                raise DomainError("Area-based allocation needs a floor or unit with an area.")
            t["weight"] = D(area)
        else:
            t["weight"] = D(100)
        targets.append(t)
    if method == "direct" and len(targets) != 1:
        raise DomainError("Direct assignment takes exactly one target.")
    if any(t["weight"] <= 0 for t in targets):
        raise DomainError("Every share must be greater than zero.")
    if method == "percent" and sum((t["weight"] for t in targets), ZERO) != D(100):
        raise DomainError("Percentages must add up to 100.")
    base = sum((t["weight"] for t in targets), ZERO)
    cost.allocations.all().delete()
    left = cost.amount
    for i, t in enumerate(targets):
        amt = left if i == len(targets) - 1 else D(cost.amount * t["weight"] / base)
        left -= amt
        CostAllocation.objects.create(organization=org, cost=cost, building=t["building"], floor=t["floor"], unit=t["unit"], cost_center=t["cost_center"],
                                      basis=method, percent=(t["weight"] * 100 / base).quantize(Decimal("0.0001")), amount=amt)
    record_audit(user, "project.allocate", cost, method=method, targets=len(targets))
    return cost


def committed_costs(project):
    """Value of approved purchase orders not yet received (money already promised but not yet in actual cost)."""
    from apps.procurement.models import PurchaseOrder
    pos = PurchaseOrder.objects.filter(organization=project.organization, project=project, status__in=("approved", "part_received"))
    total = sum((po.total for po in pos), ZERO)
    received = sum((po.received_value for po in pos), ZERO)
    return {"ordered": D(total), "received": D(received), "open": max(D(total) - D(received), ZERO)}


def costing_report(project):
    """Budget, committed, actual, forecast and the cost breakdowns the project cost screen shows."""
    project = Project.objects.get(pk=project.pk)
    costs = list(project.costs.select_related("cost_code", "work_package").prefetch_related("allocations"))
    actual = sum((c.amount for c in costs), ZERO)
    com = committed_costs(project)
    revised = project.budget
    original = project.original_budget or project.budget
    etc = project.estimate_to_complete if project.estimate_to_complete is not None else max(revised - actual - com["open"], ZERO)
    forecast = actual + com["open"] + etc
    by = lambda keyf: _group(costs, keyf)
    unallocated = ZERO
    by_building, by_floor = {}, {}
    for c in costs:
        al = list(c.allocations.all())
        if not al:
            unallocated += c.amount
        for a in al:
            if a.building_id:
                by_building[a.building.name] = by_building.get(a.building.name, ZERO) + a.amount
            if a.floor_id:
                by_floor[str(a.floor)] = by_floor.get(str(a.floor), ZERO) + a.amount
    return {"original_budget": original, "revised_budget": revised, "committed_open": com["open"], "committed_ordered": com["ordered"], "actual": actual,
            "remaining_budget": revised - actual - com["open"], "estimate_to_complete": etc, "etc_is_manual": project.estimate_to_complete is not None,
            "forecast_final_cost": forecast, "budget_variance": revised - forecast, "capital_costs": D(sum((c.amount for c in costs if c.capitalizable), ZERO)),
            "by_category": by(lambda c: c.category), "by_cost_code": by(lambda c: str(c.cost_code) if c.cost_code_id else "(no cost code)"),
            "by_contractor": by(lambda c: c.supplier or "(none named)"), "by_phase": by(lambda c: c.work_package.name if c.work_package_id else "(no phase)"),
            "by_building": _rows(by_building), "by_floor": _rows(by_floor), "unallocated": unallocated}


def _group(costs, keyf):
    out = {}
    for c in costs:
        k = keyf(c)
        out[k] = out.get(k, ZERO) + c.amount
    return _rows(out)


def _rows(d):
    return sorted(({"name": k, "amount": v} for k, v in d.items()), key=lambda r: -r["amount"])


@transaction.atomic
def set_estimate_to_complete(project, amount, user=None):
    project = _lock(project)
    if amount in (None, ""):
        project.estimate_to_complete = None
    else:
        amount = D(amount)
        if amount < 0:
            raise DomainError("The estimate cannot be negative.")
        project.estimate_to_complete = amount
    project.save(update_fields=["estimate_to_complete"])
    record_audit(user, "project.etc", project, amount=str(amount))
    return project


@transaction.atomic
def revise_budget(project, new_budget, reason, user=None):
    project = _lock(project)
    new_budget = D(new_budget)
    if project.status not in (P.PLANNED, P.ACTIVE):
        raise DomainError("The budget can only be revised on planned or active projects.")
    if not (reason or "").strip():
        raise DomainError("A reason is required.")
    if new_budget <= 0 or new_budget < spent(project):
        raise DomainError(f"The new budget must be positive and not below the amount already spent ({spent(project)}).")
    old = project.budget
    project.budget = new_budget
    project.notes = (project.notes + f"\nBudget revised {old} -> {new_budget}: {reason.strip()}").strip()
    project.save(update_fields=["budget", "notes"])
    record_audit(user, "project.budget", project, old=str(old), new=str(new_budget), reason=reason)
    return project


@transaction.atomic
def cancel_project(project, reason, user=None):
    project = _lock(project)
    if project.status not in (P.PLANNED, P.ACTIVE):
        raise DomainError("Only planned or active projects can be cancelled.")
    if project.costs.exists():
        raise DomainError("A project with recorded costs cannot be cancelled; complete it, or expense the costs with a journal first.")
    if not (reason or "").strip():
        raise DomainError("A reason is required.")
    project.status = P.CANCELLED
    project.notes = (project.notes + f"\nCancelled: {reason.strip()}").strip()
    project.save(update_fields=["status", "notes"])
    record_audit(user, "project.cancel", project, reason=reason)
    return project


# ---- planning: work packages (Gantt) and milestones -------------------------------------------------
def _open_for_planning(project):
    if project.status in (P.CAPITALIZED, P.CANCELLED):
        raise DomainError("This project is closed.")


@transaction.atomic
def add_package(project, name, start_date, end_date, contractor="", user=None):
    _open_for_planning(project)
    if not (name or "").strip():
        raise DomainError("Give the work package a name.")
    if end_date < start_date:
        raise DomainError("The end date cannot be before the start date.")
    wp = WorkPackage.objects.create(organization=project.organization, project=project, name=name.strip(), start_date=start_date, end_date=end_date,
                                    contractor=(contractor or "").strip())
    record_audit(user, "package.add", wp)
    return wp


@transaction.atomic
def update_package(project, package_id, name, start_date, end_date, contractor="", user=None):
    _open_for_planning(project)
    wp = WorkPackage.objects.select_for_update().filter(project=project, pk=package_id).first()
    if wp is None:
        raise DomainError("Unknown work package.")
    if not (name or "").strip():
        raise DomainError("Give the work package a name.")
    if end_date < start_date:
        raise DomainError("The end date cannot be before the start date.")
    wp.name, wp.start_date, wp.end_date, wp.contractor = name.strip(), start_date, end_date, (contractor or "").strip()
    wp.save(update_fields=["name", "start_date", "end_date", "contractor"])
    record_audit(user, "package.update", wp)
    return wp


@transaction.atomic
def update_milestone(project, milestone_id, name, due_date, user=None):
    _open_for_planning(project)
    m = Milestone.objects.select_for_update().filter(project=project, pk=milestone_id).first()
    if m is None:
        raise DomainError("Unknown milestone.")
    if m.achieved_on:
        raise DomainError("An achieved milestone cannot be changed.")
    if not (name or "").strip():
        raise DomainError("Give the milestone a name.")
    m.name, m.due_date = name.strip(), due_date
    m.save(update_fields=["name", "due_date"])
    record_audit(user, "milestone.update", m)
    return m


@transaction.atomic
def set_package_progress(project, package_id, percent, user=None):
    _open_for_planning(project)
    wp = WorkPackage.objects.select_for_update().filter(project=project, pk=package_id).first()
    if wp is None:
        raise DomainError("Unknown work package.")
    percent = int(percent)
    if not 0 <= percent <= 100:
        raise DomainError("Progress must be between 0 and 100.")
    wp.percent_complete = percent
    wp.save(update_fields=["percent_complete"])
    record_audit(user, "package.progress", wp, percent=percent)
    return wp


@transaction.atomic
def add_milestone(project, name, due_date, user=None):
    _open_for_planning(project)
    if not (name or "").strip():
        raise DomainError("Give the milestone a name.")
    m = Milestone.objects.create(organization=project.organization, project=project, name=name.strip(), due_date=due_date)
    record_audit(user, "milestone.add", m)
    return m


@transaction.atomic
def achieve_milestone(project, milestone_id, on, user=None):
    _open_for_planning(project)
    m = Milestone.objects.select_for_update().filter(project=project, pk=milestone_id).first()
    if m is None:
        raise DomainError("Unknown milestone.")
    if m.achieved_on:
        raise DomainError("This milestone is already marked as achieved.")
    m.achieved_on = on
    m.save(update_fields=["achieved_on"])
    record_audit(user, "milestone.achieve", m)
    return m


def timeline(project, today=None):
    """Everything the project command centre draws: dates, Gantt bars, milestones, cost by category and by contractor/supplier."""
    from datetime import date as _date
    today = today or _date.today()
    packages = [{"id": w.id, "name": w.name, "contractor": w.contractor, "start": w.start_date, "end": w.end_date, "percent": w.percent_complete,
                 "late": w.percent_complete < 100 and w.end_date < today} for w in project.packages.all()]
    miles = [{"id": m.id, "name": m.name, "due": m.due_date, "achieved_on": m.achieved_on, "late": m.achieved_on is None and m.due_date < today}
             for m in project.milestones.all()]
    by_supplier = {}
    for c in project.costs.all():
        key = c.supplier or "(no supplier named)"
        by_supplier[key] = by_supplier.get(key, ZERO) + c.amount
    s = summary(project)
    return {"project": {"id": project.id, "code": project.code, "name": project.name, "status": project.status, "start": project.start_date,
                        "planned_end": project.planned_end, "percent": project.percent_complete, "building": project.building_id},
            "packages": packages, "milestones": miles, "summary": s,
            "by_supplier": sorted(({"supplier": k, "amount": v} for k, v in by_supplier.items()), key=lambda r: -r["amount"]),
            "progress": [{"date": p.date, "percent": p.percent, "note": p.note} for p in project.progress.all().order_by("date", "id")],
            "alerts": [a for a in (
                [f"{sum(1 for p in packages if p['late'])} work package(s) are past their end date and not complete"] if any(p["late"] for p in packages) else []) + (
                [f"{sum(1 for m in miles if m['late'])} milestone(s) are overdue"] if any(m["late"] for m in miles) else []) + (
                ["Budget exceeded"] if s.get("over_budget") else []) + (
                ["The planned end date has passed"] if project.planned_end and project.planned_end < today and project.status == "active" else [])]}

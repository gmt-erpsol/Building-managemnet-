from apps.core.models import Organization


def next_number(org, model, field, prefix, year) -> str:
    """Gap-free-per-organization document numbers. Call inside transaction.atomic();
    locks the organization row so concurrent requests cannot take the same number."""
    Organization.objects.select_for_update().get(pk=org.pk)
    start = f"{prefix}-{year}-"
    # highest number used so far + 1 (a count would reuse a number after a deletion or a gap and collide with an existing document)
    last = (model.objects.filter(organization=org, **{f"{field}__startswith": start}).order_by(f"-{field}")
            .values_list(field, flat=True).first())
    try:
        n = int(str(last).rsplit("-", 1)[-1]) + 1 if last else 1
    except ValueError:
        n = model.objects.filter(organization=org, **{f"{field}__startswith": start}).count() + 1
    return f"{start}{n:06d}"

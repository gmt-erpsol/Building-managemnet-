from apps.core.models import Organization


def next_number(org, model, field, prefix, year) -> str:
    """Gap-free-per-organization document numbers. Call inside transaction.atomic();
    locks the organization row so concurrent requests cannot take the same number."""
    Organization.objects.select_for_update().get(pk=org.pk)
    start = f"{prefix}-{year}-"
    n = model.objects.filter(organization=org, **{f"{field}__startswith": start}).count() + 1
    return f"{start}{n:06d}"

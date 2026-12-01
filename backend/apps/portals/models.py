from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel, User


class PortalAccount(OrgScopedModel):
    """Links a portal login (role tenant / hotel_guest) to exactly one tenant or guest record."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="portal_account")
    tenant = models.ForeignKey("leasing.Tenant", null=True, blank=True, on_delete=models.PROTECT, related_name="portal_accounts")
    guest = models.ForeignKey("hotel.Guest", null=True, blank=True, on_delete=models.PROTECT, related_name="portal_accounts")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=(Q(tenant__isnull=False) & Q(guest__isnull=True)) | (Q(tenant__isnull=True) & Q(guest__isnull=False)),
                                              name="portal_exactly_one_subject")]

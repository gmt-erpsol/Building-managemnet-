from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel, User


class PortalAccount(OrgScopedModel):
    """Links a portal login (role tenant / hotel_guest) to exactly one tenant or guest record."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="portal_account")
    tenant = models.ForeignKey("leasing.Tenant", null=True, blank=True, on_delete=models.PROTECT, related_name="portal_accounts")
    guest = models.ForeignKey("hotel.Guest", null=True, blank=True, on_delete=models.PROTECT, related_name="portal_accounts")
    code = models.CharField(max_length=8, blank=True, db_index=True, help_text="Short reference code printed on the login slip; quote it to staff for help")
    must_change_password = models.BooleanField(default=False, help_text="Set while the password is a temporary one handed out by staff")
    # a guest login belongs to ONE stay: made at check-in, switched off at check-out, kept as history (a later stay gets a new login)
    reservation = models.ForeignKey("hotel.Reservation", null=True, blank=True, on_delete=models.SET_NULL, related_name="portal_logins")
    stay_password = models.CharField(max_length=40, blank=True, help_text="Temporary password of a stay login, kept so the front desk can reprint it")
    ended_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=(Q(tenant__isnull=False) & Q(guest__isnull=True)) | (Q(tenant__isnull=True) & Q(guest__isnull=False)),
                                              name="portal_exactly_one_subject")]

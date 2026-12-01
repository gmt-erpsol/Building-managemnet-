from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel, User


class SmsMessage(OrgScopedModel):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    to = models.CharField(max_length=20)
    body = models.CharField(max_length=480)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.QUEUED)
    provider = models.CharField(max_length=30, default="mock")
    provider_ref = models.CharField(max_length=80, blank=True)
    error = models.CharField(max_length=300, blank=True)
    dedupe_key = models.CharField(max_length=100, blank=True)
    kind = models.CharField(max_length=30, default="manual")
    related_id = models.CharField(max_length=30, blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "dedupe_key"], condition=~Q(dedupe_key=""), name="uniq_sms_dedupe")]

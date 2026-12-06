"""Documents attached to business records. One generic, org-scoped store used by every screen that needs documents
(tenants, leases, units, suppliers, bills, projects, work orders, guests, assets, ...)."""
import mimetypes
import os

from django.apps import apps
from django.http import FileResponse
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .exceptions import DomainError
from .models import PORTAL_ROLES, Attachment, Role, record_audit
from .permissions import ModuleLicensed, OrgRolePermission

MAX_BYTES = 10 * 1024 * 1024
ALLOWED = {"pdf", "png", "jpg", "jpeg", "webp", "gif", "doc", "docx", "xls", "xlsx", "csv", "txt", "ppt", "pptx", "dwg", "dxf"}
# attachable records: 'app.Model' -> licensed module that owns it
TARGETS = {
    "properties.Property": "properties", "properties.Building": "properties", "properties.Floor": "properties", "properties.Unit": "properties",
    "leasing.Tenant": "leasing", "leasing.Lease": "leasing",
    "billing.Invoice": "billing", "billing.Payment": "billing",
    "accounting.JournalEntry": "accounting",
    "construction.Project": "construction", "construction.CostEntry": "construction",
    "hotel.Guest": "hotel", "hotel.Reservation": "hotel",
    "maintenance.WorkOrder": "maintenance",
    "procurement.Supplier": "procurement", "procurement.PurchaseOrder": "procurement", "procurement.SupplierBill": "procurement",
    "assets.FixedAsset": "accounting",
    "hr.Employee": "hr",
    "reqs.Request": "requests",          # not a licensed module: visible to whoever may see the request
}
WRITERS = (Role.COMPANY_ADMIN,)


def _guard(request, target, object_id, write):
    """Resolve the record and make sure the caller may use this module. Returns the record."""
    module = TARGETS.get(target)
    if not module:
        raise DomainError("Documents cannot be attached to this kind of record.")
    u = request.user
    from datetime import date
    from .models import ModuleEntitlement
    if module == "requests":
        obj = apps.get_model(target).objects.filter(pk=object_id, organization_id=u.organization_id).first()
        from apps.reqs.services import visible_to
        if obj is None or not visible_to(u, obj):
            raise DomainError("Record not found.")
        return obj
    if not u.is_superuser:
        ent = ModuleEntitlement.objects.filter(organization_id=u.organization_id, module=module, enabled=True).first()
        if not ent or (ent.valid_until and ent.valid_until < date.today()):
            raise DomainError("This module is not licensed for your company.")
        from .permissions import FINANCE_READ, PAYABLES_READ, can_read, role_levels
        lvl = role_levels(u).get(module) if u.role != Role.COMPANY_ADMIN else None
        if lvl == "none" or (write and lvl == "read"):
            raise DomainError("You do not have permission for this module.")
        narrow = FINANCE_READ if module == "accounting" else PAYABLES_READ if target in ("procurement.SupplierBill",) else None
        if not can_read(u, module, narrow):                   # the same read rules as the screens: no document access the screen would refuse
            raise DomainError("You do not have permission for this module.")
        if write and u.role == Role.AUDITOR:
            raise DomainError("Auditors can read documents but not add or remove them.")
    if target == "hr.Employee" and not u.is_superuser:       # personnel files are private to HR, finance, management and audit
        from apps.hr.views import HrReaders
        if not HrReaders().has_permission(request, None):
            raise DomainError("Personnel files are restricted to HR, finance and management.")
    model = apps.get_model(target)
    obj = model.objects.filter(pk=object_id, organization_id=u.organization_id).first()
    if obj is None:
        raise DomainError("Record not found.")
    return obj


def _ser(a: Attachment, request):
    return {"id": a.id, "title": a.title, "category": a.category, "name": a.original_name, "size": a.size, "content_type": a.content_type,
            "uploaded_by": a.uploaded_by.username if a.uploaded_by_id else "", "created_at": a.created_at,
            "url": f"/api/v1/attachments/{a.id}/download/"}


class StaffOnly(OrgRolePermission):
    """Staff of a company; the module check is done per target inside the view."""


class AttachmentList(APIView):
    permission_classes = [StaffOnly]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        t, i = request.query_params.get("target", ""), request.query_params.get("id", "")
        if not i.isdigit():
            raise DomainError("id is required.")
        _guard(request, t, int(i), write=False)
        qs = Attachment.objects.filter(organization=request.user.organization, target=t, object_id=int(i)).select_related("uploaded_by")
        return Response([_ser(a, request) for a in qs])

    def post(self, request):
        t, i = request.data.get("target", ""), request.data.get("id", "")
        if not str(i).isdigit():
            raise DomainError("id is required.")
        _guard(request, t, int(i), write=True)
        f = request.FILES.get("file")
        if not f:
            raise DomainError("Choose a file to attach.")
        ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""
        if ext not in ALLOWED:
            raise DomainError(f"This file type is not allowed. Allowed: {', '.join(sorted(ALLOWED))}.")
        if f.size > MAX_BYTES:
            raise DomainError("The file is larger than 10 MB.")
        a = Attachment.objects.create(organization=request.user.organization, target=t, object_id=int(i), file=f,
                                      title=(request.data.get("title") or f.name)[:200], category=(request.data.get("category") or "")[:60],
                                      original_name=os.path.basename(f.name)[:255], size=f.size,
                                      content_type=(mimetypes.guess_type(f.name)[0] or "")[:100], uploaded_by=request.user)
        record_audit(request.user, "attachment.add", a, target=t, object_id=int(i), name=a.original_name)
        return Response(_ser(a, request), status=201)


class AttachmentDetail(APIView):
    permission_classes = [StaffOnly]

    def _get(self, request, pk):
        a = Attachment.objects.filter(pk=pk, organization=request.user.organization).first()
        if a is None:
            raise DomainError("Document not found.")
        return a

    def get(self, request, pk):                                   # download (authenticated; files are never served from a public URL)
        a = self._get(request, pk)
        _guard(request, a.target, a.object_id, write=False)
        resp = FileResponse(a.file.open("rb"), as_attachment=True, filename=a.original_name)
        return resp

    def delete(self, request, pk):
        a = self._get(request, pk)
        obj = _guard(request, a.target, a.object_id, write=True)
        if a.target in ("accounting.JournalEntry", "billing.Invoice", "billing.Payment", "procurement.SupplierBill") and getattr(obj, "status", "draft") != "draft":
            raise DomainError("Documents attached to posted accounting records are evidence and cannot be removed.")
        record_audit(request.user, "attachment.delete", a, target=a.target, object_id=a.object_id, name=a.original_name)
        a.file.delete(save=False)
        a.delete()
        return Response(status=204)

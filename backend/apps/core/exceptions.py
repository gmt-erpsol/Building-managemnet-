from decimal import InvalidOperation

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.views import exception_handler


class DomainError(Exception):
    """Business-rule violation; surfaced to API clients as HTTP 400."""


def api_exception_handler(exc, context):
    if isinstance(exc, DomainError):
        exc = DRFValidationError(detail=str(exc))
    elif isinstance(exc, DjangoValidationError):
        exc = DRFValidationError(detail=exc.messages)
    elif isinstance(exc, IntegrityError):
        exc = DRFValidationError(detail="Duplicate or conflicting record.")
    elif isinstance(exc, InvalidOperation):
        exc = DRFValidationError(detail="A number in the request is not valid.")
    elif isinstance(exc, ValueError) and any(m in str(exc) for m in ("isoformat", "out of range", "month must be", "day is out of")):
        exc = DRFValidationError(detail="A date in the request is not valid. Dates are written YYYY-MM-DD.")   # one clean 400 for every screen
    return exception_handler(exc, context)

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
    return exception_handler(exc, context)

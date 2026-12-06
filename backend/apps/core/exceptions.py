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
    resp = exception_handler(exc, context)
    if resp is None:     # an unexpected fault: answer in JSON (never a web page) and keep the details in the server log
        import logging
        from rest_framework.response import Response
        logging.getLogger("tv.api").exception("Unhandled error in %s", getattr(context.get("view"), "__class__", type("x", (), {})).__name__, exc_info=exc)
        from django.conf import settings
        msg = "The server had a problem. Please try again; if it keeps happening tell your administrator."
        if settings.DEBUG:       # on a development machine the screen also names the fault, so it can be fixed without reading the console
            msg += f" [{type(exc).__name__}: {str(exc)[:300]}]"
        return Response({"detail": msg}, status=500)
    return resp

"""Which bank account a request pays from or receives into.

The front end sends the chosen account in the X-Bank-Account header while it saves a payment form. The middleware keeps it in a context variable
for the duration of that one request, and `rules.method_account` reads it when it picks the ledger account for a non-cash method. Nothing outside
a request ever sees a value (services called from scripts, seeds and tests use the default account)."""
from contextvars import ContextVar

_current: ContextVar = ContextVar("bank_account_id", default=None)


def current():
    return _current.get()


class BankAccountMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        raw = (request.META.get("HTTP_X_BANK_ACCOUNT") or "").strip()
        token = _current.set(int(raw) if raw.isdigit() else None)
        try:
            return self.get_response(request)
        finally:
            _current.reset(token)

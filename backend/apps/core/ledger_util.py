"""Create a posting account (and its mapping key) on demand, for organisations whose chart was created before the account existed."""
from apps.accounting.models import Account, AccountMapping


def ensure_mapped_account(org, key, code, name, type_):
    m = AccountMapping.objects.filter(organization=org, key=key).select_related("account").first()
    if m:
        return m.account
    a = Account.objects.filter(organization=org, code=code).first()
    if a is None:
        a = Account.objects.create(organization=org, code=code, name=name, type=type_)
    AccountMapping.objects.create(organization=org, key=key, account=a)
    return a

try:
    from .celery import app as celery_app
    __all__ = ("celery_app",)
except Exception:  # celery optional at import time (e.g. minimal test envs)
    pass

from django.apps import AppConfig
from django.db.models.signals import post_migrate


class ConstructionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.construction"

    def ready(self):
        from .seed import on_post_migrate
        post_migrate.connect(on_post_migrate, dispatch_uid="tv_seed_cost_codes")

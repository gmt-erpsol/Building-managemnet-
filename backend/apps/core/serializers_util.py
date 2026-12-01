from .api import OrgModelSerializer


def plain(model, read_only=()):
    """Org-safe ModelSerializer with all fields; `organization` and any extra read_only are server-controlled."""
    class S(OrgModelSerializer):
        class Meta:
            fields = "__all__"
            read_only_fields = ("organization",) + tuple(read_only)
    S.Meta.model = model
    S.__name__ = f"{model.__name__}Serializer"
    return S

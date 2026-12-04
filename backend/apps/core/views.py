from rest_framework.response import Response
from rest_framework.generics import RetrieveUpdateAPIView

from .serializers import MeSerializer


class MeView(RetrieveUpdateAPIView):
    """Current user; language and theme preferences persist server-side across devices."""
    serializer_class = MeSerializer

    def get_object(self):
        return self.request.user

    def update(self, request, *a, **kw):
        if getattr(request.user, "impersonator", None) is not None:      # preferences of the person being impersonated stay as they are
            return Response(self.get_serializer(request.user).data)
        return super().update(request, *a, **kw)

from rest_framework.generics import RetrieveUpdateAPIView

from .serializers import MeSerializer


class MeView(RetrieveUpdateAPIView):
    """Current user; language and theme preferences persist server-side across devices."""
    serializer_class = MeSerializer

    def get_object(self):
        return self.request.user

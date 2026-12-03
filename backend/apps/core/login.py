"""Sign-in view. Kept apart from auth.py: auth.py is loaded while Django REST framework configures itself, and importing the
simplejwt views there would create a circular import."""
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from .auth import fingerprint


class FingerprintTokenSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["fp"] = fingerprint(user)          # copied into the access tokens made from this refresh token
        return token


class LoginView(TokenObtainPairView):
    serializer_class = FingerprintTokenSerializer

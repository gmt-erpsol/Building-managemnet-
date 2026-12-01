from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("sms/messages", views.SmsViewSet)
urlpatterns = router.urls

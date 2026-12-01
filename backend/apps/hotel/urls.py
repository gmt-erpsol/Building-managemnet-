from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("hotel/hotels", views.HotelViewSet)
router.register("hotel/outlets", views.OutletViewSet)
router.register("hotel/room-types", views.RoomTypeViewSet)
router.register("hotel/rooms", views.RoomViewSet)
router.register("hotel/guests", views.GuestViewSet)
router.register("hotel/reservations", views.ReservationViewSet)
router.register("hotel/housekeeping", views.HousekeepingViewSet)
urlpatterns = router.urls + [
    path("hotel/night-audit/", views.NightAuditView.as_view()),
    path("hotel/availability/", views.AvailabilityView.as_view()),
    path("hotel/stats/", views.StatsView.as_view()),
    path("hotel/frontdesk/", views.FrontDeskView.as_view()),
]

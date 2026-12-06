from rest_framework.routers import SimpleRouter

from django.urls import path

from . import views

router = SimpleRouter()
router.register("fnb/terms", views.TermsViewSet)
router.register("fnb/declarations", views.DeclarationViewSet)
router.register("fnb/categories", views.CategoryViewSet)
router.register("fnb/menu", views.MenuItemViewSet)
router.register("fnb/tables", views.TableViewSet)
router.register("fnb/shifts", views.ShiftViewSet)
router.register("fnb/orders", views.OrderViewSet)
urlpatterns = [path("fnb/sample-data/", views.SampleDataView.as_view())] + router.urls

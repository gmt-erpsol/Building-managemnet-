from django.urls import path

from .exports import ExportView

urlpatterns = [path("export/<str:kind>/", ExportView.as_view())]

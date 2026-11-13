from django.urls import path

from . import views

app_name = "emergencies"

urlpatterns = [
    path("", views.emergency_list, name="list"),
    path("new/", views.emergency_create, name="create"),
    path("<int:pk>/", views.emergency_detail, name="detail"),
    path("<int:emergency_id>/lots/new/", views.lot_create, name="lot_create"),
    path("<int:pk>/decide/", views.emergency_decide, name="decide"),
    path("<int:pk>/adjudicate/", views.emergency_adjudicate, name="adjudicate"),
    path("<int:pk>/start-execution/", views.emergency_start_execution, name="start_execution"),
    path("monitor/", views.emergency_monitor, name="monitor"),
]

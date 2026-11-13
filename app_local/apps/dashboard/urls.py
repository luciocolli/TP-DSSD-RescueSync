from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.dashboard_home, name="home"),
    path("stage-times/", views.stage_times, name="stage_times"),
    path("export/", views.export, name="export"),
]

from django.urls import path

from . import views

app_name = "bonita"

urlpatterns = [
    path("cases/", views.case_list, name="case_list"),
]

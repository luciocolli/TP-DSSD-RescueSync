from django.urls import path

from . import views

app_name = "organizations"

urlpatterns = [
    path("", views.ong_list, name="list"),
    path("<int:pk>/", views.ong_detail, name="detail"),
    path("inventory/", views.inventory_list, name="inventory"),
    path("inventory/new/", views.inventory_form, name="inventory_create"),
    path("inventory/<int:pk>/edit/", views.inventory_form, name="inventory_edit"),
    path("inventory/<int:pk>/delete/", views.inventory_delete, name="inventory_delete"),
]

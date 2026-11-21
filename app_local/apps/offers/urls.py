from django.urls import path

from . import views

app_name = "offers"

urlpatterns = [
    path("", views.offer_list, name="list"),
    path("new/", views.offer_create, name="create"),
    path("other/", views.other_offers, name="other_offers"),
    path("lots/", views.lot_options, name="lot_options"),
    path("<int:pk>/", views.offer_detail, name="detail"),
    path("<int:pk>/edit/", views.offer_edit, name="edit"),
    path("<int:pk>/withdraw/", views.offer_withdraw, name="withdraw"),
    path(
        "<int:pk>/consortium/accept/",
        views.respond_invitation,
        {"answer": "accept"},
        name="accept_invitation",
    ),
    path(
        "<int:pk>/consortium/reject/",
        views.respond_invitation,
        {"answer": "reject"},
        name="reject_invitation",
    ),
    path("emergency/<int:emergency_id>/finish/", views.finish_activities, name="finish"),
    path("notifications/", views.notification_list, name="notifications"),
]

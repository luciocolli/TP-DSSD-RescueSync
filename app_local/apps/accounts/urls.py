from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.RescueSyncLoginView.as_view(), name="login"),
    path("logout/", views.RescueSyncLogoutView.as_view(), name="logout"),
    path("signup/", views.signup, name="signup"),
    path("redirect/", views.post_login_redirect, name="post_login_redirect"),
    #path("switch/<int:user_id>/", views.switch_user, name="switch_user"),
]

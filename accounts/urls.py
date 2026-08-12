from django.urls import path, include
from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("search_users/", views.search_users, name="search_users"),
]

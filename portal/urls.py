from django.contrib import admin
from django.urls import include, path

from desk.accounts import account
from desk.gateways import start
from desk.operations import operations
from desk.views import desk

urlpatterns = [
    path("operations/", operations),
    path("billing/gateway/start/", start),
    path("admin/", admin.site.urls),
    path("login/", account),
    path("register/", account, {"mode": "register"}),
    path("verify/<str:token>/", account, {"mode": "verify"}),
    path("accounts/login/", account),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", desk),
    path("<slug:page>/", desk),
    path("<slug:page>/<int:pk>/", desk),
    path("<slug:page>/<slug:action>/", desk),
    path("<slug:page>/<int:pk>/<slug:action>/", desk),
]

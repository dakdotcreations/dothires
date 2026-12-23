from allauth.account import views as auth
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView, TemplateView

from hiring import identity
from hiring import views as v
from hiring.api import api
from hiring.uploads import upload

urlpatterns = [
    path("admin/login/", RedirectView.as_view(pattern_name="account_login")),
    path("admin/", admin.site.urls),
    path("login/", identity.entry, name="account_login"),
    path("join/", identity.entry, {"signup": True}, name="account_signup"),
    path("code/", identity.verify, name="verify"),
    path("logout/", auth.logout, name="account_logout"),
    path("reauthenticate/", auth.reauthenticate, name="account_reauthenticate"),
    path("account/", RedirectView.as_view(pattern_name="desk"), name="account_email"),
    path("inactive/", auth.account_inactive, name="account_inactive"),
    path("security/webauthn/login/", identity.PasskeyLoginView.as_view()),
    path("security/", include("allauth.mfa.urls")),
]


urlpatterns += (
    [
        path(
            "sw.js",
            TemplateView.as_view(template_name="sw.js", content_type="text/javascript"),
        ),
        path("terms/", TemplateView.as_view(template_name="terms.html")),
        path("", v.jobs, name="jobs"),
        path("jobs/<int:pk>/", v.job, name="job"),
        path("desk/", v.desk, name="desk"),
        path("preferences/", v.settings_view),
        path("reference/<uuid:token>/", v.reply, name="reply"),
        path("jobs/<int:pk>/edit/", v.edit, {"kind": "vacancy"}),
        path("jobs/<int:pk>/teachers/", v.search, name="search"),
        path("jobs/<int:pk>/connect/", v.connect),
        path("pipeline/<int:pk>/", v.thread, name="thread"),
        path("invoice/<int:pk>/", v.receipt),
        path("exam/<int:pk>/", v.start),
        path("attempt/<int:pk>/<int:index>/", v.attempt, name="attempt"),
    ]
    + [
        path(f"edit/{k}/", v.edit, {"kind": k})
        for k in ["school", "profile", "vacancy", "document", "reference", "demo"]
    ]
    + [
        path(f"files/{k}/<int:pk>/", v.download, {"kind": k})
        for k in ["document", "proof", "message", "video", "photo", "logo"]
    ]
    + [
        path(f"review/{k}/<int:pk>/", v.review, {"kind": k})
        for k in ["demo", "written"]
    ]
)
urlpatterns.append(path("reports/", v.reports))

urlpatterns.append(path("api/v1/demo-lessons/upload/", upload))

urlpatterns.append(path("api/v1/", api.urls))

from django.conf import settings
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.utils.cache import add_never_cache_headers


def site(request):
    return {"public_url": settings.PUBLIC_URL.rstrip("/")}


class AccessPolicy:
    """Apply the same staff enrollment gate to HTML, admin, file and API routes."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and not user.email:
            logout(request)
            return redirect("account_login")
        if (
            user.is_staff
            and not request.path.startswith(
                ("/security/", "/logout/", "/reauthenticate/", "/static/")
            )
            and not user.authenticator_set.filter(
                type__in=["webauthn", "totp"]
            ).exists()
        ):
            return redirect("mfa_index")
        response = self.get_response(request)
        if user.is_authenticated or request.path.startswith(
            ("/security/", "/reference/", "/code/")
        ):
            add_never_cache_headers(response)
        response["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

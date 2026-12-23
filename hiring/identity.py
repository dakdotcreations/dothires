import secrets
from datetime import timedelta
from smtplib import SMTPException

from allauth.account.adapter import get_adapter
from allauth.account.forms import LoginForm
from allauth.account.internal.flows.login import record_authentication
from allauth.account.models import EmailAddress
from allauth.account.utils import perform_login
from allauth.mfa.adapter import DefaultMFAAdapter
from allauth.mfa.webauthn.forms import AddWebAuthnForm, LoginWebAuthnForm
from allauth.mfa.webauthn.internal import auth as webauthn
from allauth.mfa.webauthn.views import LoginWebAuthnView
from cryptography.fernet import Fernet
from django import forms
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from fido2.webauthn import AuthenticationResponse

from .development import ADDRESSES
from .models import Challenge, Membership, User


class SecurityAdapter(DefaultMFAAdapter):
    def encrypt(self, text):
        return Fernet(settings.MFA_KEY).encrypt(text.encode()).decode()

    def decrypt(self, encrypted_text):
        return Fernet(settings.MFA_KEY).decrypt(encrypted_text.encode()).decode()

    def get_public_key_credential_rp_entity(self):
        return {**super().get_public_key_credential_rp_entity(), "name": "Dothires"}


class PasskeyForm(AddWebAuthnForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["passwordless"].initial = True


class PasskeyLoginView(LoginWebAuthnView):
    @method_decorator(never_cache)
    def get(self, request, *args, **kwargs):
        if not get_adapter().is_ajax(request):
            return redirect("account_login")
        options = webauthn.begin_authentication(user=None)
        options["publicKey"]["userVerification"] = "required"
        return JsonResponse({"request_options": options})


class VerifiedLogin(LoginWebAuthnForm):
    def clean_credential(self):
        raw = self.cleaned_data["credential"]
        try:
            auth = super().clean_credential()
            verified = AuthenticationResponse.from_dict(
                raw
            ).response.authenticator_data.is_user_verified()
        except TypeError, KeyError, ValueError, AttributeError:
            raise forms.ValidationError("Invalid passkey response.")
        if not verified or not auth.user.is_active or not auth.user.email:
            raise forms.ValidationError(
                "Use a passkey with device verification or sign in with a code."
            )
        return auth


def normalize(value):
    value = value.strip().lower()
    validate_email(value)
    return value


def deliver(channel, to, body):
    if channel != "Email":
        raise ValueError("Only email delivery is enabled.")
    if not send_mail("Dothires", body, None, [to]):
        raise OSError("Email delivery failed.")


def throttle(bucket, max_requests):
    key = salted_hmac("requests", bucket).hexdigest()
    return not cache.add(key, 1, 600) and cache.incr(key) > max_requests


class Contact(forms.Form):
    contact = forms.EmailField(
        label="Email address",
        max_length=190,
        widget=forms.EmailInput(
            attrs={
                "placeholder": "name@example.com",
                "autocomplete": "username webauthn",
            }
        ),
    )
    remember = forms.BooleanField(
        required=False, label="Keep me signed in for 14 days on this device"
    )

    def clean_contact(self):
        return normalize(self.cleaned_data["contact"])


class Signup(Contact):
    role = forms.ChoiceField(
        choices=[("Teacher", "Teacher"), ("School", "School")], widget=forms.RadioSelect
    )
    consent = forms.BooleanField(
        label="I agree to the terms and consent to profile and screening data processing."
    )


class DevelopmentLogin(LoginForm):
    def clean_login(self):
        email = super().clean_login().lower()
        if email not in ADDRESSES.values():
            raise forms.ValidationError("Use a seeded development email address.")
        return email


@never_cache
def entry(request, signup=False):
    if request.user.is_authenticated:
        return redirect("desk")
    development = settings.DEBUG and settings.DEV_PASSWORD_LOGIN and not signup
    if development and request.GET.get("dev") == "1":
        form = DevelopmentLogin(request.POST or None, request=request)
        if form.is_valid():
            return form.login(request, redirect_url=reverse("desk"))
        return render(request, "development_login.html", {"form": form})
    form = (Signup if signup else Contact)(
        request.POST or None,
        initial={
            "role": "School" if request.GET.get("role") == "School" else "Teacher"
        },
        label_suffix="",
    )
    if form.is_valid():
        data = form.cleaned_data
        contact = data["contact"]
        if throttle(request.META["REMOTE_ADDR"], 30) or throttle(contact, 4):
            form.add_error(None, "Too many requests. Try again in 10 minutes.")
        else:
            code = f"{secrets.randbelow(1000000):06}"
            c = Challenge(
                contact=contact, role=data.get("role", ""), remember=data["remember"]
            )
            c.digest = salted_hmac(str(c.pk), code, algorithm="sha256").hexdigest()
            try:
                deliver(
                    "Email",
                    contact,
                    f"Your Dothires code is {code}. It expires in five minutes. Never share it.",
                )
            except OSError, SMTPException:
                form.add_error(
                    None, "Delivery failed. Please retry or use another method."
                )
            else:
                c.save()
                request.session["challenge"] = str(c.pk)
                return redirect("verify")
    return render(request, "entry.html", locals())


@never_cache
@transaction.atomic
def verify(request):
    if request.user.is_authenticated:
        return redirect("desk")
    c = (
        Challenge.objects.select_for_update()
        .filter(
            pk=request.session.get("challenge"),
            sent__gte=timezone.now() - timedelta(minutes=5),
            tries__lt=5,
            contact__contains="@",
        )
        .first()
    )
    if not c:
        return redirect("account_login")
    if request.method == "POST":
        code = request.POST.get("code", "").strip()
        if constant_time_compare(
            c.digest, salted_hmac(str(c.pk), code, algorithm="sha256").hexdigest()
        ):
            c.delete()
            request.session.pop("challenge")
            email = normalize(c.contact)
            user = User.objects.filter(email=email).first()
            new = not user
            if new and c.role in ("School", "Teacher"):
                user = User.objects.create_user(
                    email=email,
                    consent_at=timezone.now(),
                    channels=["Email"],
                )
                Membership.objects.create(user=user, role=c.role)
            if not user or not user.is_active:
                return render(request, "entry.html", {"missing": True})
            if user.email:
                EmailAddress.objects.get_or_create(
                    user=user,
                    email=user.email,
                    defaults={"verified": True, "primary": True},
                )
            request.session.set_expiry(1209600 if c.remember else 0)
            record_authentication(request, user, method="code")
            return perform_login(
                request, user, redirect_url=reverse("mfa_index" if new else "desk")
            )
        c.tries += 1
        c.save()
        error = (
            "Incorrect code. Please try again."
            if c.tries < 5
            else "Request a new code."
        )
    return render(request, "verify.html", locals())

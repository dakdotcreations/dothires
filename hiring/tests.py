import re
import uuid
from datetime import timedelta
from unittest.mock import patch

import pyotp
from allauth.mfa.models import Authenticator
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from . import models as m
from . import services as s


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
)
class Identity(TestCase):
    def test_passkey_options(self):
        response = self.client.get(
            "/security/webauthn/login/", HTTP_ACCEPT="application/json"
        )
        self.assertEqual(
            response.json()["request_options"]["publicKey"]["userVerification"],
            "required",
        )
        self.assertIn("no-store", response["Cache-Control"])

    def setUp(self):
        cache.clear()

    @patch("hiring.identity.deliver")
    def test_totp(self, send):
        email = "teacher@example.org"

        def enter(path):
            response = self.client.post(
                path, dict(contact=email, role="Teacher", consent=True)
            )
            self.assertRedirects(response, "/code/")
            code = re.search(r"code is (\d+)", send.call_args.args[-1])[1]
            return self.client.post("/code/", {"code": code})

        self.assertRedirects(enter("/join/"), "/security/")
        page = self.client.get("/security/totp/activate/")
        secret = page.context["form"].secret
        code = pyotp.TOTP(secret).now()
        result = self.client.post(
            "/security/totp/activate/", {"code": code}, follow=True
        )
        self.assertContains(result, "Recovery Codes")
        self.assertNotEqual(
            Authenticator.objects.get(type="totp").data["secret"], secret
        )
        self.client.logout()
        self.assertRedirects(enter("/login/"), "/security/authenticate/")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.client.post("/security/authenticate/", {"code": "notvalid"})
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertRedirects(
            self.client.post(
                "/security/authenticate/", {"code": pyotp.TOTP(secret).now()}
            ),
            "/desk/",
        )
        self.client.logout()
        enter("/login/")
        self.client.post("/security/authenticate/", {"code": code})
        self.assertNotIn("_auth_user_id", self.client.session)

    @patch("hiring.identity.deliver")
    def test_throttle(self, send):
        for _ in range(6):
            self.client.post("/login/", {"contact": "test@example.org"})
        self.assertEqual(send.call_count, 4)
        self.assertEqual(send.call_args.args[1], "test@example.org")
        for _ in range(5):
            self.client.post("/code/", {"code": "wrong"})
        self.assertRedirects(self.client.get("/code/"), "/login/")


def account(name, role):
    user = m.User.objects.create_user(name + "@example.org")
    m.Membership.objects.create(user=user, role=role)
    return user


class Hiring(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.u = account("teacher", "Teacher")
        self.owner = account("director", "School")
        self.t = m.Teacher.objects.create(
            user=self.u,
            name="Amina",
            district="Wakiso",
            experience=5,
            primary_subject="English",
            levels="Upper primary",
            available_from=timezone.localdate(),
            salary_min=321123,
            salary_max=700000,
        )
        self.org = m.School.objects.create(
            user=self.owner, name="Primary", status="Verified"
        )
        self.date = timezone.localdate() + timedelta(days=7)
        self.v = m.Vacancy.objects.create(
            school=self.org,
            subjects="English",
            title="Teacher",
            salary_min=500000,
            salary_max=800000,
            start=self.date,
            deadline=self.date,
            status="Open",
        )
        self.client.force_login(self.u)

    def test_pages(self):
        for path in [
            "/",
            "/desk/",
            "/jobs/1/",
            "/edit/profile/",
            "/edit/document/",
            "/edit/demo/",
            "/security/",
            "/edit/reference/",
        ]:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.assertEqual(self.client.get("/jobs/1/teachers/").status_code, 403)
        self.assertEqual(self.client.get("/files/proof/1/").status_code, 403)
        self.client.force_login(self.owner)
        for path in [
            "/desk/",
            "/edit/school/",
            "/edit/vacancy/",
            "/jobs/1/edit/",
            "/jobs/1/teachers/",
        ]:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.org.status = "Pending"
        self.org.save()
        self.assertEqual(self.client.get("/jobs/1/teachers/").status_code, 403)
        self.assertNotContains(self.client.get("/"), "Primary")

    def test_pipeline(self):
        self.client.post("/jobs/1/connect/", {"action": "Applied"})
        self.client.force_login(self.owner)
        url = "/pipeline/1/"
        for value in ("teacher@example.org", "321123"):
            self.assertNotContains(self.client.get(url), value)
        self.assertEqual(
            self.client.post(url, {"action": "Send", "body": "Hello"}).status_code, 403
        )
        self.client.post(url, {"action": "Accept"})
        self.assertContains(self.client.get(url), "teacher@example.org")
        self.client.post(url, {"action": "Send", "body": "Hello"})
        self.client.post(
            url, {"action": "Offered", "salary": 500000, "start": self.date}
        )
        self.assertFalse(m.Invoice.objects.exists())
        self.assertEqual(self.client.post(url, {"action": "Confirm"}).status_code, 403)
        self.client.force_login(self.u)
        self.assertContains(self.client.get(url), "Hello")
        self.client.post(url, {"action": "Confirm"})
        self.assertEqual(m.Invoice.objects.get().amount, 50000)
        self.assertEqual(self.client.post(url, {"action": "Confirm"}).status_code, 403)
        self.assertEqual(self.client.get("/invoice/1/").status_code, 403)
        self.client.force_login(self.owner)
        self.assertEqual(
            self.client.get("/invoice/1/")["Content-Type"], "application/pdf"
        )

    def test_panel(self):
        d = m.Demo.objects.create(topic="Fractions", teacher=self.t)
        for i, n in enumerate([5, 2, 5]):
            reviewer = account("r" + str(i), "Reviewer")
            r = m.Review.objects.create(reviewer=reviewer, demo=d)
            self.assertEqual(
                self.client.get(f"/review/demo/{r.pk}/").status_code,
                403 if i == 0 else 404,
            )
            self.client.force_login(reviewer)
            self.assertNotContains(
                self.client.get(f"/review/demo/{r.pk}/"), self.u.email
            )
            s.score_demo(r, reviewer, [n] * 8, "Feedback")
            d.refresh_from_db()
            if i == 1:
                self.assertTrue(d.needs_third)
        self.assertEqual(d.score, 4)
        self.assertTrue(self.t.badge_set.filter(kind="Demo").exists())

    def test_exam(self):
        exam = m.Exam.objects.create(subject="English", count=1)
        m.Question.objects.create(
            exam=exam, prompt="Choose", choices=["Yes", "No"], answer="Yes"
        )
        a = s.start_exam(self.t, exam)
        self.assertEqual(a, s.start_exam(self.t, exam))
        url = f"/attempt/{a.pk}/0/"
        self.assertContains(self.client.get(url), "Choose")
        self.client.post(url, {"answer": "Yes", "action": "save"})
        self.client.post(url, {"answer": "Yes", "action": "submit"})
        a.refresh_from_db()
        self.assertEqual(a.score, 100)
        self.assertRaises(ValidationError, s.start_exam, self.t, exam)

    def test_profile(self):
        data = dict(
            name="Amina",
            district="Wakiso",
            primary_subject="English",
            levels=["Upper primary", "Lower primary"],
            curricula="National",
            experience=4,
            education="Degree",
            qualifications="Degree, 2020",
            languages="English",
            bio="Educator",
            contracts=["Full-time"],
            available_from=self.date,
            salary_min=100,
            salary_max=200,
        )
        self.assertRedirects(self.client.post("/edit/profile/", data), "/desk/")
        self.t.refresh_from_db()
        self.assertEqual(self.t.levels, "Upper primary,Lower primary")
        self.assertEqual(self.client.get("/api/v1/me").json()["roles"], ["Teacher"])
        self.assertEqual(self.client.get("/api/v1/teachers").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/vacancies").json()["total"], 1)
        self.assertEqual(self.client.get("/api/v1/openapi.json").status_code, 200)

    def test_upload(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from django.core.files.uploadedfile import SimpleUploadedFile

        with (
            TemporaryDirectory() as tmp,
            self.settings(MEDIA_ROOT=Path(tmp), SCAN_UPLOADS=False),
        ):
            data = b"1234ftyp" + b"0" * 40

            def piece(offset, chunk=None):
                body = dict(
                    size=len(data),
                    filename="lesson.mp4",
                    key="lesson",
                    offset=offset,
                    topic="Test",
                )
                if chunk:
                    body.update(chunk=SimpleUploadedFile("blob", chunk))
                return self.client.post("/api/v1/demo-lessons/upload/", body).json()

            self.assertEqual(piece(-1)["offset"], 0)
            self.assertEqual(piece(0, data[:15])["offset"], 15)
            self.assertEqual(piece(-1)["offset"], 15)
            self.assertEqual(piece(15, data[15:])["offset"], len(data))
            self.assertTrue(piece(len(data))["done"])
            self.assertEqual(m.Demo.objects.get().video.read(), data)
            self.assertEqual(self.client.get("/files/video/1/").status_code, 403)
            response = self.client.post(
                "/edit/document/",
                {"kind": "ID", "file": SimpleUploadedFile("ID.pdf", b"%PDF-1.4")},
            )
            self.assertRedirects(response, "/desk/")
            self.assertEqual(self.client.get("/files/document/1/").status_code, 403)

    def test_admin(self):
        admin = m.User.objects.create_superuser(
            "admin@example.org", "example-test-password"
        )
        self.client.force_login(admin)
        self.assertRedirects(self.client.get("/admin/"), "/security/")
        Authenticator.objects.create(user=admin, type="totp", data={})
        for path in [
            "",
            "hiring/school/1/change/",
            "hiring/review/add/",
            "hiring/attempt/",
            "accounts/user/add/",
            "hiring/teacher/1/change/",
            "hiring/document/",
        ]:
            self.assertEqual(self.client.get("/admin/" + path).status_code, 200)
        self.assertEqual(self.client.get("/reports/").status_code, 200)

    @patch("hiring.identity.deliver")
    def test_email_only(self, deliver):
        self.client.logout()
        for path in ["/join/", "/login/"]:
            self.assertContains(
                self.client.post(
                    path, dict(contact="0772123456", role="School", consent=True)
                ),
                "Enter a valid email",
            )
        deliver.assert_not_called()
        self.client.force_login(self.u)
        self.assertNotIn("phone", self.client.get("/api/v1/me").json())
        self.client.post("/preferences/", {"channels": ["SMS", "WhatsApp", "Email"]})
        self.u.refresh_from_db()
        self.assertEqual(self.u.channels, ["Email"])
        self.client.post(
            "/edit/reference/",
            dict(contact="0772123456", name="Test", relationship="Director"),
        )
        self.assertFalse(m.Reference.objects.exists())
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get("/edit/school/"), 'name="phone"')

    def test_revoked_school_access(self):
        self.t.photo = "photos/example.png"
        self.t.save()
        app = s.connect(self.u, self.v, self.t, "Applied")
        s.transition(app, self.owner, "Accept", {})
        s.transition(app, self.owner, "Offered", dict(salary=500000, start=self.date))
        s.confirm(app, self.u)
        invoice = m.Invoice.objects.get()
        self.client.force_login(self.owner)
        for status in ["Suspended", "Verified"]:
            self.org.status = status
            self.org.save()
            if status == "Verified":
                self.owner.membership_set.all().delete()
            for url in [
                f"/files/photo/{self.t.pk}/",
                f"/invoice/{invoice.pk}/",
                "/api/v1/teachers",
                "/api/v1/invoices",
                f"/pipeline/{app.pk}/",
                f"/jobs/{self.v.pk}/teachers/",
            ]:
                self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_staff_permission_boundaries(self):
        from django.contrib.auth.models import Permission

        staff = m.User.objects.create_user("staff@example.org", is_staff=True)
        Authenticator.objects.create(user=staff, type="totp", data={})
        self.client.force_login(staff)
        for path in [
            "/reports/",
            "/admin/accounts/user/",
            "/admin/hiring/school/",
            "/api/v1/teachers",
            f"/files/proof/{self.org.pk}/",
        ]:
            self.assertEqual(self.client.get(path).status_code, 403, path)
        staff.user_permissions.add(Permission.objects.get(codename="view_school"))
        self.assertEqual(self.client.get("/admin/hiring/school/").status_code, 200)
        self.assertEqual(
            self.client.post(
                f"/admin/hiring/school/{self.org.pk}/change/", dict(status="Suspended")
            ).status_code,
            403,
        )
        staff.is_staff = False
        staff.save()
        self.assertEqual(
            self.client.get(f"/files/proof/{self.org.pk}/").status_code, 403
        )

    def test_unrelated_accounts_and_block(self):
        app = s.connect(self.u, self.v, self.t, "Applied")
        s.transition(app, self.owner, "Accept", {})
        stranger = account("unrelated", "Teacher")
        self.client.force_login(stranger)
        for url in [
            f"/pipeline/{app.pk}/",
            f"/api/v1/conversations/{app.pk}/messages",
            "/edit/vacancy/",
            "/edit/school/",
            "/reports/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.client.force_login(self.u)
        self.client.post(
            f"/pipeline/{app.pk}/", dict(action="Report", reason="Unwanted contact")
        )
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(f"/pipeline/{app.pk}/"), self.u.email)
        self.assertEqual(
            self.client.post(
                f"/pipeline/{app.pk}/", dict(action="Send", body="Hello")
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/conversations/{app.pk}/messages").status_code, 403
        )

    def test_sensitive_models_not_in_admin(self):
        from allauth.account.models import EmailAddress
        from django.contrib import admin

        for model in [Authenticator, EmailAddress, m.Challenge, m.Notification]:
            self.assertFalse(admin.site.is_registered(model))


class DevelopmentAccess(TestCase):
    @override_settings(DEBUG=True, DEV_PASSWORD_LOGIN=True)
    def test_password_login_respects_mfa_and_allowlist(self):
        password = uuid.uuid4().hex
        user = m.User.objects.create_user("teacher@example.test", password)
        url = "/login/?dev=1"
        data = {"login": user.email, "password": password}
        self.assertRedirects(self.client.post(url, data), "/desk/")
        self.client.logout()
        Authenticator.objects.create(user=user, type="totp", data={})
        self.assertRedirects(self.client.post(url, data), "/security/authenticate/")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.client.logout()
        other = m.User.objects.create_user("other@example.test", password)
        self.assertContains(
            self.client.post(url, dict(login=other.email, password=password)),
            "seeded development email",
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_development_option_requires_both_switches(self):
        for debug, enabled in [(False, True), (True, False)]:
            with self.settings(DEBUG=debug, DEV_PASSWORD_LOGIN=enabled):
                self.assertNotContains(
                    self.client.get("/login/?dev=1"), 'name="password"'
                )

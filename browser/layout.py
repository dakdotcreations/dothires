import os

from allauth.mfa.models import Authenticator
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from playwright.sync_api import sync_playwright

from hiring import models as m
from hiring.tests import account


class Layout(StaticLiveServerTestCase):
    @override_settings(DEBUG=True)
    def test_views(self):
        call_command("pilot")
        teacher = account("teacher", "Teacher")
        profile = m.Teacher.objects.create(
            user=teacher,
            name="Amina Kato",
            primary_subject="Science",
            levels="Lower primary",
            district="Kampala",
            experience=4,
            available_from=timezone.localdate(),
        )
        job = m.Vacancy.objects.get(subjects="Science")
        school = job.school.user
        app = m.Application.objects.create(
            teacher=profile, vacancy=job, accepted=True, status="Shortlisted"
        )
        reviewer = account("reviewer", "Reviewer")
        demo = m.Demo.objects.create(teacher=profile, topic="Plants in the classroom")
        r = m.Review.objects.create(demo=demo, reviewer=reviewer)
        admin = m.User.objects.create_superuser("ops@example.org")
        Authenticator.objects.create(user=admin, type="totp", data={})
        paths = [
            (None, ["/", "/login/", "/join/", "/terms/", f"/jobs/{job.pk}/"]),
            (
                teacher,
                [
                    "/desk/",
                    "/security/",
                    "/logout/",
                    "/security/webauthn/add/",
                    "/security/totp/activate/",
                    "/edit/profile/",
                    "/edit/demo/",
                    "/edit/document/",
                    "/edit/reference/",
                    f"/pipeline/{app.pk}/",
                ],
            ),
            (
                school,
                [
                    "/desk/",
                    "/edit/school/",
                    "/edit/vacancy/",
                    f"/jobs/{job.pk}/teachers/",
                    f"/pipeline/{app.pk}/",
                ],
            ),
            (reviewer, ["/desk/", f"/review/demo/{r.pk}/"]),
            (admin, ["/admin/", "/reports/"]),
        ]
        problems = []
        sessions = {}
        for user, _ in paths:
            if user:
                from django.test import Client

                self.client = Client()
                self.client.force_login(user)
                sessions[user] = self.client.cookies["sessionid"].value
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=os.getenv("CHROME"))
            for user, urls in paths:
                ctx = b.new_context()
                if user:
                    ctx.add_cookies(
                        [
                            {
                                "name": "sessionid",
                                "value": sessions[user],
                                "url": self.live_server_url,
                            }
                        ]
                    )
                p = ctx.new_page()
                p.set_default_timeout(30000)
                p.on("pageerror", lambda exc: problems.append(str(exc)))
                for url in urls:
                    response = p.goto(self.live_server_url + url)
                    self.assertEqual(response.status, 200, url)
                    self.assertTrue(p.url.endswith(url), p.url)
                    p.evaluate("document.fonts.ready")
                    for width in (360, 768, 1366):
                        p.set_viewport_size(dict(width=width, height=910))
                        if p.evaluate(
                            "document.documentElement.scrollWidth>innerWidth"
                        ):
                            problems.append((url, width, "overflow"))
                        if (
                            os.getenv("PREVIEW")
                            and width != 768
                            and url
                            in [
                                "/",
                                "/desk/",
                                "/login/",
                                "/join/",
                                "/edit/profile/",
                                "/admin/",
                            ]
                        ):
                            prefix = str(user).split("@")[0]
                            p.screenshot(
                                path=f"/tmp/{prefix}-{width}{url.replace('/', '-')}.png"
                            )
                        if os.getenv("AXE") and width in (360, 1366):
                            if width == 360:
                                p.add_script_tag(path=os.environ["AXE"])
                            issues = p.evaluate(
                                """async()=> (await axe.run({runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>[v.id,v.nodes[0].target])"""
                            )
                            if issues:
                                problems.append((url, width, issues))
                ctx.close()
            b.close()
        self.assertFalse(problems, problems)

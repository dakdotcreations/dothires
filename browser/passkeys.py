import os
import re
from unittest.mock import patch

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import sync_playwright


class Browser(StaticLiveServerTestCase):
    @patch("hiring.identity.deliver")
    def test_login(self, send):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
            p = browser.new_page(viewport={"width": 360, "height": 780})
            p.set_default_timeout(30000)
            errors = []
            p.on("pageerror", lambda error: errors.append(str(error)))
            session = p.context.new_cdp_session(p)
            session.send("WebAuthn.enable")
            virtual = session.send(
                "WebAuthn.addVirtualAuthenticator",
                {
                    "options": {
                        "protocol": "ctap2",
                        "transport": "internal",
                        "hasResidentKey": True,
                        "hasUserVerification": True,
                        "isUserVerified": True,
                        "automaticPresenceSimulation": True,
                    }
                },
            )

            def go(path):
                p.goto(self.live_server_url + path)
                self.assertTrue(
                    p.evaluate("document.body.scrollWidth<=innerWidth"), path
                )

            go("/")
            if os.getenv("PREVIEW"):
                p.screenshot(path="/tmp/dothires-screen.png")
            go("/join/")
            p.fill("[name=contact]", "test@example.org")
            p.check("[value=Teacher]")
            p.check("[name=consent]")
            p.click("main button")
            code = re.search(r"code is (\d+)", send.call_args.args[-1])[1]
            p.fill("[name=code]", code)
            p.click("main button")
            p.wait_for_url("**/security/")
            go("/security/webauthn/add/")
            self.assertTrue(p.is_checked("#id_passwordless"))
            p.click("#mfa_webauthn_add")
            p.wait_for_url("**/security/recovery-codes/")
            credentials = session.send("WebAuthn.getCredentials", virtual)[
                "credentials"
            ]
            self.assertTrue(credentials[0]["isResidentCredential"])
            go("/logout/")
            p.click("main button")
            go("/login/")
            p.click("#passkey_login")
            p.wait_for_url("**/desk/")
            go("/security/totp/activate/")
            self.assertTrue(p.locator("#authenticator_secret").input_value())
            go("/logout/")
            p.click("main button")
            go("/login/")
            p.fill("[name=contact]", "test@example.org")
            p.click("form:not(#mfa_login) button")
            p.fill(
                "[name=code]", re.search(r"code is (\d+)", send.call_args.args[-1])[1]
            )
            p.click("main button")
            p.wait_for_url("**/security/authenticate/")
            p.click("#mfa_webauthn_authenticate")
            p.wait_for_url("**/desk/")
            self.assertEqual(errors, [])
            browser.close()

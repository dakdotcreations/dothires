# Dothires release review

The Docker Compose stack is for local evaluation. Only use fictional data in it. The image can be configured separately for deployment. No public deployment or external mail delivery is part of this review.

## Effective access

| Account | Allowed | Boundaries checked |
| --- | --- | --- |
| Visitor | Published openings, email enrollment, passkey login, terms | No workspace or private files. Reference links require a unique, expiring, single-use token. |
| Teacher | Own profile, assessments, documents, applications and accepted conversations | No school search, staff files or school invoice. Cannot mark their own demo. |
| School | Own school details and verification status | Verification and active school membership are required for candidate access. Suspended schools and accounts with revoked roles lose access to candidate photos, conversations and invoices. |
| Reviewer | Assigned written responses and demo rubric | No default staff access. Video access is restricted to pending assignments. |
| Staff | Enroll MFA, then use explicitly granted Django permissions | Read access does not grant edit access. Group changes, account changes and reports are restricted to superusers. |
| Superuser | Administration and reporting | Authentication credentials and verification challenges are excluded from the admin registry. |

The UI hides unavailable actions where possible. Use the server checks as the authorization boundary. Roles can coexist. Grant staff privileges separately from reviewer duties. A school sees the teacher's email and salary expectations only after mutual acceptance. User-supplied text and media can still contain personal information and require moderation.

## Reproduce checks

Use the Docker setup in README.md. Run these against a local stack with an isolated test database.

```sh
docker compose config --quiet
docker compose exec web python manage.py makemigrations --check
docker compose exec web python manage.py test
docker compose exec -e DEBUG=False -e SCAN_UPLOADS=True -e ALLOWED_HOSTS=dothires.example -e PUBLIC_URL=https://dothires.example web python manage.py check --deploy
```

The last command checks Django configuration only. The example host is a placeholder. Run again with real deployment settings on staging. Keep HSTS coverage of subdomains and preload off until the owner confirms HTTPS across every relevant host and accepts the long-term commitment. These switches are HSTS_INCLUDE_SUBDOMAINS and HSTS_PRELOAD. The default production policy sets a one-year lifetime on the application host.

The separate Playwright suite uses a disposable live server and a virtual CTAP2 authenticator. Run the browser commands in README.md. For automated accessibility checks supply AXE as an absolute path to an installed axe-core/axe.min.js file. The layout suite checks page loads, JavaScript failures and horizontal overflow at 360, 768 and 1366 pixels. With AXE set it also checks selected WCAG A and AA rules at the smallest and largest widths. These automated checks cannot certify accessibility or validate every device.

## Before public traffic

1. Configure a stable HTTPS domain, matching PUBLIC_URL, secure reverse proxy headers, real SMTP credentials, encrypted storage and persistent, separately backed-up MFA_KEY and SECRET_KEY. Use a dedicated production database and Redis. Avoid reusing the development configuration volume.
2. Verify email delivery and recovery, rate limits at the real proxy, real passkeys on Android and iOS, assistive technology and slow-network navigation. The development console exposes codes to anyone with log access. Existing accounts with only a phone number need an operator-verified email before sign-in. Never assign an address based only on a submitted claim.
3. Check the private file store and scanner with real deployment limits. Test database and object restores, monitoring, worker retry handling and log redaction. Verify previews with an external crawler after the public domain is available.
4. Replace fictional vacancies, screening questions, pilot terms, and commercial defaults. Review account deletion, retention, consent and moderation procedures with the business and legal teams.

## Design assets

The Dothires monogram, launcher icons, 1200 × 630 social image and optimized teacher portrait are in hiring/static. The photograph is generated artwork. The app serves Plus Jakarta Sans and a subset of the Lucide sprite locally. Both license files accompany the assets. Footer credits link to Dakdot.

## December 23, 2026 run

- All 15 Django tests passed on local SQLite and on PostgreSQL in the rebuilt Docker stack. No pending model changes were detected. Setup applied hiring migration 0003 successfully.
- Chromium passed 24 route and role combinations at three viewport widths. The selected axe-core rules reported no violations at 360 and 1366 pixels.
- The WebAuthn browser scenario passed on a separate run after a navigation timeout during a concurrent container build. It covered email enrollment, resident credential creation, direct login, the authenticator setup screen and passkey verification after an email code. The Django suite checked TOTP enrollment, invalid codes and replay rejection.
- The container served the homepage, Dakdot credit and sharing JPEG on localhost port 18070. Use `docker compose -p dothires-check logs -f web` for development email codes on this running stack.
- The production settings simulation reported two warnings, security.W005 and security.W021. The HSTS decisions and external deployment prerequisites above remain open.

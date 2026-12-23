# Dothires Uganda

Mobile-first Django hiring pilot based on [eliHeist/scaffold](https://github.com/eliHeist/scaffold/tree/2b42696e014dd2d86851cc899bce7df1f0aac501) and the Dothires developer specification v0.1. The primary interface is server-rendered HTML. See [/api/v1/docs](http://localhost:8000/api/v1/docs) for the smaller JSON API.

## Docker setup

Install Docker with Compose. In the repository root run

```sh
docker compose up --build -d
docker compose logs -f web worker
```

Open [localhost:8000](http://localhost:8000). The setup service generates development secrets once, runs migrations and exits. Gunicorn serves the site and static files. A separate worker processes alerts, reminders, expiring vacancies, assessments and staged upload cleanup. PostgreSQL, Redis and the optional scanner have no published ports. Set PORT to change the loopback web port.

Local development uses console delivery. Read sign-in codes in the web logs and referee links in the worker logs. Use fictional personal data only. To populate development schools, jobs and one-question examples or create an administrator, run

```sh
docker compose exec web python manage.py pilot
docker compose exec web python manage.py bootstrap admin@example.test
```

Staff must enroll a passkey or authenticator app after signing in with an email code. The pilot schools use school1@example.test through school3@example.test. Run pilot only when you want to reset the fixture vacancies. The included school accounts lack real verification files.

Use `docker compose down` to stop. Preserve the secrets, postgres and private volumes together. Deleting secrets makes existing encrypted authenticator secrets unreadable. Use `docker compose up --build -d` after code changes. The image runs as UID 10001, installs locked runtime dependencies and excludes host credentials, databases and uploads.

For local ClamAV scanning run `SCAN_UPLOADS=true docker compose --profile scan up --build -d`. Allow time for signature downloads. Uploads fail closed if scanning fails. Configure the daemon's stream and scan size limits to cover 100 MiB video before using large files. Scanning is disabled for ordinary development. Production settings reject disabled scanning.

## Seeded PostgreSQL development

The optional compose.dev.yaml overlay uses a separate project with PostgreSQL on the loopback interface. It uses the host development SECRET_KEY and MFA_KEY inside the containers, so a host management command and the Docker app share credentials. Use only fictional data. Keep the local .env private and outside Git.

To reproduce this setup from a new checkout, run `uv sync --frozen` and `uv run python init_local.py` once. Add these settings to .env, replacing the placeholders. Use the same random URL-safe database secret in both places. Choose a different password for the sample users.

```dotenv
COMPOSE_FILE=compose.yaml:compose.dev.yaml
COMPOSE_PROJECT_NAME=dothires-dev
PORT=8000
PUBLIC_URL=http://localhost:8000
ALLOWED_HOSTS=localhost,127.0.0.1
POSTGRES_PORT=55432
POSTGRES_PASSWORD=<database-secret>
DATABASE_URL=postgres://dothires:<database-secret>@127.0.0.1:55432/dothires_dev
DEV_PASSWORD_LOGIN=True
DEV_SEED_PASSWORD=<local-sample-password>
```

```sh
docker compose up --build -d --wait
uv run python manage.py devseed
```

Run devseed from the host. The sample password is only used to create accounts in an empty dothires_dev database. Repeating the command leaves existing passwords and activity unchanged. Skip the pilot and bootstrap commands above on this database.

Open [development sign-in](http://localhost:8000/login/?dev=1). Sample accounts all use the example.test domain.

| Role | Email addresses |
| --- | --- |
| Teacher | teacher@example.test, teacher2@example.test, teacher3@example.test |
| School | school1@example.test, school2@example.test, school3@example.test |
| Reviewer | reviewer@example.test, reviewer2@example.test |
| Administrator | admin@example.test |

Staff must enroll a passkey or authenticator app. The password form only accepts the sample emails with DEBUG and DEV_PASSWORD_LOGIN both enabled. It uses the same MFA checks as the rest of the application. Set DEV_PASSWORD_LOGIN=False and recreate the containers to switch off password sign-in.

## Using the pilot

- Register a teacher or school with email. Old phone fields are retained in storage only. Phone-only accounts require a verified email migration before access. Sign-in codes expire after five minutes with five attempts and throttling per address and IP.
- In Security, add a passkey with Passwordless selected. Use localhost consistently during development and a stable HTTPS hostname elsewhere. Switching hosts changes the relying party. Add a second device, connect an authenticator app by QR or manual key, and store recovery codes offline. Sign in directly with a device-verified passkey or follow an email code with enrolled MFA. A remembered session lasts 14 days.
- Teachers complete a profile, submit supporting files, request two references and take tests. A submitted video can resume by reselecting the same file for up to 48 hours. Each teacher has one active staged upload. Live sessions need manual coordination. Profile drafts are tab-local and may remain on shared devices until the tab closes.
- Administrators use /admin/ for verification, account roles, assessments, panel assignment, manual matching, disputes and manual invoice reconciliation. Use /reports/ for superuser metrics. Complete the school document check and email verification before setting Verified. For reviewers create users with a normalized email and a Reviewer membership. Keep staff access off. Provide their login instructions separately.
- In Exams create a subject matching the teacher's primary subject or a shared pedagogy section. Add questions through admin or run `python manage.py questions EXAM_ID file.csv` inside the container with a CSV containing prompt, choices and answer columns. Separate choices with a pipe character. Empty choices create a written question. For submitted attempts awaiting marks assign a reviewer. Create two Review assignments per demo. A gap over one point on the five-point scale requests a third. A mean of four earns the demo badge.
- Verification requires 80% profile completion, approved identity and teaching credentials and two positive references. Document badges last 365 days. Subject and pedagogy passes unlock Assessed. Top Rated is reserved for a future performance badge.
- School users post vacancies, shortlist, invite, accept applications and make offers. Public listings include salaries. Contact fields, expected salary and conversations unlock at mutual acceptance. Free text still requires moderation. A teacher's acceptance of the school's confirmed offer creates one invoice. Pilot defaults are 10% of the first month's pay and 90 days of cover. Billing staff record payment references, refunds and credits manually.

## Checks

```sh
docker compose exec web python manage.py test
docker compose exec web python manage.py makemigrations --check
```

Browser checks run separately using uv, which installs the development group. For the non-Docker fallback use a new checkout and run the following commands. Skip init_local.py if .env already exists.

```sh
uv sync --frozen
uv run python init_local.py
uv run python manage.py migrate
uv run playwright install chromium
uv run python manage.py test browser.passkeys browser.layout
uv run python manage.py runserver localhost:8000
```

Set CHROME to an existing Chromium executable if needed. The browser test uses a virtual CTAP2 device at a 360px viewport. The host fallback uses SQLite and a per-process cache. Run `python manage.py process` periodically there.

## Before production

Compose is local only. Deploy the Dockerfile image behind HTTPS. Run migrations as a release job and schedule a single process command every minute. Supply DEBUG=False, SECRET_KEY, a separate stable Fernet MFA_KEY, ALLOWED_HOSTS, PUBLIC_URL, DATABASE_URL, REDIS_URL, CLAMD_HOST and SMTP settings. Only enable TRUST_PROXY when the trusted front end replaces the forwarded protocol header. Configure upstream client IP handling and rate limits. Keep the private staging volume shared across workers. Set AWS_STORAGE_BUCKET_NAME and optionally AWS_S3_ENDPOINT_URL with AWS credentials for private object storage with short-lived signed links. Use an encrypted bucket and database. Schedule backups and test restores.

Configure SMTP and monitor delivery retries before launch. Configure FEE_PERCENT and GUARANTEE_DAYS with agreed commercial terms.

The pilot still needs production hardening and review of permissions, retention, privacy, terms, incident recovery, accessibility and physical-device compatibility. Managed video transcoding, push notifications, provider webhooks, encrypted infrastructure backups, read-only support impersonation, full JSON API coverage, editable lookup catalogs and broader analytics remain open. Later phases include ratings, payment gateway automation, CV parsing, scored matching, multi-user schools, relief broadcasts and subscriptions.

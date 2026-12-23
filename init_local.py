"""Create private development secrets once, without overwriting an existing configuration."""

import os
import secrets

from cryptography.fernet import Fernet

if __name__ == "__main__":
    with os.fdopen(
        os.open(".env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
    ) as config:
        config.write(f"""DEBUG=True
SECRET_KEY={secrets.token_urlsafe(64)}
MFA_KEY={Fernet.generate_key().decode()}
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
SCAN_UPLOADS=False
""")

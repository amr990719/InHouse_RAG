import os

# Existing tests create users through /auth/sign-up; production default is off.
os.environ.setdefault("ALLOW_SIGNUP", "true")

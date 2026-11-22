"""Step 4: how the account manager can reach the homeowner. Business rules only.

We collect as little personal data as possible: a name, an email address and the
homeowner's consent, stored with the exact wording they agreed to (GDPR).
"""

import re

from pydantic import BaseModel

CONSENT_TEXT = (
    "I agree that RoofSense stores my name, email address and answers, and that an "
    "account manager contacts me by email about my solar enquiry."
)
# Deliberately simple: one @, no spaces, a dot in the domain. The real check is
# whether the account manager's email arrives.
MAX_NAME_LENGTH = 100
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class Contact(BaseModel):
    name: str  # as the homeowner wrote it, extra spaces removed
    email: str  # trimmed and lower-case
    consent: bool
    consent_text: str = CONSENT_TEXT


class ContactValidationError(ValueError):
    """The contact details are incomplete. problems are shown to the user."""

    def __init__(self, problems: list[str]):
        super().__init__(" ".join(problems))
        self.problems = problems


def normalise_email(email: str) -> str:
    return email.strip().lower()


def make_contact(*, name: str | None, email: str | None, consent: bool) -> Contact:
    name = " ".join((name or "").split())
    email = normalise_email(email or "")
    problems = []
    if not name:
        problems.append("Please enter your name.")
    elif len(name) > MAX_NAME_LENGTH or not any(c.isalpha() for c in name):
        problems.append("Please check your name.")
    if not email:
        problems.append("Please enter your email address.")
    elif not _EMAIL.fullmatch(email):
        problems.append("Please check your email address, e.g. name@example.com.")
    if not consent:
        problems.append("Please agree that we may store your details and contact you.")
    if problems:
        raise ContactValidationError(problems)
    return Contact(name=name, email=email, consent=True)

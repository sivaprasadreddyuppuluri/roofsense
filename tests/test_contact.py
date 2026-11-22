import pytest

from roofsense.contact import ContactValidationError, make_contact


def test_valid_email_and_consent():
    contact = make_contact(
        name="  Kim   Muster ", email="  Kim.Muster@Example.COM ", consent=True
    )

    assert contact.name == "Kim Muster"  # extra spaces removed
    assert contact.email == "kim.muster@example.com"  # trimmed, one spelling per inbox
    assert contact.consent


@pytest.mark.parametrize(
    "email",
    [
        "kim",
        "kim@",
        "@example.com",
        "kim@example",
        "kim muster@example.com",
        "a@b@c.de",
    ],
)
def test_implausible_email_is_rejected(email):
    with pytest.raises(ContactValidationError) as exc:
        make_contact(name="Kim Muster", email=email, consent=True)

    assert exc.value.problems == [
        "Please check your email address, e.g. name@example.com."
    ]


def test_missing_email_and_consent_are_reported_together():
    with pytest.raises(ContactValidationError) as exc:
        make_contact(name=" ", email="  ", consent=False)

    assert exc.value.problems == [
        "Please enter your name.",
        "Please enter your email address.",
        "Please agree that we may store your details and contact you.",
    ]


@pytest.mark.parametrize("name", ["123", "-", "x" * 101])
def test_implausible_name_is_rejected(name):
    with pytest.raises(ContactValidationError) as exc:
        make_contact(name=name, email="kim@example.com", consent=True)

    assert exc.value.problems == ["Please check your name."]


def test_names_from_many_languages_are_accepted():
    for name in ["Zoë Ðorđević", "Jean-Luc O'Neill", "李 小龙", "Ali"]:
        assert make_contact(name=name, email="a@example.com", consent=True).name == name

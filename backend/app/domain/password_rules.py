"""What a password must be. frontend/src/domain/passwordRules.js shows the same rules on screen, except the check for
common passwords, which only the server makes. Letters, digits and symbols are told apart by their Unicode category,
as the frontend does, so both always agree."""

import re
import unicodedata

MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 200
# A shorter name or part of one ("Al") is found inside too many ordinary words to be refused
MIN_NAME_PART = 3
# A password made of this many different words or more is not a common one, even when each word is
WORDS_OF_A_PHRASE = 3

# The words the usual lists of leaked passwords are built on. A common word is recognised with other capitals, with
# digits and symbols around it, and with look-alike characters inside it, so "P@ssw0rd2026!" is "password".
_COMMON = """
password passwords passwort passwd passcode pass mypassword newpassword yourpassword changeme changepassword change
default secret letmein letmeinnow login logon signin welcome welcomeback hello helloworld access enter open
admin administrator adminadmin sysadmin root superuser superadmin user username guest test tester testing testuser
temp temporary temppass demo sample example master server system computer internet network security manager support
service office company business project projectone engineer engineers firewall windows microsoft google gmail
facebook samsung apple android iphone linux oracle cisco dell lenovo
iloveyou loveyou love lovely lover myself forever friend friends family mother father baby babygirl angel princess
sunshine flower flowers rainbow butterfly chocolate cookie cookies cheese banana orange purple yellow silver golden
diamond summer winter spring autumn monsoon january february march april may june july august september october
november december monday tuesday wednesday thursday friday saturday sunday
monkey dragon tiger lion eagle falcon phoenix panther dolphin shadow hunter ranger killer knight warrior ninja
superman batman spiderman ironman pokemon starwars matrix legend freedom liberty trustno trustnoone whatever
nothing something money lucky happy smile peace power magic mustang ferrari porsche mercedes harley corvette
football baseball basketball soccer hockey cricket tennis golf liverpool chelsea arsenal barcelona manchester
michael michelle jennifer jessica jordan daniel charlie thomas robert ashley nicole andrew joshua matthew george
india indian bharat mumbai delhi pune bangalore bengaluru chennai kolkata hyderabad jaihind ganesh ganesha krishna
shivaji sairam omsairam saibaba london america
qwertyuiop qwerty qwert azerty asdf asdfgh asdfghjkl zxcvbn zxcvbnm qazwsx qazwsxedc qwe qweasd qweasdzxc asd zxc
abc abcabc abcd abcdef xyz
"""
_COMMON_WORDS = frozenset(_COMMON.split())
_RUNS = ("abcdefghijklmnopqrstuvwxyz", "qwertyuiop", "asdfghjkl", "zxcvbnm")
# keys pressed in columns ("1qaz@WSX"): what is left of them without symbols
_KEY_COLUMNS = (
    "1qaz2wsx3edc4rfv5tgb6yhn7ujm",
    "1qazwsx3edc",
    "q1w2e3r4t5y6u7i8o9p0",
    "1q2w3e4r5t6y7u8i9o0p",
    "zaq12wsxcde34rfv",
)
_LOOK_ALIKES = str.maketrans("0134578@$!", "oieastbasi")


def _is_common(password: str) -> bool:
    lowered = password.lower()
    if len(set(lowered)) < MIN_PASSWORD_LENGTH // 2:
        return True
    plain = re.sub(r"[\W_]", "", lowered)
    if any(plain in keys for keys in _KEY_COLUMNS):
        return True
    core = re.sub(r"^[\W\d_]+|[\W\d_]+$", "", lowered)
    whole = re.sub(r"[\W\d_]", "", core.translate(_LOOK_ALIKES))
    if whole in _COMMON_WORDS or any(len(whole) >= MIN_NAME_PART and whole in run for run in _RUNS):
        return True
    parts = set(re.findall(r"[^\W\d_]+", lowered))
    return len(parts) < WORDS_OF_A_PHRASE and parts <= _COMMON_WORDS


def _holds_identity(password: str, full_name: str, email: str) -> bool:
    """Whether the password contains the person's name, a part of it, or their email with or without its domain."""
    lowered = password.lower()
    name, address = full_name.lower().split(), email.strip().lower()
    parts = [*name, "".join(name), address, address.split("@", 1)[0]]
    return any(len(part) >= MIN_NAME_PART and part in lowered for part in parts)


def password_problem(password: str, *, full_name: str = "", email: str = "") -> str | None:
    """The first rule the password breaks, as a sentence for the screen, or None when it meets them all."""
    kinds = {unicodedata.category(c) for c in password}
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Use at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"Use at most {MAX_PASSWORD_LENGTH} characters."
    if "Lu" not in kinds:
        return "Add an uppercase letter."
    if "Ll" not in kinds:
        return "Add a lowercase letter."
    if "Nd" not in kinds:
        return "Add a number."
    if not any(kind[0] in "PS" for kind in kinds):
        return "Add a special character, such as ! or #."
    if _holds_identity(password, full_name, email):
        return "Leave your name and email out of the password."
    if _is_common(password):
        return "This password is too common. Choose one that is harder to guess."
    return None

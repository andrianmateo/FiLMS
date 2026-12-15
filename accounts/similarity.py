"""Spot accounts that might belong to the same person (different usernames, same or very similar name)."""
import re
import unicodedata
from difflib import SequenceMatcher

from django.contrib.auth import get_user_model


def name_tokens(*parts):
    """'Ana Marie', 'de la Cruz' -> ['ana', 'marie', 'de', 'la', 'cruz'] (lower case, no accents or punctuation)."""
    text = " ".join(p for p in parts if p)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.findall(r"[a-z]+", text)


def _tokens_match(x, y):
    """Same word, or a long word with a small typo ('Cristina' and 'Christina'). Short words must match exactly."""
    if x == y:
        return True
    if min(len(x), len(y)) < 5:
        return False
    return SequenceMatcher(None, x, y).ratio() >= 0.85


def _covered(short, long):
    """Every word of `short` has its own matching word in `long`."""
    remaining = list(long)
    for token in short:
        for i, other in enumerate(remaining):
            if _tokens_match(token, other):
                del remaining[i]
                break
        else:
            return False
    return True


def names_are_similar(a, b):
    """True when two token lists probably describe the same person.

    Compared word by word, because common surnames (Reyes, Santos, Cruz) would otherwise make
    different people such as 'Ana Reyes' and 'Dan Reyes' look alike.
    """
    if not a or not b:
        return False
    if sorted(a) == sorted(b):  # same words in any order: 'Ana Reyes' and 'Reyes Ana'
        return True
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) < 2:  # one shared word is never enough
        return False
    return _covered(short, long)  # also catches 'Ana Reyes' inside 'Ana Marie Reyes'


def find_similar_users(first_name, last_name, email="", role=None, exclude_pk=None, limit=5):
    """Existing accounts that look like the same person. Returns a list of (user, reason)."""
    User = get_user_model()
    wanted = name_tokens(first_name, last_name)
    qs = User.objects.all()
    if role:
        qs = qs.filter(role=role)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    found = []
    email = (email or "").strip()
    for user in qs.only("id", "username", "first_name", "last_name", "email", "student_id", "faculty_id", "role", "is_active"):
        if email and user.email and user.email.lower() == email.lower():
            found.append((user, "same email address"))
        elif names_are_similar(wanted, name_tokens(user.first_name, user.last_name)):
            found.append((user, "same or very similar name"))
        if len(found) >= limit:
            break
    return found

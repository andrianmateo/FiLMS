"""Create many student accounts from a class list.

Each line:  student ID, last name, first name [, email]
            2024-CCS1-0001, Reyes, Ana
Lines can be separated by commas or tabs (so a list copied from Excel or Google Sheets works).
"""
import csv
import re
import secrets
from dataclasses import dataclass, field

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower

from .similarity import name_tokens, names_are_similar
from .validators import STUDENT_ID_EXAMPLE, STUDENT_ID_RE, normalize_student_id, validate_student_id

User = get_user_model()

MAX_ROWS = 150  # each password takes a fraction of a second to protect, so keep a batch small

NEW, EXISTS, REVIEW, ERROR = "new", "exists", "review", "error"
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"  # no 0/O, 1/l/I


def temporary_password():
    """Random and easy to read out loud, for example 'Km7Qa-Zr4Wn'."""
    return "-".join("".join(secrets.choice(ALPHABET) for _ in range(5)) for _ in range(2))


@dataclass
class Row:
    line: int
    raw: str
    student_id: str = ""
    last_name: str = ""
    first_name: str = ""
    email: str = ""
    status: str = ERROR
    message: str = ""
    similar: list = field(default_factory=list)  # [{"label": ..., "reason": ...}]
    existing: object = None
    password: str = ""
    created: bool = False
    enrolled: bool = False

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()


def _split(line):
    if "\t" in line:
        return [p.strip() for p in line.split("\t")]
    try:
        return [p.strip() for p in next(csv.reader([line], skipinitialspace=True))]
    except (csv.Error, StopIteration):
        return [p.strip() for p in line.split(",")]


def parse(text):
    """Turn pasted text into Row objects. Lines with problems become rows with status 'error'."""
    rows, first_line_seen, first_line_of_id = [], False, {}
    for number, raw in enumerate((text or "").splitlines(), start=1):
        if not raw.strip():
            continue
        parts = _split(raw)
        if not first_line_seen:
            first_line_seen = True
            head = normalize_student_id(parts[0]) if parts else ""
            if not STUDENT_ID_RE.match(head) and re.search(r"id", parts[0] if parts else "", re.IGNORECASE):
                continue  # a header row such as "Student ID, Last name, First name"
        row = Row(line=number, raw=raw.strip())
        rows.append(row)
        if len(parts) < 3:
            row.message = f"Expected: student ID, last name, first name. Example: {STUDENT_ID_EXAMPLE}, Reyes, Ana"
            continue
        row.student_id = normalize_student_id(parts[0])
        row.last_name, row.first_name = parts[1], parts[2]
        row.email = parts[3] if len(parts) > 3 else ""
        try:
            validate_student_id(row.student_id)
        except ValidationError as exc:
            row.message = exc.messages[0]
            continue
        if not row.last_name or not row.first_name:
            row.message = "Both the last name and the first name are needed."
            continue
        if len(row.last_name) > 150 or len(row.first_name) > 150:
            row.message = "A name is too long."
            continue
        if row.email:
            try:
                validate_email(row.email)
            except ValidationError:
                row.message = f"“{row.email}” is not a valid email address."
                continue
        if row.student_id in first_line_of_id:
            row.message = f"This ID already appears on line {first_line_of_id[row.student_id]} of your list."
            continue
        first_line_of_id[row.student_id] = number
        row.status = NEW
    if len(rows) > MAX_ROWS:
        raise ValueError(f"A list can have up to {MAX_ROWS} students at a time. Yours has {len(rows)}. Split it into smaller lists.")
    return rows


def analyze(rows, course=None):
    """Decide what would happen to each row: create it, skip it as already existing, flag it, or reject it."""
    from courses.models import Enrollment

    candidates = [r for r in rows if r.status == NEW]
    existing = {u.student_id: u for u in User.objects.filter(student_id__in=[r.student_id for r in candidates])}
    wanted = [r.student_id.lower() for r in candidates]
    usernames_taken = {u.lu: u for u in User.objects.annotate(lu=Lower("username")).filter(lu__in=wanted)} if wanted else {}
    students = [(u, name_tokens(u.first_name, u.last_name)) for u in User.objects.filter(role="student").only("id", "username", "first_name", "last_name", "student_id")]
    enrolled_ids = set(Enrollment.objects.filter(course=course).values_list("student_id", flat=True)) if course else set()

    for row in candidates:
        mine = name_tokens(row.first_name, row.last_name)
        user = existing.get(row.student_id)
        if user:
            if names_are_similar(mine, name_tokens(user.first_name, user.last_name)):
                row.status, row.existing = EXISTS, user
                if course and user.pk not in enrolled_ids:
                    row.message = f"Already has an account ({user.username}). It will be enrolled in {course.label}."
                else:
                    row.message = f"Already has an account ({user.username}). Nothing to create."
            else:
                row.status = ERROR
                row.message = f"This ID already belongs to {user.display_name}, which is a different name."
            continue
        if row.student_id.lower() in usernames_taken:
            row.status = ERROR
            row.message = "Another account already uses this ID as its username."
            continue
        for u, tokens in students:
            if names_are_similar(mine, tokens):
                row.similar.append({"label": f"{u.display_name} ({u.student_id or u.username})", "reason": "similar name already has an account"})
            if len(row.similar) >= 3:
                break
        row.status = REVIEW if row.similar else NEW

    # similar names inside the same list, under different IDs
    token_by_row = [(r, name_tokens(r.first_name, r.last_name)) for r in rows if r.status in (NEW, REVIEW)]
    for i, (a, ta) in enumerate(token_by_row):
        for b, tb in token_by_row[i + 1 :]:
            if a.student_id != b.student_id and names_are_similar(ta, tb):
                b.similar.append({"label": f"{a.full_name} ({a.student_id}), line {a.line}", "reason": "similar name earlier in this list"})
                if b.status == NEW:
                    b.status = REVIEW
    return rows


def create(rows, allow_lines, course=None):
    """Create the accounts. Rows flagged 'review' are created only when their line number is in allow_lines."""
    from courses.models import Enrollment

    for row in rows:
        if row.status == EXISTS:
            if course:
                _, made = Enrollment.objects.get_or_create(course=course, student=row.existing)
                row.enrolled = made
            continue
        if row.status == REVIEW and row.line not in allow_lines:
            row.message = "Skipped. It may be a duplicate and was not ticked."
            continue
        if row.status not in (NEW, REVIEW):
            continue
        password = temporary_password()
        try:
            with transaction.atomic():
                user = User(
                    username=row.student_id,
                    first_name=row.first_name,
                    last_name=row.last_name,
                    email=row.email,
                    role=User.Role.STUDENT,
                    student_id=row.student_id,
                    must_change_password=True,
                )
                user.set_password(password)
                user.save()
                if course:
                    Enrollment.objects.create(course=course, student=user)
                    row.enrolled = True
        except IntegrityError:
            row.status, row.message = ERROR, "This ID was just taken by another account."
            continue
        row.created, row.password, row.message = True, password, ""
    return rows


def summarize(rows):
    return {
        "created": sum(1 for r in rows if r.created),
        "existing": sum(1 for r in rows if r.status == EXISTS),
        "enrolled": sum(1 for r in rows if r.enrolled),
        "skipped": sum(1 for r in rows if r.status == REVIEW and not r.created),
        "errors": sum(1 for r in rows if r.status == ERROR),
    }

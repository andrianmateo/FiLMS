"""Student ID rules.

Format: YEAR-COLLEGE-NUMBER, for example 2024-CCS1-0001
  * 4 digits (year)
  * 3 capital letters followed by 1 digit (college and program code)
  * 4 digits (running number)
"""
import re

from django.core.exceptions import ValidationError

STUDENT_ID_RE = re.compile(r"^\d{4}-[A-Z]{3}\d-\d{4}$")
STUDENT_ID_EXAMPLE = "2024-CCS1-0001"
STUDENT_ID_HELP = f"Format: year, college code, then a 4-digit number. Example: {STUDENT_ID_EXAMPLE}"


def normalize_student_id(value):
    """Trim spaces and use capital letters, so 2024-ccs1-0001 and 2024-CCS1-0001 are the same ID."""
    return (value or "").strip().upper()


def validate_student_id(value):
    if not STUDENT_ID_RE.match(value or ""):
        raise ValidationError(
            f"“{value}” is not a valid student ID. Use the format {STUDENT_ID_EXAMPLE}.", code="invalid_student_id"
        )


# ---- Faculty ID ----------------------------------------------------------------------------------
# Format: FAC-COLLEGE-NUMBER, for example FAC-CCS-0001. To use a different pattern, change the next
# three lines (FiLMS has no other place that depends on the format).
FACULTY_ID_RE = re.compile(r"^FAC-[A-Z]{3}-\d{4}$")
FACULTY_ID_EXAMPLE = "FAC-CCS-0001"
FACULTY_ID_HELP = f"Format: FAC, college code, then a 4-digit number. Example: {FACULTY_ID_EXAMPLE}"


def normalize_faculty_id(value):
    return (value or "").strip().upper()


def validate_faculty_id(value):
    if not FACULTY_ID_RE.match(value or ""):
        raise ValidationError(
            f"“{value}” is not a valid faculty ID. Use the format {FACULTY_ID_EXAMPLE}.", code="invalid_faculty_id"
        )

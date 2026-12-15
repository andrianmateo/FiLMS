from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models

from .validators import (
    FACULTY_ID_HELP,
    STUDENT_ID_HELP,
    normalize_faculty_id,
    normalize_student_id,
    validate_faculty_id,
    validate_student_id,
)


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", User.Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        FACULTY = "faculty", "Faculty"
        STUDENT = "student", "Student"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.STUDENT, db_index=True)
    student_id = models.CharField(
        "Student ID",
        max_length=14,
        unique=True,
        null=True,
        blank=True,
        validators=[validate_student_id],
        help_text=STUDENT_ID_HELP,
        error_messages={"unique": "Another account already uses this student ID."},
    )
    faculty_id = models.CharField(
        "Faculty ID",
        max_length=12,
        unique=True,
        null=True,
        blank=True,
        validators=[validate_faculty_id],
        help_text=FACULTY_ID_HELP,
        error_messages={"unique": "Another account already uses this faculty ID."},
    )
    must_change_password = models.BooleanField(
        default=False, help_text="Set when the account has a temporary password that the person must replace."
    )

    objects = UserManager()

    class Meta:
        ordering = ["last_name", "first_name", "username"]

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        self.student_id = normalize_student_id(self.student_id) or None
        self.faculty_id = normalize_faculty_id(self.faculty_id) or None
        super().save(*args, **kwargs)

    @property
    def school_id(self):
        """The ID that applies to this person: the student ID for students, the faculty ID for faculty."""
        return self.student_id or self.faculty_id or ""

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def is_faculty(self):
        return self.role == self.Role.FACULTY

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    def __str__(self):
        return f"{self.display_name} ({self.get_role_display()})"

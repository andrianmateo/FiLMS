"""Helpers shared by the test suites."""
import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from courses.models import Course, Enrollment, Module, Question, ReviewStatus, Summary
from courses.services.extract import extract_text

User = get_user_model()
PASSWORD = "Sturdy-pass-2026"

LONG_TEXT = [
    "A database is an organized collection of data that is stored so that it can be found, updated, and managed easily by many people.",
    "A primary key is a column that uniquely identifies each row in a table and may never be left empty in any record.",
    "A foreign key is a column that refers to the primary key of another table and connects the two tables together.",
    "Normalization is the process of organizing tables to reduce repeated data and to avoid update problems in the database.",
    "An index is a data structure that helps the database find rows faster, much like the index at the back of a book.",
    "A transaction is a group of database operations that must all succeed or all fail together without exception.",
    "Backups protect a database against data loss caused by hardware failure, mistakes, or attacks on the system.",
]


def docx_bytes(paragraphs=LONG_TEXT):
    import docx

    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


class FilmsTestCase(TestCase):
    """Uses a throwaway media folder and a standard cast of users."""

    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp(prefix="films-test-media-")
        cls._override = override_settings(MEDIA_ROOT=cls._media, AI_MOCK=True, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    def setUp(self):
        self.admin = User.objects.create_user("admin1", password=PASSWORD, role="admin", first_name="Ada", last_name="Admin")
        self.faculty = User.objects.create_user("fac1", password=PASSWORD, role="faculty", first_name="Fe", last_name="Faculty")
        self.faculty2 = User.objects.create_user("fac2", password=PASSWORD, role="faculty", first_name="Gil", last_name="Other")
        self.student = User.objects.create_user("stu1", password=PASSWORD, role="student", first_name="Sam", last_name="Student")
        self.outsider = User.objects.create_user("stu2", password=PASSWORD, role="student", first_name="Olive", last_name="Outsider")
        self.course = Course.objects.create(code="IT 201", section="A", title="Database Systems", faculty=self.faculty)
        Enrollment.objects.create(course=self.course, student=self.student)

    def login(self, user):
        self.client.logout()
        assert self.client.login(username=user.username, password=PASSWORD)

    def make_module(self, title="Intro to Databases", status=Module.Status.PUBLISHED, course=None):
        module = Module(course=course or self.course, title=title, uploaded_by=self.faculty, original_name="intro.docx", file_type="docx", status=status)
        module.file.save("intro.docx", ContentFile(docx_bytes()), save=False)
        module.save()
        module.extracted_text = extract_text(module.file.path)
        module.save(update_fields=["extracted_text"])
        return module

    def add_questions(self, module, status=ReviewStatus.APPROVED, mcq=3, terms=3):
        made = []
        for i in range(mcq):
            made.append(
                Question.objects.create(
                    module=module, question_type="mcq", text=f"Question {i}?", choices=["a", "b", "c", "d"], correct_index=i % 4,
                    explanation=f"Because {i}", status=status,
                )
            )
        for i in range(terms):
            made.append(Question.objects.create(module=module, question_type="term", text=f"Term {i}", answer_text=f"Meaning {i}", status=status))
        return made

    def approved_summary(self, module):
        s = Summary.objects.create(module=module, content="## Title\nAbout databases.\n\n## Key points\n- One\n- Two", source="demo")
        s.approve(self.faculty)
        return s

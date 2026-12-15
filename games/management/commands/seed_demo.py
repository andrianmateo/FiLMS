"""Create demo accounts, a course, and a sample module so FiLMS can be tried straight away.

    python manage.py seed_demo            # accounts, course, enrollment, sample module
    python manage.py seed_demo --with-ai  # also generate the summary and questions and approve them

Demo accounts all use the same password. Delete them before real use.
"""
import io

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from courses.models import Course, Enrollment, Module, ReviewStatus
from courses.services import ai, workflow
from courses.services.extract import extract_text

PASSWORD = "FiLMS-demo-2026"

SAMPLE_TITLE = "Introduction to Databases"
SAMPLE_PARAGRAPHS = [
    "A database is an organized collection of data that is stored so that it can be found, updated, and managed easily. Schools, banks, hospitals, and online stores all rely on databases to keep their records.",
    "A database management system is software that lets people create, read, update, and delete the data in a database. Common examples include PostgreSQL, MySQL, and SQLite. The system controls who can see the data and keeps the data consistent when many people use it at once.",
    "A relational database stores data in tables. A table is a collection of rows and columns that describes one kind of thing, such as students or courses. Each row is one record, and each column is one attribute of that record, such as a name or a birth date.",
    "A primary key is a column that uniquely identifies each row in a table. No two rows in the same table may have the same primary key value, and the value may not be empty. A student number is a good primary key for a table of students.",
    "A foreign key is a column that refers to the primary key of another table. Foreign keys connect tables to each other. For example, an enrollment table can hold a student number and a course code that point to the students table and the courses table.",
    "Normalization is the process of organizing tables to reduce repeated data and to avoid update problems. When data is repeated in many places, changing it in one place and forgetting another leaves the database inconsistent. Splitting the data into separate related tables prevents this.",
    "Structured Query Language, known as SQL, is the standard language for working with relational databases. The SELECT statement reads data, the INSERT statement adds new rows, the UPDATE statement changes existing rows, and the DELETE statement removes rows.",
    "A join combines rows from two or more tables based on a related column. An inner join returns only the rows that have matching values in both tables, while a left join returns every row from the first table and the matching rows from the second.",
    "An index is a data structure that helps the database find rows faster, much like the index at the back of a book. Indexes speed up searches but take extra storage and make adding new rows a little slower, so they should be created only for columns that are searched often.",
    "A transaction is a group of database operations that must all succeed or all fail together. Transferring money between two bank accounts is a transaction because subtracting from one account and adding to the other must happen as one unit. If any step fails, the database returns to its earlier state.",
    "Backups protect a database against data loss caused by hardware failure, mistakes, or attacks. A good backup plan copies the data regularly, stores the copies in a different place, and tests that the copies can be restored.",
]


def build_sample_docx():
    import docx

    document = docx.Document()
    document.add_heading(SAMPLE_TITLE, level=1)
    for paragraph in SAMPLE_PARAGRAPHS:
        document.add_paragraph(paragraph)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


class Command(BaseCommand):
    help = "Create demo accounts, a course, and a sample module."

    def add_arguments(self, parser):
        parser.add_argument("--with-ai", action="store_true", help="Generate the summary and questions and approve them (uses the configured AI or demo mode).")

    def handle(self, *args, **options):
        User = get_user_model()

        def make(username, role, first, last, student_id=None, faculty_id=None):
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"role": role, "first_name": first, "last_name": last, "email": f"{username}@example.com", "student_id": student_id, "faculty_id": faculty_id},
            )
            if created:
                user.set_password(PASSWORD)
                user.is_staff = role == "admin"
                user.save()
            elif student_id and not user.student_id:
                user.student_id = student_id
                user.save(update_fields=["student_id"])
            elif faculty_id and not user.faculty_id:
                user.faculty_id = faculty_id
                user.save(update_fields=["faculty_id"])
            return user

        make("admin", "admin", "Alex", "Admin")
        faculty = make("prof.santos", "faculty", "Maria", "Santos", faculty_id="FAC-CCS-0001")
        students = [
            make(f"student{i}", "student", name, "Reyes", f"2024-CCS1-{i:04d}")
            for i, name in enumerate(["Ana", "Ben", "Cara", "Dan", "Ella"], start=1)
        ]

        course, _ = Course.objects.get_or_create(code="IT 201", section="A", defaults={"title": "Database Systems", "faculty": faculty})
        for s in students:
            Enrollment.objects.get_or_create(course=course, student=s)

        module = Module.objects.filter(course=course, title=SAMPLE_TITLE).first()
        if not module:
            module = Module(course=course, title=SAMPLE_TITLE, uploaded_by=faculty, original_name="intro-to-databases.docx", file_type="docx")
            module.file.save("intro-to-databases.docx", ContentFile(build_sample_docx()), save=False)
            module.save()
            module.extracted_text = extract_text(module.file.path)
            module.save(update_fields=["extracted_text"])
            self.stdout.write("Created the sample module.")

        if options["with_ai"]:
            if not settings.AI_MOCK and not settings.ANTHROPIC_API_KEY:
                self.stdout.write(self.style.WARNING("No ANTHROPIC_API_KEY and AI_MOCK is off, so the summary and questions were not generated."))
            else:
                try:
                    workflow.generate_for_module(module)
                except ai.AIServiceError as exc:
                    self.stdout.write(self.style.ERROR(f"AI generation failed: {exc}"))
                else:
                    summary = module.current_summary
                    summary.approve(faculty)
                    module.questions.update(status=ReviewStatus.APPROVED)
                    self.stdout.write("Generated and approved the summary and questions (demo shortcut).")

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"Log in with these usernames and the password {PASSWORD}:")
        self.stdout.write("  admin (Admin)   prof.santos (Faculty, ID FAC-CCS-0001)   student1 ... student5 (Students, IDs 2024-CCS1-0001 to 0005)")

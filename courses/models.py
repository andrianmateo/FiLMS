import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def module_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f"modules/course_{instance.course_id}/{uuid.uuid4().hex}{ext}"


class Course(models.Model):
    code = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    section = models.CharField(max_length=20, blank=True)
    faculty = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="courses_taught",
        limit_choices_to={"role": "faculty"},
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code", "section"]
        constraints = [models.UniqueConstraint(fields=["code", "section"], name="unique_course_code_section")]

    def __str__(self):
        return f"{self.code} {self.section}".strip() + f" – {self.title}"

    @property
    def label(self):
        return f"{self.code} {self.section}".strip()


class Enrollment(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="enrollments",
        limit_choices_to={"role": "student"},
    )
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["course", "student"], name="unique_enrollment")]

    def __str__(self):
        return f"{self.student} in {self.course.label}"


class Module(models.Model):
    class Status(models.TextChoices):
        PUBLISHED = "published", "Visible to students"
        HIDDEN = "hidden", "Hidden"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="modules")
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to=module_upload_path)
    original_name = models.CharField(max_length=255, blank=True)
    file_type = models.CharField(max_length=5, blank=True)
    extracted_text = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PUBLISHED)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="uploaded_modules")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    ai_error = models.TextField(blank=True)
    ai_generated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return self.title

    @property
    def is_visible(self):
        return self.status == self.Status.PUBLISHED

    @property
    def char_count(self):
        return len(self.extracted_text)

    @property
    def word_count(self):
        return len(self.extracted_text.split())

    @property
    def current_summary(self):
        return self.summaries.order_by("-created_at").first()

    @property
    def approved_summary(self):
        return self.summaries.filter(status=Summary.Status.APPROVED).order_by("-created_at").first()

    @property
    def approved_questions(self):
        return self.questions.filter(status=Question.Status.APPROVED)

    @property
    def pending_review_count(self):
        pending = self.questions.filter(status=Question.Status.PENDING).count()
        summary = self.current_summary
        if summary and summary.status == Summary.Status.PENDING:
            pending += 1
        return pending


class ReviewStatus(models.TextChoices):
    PENDING = "pending", "Waiting for review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class Summary(models.Model):
    Status = ReviewStatus

    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name="summaries")
    content = models.TextField()
    status = models.CharField(max_length=10, choices=ReviewStatus.choices, default=ReviewStatus.PENDING)
    source = models.CharField(max_length=80, blank=True, help_text="Which AI produced the draft, e.g. claude-sonnet-5-5 or demo")
    edited_by_faculty = models.BooleanField(default=False)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_summaries"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "summaries"

    def __str__(self):
        return f"Summary of {self.module} ({self.status})"

    def approve(self, user):
        self.status = ReviewStatus.APPROVED
        self.approved_by = user
        self.approved_at = timezone.now()
        self.save(update_fields=["status", "approved_by", "approved_at"])

    def reject(self):
        self.status = ReviewStatus.REJECTED
        self.approved_by = None
        self.approved_at = None
        self.save(update_fields=["status", "approved_by", "approved_at"])


class Question(models.Model):
    Status = ReviewStatus

    class Type(models.TextChoices):
        MCQ = "mcq", "Multiple choice"
        TF = "tf", "True or false"
        TERM = "term", "Term and definition"

    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name="questions")
    question_type = models.CharField(max_length=5, choices=Type.choices)
    text = models.TextField(help_text="The question, the statement, or the term")
    choices = models.JSONField(default=list, blank=True)
    correct_index = models.PositiveSmallIntegerField(null=True, blank=True)
    answer_text = models.TextField(blank=True, help_text="For term cards: the definition")
    explanation = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=ReviewStatus.choices, default=ReviewStatus.PENDING)
    source = models.CharField(max_length=80, blank=True)
    edited_by_faculty = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["question_type", "id"]

    def __str__(self):
        return f"{self.get_question_type_display()}: {self.text[:60]}"

    def clean(self):
        if self.question_type == self.Type.MCQ:
            options = [c.strip() for c in self.choices if str(c).strip()]
            if len(options) != 4 or len(set(o.lower() for o in options)) != 4:
                raise ValidationError("A multiple choice question needs four different choices.")
            if self.correct_index is None or not 0 <= self.correct_index <= 3:
                raise ValidationError("Choose which of the four choices is correct.")
        elif self.question_type == self.Type.TF:
            self.choices = ["True", "False"]
            if self.correct_index not in (0, 1):
                raise ValidationError("Choose whether the statement is true or false.")
        elif self.question_type == self.Type.TERM:
            if not self.answer_text.strip():
                raise ValidationError("A term card needs a definition.")

    @property
    def correct_choice_text(self):
        if self.question_type == self.Type.TERM:
            return self.answer_text
        if self.correct_index is not None and self.correct_index < len(self.choices):
            return self.choices[self.correct_index]
        return ""

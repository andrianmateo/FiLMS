import os

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model

from .models import Course, Module, Question, Summary

User = get_user_model()


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ["code", "title", "section", "faculty", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["faculty"].queryset = User.objects.filter(role="faculty", is_active=True)
        self.fields["faculty"].label_from_instance = lambda u: f"{u.display_name} ({u.faculty_id or u.username})"


class EnrollForm(forms.Form):
    students = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(), required=False, widget=forms.CheckboxSelectMultiple, label="Enrolled students"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["students"].queryset = User.objects.filter(role="student", is_active=True).order_by("last_name", "first_name", "username")
        self.fields["students"].label_from_instance = lambda u: f"{u.display_name} ({u.student_id or u.username})"


class ModuleUploadForm(forms.ModelForm):
    class Meta:
        model = Module
        fields = ["title", "file"]

    def clean_file(self):
        f = self.cleaned_data["file"]
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in settings.ALLOWED_MODULE_EXTENSIONS:
            raise forms.ValidationError("Only PDF, DOCX, and PPTX files are accepted.")
        if f.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
            raise forms.ValidationError(f"The file is larger than {settings.MAX_UPLOAD_MB} MB.")
        head = f.read(8)
        f.seek(0)
        if ext == ".pdf" and not head.startswith(b"%PDF"):
            raise forms.ValidationError("This file is not a real PDF.")
        if ext in (".docx", ".pptx") and not head.startswith(b"PK"):
            raise forms.ValidationError("This file is not a real Word or PowerPoint file.")
        return f


class SummaryForm(forms.ModelForm):
    class Meta:
        model = Summary
        fields = ["content"]
        widgets = {"content": forms.Textarea(attrs={"rows": 16})}
        labels = {"content": "Summary text"}
        help_texts = {"content": "Start a heading with ##. Start a bullet point with a dash and a space."}


class QuestionForm(forms.ModelForm):
    choice_1 = forms.CharField(label="Choice A", required=False)
    choice_2 = forms.CharField(label="Choice B", required=False)
    choice_3 = forms.CharField(label="Choice C", required=False)
    choice_4 = forms.CharField(label="Choice D", required=False)
    correct = forms.ChoiceField(label="Correct answer", required=False)

    class Meta:
        model = Question
        fields = ["text", "answer_text", "explanation"]
        widgets = {
            "text": forms.Textarea(attrs={"rows": 3}),
            "answer_text": forms.Textarea(attrs={"rows": 3}),
            "explanation": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        q = self.instance
        if q.question_type == Question.Type.MCQ:
            for i in range(4):
                self.fields[f"choice_{i+1}"].required = True
                self.fields[f"choice_{i+1}"].initial = q.choices[i] if i < len(q.choices) else ""
            self.fields["correct"].choices = [("0", "A"), ("1", "B"), ("2", "C"), ("3", "D")]
            self.fields["correct"].required = True
            self.fields["correct"].initial = str(q.correct_index if q.correct_index is not None else 0)
            del self.fields["answer_text"]
        elif q.question_type == Question.Type.TF:
            for i in range(1, 5):
                del self.fields[f"choice_{i}"]
            self.fields["correct"].choices = [("0", "True"), ("1", "False")]
            self.fields["correct"].required = True
            self.fields["correct"].initial = str(q.correct_index if q.correct_index is not None else 0)
            del self.fields["answer_text"]
            self.fields["text"].label = "Statement"
        else:  # term card
            for i in range(1, 5):
                del self.fields[f"choice_{i}"]
            del self.fields["correct"]
            del self.fields["explanation"]
            self.fields["text"].label = "Term"
            self.fields["text"].widget.attrs["rows"] = 1
            self.fields["answer_text"].label = "Definition"
            self.fields["answer_text"].required = True

    def clean(self):
        cleaned = super().clean()
        q = self.instance
        if q.question_type == Question.Type.MCQ:
            q.choices = [cleaned.get(f"choice_{i}", "").strip() for i in range(1, 5)]
            q.correct_index = int(cleaned["correct"]) if cleaned.get("correct") else None
        elif q.question_type == Question.Type.TF:
            q.choices = ["True", "False"]
            q.correct_index = int(cleaned["correct"]) if cleaned.get("correct") else None
        return cleaned

    def save(self, commit=True):
        q = super().save(commit=False)
        q.edited_by_faculty = True
        # An edited question needs a fresh look before students see it again.
        if commit:
            q.save()
        return q


class BulkStudentForm(forms.Form):
    text = forms.CharField(
        label="Class list",
        required=False,
        widget=forms.Textarea(attrs={"rows": 10, "placeholder": "2024-CCS1-0001, Reyes, Ana\n2024-CCS1-0002, Santos, Ben\n2024-CCS1-0003, Cruz, Cara", "spellcheck": "false"}),
        help_text="One student per line: student ID, last name, first name. You can paste a list copied from Excel or Google Sheets.",
    )
    file = forms.FileField(label="Or upload a CSV or TXT file", required=False)
    course = forms.ModelChoiceField(
        queryset=Course.objects.none(), required=False, empty_label="Do not enroll them yet", label="Enroll in this course",
        help_text="Optional. Students who already have an account are enrolled too, not created twice.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].queryset = Course.objects.filter(is_active=True).select_related("faculty")
        self.fields["course"].label_from_instance = lambda c: f"{c.label}: {c.title}"

    def clean_file(self):
        f = self.cleaned_data.get("file")
        if not f:
            return f
        if not f.name.lower().endswith((".csv", ".txt")):
            raise forms.ValidationError("Upload a .csv or .txt file.")
        if f.size > 1024 * 1024:
            raise forms.ValidationError("The file is larger than 1 MB.")
        return f

    def clean(self):
        cleaned = super().clean()
        pieces = []
        if cleaned.get("text", "").strip():
            pieces.append(cleaned["text"])
        f = cleaned.get("file")
        if f:
            raw = f.read()
            try:
                pieces.append(raw.decode("utf-8-sig"))
            except UnicodeDecodeError:
                pieces.append(raw.decode("latin-1"))
        if not pieces and not self.errors:
            raise forms.ValidationError("Paste a class list or upload a file.")
        cleaned["combined"] = "\n".join(pieces)
        return cleaned

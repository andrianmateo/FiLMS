from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.password_validation import validate_password

from .similarity import find_similar_users
from .validators import (
    FACULTY_ID_EXAMPLE,
    FACULTY_ID_HELP,
    STUDENT_ID_EXAMPLE,
    STUDENT_ID_HELP,
    normalize_faculty_id,
    normalize_student_id,
    validate_faculty_id,
    validate_student_id,
)

User = get_user_model()


class StudentIDField(forms.CharField):
    """Accepts 2024-ccs1-0001 and stores 2024-CCS1-0001. Empty means 'no ID'."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("label", "Student ID")
        kwargs.setdefault("help_text", STUDENT_ID_HELP)
        kwargs.setdefault("max_length", 14)
        kwargs.setdefault("empty_value", None)
        kwargs.setdefault("widget", forms.TextInput(attrs={"placeholder": STUDENT_ID_EXAMPLE, "autocomplete": "off"}))
        super().__init__(**kwargs)
        self.validators.append(validate_student_id)

    def to_python(self, value):
        value = super().to_python(value)
        return normalize_student_id(value) or None


class FacultyIDField(forms.CharField):
    """Accepts fac-ccs-0001 and stores FAC-CCS-0001. Empty means 'no ID'."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("label", "Faculty ID")
        kwargs.setdefault("help_text", FACULTY_ID_HELP)
        kwargs.setdefault("max_length", 12)
        kwargs.setdefault("empty_value", None)
        kwargs.setdefault("widget", forms.TextInput(attrs={"placeholder": FACULTY_ID_EXAMPLE, "autocomplete": "off"}))
        super().__init__(**kwargs)
        self.validators.append(validate_faculty_id)

    def to_python(self, value):
        value = super().to_python(value)
        return normalize_faculty_id(value) or None


class UserCreateForm(forms.ModelForm):
    student_id = StudentIDField()
    faculty_id = FacultyIDField()
    # render_value keeps what the admin typed when the page comes back with the duplicate warning
    password1 = forms.CharField(label="Temporary password", widget=forms.PasswordInput(render_value=True, attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput(render_value=True, attrs={"autocomplete": "new-password"}))
    confirm_different = forms.BooleanField(required=False, label="I checked those accounts. This is a different person.")

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "role", "student_id", "faculty_id"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].required = False
        self.fields["username"].help_text = "Leave empty for students and faculty. Their ID becomes the username."
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.similar = []

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        sid = cleaned.get("student_id")
        fid = cleaned.get("faculty_id")
        username = (cleaned.get("username") or "").strip()

        if role == User.Role.STUDENT and not sid and "student_id" not in self.errors:
            self.add_error("student_id", f"Students need a student ID. Example: {STUDENT_ID_EXAMPLE}")
        if role and role != User.Role.STUDENT and sid:
            self.add_error("student_id", "Only students have a student ID.")
        if role == User.Role.FACULTY and not fid and "faculty_id" not in self.errors:
            self.add_error("faculty_id", f"Faculty need a faculty ID. Example: {FACULTY_ID_EXAMPLE}")
        if role and role != User.Role.FACULTY and fid:
            self.add_error("faculty_id", "Only faculty have a faculty ID.")

        if not username and role == User.Role.STUDENT and sid:
            username = sid
        if not username and role == User.Role.FACULTY and fid:
            username = fid
        if not username:
            if "username" not in self.errors:
                self.add_error("username", "Enter a username.")
        elif User.objects.filter(username__iexact=username).exists():
            self.add_error("username", "That username is already taken.")
        else:
            cleaned["username"] = username

        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords do not match.")
        if p1:
            candidate = User(username=username, first_name=cleaned.get("first_name", ""), last_name=cleaned.get("last_name", ""), email=cleaned.get("email", ""))
            try:
                validate_password(p1, candidate)
            except forms.ValidationError as exc:
                self.add_error("password1", exc)

        if role and (cleaned.get("first_name") or cleaned.get("last_name")):
            self.similar = find_similar_users(cleaned.get("first_name", ""), cleaned.get("last_name", ""), cleaned.get("email", ""), role=role)
            if self.similar and not cleaned.get("confirm_different"):
                self.add_error(None, "An account with a similar name already exists. Check the list below to avoid a duplicate, then tick the box if this is a different person.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        user.must_change_password = True  # the person replaces this temporary password at first login
        if commit:
            user.save()
        return user


class UserEditForm(forms.ModelForm):
    student_id = StudentIDField()
    faculty_id = FacultyIDField()

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "role", "is_active", "student_id", "faculty_id"]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("role") and cleaned["role"] != User.Role.STUDENT and cleaned.get("student_id"):
            self.add_error("student_id", "Only students have a student ID.")
        if cleaned.get("role") and cleaned["role"] != User.Role.FACULTY and cleaned.get("faculty_id"):
            self.add_error("faculty_id", "Only faculty have a faculty ID.")
        return cleaned


class AdminSetPasswordForm(forms.Form):
    password1 = forms.CharField(label="New temporary password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirm new password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords do not match.")
        if p1:
            try:
                validate_password(p1, self.user)
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    def save(self):
        self.user.set_password(self.cleaned_data["password1"])
        self.user.must_change_password = True
        self.user.save(update_fields=["password", "must_change_password"])
        return self.user


class FilmsPasswordChangeForm(PasswordChangeForm):
    def clean(self):
        cleaned = super().clean()
        old, new = cleaned.get("old_password"), cleaned.get("new_password1")
        if old and new and old == new:
            self.add_error("new_password1", "Choose a password that is different from your current one.")
        return cleaned

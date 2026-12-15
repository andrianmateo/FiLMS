import logging
from dataclasses import dataclass

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import admin_required
from accounts import bulk
from accounts.forms import AdminSetPasswordForm, UserCreateForm, UserEditForm

from .forms import BulkStudentForm, CourseForm, EnrollForm
from games.models import GameAttempt, StudentBadge

from .models import Course, Enrollment, Module, Question, Summary

User = get_user_model()
audit = logging.getLogger("films.audit")


@admin_required
def dashboard(request):
    context = {
        "student_count": User.objects.filter(role="student", is_active=True).count(),
        "faculty_count": User.objects.filter(role="faculty", is_active=True).count(),
        "course_count": Course.objects.filter(is_active=True).count(),
        "module_count": Module.objects.count(),
        "pending_summaries": Summary.objects.filter(status="pending").count(),
        "pending_questions": Question.objects.filter(status="pending").count(),
        "recent_courses": Course.objects.select_related("faculty").annotate(n_students=Count("enrollments", distinct=True), n_modules=Count("modules", distinct=True))[:6],
    }
    return render(request, "manage/dashboard.html", context)


@admin_required
def users(request):
    qs = User.objects.all()
    role = request.GET.get("role", "")
    q = request.GET.get("q", "").strip()
    if role in {"admin", "faculty", "student"}:
        qs = qs.filter(role=role)
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q) | Q(student_id__icontains=q) | Q(faculty_id__icontains=q))
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "manage/users.html", {"page": page, "role": role, "q": q})


@admin_required
def user_create(request):
    form = UserCreateForm(request.POST or None, initial={"role": request.GET.get("role", "student")})
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, f"Account created for {user.display_name}. Share the username and temporary password with them. They will be asked to choose their own password at first login.")
        return redirect("manage:users")
    return render(request, "manage/user_form.html", {"form": form, "title": "New account", "is_new": True, "similar": form.similar if form.is_bound else []})


@admin_required
def user_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = UserEditForm(request.POST or None, instance=target)
    if request.method == "POST" and form.is_valid():
        if target.pk == request.user.pk and (not form.cleaned_data["is_active"] or form.cleaned_data["role"] != "admin"):
            form.add_error(None, "You cannot deactivate your own account or remove your own admin role.")
        else:
            form.save()
            messages.success(request, f"Saved changes to {target.display_name}.")
            return redirect("manage:users")
    return render(request, "manage/user_form.html", {"form": form, "title": f"Edit {target.display_name}", "target": target})


@admin_required
def user_password(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = AdminSetPasswordForm(target, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Password reset for {target.display_name}.")
        return redirect("manage:users")
    return render(request, "manage/password_form.html", {"form": form, "target": target})


@admin_required
def courses(request):
    qs = Course.objects.select_related("faculty").annotate(n_students=Count("enrollments", distinct=True), n_modules=Count("modules", distinct=True))
    return render(request, "manage/courses.html", {"courses": qs})


@admin_required
def course_create(request):
    form = CourseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        course = form.save()
        messages.success(request, f"{course.label} was created. Now enroll students.")
        return redirect("manage:course_enroll", pk=course.pk)
    return render(request, "manage/course_form.html", {"form": form, "title": "New course"})


@admin_required
def course_edit(request, pk):
    course = get_object_or_404(Course, pk=pk)
    form = CourseForm(request.POST or None, instance=course)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Saved changes to {course.label}.")
        return redirect("manage:courses")
    return render(request, "manage/course_form.html", {"form": form, "title": f"Edit {course.label}", "course": course})


@admin_required
def course_enroll(request, pk):
    course = get_object_or_404(Course.objects.select_related("faculty"), pk=pk)
    current = list(Enrollment.objects.filter(course=course).values_list("student_id", flat=True))
    form = EnrollForm(request.POST or None, initial={"students": current})
    if request.method == "POST" and form.is_valid():
        chosen = {s.pk for s in form.cleaned_data["students"]}
        Enrollment.objects.filter(course=course).exclude(student_id__in=chosen).delete()
        for student_id in chosen - set(current):
            Enrollment.objects.create(course=course, student_id=student_id)
        messages.success(request, f"{len(chosen)} student(s) are now enrolled in {course.label}.")
        return redirect("manage:courses")
    return render(request, "manage/enroll.html", {"form": form, "course": course})


@admin_required
def users_bulk(request):
    """Create many student accounts from a class list. Step 1 checks the list, step 2 creates the accounts."""
    form = BulkStudentForm(request.POST or None, request.FILES or None)
    context = {"form": form, "max_rows": bulk.MAX_ROWS, "example": "2024-CCS1-0001, Reyes, Ana"}
    if request.method == "POST" and form.is_valid():
        course = form.cleaned_data["course"]
        try:
            rows = bulk.analyze(bulk.parse(form.cleaned_data["combined"]), course)
        except ValueError as exc:
            form.add_error(None, str(exc))
            return render(request, "manage/bulk.html", context)
        if not rows:
            form.add_error(None, "No students were found in that list.")
            return render(request, "manage/bulk.html", context)
        if request.POST.get("action") == "create":
            allow = {int(v) for v in request.POST.getlist("allow") if v.isdigit()}
            bulk.create(rows, allow, course)
            return render(request, "manage/bulk_done.html", {"rows": rows, "course": course, "summary": bulk.summarize(rows)})
        # step 1: show what would happen; keep the list in the box (and drop the uploaded file)
        form = BulkStudentForm(initial={"text": form.cleaned_data["combined"], "course": course})
        creatable = [r for r in rows if r.status in (bulk.NEW, bulk.REVIEW)]
        context.update(
            {
                "form": form,
                "rows": rows,
                "course": course,
                "n_new": sum(1 for r in rows if r.status == bulk.NEW),
                "n_review": sum(1 for r in rows if r.status == bulk.REVIEW),
                "n_exists": sum(1 for r in rows if r.status == bulk.EXISTS),
                "n_error": sum(1 for r in rows if r.status == bulk.ERROR),
                "can_create": bool(creatable) or (course is not None and any(r.status == bulk.EXISTS for r in rows)),
            }
        )
    return render(request, "manage/bulk.html", context)


# ----------------------------------------------------------------------------- deleting
@dataclass
class UserImpact:
    user: object
    blocked: str = ""
    attempts: int = 0
    enrollments: int = 0
    badges: int = 0
    courses: int = 0
    uploads: int = 0


def user_impact(user, actor):
    """What deleting this account would remove, and whether it is allowed at all."""
    impact = UserImpact(user=user)
    teaches = Course.objects.filter(faculty=user).count()
    if user.pk == actor.pk:
        impact.blocked = "This is your own account. You cannot delete yourself."
    elif teaches:
        impact.blocked = f"Teaches {teaches} course{'s' if teaches != 1 else ''}. Reassign or delete {'them' if teaches != 1 else 'it'} first."
    impact.attempts = GameAttempt.objects.filter(student=user).count()
    impact.enrollments = Enrollment.objects.filter(student=user).count()
    impact.badges = StudentBadge.objects.filter(student=user).count()
    impact.uploads = Module.objects.filter(uploaded_by=user).count()
    return impact


@admin_required
def users_delete(request):
    """Review, then permanently delete, one or more accounts."""
    raw = request.POST.getlist("ids") if request.method == "POST" else request.GET.getlist("id")
    ids = [int(v) for v in raw if v.isdigit()]
    users = list(User.objects.filter(pk__in=ids))
    if not users:
        messages.info(request, "Select at least one account first.")
        return redirect("manage:users")
    plan = [user_impact(u, request.user) for u in users]
    deletable = [i for i in plan if not i.blocked]
    context = {"plan": plan, "deletable": deletable, "blocked": [i for i in plan if i.blocked],
               "totals": {"attempts": sum(i.attempts for i in deletable), "enrollments": sum(i.enrollments for i in deletable), "badges": sum(i.badges for i in deletable)}}
    if request.method == "POST" and request.POST.get("step") == "confirm":
        if not request.POST.get("understand"):
            context["error"] = "Tick the box to confirm that you understand this cannot be undone."
        elif not deletable:
            messages.info(request, "None of the selected accounts can be deleted.")
            return redirect("manage:users")
        else:
            removed, failed = [], []
            for item in deletable:
                try:
                    with transaction.atomic():
                        label = f"{item.user.username} (id {item.user.pk})"
                        item.user.delete()
                    audit.info("account %s deleted by %s", label, request.user.username)
                    removed.append(item.user)
                except ProtectedError:
                    failed.append(item.user)
            if removed:
                messages.success(request, f"{len(removed)} account{'s' if len(removed) != 1 else ''} permanently deleted.")
            if failed:
                messages.error(request, "Could not delete: " + ", ".join(u.display_name for u in failed) + ". They are still linked to other records.")
            if context["blocked"]:
                messages.warning(request, f"{len(context['blocked'])} account{'s were' if len(context['blocked']) != 1 else ' was'} not deleted: " + "; ".join(f"{i.user.display_name}: {i.blocked}" for i in context["blocked"]))
            return redirect("manage:users")
    return render(request, "manage/delete_users.html", context)


@admin_required
def course_delete(request, pk):
    """Review, then permanently delete, a course and everything inside it."""
    course = get_object_or_404(Course.objects.select_related("faculty"), pk=pk)
    impact = {
        "enrollments": Enrollment.objects.filter(course=course).count(),
        "modules": Module.objects.filter(course=course).count(),
        "summaries": Summary.objects.filter(module__course=course).count(),
        "questions": Question.objects.filter(module__course=course).count(),
        "attempts": GameAttempt.objects.filter(module__course=course).count(),
    }
    context = {"course": course, "impact": impact}
    if request.method == "POST":
        if not request.POST.get("understand"):
            context["error"] = "Tick the box to confirm that you understand this cannot be undone."
        else:
            label = f"{course.label} (id {course.pk})"
            course.delete()
            audit.info("course %s deleted by %s", label, request.user.username)
            messages.success(request, f"{label.rsplit(' (', 1)[0]} and everything in it was permanently deleted. The students' accounts were kept.")
            return redirect("manage:courses")
    return render(request, "manage/delete_course.html", context)

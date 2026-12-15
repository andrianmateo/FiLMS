import os

from django.contrib import messages
from django.db.models import Count, Max, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import faculty_required
from games.models import GameAttempt

from .forms import ModuleUploadForm, QuestionForm, SummaryForm
from .models import Course, Enrollment, Module, Question, ReviewStatus, Summary
from .permissions import faculty_course_or_404, faculty_module_or_404
from .services import ai, workflow
from .services.extract import ExtractionError, extract_text


@faculty_required
def dashboard(request):
    courses = (
        Course.objects.filter(faculty=request.user, is_active=True)
        .annotate(n_students=Count("enrollments", distinct=True), n_modules=Count("modules", distinct=True))
    )
    needs_review = [m for m in Module.objects.filter(course__faculty=request.user).select_related("course") if m.pending_review_count]
    return render(request, "faculty/dashboard.html", {"courses": courses, "needs_review": needs_review[:8]})


@faculty_required
def course_detail(request, pk):
    course = faculty_course_or_404(request.user, pk)
    form = ModuleUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        module = form.save(commit=False)
        module.course = course
        module.uploaded_by = request.user
        upload = request.FILES["file"]
        module.original_name = upload.name[:255]
        module.file_type = os.path.splitext(upload.name)[1].lower().lstrip(".")
        module.save()
        try:
            module.extracted_text = extract_text(module.file.path)
        except ExtractionError as exc:
            module.delete()
            form.add_error("file", str(exc))
        else:
            module.save(update_fields=["extracted_text"])
            messages.success(request, "Module uploaded. Next, generate the AI summary and questions so you can review them.")
            return redirect("faculty:module_detail", pk=module.pk)
    modules = course.modules.all()
    return render(request, "faculty/course_detail.html", {"course": course, "modules": modules, "form": form, "n_students": course.enrollments.count()})


@faculty_required
def module_detail(request, pk):
    module = faculty_module_or_404(request.user, pk)
    questions = list(module.questions.all())
    grouped = [
        ("Multiple choice", [q for q in questions if q.question_type == Question.Type.MCQ]),
        ("True or false", [q for q in questions if q.question_type == Question.Type.TF]),
        ("Term cards", [q for q in questions if q.question_type == Question.Type.TERM]),
    ]
    context = {
        "module": module,
        "summary": module.current_summary,
        "grouped": grouped,
        "n_questions": len(questions),
        "n_pending": sum(1 for q in questions if q.status == ReviewStatus.PENDING),
        "n_approved": sum(1 for q in questions if q.status == ReviewStatus.APPROVED),
        "source_preview": module.extracted_text[:6000],
        "source_truncated": len(module.extracted_text) > 6000,
    }
    return render(request, "faculty/module_detail.html", context)


@faculty_required
@require_POST
def module_generate(request, pk):
    module = faculty_module_or_404(request.user, pk)
    try:
        result = workflow.generate_for_module(module)
    except ai.AIServiceError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "The AI drafts are ready. Nothing is visible to students until you approve it.")
        for warning in result.warnings:
            messages.warning(request, warning)
    return redirect("faculty:module_detail", pk=module.pk)


@faculty_required
@require_POST
def module_visibility(request, pk):
    module = faculty_module_or_404(request.user, pk)
    module.status = Module.Status.HIDDEN if module.is_visible else Module.Status.PUBLISHED
    module.save(update_fields=["status"])
    messages.success(request, "The module is now visible to students." if module.is_visible else "The module is now hidden from students.")
    return redirect("faculty:module_detail", pk=module.pk)


@faculty_required
@require_POST
def module_delete(request, pk):
    module = faculty_module_or_404(request.user, pk)
    course_id = module.course_id
    module.delete()
    messages.success(request, "The module and everything made from it were deleted.")
    return redirect("faculty:course_detail", pk=course_id)


# ---------------- summary review ----------------
def _owned_summary(user, pk):
    summary = get_object_or_404(Summary.objects.select_related("module__course"), pk=pk, module__course__faculty=user)
    return summary


@faculty_required
def summary_edit(request, pk):
    summary = _owned_summary(request.user, pk)
    form = SummaryForm(request.POST or None, instance=summary)
    if request.method == "POST" and form.is_valid():
        s = form.save(commit=False)
        s.edited_by_faculty = True
        s.save()
        if "save_approve" in request.POST:
            s.approve(request.user)
            messages.success(request, "Summary saved and approved. Students can now read it.")
        else:
            messages.success(request, "Summary saved.")
        return redirect("faculty:module_detail", pk=summary.module_id)
    return render(request, "faculty/summary_form.html", {"form": form, "summary": summary, "module": summary.module})


@faculty_required
@require_POST
def summary_action(request, pk, action):
    summary = _owned_summary(request.user, pk)
    if action == "approve":
        summary.approve(request.user)
        messages.success(request, "Summary approved. Students can now read it.")
    elif action == "reject":
        summary.reject()
        messages.success(request, "Summary rejected. Students will not see it.")
    else:
        messages.error(request, "Unknown action.")
    return redirect("faculty:module_detail", pk=summary.module_id)


# ---------------- question review ----------------
def _owned_question(user, pk):
    return get_object_or_404(Question.objects.select_related("module__course"), pk=pk, module__course__faculty=user)


@faculty_required
def question_edit(request, pk):
    question = _owned_question(request.user, pk)
    form = QuestionForm(request.POST or None, instance=question)
    if request.method == "POST" and form.is_valid():
        q = form.save()
        if "save_approve" in request.POST:
            q.status = ReviewStatus.APPROVED
            q.save(update_fields=["status"])
            messages.success(request, "Question saved and approved.")
        else:
            messages.success(request, "Question saved.")
        return redirect("faculty:module_detail", pk=question.module_id)
    return render(request, "faculty/question_form.html", {"form": form, "question": question, "module": question.module})


@faculty_required
@require_POST
def question_action(request, pk, action):
    question = _owned_question(request.user, pk)
    module_id = question.module_id
    if action == "approve":
        question.status = ReviewStatus.APPROVED
        question.save(update_fields=["status"])
    elif action == "reject":
        question.status = ReviewStatus.REJECTED
        question.save(update_fields=["status"])
    elif action == "delete":
        question.delete()
        messages.success(request, "Question deleted.")
    else:
        messages.error(request, "Unknown action.")
    return redirect("faculty:module_detail", pk=module_id)


@faculty_required
@require_POST
def questions_approve_all(request, pk):
    module = faculty_module_or_404(request.user, pk)
    count = module.questions.filter(status=ReviewStatus.PENDING).update(status=ReviewStatus.APPROVED)
    messages.success(request, f"{count} question(s) approved.")
    return redirect("faculty:module_detail", pk=module.pk)


# ---------------- class results ----------------
@faculty_required
def course_results(request, pk):
    course = faculty_course_or_404(request.user, pk)
    attempts = GameAttempt.objects.filter(module__course=course)
    stats = {
        row["student"]: row
        for row in attempts.values("student").annotate(n=Count("id"), pts=Sum("points"), sc=Sum("score"), tot=Sum("total_items"), last=Max("completed_at"))
    }
    students = [e.student for e in Enrollment.objects.filter(course=course).select_related("student").order_by("student__last_name", "student__first_name")]
    rows = []
    for s in students:
        st = stats.get(s.pk)
        rows.append(
            {
                "student": s,
                "attempts": st["n"] if st else 0,
                "points": st["pts"] if st else 0,
                "accuracy": round(100 * st["sc"] / st["tot"]) if st and st["tot"] else None,
                "last": st["last"] if st else None,
            }
        )
    module_rows = []
    for m in course.modules.all():
        agg = attempts.filter(module=m).aggregate(n=Count("id"), players=Count("student", distinct=True), sc=Sum("score"), tot=Sum("total_items"))
        module_rows.append(
            {
                "module": m,
                "attempts": agg["n"],
                "players": agg["players"],
                "accuracy": round(100 * agg["sc"] / agg["tot"]) if agg["tot"] else None,
            }
        )
    return render(request, "faculty/results.html", {"course": course, "rows": rows, "module_rows": module_rows, "n_students": len(students)})

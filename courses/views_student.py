from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404
from django.shortcuts import render

from accounts.decorators import student_required
from games import services as game_services
from games.models import Badge, GameAttempt, StudentBadge

from .models import Course, Enrollment, Module, Question
from .permissions import can_download, student_course_or_404, student_module_or_404


@student_required
def dashboard(request):
    user = request.user
    course_ids = Enrollment.objects.filter(student=user, course__is_active=True).values_list("course_id", flat=True)
    courses = (
        Course.objects.filter(pk__in=course_ids)
        .select_related("faculty")
        .annotate(n_modules=Count("modules", filter=Q(modules__status=Module.Status.PUBLISHED), distinct=True))
    )
    totals = GameAttempt.objects.filter(student=user).aggregate(points=Sum("points"), n=Count("id"))
    recent = GameAttempt.objects.filter(student=user).select_related("module")[:5]
    new_modules = (
        Module.objects.filter(course__in=course_ids, status=Module.Status.PUBLISHED, summaries__status="approved")
        .select_related("course")
        .distinct()
        .order_by("-uploaded_at")[:5]
    )
    return render(
        request,
        "student/dashboard.html",
        {
            "courses": courses,
            "points": totals["points"] or 0,
            "attempt_count": totals["n"],
            "badge_count": StudentBadge.objects.filter(student=user).count(),
            "recent": recent,
            "ready_modules": new_modules,
        },
    )


@student_required
def course_detail(request, pk):
    course = student_course_or_404(request.user, pk)
    modules = []
    for m in course.modules.filter(status=Module.Status.PUBLISHED):
        modules.append({"module": m, "has_summary": m.approved_summary is not None, "avail": game_services.availability(m)})
    return render(request, "student/course_detail.html", {"course": course, "modules": modules})


@student_required
def module_detail(request, pk):
    module = student_module_or_404(request.user, pk)
    avail = game_services.availability(module)
    best = game_services.best_scores(request.user, module)
    return render(
        request,
        "student/module_detail.html",
        {"module": module, "summary": module.approved_summary, "avail": avail, "best": best},
    )


@student_required
def progress(request):
    user = request.user
    attempts = GameAttempt.objects.filter(student=user).select_related("module", "module__course")
    totals = attempts.aggregate(points=Sum("points"), n=Count("id"), sc=Sum("score"), tot=Sum("total_items"))
    earned = {sb.badge_id: sb for sb in StudentBadge.objects.filter(student=user).select_related("badge")}
    badges = [{"badge": b, "earned": earned.get(b.pk)} for b in Badge.objects.all()]
    return render(
        request,
        "student/progress.html",
        {
            "points": totals["points"] or 0,
            "attempt_count": totals["n"],
            "accuracy": round(100 * totals["sc"] / totals["tot"]) if totals["tot"] else None,
            "badges": badges,
            "earned_count": len(earned),
            "history": attempts[:30],
        },
    )


@login_required
def module_file(request, pk):
    """Permission-checked download of an uploaded module."""
    try:
        module = Module.objects.select_related("course").get(pk=pk)
    except Module.DoesNotExist:
        raise Http404
    if not can_download(request.user, module):
        raise Http404
    filename = module.original_name or f"module-{module.pk}.{module.file_type}"
    return FileResponse(module.file.open("rb"), as_attachment=True, filename=filename)

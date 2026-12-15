"""Object-level access rules shared by the views."""
from django.http import Http404

from .models import Course, Enrollment, Module


def faculty_course_or_404(user, pk):
    try:
        return Course.objects.select_related("faculty").get(pk=pk, faculty=user)
    except Course.DoesNotExist:
        raise Http404


def faculty_module_or_404(user, pk):
    try:
        return Module.objects.select_related("course").get(pk=pk, course__faculty=user)
    except Module.DoesNotExist:
        raise Http404


def student_course_or_404(user, pk):
    try:
        course = Course.objects.select_related("faculty").get(pk=pk, is_active=True)
    except Course.DoesNotExist:
        raise Http404
    if not Enrollment.objects.filter(course=course, student=user).exists():
        raise Http404
    return course


def student_module_or_404(user, pk):
    """A student may open only published modules of courses they are enrolled in."""
    try:
        module = Module.objects.select_related("course", "course__faculty").get(
            pk=pk, status=Module.Status.PUBLISHED, course__is_active=True
        )
    except Module.DoesNotExist:
        raise Http404
    if not Enrollment.objects.filter(course=module.course, student=user).exists():
        raise Http404
    return module


def can_download(user, module):
    if user.role == "admin":
        return True
    if user.role == "faculty":
        return module.course.faculty_id == user.id
    if user.role == "student":
        return (
            module.status == Module.Status.PUBLISHED
            and module.course.is_active
            and Enrollment.objects.filter(course=module.course, student=user).exists()
        )
    return False

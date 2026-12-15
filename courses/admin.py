from django.contrib import admin

from .models import Course, Enrollment, Module, Question, Summary


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("code", "section", "title", "faculty", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "title")


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("course", "student", "enrolled_at")


@admin.register(Module)
class ModuleAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "file_type", "status", "uploaded_at")
    list_filter = ("status", "file_type")
    exclude = ("extracted_text",)


@admin.register(Summary)
class SummaryAdmin(admin.ModelAdmin):
    list_display = ("module", "status", "source", "created_at")
    list_filter = ("status",)


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("text", "question_type", "status", "module")
    list_filter = ("status", "question_type")

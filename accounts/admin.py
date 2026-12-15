from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class FilmsUserAdmin(UserAdmin):
    list_display = ("username", "student_id", "faculty_id", "first_name", "last_name", "email", "role", "is_active")
    list_filter = ("role", "is_active")
    search_fields = ("username", "student_id", "faculty_id", "first_name", "last_name", "email")
    fieldsets = UserAdmin.fieldsets + (("FiLMS", {"fields": ("role", "student_id", "faculty_id", "must_change_password")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("FiLMS", {"fields": ("role", "student_id", "faculty_id", "first_name", "last_name", "email")}),)

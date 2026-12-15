from django.urls import path

from . import views_admin as v

app_name = "manage"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("users/", v.users, name="users"),
    path("users/new/", v.user_create, name="user_create"),
    path("users/bulk/", v.users_bulk, name="users_bulk"),
    path("users/delete/", v.users_delete, name="users_delete"),
    path("users/<int:pk>/edit/", v.user_edit, name="user_edit"),
    path("users/<int:pk>/password/", v.user_password, name="user_password"),
    path("courses/", v.courses, name="courses"),
    path("courses/new/", v.course_create, name="course_create"),
    path("courses/<int:pk>/edit/", v.course_edit, name="course_edit"),
    path("courses/<int:pk>/enroll/", v.course_enroll, name="course_enroll"),
    path("courses/<int:pk>/delete/", v.course_delete, name="course_delete"),
]

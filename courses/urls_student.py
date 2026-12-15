from django.urls import path

from . import views_student as v

app_name = "student"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("courses/<int:pk>/", v.course_detail, name="course_detail"),
    path("modules/<int:pk>/", v.module_detail, name="module_detail"),
    path("progress/", v.progress, name="progress"),
]

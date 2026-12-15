from django.urls import path

from . import views_faculty as v

app_name = "faculty"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("courses/<int:pk>/", v.course_detail, name="course_detail"),
    path("courses/<int:pk>/results/", v.course_results, name="course_results"),
    path("modules/<int:pk>/", v.module_detail, name="module_detail"),
    path("modules/<int:pk>/generate/", v.module_generate, name="module_generate"),
    path("modules/<int:pk>/visibility/", v.module_visibility, name="module_visibility"),
    path("modules/<int:pk>/delete/", v.module_delete, name="module_delete"),
    path("modules/<int:pk>/questions/approve-all/", v.questions_approve_all, name="questions_approve_all"),
    path("summaries/<int:pk>/edit/", v.summary_edit, name="summary_edit"),
    path("summaries/<int:pk>/<str:action>/", v.summary_action, name="summary_action"),
    path("questions/<int:pk>/edit/", v.question_edit, name="question_edit"),
    path("questions/<int:pk>/<str:action>/", v.question_action, name="question_action"),
]

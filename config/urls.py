from django.conf import settings
from django.conf.urls.static import static  # noqa: F401  (media is served through permission-checked views)
from django.contrib import admin
from django.urls import include, path

from accounts.views import home
from courses.views_student import module_file

urlpatterns = [
    path("", home, name="home"),
    path("django-admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("manage/", include("courses.urls_admin")),
    path("faculty/", include("courses.urls_faculty")),
    path("student/", include("courses.urls_student")),
    path("play/", include("games.urls")),
    path("files/modules/<int:pk>/", module_file, name="module_file"),
]

handler403 = "accounts.views.permission_denied"
handler404 = "accounts.views.not_found"

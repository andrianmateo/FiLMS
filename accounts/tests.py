from django.test import override_settings
from django.urls import reverse

from courses.testing import PASSWORD, FilmsTestCase


class RoleAccessTests(FilmsTestCase):
    def test_anonymous_users_are_sent_to_login(self):
        for name in ["manage:dashboard", "faculty:dashboard", "student:dashboard", "student:progress"]:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 302, name)
            self.assertIn(reverse("accounts:login"), resp["Location"])

    def test_home_redirects_by_role(self):
        for user, target in [(self.admin, "manage:dashboard"), (self.faculty, "faculty:dashboard"), (self.student, "student:dashboard")]:
            self.login(user)
            self.assertRedirects(self.client.get(reverse("home")), reverse(target))

    def test_each_role_is_blocked_from_other_areas(self):
        self.login(self.student)
        self.assertEqual(self.client.get(reverse("manage:dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 403)
        self.login(self.faculty)
        self.assertEqual(self.client.get(reverse("manage:users")).status_code, 403)
        self.assertEqual(self.client.get(reverse("student:dashboard")).status_code, 403)
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("student:dashboard")).status_code, 403)

    def test_login_logout_flow(self):
        resp = self.client.post(reverse("accounts:login"), {"username": "stu1", "password": PASSWORD})
        self.assertRedirects(resp, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(self.client.post(reverse("accounts:logout")).status_code, 302)
        self.assertEqual(self.client.get(reverse("student:dashboard")).status_code, 302)

    def test_wrong_password_is_rejected(self):
        resp = self.client.post(reverse("accounts:login"), {"username": "stu1", "password": "nope"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Please enter a correct username and password")

    def test_deactivated_user_cannot_log_in(self):
        self.student.is_active = False
        self.student.save()
        resp = self.client.post(reverse("accounts:login"), {"username": "stu1", "password": PASSWORD})
        self.assertEqual(resp.status_code, 200)

    def test_superuser_is_always_admin_role(self):
        from django.contrib.auth import get_user_model

        su = get_user_model().objects.create_superuser("root", "r@example.com", PASSWORD)
        self.assertEqual(su.role, "admin")

    def test_password_change(self):
        self.login(self.student)
        resp = self.client.post(
            reverse("accounts:password_change"),
            {"old_password": PASSWORD, "new_password1": "Another-pass-777", "new_password2": "Another-pass-777"},
        )
        self.assertRedirects(resp, reverse("home"), fetch_redirect_response=False)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("Another-pass-777"))


class AdminPanelTests(FilmsTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.admin)

    def test_admin_creates_a_faculty_account(self):
        resp = self.client.post(
            reverse("manage:user_create"),
            {"username": "newfac", "first_name": "New", "last_name": "Faculty", "email": "n@x.com", "role": "faculty", "faculty_id": "FAC-CCS-0042",
             "password1": "Fresh-pass-2026", "password2": "Fresh-pass-2026"},
        )
        self.assertRedirects(resp, reverse("manage:users"))
        from django.contrib.auth import get_user_model

        u = get_user_model().objects.get(username="newfac")
        self.assertEqual((u.role, u.faculty_id), ("faculty", "FAC-CCS-0042"))
        self.assertTrue(u.check_password("Fresh-pass-2026"))

    def test_weak_or_mismatched_password_is_rejected(self):
        resp = self.client.post(reverse("manage:user_create"), {"username": "x1", "role": "student", "password1": "12345678", "password2": "12345678"})
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(reverse("manage:user_create"), {"username": "x2", "role": "student", "password1": "Fresh-pass-2026", "password2": "different-Pass-9"})
        self.assertContains(resp, "do not match")

    def test_admin_cannot_deactivate_self(self):
        resp = self.client.post(reverse("manage:user_edit", args=[self.admin.pk]), {"first_name": "Ada", "last_name": "Admin", "email": "", "role": "admin"})
        self.assertEqual(resp.status_code, 200)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_admin_resets_a_password(self):
        resp = self.client.post(reverse("manage:user_password", args=[self.student.pk]), {"password1": "Reset-pass-2026", "password2": "Reset-pass-2026"})
        self.assertRedirects(resp, reverse("manage:users"))
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("Reset-pass-2026"))

    def test_user_search_and_filter(self):
        resp = self.client.get(reverse("manage:users"), {"role": "student", "q": "Outsider"})
        self.assertContains(resp, "stu2")
        self.assertNotContains(resp, "fac1")

    def test_course_creation_and_enrollment(self):
        resp = self.client.post(reverse("manage:course_create"), {"code": "IT 305", "title": "Web Systems", "section": "B", "faculty": self.faculty2.pk, "is_active": "on"})
        from courses.models import Course, Enrollment

        course = Course.objects.get(code="IT 305")
        self.assertRedirects(resp, reverse("manage:course_enroll", args=[course.pk]))
        self.client.post(reverse("manage:course_enroll", args=[course.pk]), {"students": [self.student.pk, self.outsider.pk]})
        self.assertEqual(Enrollment.objects.filter(course=course).count(), 2)
        self.client.post(reverse("manage:course_enroll", args=[course.pk]), {"students": [self.student.pk]})
        self.assertEqual(Enrollment.objects.filter(course=course).count(), 1)

    def test_only_faculty_can_be_assigned_to_a_course(self):
        resp = self.client.post(reverse("manage:course_create"), {"code": "IT 999", "title": "X", "section": "", "faculty": self.student.pk})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Select a valid choice")

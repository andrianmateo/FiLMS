import os

from django.contrib.auth import get_user_model
from django.urls import reverse

from games.models import GameAttempt, StudentBadge, Badge

from .models import Course, Enrollment, Module, Question, Summary
from .testing import FilmsTestCase

User = get_user_model()


class DeleteTestCase(FilmsTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.admin)
        self.module = self.make_module()
        self.add_questions(self.module, mcq=2, terms=2)
        self.approved_summary(self.module)
        self.attempt = GameAttempt.objects.create(student=self.student, module=self.module, game_type="quiz", score=2, total_items=2, points=20)
        StudentBadge.objects.create(student=self.student, badge=Badge.objects.first())

    def delete_users(self, *users, confirm=True):
        data = {"ids": [u.pk for u in users], "step": "confirm"}
        if confirm:
            data["understand"] = "on"
        return self.client.post(reverse("manage:users_delete"), data)


class AccessTests(DeleteTestCase):
    def test_only_admins_can_reach_delete_pages(self):
        for user in (self.faculty, self.student):
            self.login(user)
            for url in (reverse("manage:users_delete") + f"?id={self.outsider.pk}", reverse("manage:course_delete", args=[self.course.pk])):
                self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.delete_users(self.outsider).status_code, 403)
            self.assertEqual(self.client.post(reverse("manage:course_delete", args=[self.course.pk]), {"understand": "on"}).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.outsider.pk).exists())
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())

    def test_viewing_the_confirmation_page_deletes_nothing(self):
        self.client.get(reverse("manage:users_delete") + f"?id={self.student.pk}")
        self.client.get(reverse("manage:course_delete", args=[self.course.pk]))
        self.assertTrue(User.objects.filter(pk=self.student.pk).exists())
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())

    def test_nothing_selected(self):
        resp = self.client.post(reverse("manage:users_delete"), {}, follow=True)
        self.assertContains(resp, "Select at least one account")


class DeleteAccountTests(DeleteTestCase):
    def test_confirmation_page_shows_what_will_be_lost(self):
        resp = self.client.get(reverse("manage:users_delete") + f"?id={self.student.pk}")
        self.assertContains(resp, "Delete 1 account?")
        self.assertContains(resp, "Sam Student")
        self.assertEqual((resp.context["totals"]["attempts"], resp.context["totals"]["enrollments"], resp.context["totals"]["badges"]), (1, 1, 1))

    def test_must_tick_the_box(self):
        resp = self.delete_users(self.student, confirm=False)
        self.assertContains(resp, "Tick the box to confirm")
        self.assertTrue(User.objects.filter(pk=self.student.pk).exists())

    def test_deleting_a_student_removes_their_data_only(self):
        other_attempt = GameAttempt.objects.create(student=self.outsider, module=self.module, game_type="quiz", score=1, total_items=2, points=10)
        resp = self.delete_users(self.student)
        self.assertRedirects(resp, reverse("manage:users"))
        self.assertFalse(User.objects.filter(pk=self.student.pk).exists())
        self.assertFalse(GameAttempt.objects.filter(pk=self.attempt.pk).exists())
        self.assertFalse(StudentBadge.objects.filter(student_id=self.student.pk).exists())
        self.assertFalse(Enrollment.objects.filter(student_id=self.student.pk).exists())
        self.assertTrue(GameAttempt.objects.filter(pk=other_attempt.pk).exists())
        self.assertTrue(Module.objects.filter(pk=self.module.pk).exists())
        self.assertTrue(Question.objects.filter(module=self.module).exists())

    def test_deleted_student_disappears_from_class_results(self):
        self.delete_users(self.student)
        self.login(self.faculty)
        self.assertNotContains(self.client.get(reverse("faculty:course_results", args=[self.course.pk])), "Sam Student")

    def test_cannot_delete_yourself(self):
        resp = self.delete_users(self.admin)
        self.assertRedirects(resp, reverse("manage:users"), fetch_redirect_response=False)
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
        page = self.client.get(reverse("manage:users_delete") + f"?id={self.admin.pk}")
        self.assertContains(page, "cannot delete yourself")

    def test_teacher_with_a_course_is_protected_until_the_course_is_gone(self):
        page = self.client.get(reverse("manage:users_delete") + f"?id={self.faculty.pk}")
        self.assertContains(page, "Teaches 1 course")
        self.delete_users(self.faculty)
        self.assertTrue(User.objects.filter(pk=self.faculty.pk).exists())
        # reassign the course, and now the teacher can go
        self.course.faculty = self.faculty2
        self.course.save()
        self.delete_users(self.faculty)
        self.assertFalse(User.objects.filter(pk=self.faculty.pk).exists())

    def test_modules_survive_their_uploader_being_deleted(self):
        self.course.faculty = self.faculty2
        self.course.save()
        self.assertEqual(self.module.uploaded_by, self.faculty)
        self.delete_users(self.faculty)
        self.module.refresh_from_db()
        self.assertIsNone(self.module.uploaded_by)
        self.assertEqual(self.module.summaries.count(), 1)

    def test_approver_deleted_summary_stays(self):
        self.course.faculty = self.faculty2
        self.course.save()
        self.delete_users(self.faculty)
        summary = Summary.objects.get(module=self.module)
        self.assertIsNone(summary.approved_by)

    def test_bulk_delete_skips_the_protected_ones_and_says_so(self):
        resp = self.client.post(reverse("manage:users_delete"), {"ids": [self.student.pk, self.outsider.pk, self.faculty.pk, self.admin.pk], "step": "confirm", "understand": "on"}, follow=True)
        self.assertFalse(User.objects.filter(pk__in=[self.student.pk, self.outsider.pk]).exists())
        self.assertTrue(User.objects.filter(pk__in=[self.faculty.pk, self.admin.pk]).count() == 2)
        self.assertContains(resp, "2 accounts permanently deleted")
        self.assertContains(resp, "2 accounts were not deleted")

    def test_nothing_deletable_selected(self):
        resp = self.client.post(reverse("manage:users_delete"), {"ids": [self.admin.pk], "step": "confirm", "understand": "on"}, follow=True)
        self.assertContains(resp, "None of the selected accounts can be deleted")

    def test_unknown_ids_are_ignored(self):
        resp = self.client.post(reverse("manage:users_delete"), {"ids": ["99999", "abc", str(self.outsider.pk)], "step": "confirm", "understand": "on"}, follow=True)
        self.assertContains(resp, "1 account permanently deleted")

    def test_accounts_page_has_checkboxes_but_not_for_yourself(self):
        resp = self.client.get(reverse("manage:users"))
        self.assertContains(resp, f'value="{self.student.pk}"')
        self.assertNotContains(resp, f'name="ids" value="{self.admin.pk}"')
        self.assertContains(resp, "Delete selected")
        edit = self.client.get(reverse("manage:user_edit", args=[self.student.pk]))
        self.assertContains(edit, "Delete account")
        own = self.client.get(reverse("manage:user_edit", args=[self.admin.pk]))
        self.assertNotContains(own, "Delete account")

    def test_a_deleted_user_cannot_log_back_in(self):
        self.delete_users(self.outsider)
        self.client.logout()
        self.assertFalse(self.client.login(username="stu2", password="Sturdy-pass-2026"))

    def test_audit_log_records_who_deleted_what(self):
        with self.assertLogs("films.audit", level="INFO") as logs:
            self.delete_users(self.outsider)
        self.assertIn("stu2", logs.output[0])
        self.assertIn("admin1", logs.output[0])


class DeleteCourseTests(DeleteTestCase):
    def url(self, course=None):
        return reverse("manage:course_delete", args=[(course or self.course).pk])

    def test_confirmation_page_counts_everything(self):
        resp = self.client.get(self.url())
        self.assertEqual(resp.context["impact"], {"enrollments": 1, "modules": 1, "summaries": 1, "questions": 4, "attempts": 1})
        self.assertContains(resp, "Delete IT 201 A?")

    def test_must_tick_the_box(self):
        resp = self.client.post(self.url())
        self.assertContains(resp, "Tick the box to confirm")
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())

    def test_deleting_a_course_removes_its_content_but_keeps_the_people(self):
        path = self.module.file.path
        self.assertTrue(os.path.exists(path))
        other_course = Course.objects.create(code="IT 305", section="B", title="Web", faculty=self.faculty2)
        other_module = self.make_module("Other module", course=other_course)
        other_path = other_module.file.path
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(self.url(), {"understand": "on"})
        self.assertRedirects(resp, reverse("manage:courses"))
        self.assertFalse(Course.objects.filter(pk=self.course.pk).exists())
        self.assertEqual(Module.objects.filter(pk=self.module.pk).count(), 0)
        self.assertEqual(Question.objects.filter(module_id=self.module.pk).count(), 0)
        self.assertEqual(Summary.objects.filter(module_id=self.module.pk).count(), 0)
        self.assertEqual(GameAttempt.objects.filter(pk=self.attempt.pk).count(), 0)
        self.assertEqual(Enrollment.objects.filter(course_id=self.course.pk).count(), 0)
        # people, badges and other courses are untouched
        self.assertTrue(User.objects.filter(pk__in=[self.student.pk, self.faculty.pk]).count() == 2)
        self.assertTrue(StudentBadge.objects.filter(student=self.student).exists())
        self.assertTrue(Module.objects.filter(pk=other_module.pk).exists())
        # and the uploaded files are gone from disk, which is the data that would otherwise pile up
        self.assertFalse(os.path.exists(path))
        self.assertTrue(os.path.exists(other_path))

    def test_the_teacher_can_be_deleted_after_their_course(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url(), {"understand": "on"})
        self.delete_users(self.faculty)
        self.assertFalse(User.objects.filter(pk=self.faculty.pk).exists())

    def test_inactive_courses_can_be_deleted_too(self):
        self.course.is_active = False
        self.course.save()
        self.client.post(self.url(), {"understand": "on"})
        self.assertFalse(Course.objects.filter(pk=self.course.pk).exists())

    def test_students_lose_access_to_a_deleted_course(self):
        self.client.post(self.url(), {"understand": "on"})
        self.login(self.student)
        self.assertEqual(self.client.get(reverse("student:course_detail", args=[self.course.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("student:module_detail", args=[self.module.pk])).status_code, 404)

    def test_course_pages_link_to_delete(self):
        self.assertContains(self.client.get(reverse("manage:courses")), self.url())
        self.assertContains(self.client.get(reverse("manage:course_edit", args=[self.course.pk])), "Delete course")

    def test_audit_log_records_course_deletion(self):
        with self.assertLogs("films.audit", level="INFO") as logs:
            self.client.post(self.url(), {"understand": "on"})
        self.assertIn("IT 201 A", logs.output[0])
        self.assertIn("admin1", logs.output[0])

    def test_deleting_a_module_directly_still_removes_its_file(self):
        path = self.module.file.path
        with self.captureOnCommitCallbacks(execute=True):
            self.module.delete()
        self.assertFalse(os.path.exists(path))

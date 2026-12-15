from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase
from django.urls import reverse

from courses.testing import PASSWORD, FilmsTestCase

from .validators import normalize_faculty_id, validate_faculty_id

User = get_user_model()


class FacultyIdFormatTests(SimpleTestCase):
    def test_valid(self):
        for value in ["FAC-CCS-0001", "FAC-CAS-0150", "FAC-ABC-9999"]:
            validate_faculty_id(value)

    def test_invalid(self):
        for value in ["", None, "FAC-CCS-001", "FAC-CCS-00001", "FAC-CS-0001", "FAC-CCSS-0001", "fac-ccs-0001", "2024-CCS1-0001",
                      "FAC_CCS_0001", "FAC-CCS-ABCD", " FAC-CCS-0001", "CCS-FAC-0001"]:
            with self.assertRaises(ValidationError, msg=repr(value)):
                validate_faculty_id(value)

    def test_normalize(self):
        self.assertEqual(normalize_faculty_id("  fac-ccs-0001 "), "FAC-CCS-0001")


class FacultyIdModelTests(FilmsTestCase):
    def test_saved_in_capitals_and_blank_is_none(self):
        u = User.objects.create_user("t1", password=PASSWORD, role="faculty", faculty_id="fac-ccs-0007")
        self.assertEqual(u.faculty_id, "FAC-CCS-0007")
        v = User.objects.create_user("t2", password=PASSWORD, role="faculty", faculty_id="  ")
        self.assertIsNone(v.faculty_id)

    def test_database_refuses_duplicates(self):
        User.objects.create_user("t1", password=PASSWORD, role="faculty", faculty_id="FAC-CCS-0007")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("t2", password=PASSWORD, role="faculty", faculty_id="fac-ccs-0007")

    def test_school_id_is_the_one_that_applies(self):
        self.faculty.faculty_id = "FAC-CCS-0001"
        self.faculty.save()
        self.student.student_id = "2024-CCS1-0001"
        self.student.save()
        self.assertEqual(self.faculty.school_id, "FAC-CCS-0001")
        self.assertEqual(self.student.school_id, "2024-CCS1-0001")
        self.assertEqual(self.admin.school_id, "")


class CreateFacultyTests(FilmsTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.admin)

    def data(self, **extra):
        base = {"username": "", "first_name": "Rica", "last_name": "Valdez", "email": "", "role": "faculty", "student_id": "", "faculty_id": "FAC-CCS-0010",
                "password1": "Temp-pass-2026", "password2": "Temp-pass-2026"}
        base.update(extra)
        return base

    def test_the_faculty_id_becomes_the_username(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(faculty_id="fac-ccs-0010"))
        self.assertRedirects(resp, reverse("manage:users"))
        u = User.objects.get(faculty_id="FAC-CCS-0010")
        self.assertEqual((u.username, u.role, u.must_change_password), ("FAC-CCS-0010", "faculty", True))

    def test_a_custom_username_is_still_allowed(self):
        self.client.post(reverse("manage:user_create"), self.data(username="prof.valdez"))
        u = User.objects.get(faculty_id="FAC-CCS-0010")
        self.assertEqual(u.username, "prof.valdez")

    def test_faculty_need_an_id(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(faculty_id=""))
        self.assertContains(resp, "Faculty need a faculty ID")
        self.assertFalse(User.objects.filter(last_name="Valdez").exists())

    def test_wrong_format_is_explained(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(faculty_id="FAC-CCS-10"))
        self.assertContains(resp, "is not a valid faculty ID")
        self.assertContains(resp, "FAC-CCS-0001")

    def test_duplicate_faculty_id_is_refused(self):
        self.client.post(reverse("manage:user_create"), self.data())
        resp = self.client.post(reverse("manage:user_create"), self.data(first_name="Other", last_name="Teacher", faculty_id="fac-ccs-0010"))
        self.assertContains(resp, "Another account already uses this faculty ID")
        self.assertEqual(User.objects.filter(faculty_id="FAC-CCS-0010").count(), 1)

    def test_ids_must_match_the_role(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(role="student", student_id="", faculty_id="FAC-CCS-0011"))
        self.assertContains(resp, "Only faculty have a faculty ID")
        resp = self.client.post(reverse("manage:user_create"), self.data(role="faculty", student_id="2024-CCS1-0011", faculty_id="FAC-CCS-0012"))
        self.assertContains(resp, "Only students have a student ID")
        resp = self.client.post(reverse("manage:user_create"), self.data(role="admin", username="boss", faculty_id="FAC-CCS-0013"))
        self.assertContains(resp, "Only faculty have a faculty ID")
        self.assertEqual(User.objects.filter(last_name="Valdez").count(), 0)

    def test_a_student_id_cannot_be_used_as_a_faculty_id_or_the_reverse(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(faculty_id="2024-CCS1-0010"))
        self.assertContains(resp, "is not a valid faculty ID")
        resp = self.client.post(reverse("manage:user_create"), self.data(role="student", faculty_id="", student_id="FAC-CCS-0010"))
        self.assertContains(resp, "is not a valid student ID")

    def test_similar_faculty_names_are_warned_about(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(first_name="Fe", last_name="Faculty", faculty_id="FAC-CCS-0099"))
        self.assertContains(resp, "Possible duplicate")
        self.assertContains(resp, "fac1")
        self.assertFalse(User.objects.filter(faculty_id="FAC-CCS-0099").exists())

    def test_faculty_log_in_with_their_id_in_any_case(self):
        self.client.post(reverse("manage:user_create"), self.data())
        self.client.logout()
        self.assertTrue(self.client.login(username="fac-ccs-0010", password="Temp-pass-2026"))


class EditAndShowFacultyIdTests(FilmsTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.admin)

    def test_adding_an_id_to_an_existing_teacher(self):
        resp = self.client.post(reverse("manage:user_edit", args=[self.faculty.pk]),
                                {"first_name": "Fe", "last_name": "Faculty", "email": "", "role": "faculty", "is_active": "on", "faculty_id": "fac-ccs-0123", "student_id": ""})
        self.assertRedirects(resp, reverse("manage:users"))
        self.faculty.refresh_from_db()
        self.assertEqual(self.faculty.faculty_id, "FAC-CCS-0123")

    def test_cannot_give_a_student_a_faculty_id(self):
        resp = self.client.post(reverse("manage:user_edit", args=[self.student.pk]),
                                {"first_name": "Sam", "last_name": "Student", "email": "", "role": "student", "is_active": "on", "faculty_id": "FAC-CCS-0124", "student_id": ""})
        self.assertContains(resp, "Only faculty have a faculty ID")

    def test_cannot_reuse_another_teachers_id(self):
        self.faculty.faculty_id = "FAC-CCS-0123"
        self.faculty.save()
        resp = self.client.post(reverse("manage:user_edit", args=[self.faculty2.pk]),
                                {"first_name": "Gil", "last_name": "Other", "email": "", "role": "faculty", "is_active": "on", "faculty_id": "FAC-CCS-0123", "student_id": ""})
        self.assertContains(resp, "Another account already uses this faculty ID")

    def test_accounts_page_shows_ids_and_flags_teachers_without_one(self):
        self.faculty.faculty_id = "FAC-CCS-0555"
        self.faculty.save()
        page = self.client.get(reverse("manage:users"))
        self.assertContains(page, "FAC-CCS-0555")
        self.assertContains(page, "No ID")  # faculty2 and the students have none yet
        found = self.client.get(reverse("manage:users"), {"q": "ccs-0555"})
        self.assertContains(found, "fac1")
        self.assertNotContains(found, "fac2")

    def test_username_that_equals_the_id_is_shown_as_same_as_id(self):
        User.objects.create_user("FAC-CCS-0600", password=PASSWORD, role="faculty", faculty_id="FAC-CCS-0600", first_name="Zed", last_name="Zamora")
        self.assertContains(self.client.get(reverse("manage:users"), {"q": "Zamora"}), "same as ID")

    def test_the_sidebar_shows_the_faculty_id(self):
        self.faculty.faculty_id = "FAC-CCS-0001"
        self.faculty.save()
        self.login(self.faculty)
        self.assertContains(self.client.get(reverse("faculty:dashboard")), "FAC-CCS-0001")

    def test_delete_page_shows_the_faculty_id(self):
        self.faculty2.faculty_id = "FAC-CCS-0777"
        self.faculty2.save()
        self.assertContains(self.client.get(reverse("manage:users_delete") + f"?id={self.faculty2.pk}"), "FAC-CCS-0777")

    def test_course_form_lists_teachers_by_id(self):
        self.faculty.faculty_id = "FAC-CCS-0001"
        self.faculty.save()
        self.assertContains(self.client.get(reverse("manage:course_create")), "Fe Faculty (FAC-CCS-0001)")

    def test_user_form_has_both_id_fields_and_hides_the_wrong_one_with_a_script(self):
        page = self.client.get(reverse("manage:user_create"))
        self.assertContains(page, 'id="id_student_id"')
        self.assertContains(page, 'id="id_faculty_id"')
        self.assertContains(page, "FAC-CCS-0001")  # the example shown as a placeholder


class UpgradeKeepsExistingTeachersTests(FilmsTestCase):
    def test_teachers_without_an_id_still_work(self):
        self.assertIsNone(self.faculty.faculty_id)
        self.login(self.faculty)
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 200)

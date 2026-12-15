import io

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from courses.models import Enrollment
from courses.testing import PASSWORD, FilmsTestCase

from . import bulk
from .similarity import find_similar_users, name_tokens, names_are_similar
from .validators import normalize_student_id, validate_student_id

User = get_user_model()


# ------------------------------------------------------------------ the ID format
class StudentIdFormatTests(SimpleTestCase):
    def test_valid_ids(self):
        for value in ["2024-CCS1-0001", "2023-CCS2-0150", "2025-CAS1-9999", "2000-ABC9-0000"]:
            validate_student_id(value)

    def test_invalid_ids(self):
        for value in ["", None, "2024-CCS-0001", "24-CCS1-0001", "2024-CCS1-001", "2024-CCS1-00001", "2024-CCSS-0001", "2024-ccs1-0001",
                      "2024_CCS1_0001", "2024-CCS1-ABCD", "2024-CC11-0001", " 2024-CCS1-0001", "2024-CCS1-0001 ", "20244-CCS1-0001"]:
            with self.assertRaises(ValidationError, msg=repr(value)):
                validate_student_id(value)

    def test_normalize(self):
        self.assertEqual(normalize_student_id("  2024-ccs1-0001 "), "2024-CCS1-0001")
        self.assertEqual(normalize_student_id(None), "")


class StudentIdModelTests(FilmsTestCase):
    def test_saved_in_capitals(self):
        u = User.objects.create_user("lower", password=PASSWORD, role="student", student_id="2024-ccs1-0042")
        self.assertEqual(u.student_id, "2024-CCS1-0042")

    def test_blank_becomes_null_and_many_accounts_may_have_no_id(self):
        User.objects.create_user("a1", password=PASSWORD, student_id="")
        User.objects.create_user("a2", password=PASSWORD, student_id="  ")
        self.assertEqual(User.objects.filter(student_id__isnull=True).count(), 2 + 5)  # plus the 5 standard test users

    def test_database_refuses_a_second_account_with_the_same_id(self):
        User.objects.create_user("one", password=PASSWORD, student_id="2024-CCS1-0007")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("two", password=PASSWORD, student_id="2024-ccs1-0007")


# ------------------------------------------------------------------ similar names
class SimilarityTests(SimpleTestCase):
    def tokens(self, first, last):
        return name_tokens(first, last)

    def test_same_name_in_any_order(self):
        self.assertTrue(names_are_similar(self.tokens("Ana", "Reyes"), self.tokens("Reyes", "Ana")))

    def test_accents_case_and_punctuation_are_ignored(self):
        self.assertTrue(names_are_similar(self.tokens("José", "Núñez"), self.tokens("JOSE", "nunez.")))

    def test_middle_name_does_not_hide_a_duplicate(self):
        self.assertTrue(names_are_similar(self.tokens("Ana Marie", "Reyes"), self.tokens("Ana", "Reyes")))

    def test_small_typos_are_caught(self):
        self.assertTrue(names_are_similar(self.tokens("Cristina", "Dela Cruz"), self.tokens("Christina", "Dela Cruz")))

    def test_different_people_are_not_flagged(self):
        for a, b in [(("Ana", "Reyes"), ("Ben", "Reyes")), (("Ana", "Reyes"), ("Ana", "Santos")), (("Mark", "Lim"), ("Maria", "Lopez"))]:
            self.assertFalse(names_are_similar(self.tokens(*a), self.tokens(*b)), (a, b))

    def test_common_surnames_and_short_first_names_are_not_confused(self):
        for a, b in [(("Ana", "Reyes"), ("Dan", "Reyes")), (("Ana", "Cruz"), ("Ann", "Cruz")), (("Jose", "Santos"), ("Josue", "Santos")),
                     (("Maria", "Santos"), ("Mario", "Santos")), (("Ben", "Reyes"), ("Ken", "Reyes"))]:
            self.assertFalse(names_are_similar(self.tokens(*a), self.tokens(*b)), (a, b))

    def test_typo_in_a_long_name_with_a_middle_name(self):
        self.assertTrue(names_are_similar(self.tokens("Cristina Marie", "Dela Cruz"), self.tokens("Christina", "Dela Cruz")))

    def test_single_shared_word_is_not_enough(self):
        self.assertFalse(names_are_similar(["maria"], ["maria", "santos"]))
        self.assertFalse(names_are_similar([], ["ana"]))


class FindSimilarUsersTests(FilmsTestCase):
    def test_finds_by_name_and_by_email(self):
        found = find_similar_users("Sam", "Student", role="student")
        self.assertEqual([u.username for u, _ in found], ["stu1"])
        self.student.email = "sam@example.com"
        self.student.save()
        found = find_similar_users("Someone", "Else", email="SAM@example.com", role="student")
        self.assertEqual(found[0][1], "same email address")

    def test_other_roles_are_not_compared_when_a_role_is_given(self):
        self.assertEqual(find_similar_users("Fe", "Faculty", role="student"), [])


# ------------------------------------------------------------------ creating one account
class SingleAccountTests(FilmsTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.admin)

    def data(self, **extra):
        base = {"username": "", "first_name": "Lia", "last_name": "Mendoza", "email": "", "role": "student", "student_id": "2024-CCS1-0010",
                "password1": "Temp-pass-2026", "password2": "Temp-pass-2026"}
        base.update(extra)
        return base

    def test_student_account_uses_the_id_as_username(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(student_id="2024-ccs1-0010"))
        self.assertRedirects(resp, reverse("manage:users"))
        u = User.objects.get(student_id="2024-CCS1-0010")
        self.assertEqual((u.username, u.role, u.must_change_password), ("2024-CCS1-0010", "student", True))
        self.assertTrue(u.check_password("Temp-pass-2026"))

    def test_student_needs_an_id(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(student_id=""))
        self.assertContains(resp, "Students need a student ID")
        self.assertFalse(User.objects.filter(last_name="Mendoza").exists())

    def test_wrong_format_is_explained(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(student_id="2024-CCS-10"))
        self.assertContains(resp, "is not a valid student ID")
        self.assertContains(resp, "2024-CCS1-0001")

    def test_duplicate_id_is_refused(self):
        self.client.post(reverse("manage:user_create"), self.data())
        resp = self.client.post(reverse("manage:user_create"), self.data(first_name="Other", last_name="Person", student_id="2024-ccs1-0010"))
        self.assertContains(resp, "Another account already uses this student ID")
        self.assertEqual(User.objects.filter(student_id="2024-CCS1-0010").count(), 1)

    def test_faculty_cannot_have_a_student_id(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(role="faculty", username="newfac", student_id="2024-CCS1-0011"))
        self.assertContains(resp, "Only students have a student ID")

    def test_faculty_still_need_a_username(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(role="faculty", student_id=""))
        self.assertContains(resp, "Enter a username")

    def test_username_clash_ignores_capital_letters(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(role="faculty", username="FAC1", student_id=""))
        self.assertContains(resp, "already taken")

    def test_similar_name_triggers_a_warning_and_creates_nothing(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(first_name="Sam", last_name="Student", student_id="2024-CCS1-0099"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Possible duplicate")
        self.assertContains(resp, "stu1")
        self.assertFalse(User.objects.filter(student_id="2024-CCS1-0099").exists())

    def test_reversed_name_is_also_caught(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(first_name="Student", last_name="Sam", student_id="2024-CCS1-0098"))
        self.assertContains(resp, "Possible duplicate")

    def test_confirming_a_different_person_creates_the_account(self):
        resp = self.client.post(reverse("manage:user_create"), self.data(first_name="Sam", last_name="Student", student_id="2024-CCS1-0097", confirm_different="on"))
        self.assertRedirects(resp, reverse("manage:users"))
        self.assertTrue(User.objects.filter(student_id="2024-CCS1-0097").exists())

    def test_no_warning_for_a_different_name(self):
        resp = self.client.post(reverse("manage:user_create"), self.data())
        self.assertRedirects(resp, reverse("manage:users"))

    def test_editing_an_id(self):
        resp = self.client.post(reverse("manage:user_edit", args=[self.student.pk]),
                                {"first_name": "Sam", "last_name": "Student", "email": "", "role": "student", "is_active": "on", "student_id": "2024-ccs1-0123"})
        self.assertRedirects(resp, reverse("manage:users"))
        self.student.refresh_from_db()
        self.assertEqual(self.student.student_id, "2024-CCS1-0123")

    def test_cannot_move_an_existing_id_to_another_student(self):
        self.student.student_id = "2024-CCS1-0123"
        self.student.save()
        resp = self.client.post(reverse("manage:user_edit", args=[self.outsider.pk]),
                                {"first_name": "Olive", "last_name": "Outsider", "email": "", "role": "student", "is_active": "on", "student_id": "2024-CCS1-0123"})
        self.assertContains(resp, "Another account already uses this student ID")

    def test_users_page_shows_ids_and_searches_by_them(self):
        self.student.student_id = "2024-CCS1-0555"
        self.student.save()
        resp = self.client.get(reverse("manage:users"), {"q": "0555"})
        self.assertContains(resp, "2024-CCS1-0555")
        self.assertNotContains(resp, "stu2")
        self.assertContains(self.client.get(reverse("manage:users")), "No ID")


# ------------------------------------------------------------------ login and temporary passwords
class LoginAndTemporaryPasswordTests(FilmsTestCase):
    def test_login_ignores_capital_letters(self):
        User.objects.create_user("2024-CCS1-0300", password=PASSWORD, role="student", student_id="2024-CCS1-0300")
        self.assertTrue(self.client.login(username="2024-ccs1-0300", password=PASSWORD))
        self.client.logout()
        self.assertFalse(self.client.login(username="2024-ccs1-0300", password="wrong"))

    def make_temp_user(self):
        u = User.objects.create_user("2024-CCS1-0301", password="Temp-pass-2026", role="student", student_id="2024-CCS1-0301", must_change_password=True)
        self.client.logout()
        self.assertTrue(self.client.login(username=u.username, password="Temp-pass-2026"))
        return u

    def test_everything_redirects_to_the_password_page_until_changed(self):
        self.make_temp_user()
        for name in ["student:dashboard", "student:progress", "home"]:
            resp = self.client.get(reverse(name))
            self.assertRedirects(resp, reverse("accounts:password_change"), fetch_redirect_response=False)
        page = self.client.get(reverse("accounts:password_change"))
        self.assertContains(page, "temporary password")

    def test_logout_is_still_possible(self):
        self.make_temp_user()
        self.assertEqual(self.client.post(reverse("accounts:logout")).status_code, 302)

    def test_game_requests_are_blocked_too(self):
        self.make_temp_user()
        resp = self.client.post("/play/1/submit/quiz/", data="{}", content_type="application/json")
        self.assertRedirects(resp, reverse("accounts:password_change"), fetch_redirect_response=False)

    def test_changing_the_password_unlocks_the_account(self):
        u = self.make_temp_user()
        same = self.client.post(reverse("accounts:password_change"), {"old_password": "Temp-pass-2026", "new_password1": "Temp-pass-2026", "new_password2": "Temp-pass-2026"})
        self.assertContains(same, "different from your current one")
        resp = self.client.post(reverse("accounts:password_change"), {"old_password": "Temp-pass-2026", "new_password1": "My-own-pass-77", "new_password2": "My-own-pass-77"})
        self.assertRedirects(resp, reverse("home"), fetch_redirect_response=False)
        u.refresh_from_db()
        self.assertFalse(u.must_change_password)
        self.assertEqual(self.client.get(reverse("student:dashboard")).status_code, 200)

    def test_admin_reset_requires_a_new_change(self):
        self.login(self.admin)
        self.client.post(reverse("manage:user_password", args=[self.student.pk]), {"password1": "Reset-pass-2026", "password2": "Reset-pass-2026"})
        self.student.refresh_from_db()
        self.assertTrue(self.student.must_change_password)

    def test_normal_accounts_are_not_forced(self):
        self.login(self.student)
        self.assertEqual(self.client.get(reverse("student:dashboard")).status_code, 200)


# ------------------------------------------------------------------ parsing a class list
class BulkParseTests(SimpleTestCase):
    def test_comma_tab_header_blank_lines_and_email(self):
        text = "Student ID, Last name, First name\n\n2024-CCS1-0001, Reyes, Ana\n2024-ccs1-0002\tSantos\tBen\n2024-CCS1-0003, Cruz, Cara, cara@example.com\n"
        rows = bulk.parse(text)
        self.assertEqual([r.status for r in rows], ["new"] * 3)
        self.assertEqual([(r.student_id, r.last_name, r.first_name) for r in rows], [("2024-CCS1-0001", "Reyes", "Ana"), ("2024-CCS1-0002", "Santos", "Ben"), ("2024-CCS1-0003", "Cruz", "Cara")])
        self.assertEqual(rows[2].email, "cara@example.com")

    def test_quoted_names_with_commas(self):
        rows = bulk.parse('2024-CCS1-0001, "Dela Cruz, Jr.", Juan')
        self.assertEqual((rows[0].last_name, rows[0].first_name, rows[0].status), ("Dela Cruz, Jr.", "Juan", "new"))

    def test_problem_lines_are_marked_not_dropped(self):
        rows = bulk.parse("2024-CCS1-0001, Reyes\n2024-CCS-1, Cruz, Cara\n2024-CCS1-0003, , Ben\n2024-CCS1-0004, Lim, Lea, not-an-email\n2024-CCS1-0005, Tan, Tom\n2024-CCS1-0005, Tan, Tomas")
        self.assertEqual([r.status for r in rows], ["error", "error", "error", "error", "new", "error"])
        self.assertIn("Expected", rows[0].message)
        self.assertIn("valid student ID", rows[1].message)
        self.assertIn("last name and the first name", rows[2].message)
        self.assertIn("email", rows[3].message)
        self.assertIn("already appears on line 5", rows[5].message)

    def test_too_many_rows(self):
        text = "\n".join(f"2024-CCS1-{i:04d}, Last{i}, First{i}" for i in range(1, bulk.MAX_ROWS + 2))
        with self.assertRaises(ValueError):
            bulk.parse(text)

    def test_passwords_are_random_and_readable(self):
        pws = {bulk.temporary_password() for _ in range(200)}
        self.assertEqual(len(pws), 200)
        for pw in pws:
            self.assertRegex(pw, r"^[A-Za-z2-9]{5}-[A-Za-z2-9]{5}$")
            self.assertFalse(set(pw) & set("0O1lI"))


# ------------------------------------------------------------------ the bulk pages
class BulkViewTests(FilmsTestCase):
    LIST = "2024-CCS1-0101, Mercado, Lara\n2024-CCS1-0102, Bautista, Noel\n2024-CCS1-0103, Aquino, Pia"

    def setUp(self):
        super().setUp()
        self.login(self.admin)

    def post(self, action, text=None, course=None, allow=(), **files):
        data = {"text": self.LIST if text is None else text, "course": course.pk if course else "", "action": action}
        if allow:
            data["allow"] = list(allow)
        data.update(files)
        return self.client.post(reverse("manage:users_bulk"), data)

    def test_only_admins_may_use_it(self):
        for user in (self.faculty, self.student):
            self.login(user)
            self.assertEqual(self.client.get(reverse("manage:users_bulk")).status_code, 403)
            self.assertEqual(self.post("create").status_code, 403)
        self.assertFalse(User.objects.filter(student_id="2024-CCS1-0101").exists())

    def test_preview_creates_nothing(self):
        resp = self.post("preview")
        self.assertContains(resp, "Create the accounts")
        self.assertContains(resp, "Mercado")
        self.assertEqual(resp.context["n_new"], 3)
        self.assertFalse(User.objects.filter(student_id="2024-CCS1-0101").exists())

    def test_create_makes_accounts_enrolls_and_shows_passwords_once(self):
        resp = self.post("create", course=self.course)
        rows = resp.context["rows"]
        self.assertEqual(resp.context["summary"], {"created": 3, "existing": 0, "enrolled": 3, "skipped": 0, "errors": 0})
        self.assertEqual(Enrollment.objects.filter(course=self.course, student__student_id__startswith="2024-CCS1-01").count(), 3)
        passwords = [r.password for r in rows]
        self.assertEqual(len(set(passwords)), 3)
        for r in rows:
            self.assertContains(resp, r.password)
            u = User.objects.get(student_id=r.student_id)
            self.assertEqual((u.username, u.role, u.must_change_password), (r.student_id, "student", True))
            self.assertNotIn(r.password, u.password)  # stored hashed, not readable
            self.client.logout()
            self.assertTrue(self.client.login(username=r.student_id.lower(), password=r.password))
        self.login(self.admin)

    def test_new_students_must_change_their_password_then_see_their_course(self):
        resp = self.post("create", course=self.course)
        row = resp.context["rows"][0]
        self.client.logout()
        self.client.login(username=row.student_id, password=row.password)
        self.assertRedirects(self.client.get(reverse("student:dashboard")), reverse("accounts:password_change"), fetch_redirect_response=False)
        self.client.post(reverse("accounts:password_change"), {"old_password": row.password, "new_password1": "My-own-pass-77", "new_password2": "My-own-pass-77"})
        self.assertContains(self.client.get(reverse("student:dashboard")), self.course.code)

    def test_running_the_same_list_twice_does_not_duplicate(self):
        self.post("create")
        resp = self.post("create", course=self.course)
        self.assertEqual(resp.context["summary"]["created"], 0)
        self.assertEqual(resp.context["summary"]["existing"], 3)
        self.assertEqual(resp.context["summary"]["enrolled"], 3)  # existing students are enrolled instead
        self.assertEqual(User.objects.filter(student_id__startswith="2024-CCS1-01").count(), 3)
        self.assertNotContains(resp, "Temporary password</th>")

    def test_id_that_belongs_to_a_different_name_is_an_error(self):
        User.objects.create_user("x", password=PASSWORD, role="student", first_name="Totally", last_name="Different", student_id="2024-CCS1-0101")
        resp = self.post("preview")
        self.assertEqual(resp.context["n_error"], 1)
        self.assertContains(resp, "already belongs to Totally Different")
        resp = self.post("create")
        self.assertEqual(resp.context["summary"]["created"], 2)

    def test_username_clash_is_an_error(self):
        User.objects.create_user("2024-ccs1-0101", password=PASSWORD, role="faculty")
        resp = self.post("preview")
        self.assertContains(resp, "already uses this ID as its username")

    def test_similar_name_needs_a_decision(self):
        text = "2024-CCS1-0201, Student, Sam\n2024-CCS1-0202, Garcia, Lito"
        resp = self.post("preview", text=text)
        self.assertEqual((resp.context["n_review"], resp.context["n_new"]), (1, 1))
        self.assertContains(resp, "This is a different person")
        skipped = self.post("create", text=text)
        self.assertEqual((skipped.context["summary"]["created"], skipped.context["summary"]["skipped"]), (1, 1))
        self.assertFalse(User.objects.filter(student_id="2024-CCS1-0201").exists())
        allowed = self.post("create", text=text, allow=[1])
        self.assertEqual((allowed.context["summary"]["created"], allowed.context["summary"]["existing"]), (1, 1))  # 0202 was made in the step above
        self.assertTrue(User.objects.filter(student_id="2024-CCS1-0201").exists())

    def test_similar_names_within_the_list_are_flagged(self):
        text = "2024-CCS1-0301, Reyes, Ana\n2024-CCS1-0302, Reyes, Ana Marie"
        resp = self.post("preview", text=text)
        self.assertEqual((resp.context["n_new"], resp.context["n_review"]), (1, 1))

    def test_bad_lines_do_not_stop_the_good_ones(self):
        resp = self.post("create", text=self.LIST + "\nnonsense line\n2024-CCS-9, X, Y")
        self.assertEqual((resp.context["summary"]["created"], resp.context["summary"]["errors"]), (3, 2))

    def test_uploading_a_csv_file(self):
        csv_bytes = b"student_id,last_name,first_name\n2024-CCS1-0401,Villanueva,Rico\n2024-CCS1-0402,Ocampo,Tess\n"
        resp = self.client.post(reverse("manage:users_bulk"), {"text": "", "course": "", "action": "create", "file": SimpleUploadedFile("class.csv", csv_bytes)})
        self.assertEqual(resp.context["summary"]["created"], 2)

    def test_file_and_pasted_text_are_combined_and_preview_keeps_the_list(self):
        resp = self.client.post(reverse("manage:users_bulk"), {"text": self.LIST, "course": "", "action": "preview",
                                                               "file": SimpleUploadedFile("more.txt", b"2024-CCS1-0501, Navarro, Jun\n")})
        self.assertEqual(resp.context["n_new"], 4)
        self.assertIn("2024-CCS1-0501", resp.context["form"].initial["text"])

    def test_wrong_file_type_and_empty_input(self):
        resp = self.client.post(reverse("manage:users_bulk"), {"text": "", "action": "preview", "file": SimpleUploadedFile("x.exe", b"MZ")})
        self.assertContains(resp, "Upload a .csv or .txt file")
        resp = self.client.post(reverse("manage:users_bulk"), {"text": "   ", "action": "preview"})
        self.assertContains(resp, "Paste a class list or upload a file")

    def test_too_long_a_list_is_refused_politely(self):
        text = "\n".join(f"2024-CCS1-{i:04d}, Last{i}, First{i}" for i in range(1, bulk.MAX_ROWS + 5))
        resp = self.post("create", text=text)
        self.assertContains(resp, f"up to {bulk.MAX_ROWS} students")
        self.assertEqual(User.objects.filter(student_id__startswith="2024-CCS1-0").count(), 0)

    def test_accounts_page_links_to_bulk_page(self):
        self.assertContains(self.client.get(reverse("manage:users")), reverse("manage:users_bulk"))


# ------------------------------------------------------------------ honesty about demo mode
class DemoModeLabelTests(FilmsTestCase):
    def test_banner_is_hidden_by_default(self):
        for user, url in [(self.faculty, "faculty:dashboard"), (self.admin, "manage:dashboard"), (self.student, "student:dashboard")]:
            self.login(user)
            self.assertNotContains(self.client.get(reverse(url)), "The AI is not connected")

    @override_settings(SHOW_DEMO_BANNER=True)
    def test_banner_can_be_switched_on_for_faculty_and_admin_only(self):
        for user, url, shown in [(self.faculty, "faculty:dashboard", True), (self.admin, "manage:dashboard", True), (self.student, "student:dashboard", False)]:
            self.login(user)
            self.assertEqual("The AI is not connected" in self.client.get(reverse(url)).content.decode(), shown, user.username)

    @override_settings(AI_MOCK=False, SHOW_DEMO_BANNER=True)
    def test_banner_never_shows_when_the_real_ai_is_on(self):
        self.login(self.faculty)
        self.assertNotContains(self.client.get(reverse("faculty:dashboard")), "The AI is not connected")

    def test_faculty_still_see_that_drafts_come_from_the_demo_generator(self):
        module = self.make_module()
        from courses.services import workflow
        workflow.generate_for_module(module)
        self.login(self.faculty)
        self.assertContains(self.client.get(reverse("faculty:module_detail", args=[module.pk])), "Demo generator")

    def test_students_are_told_when_a_summary_is_not_from_ai(self):
        module = self.make_module()
        s = self.approved_summary(module)  # source == "demo"
        self.login(self.student)
        self.assertContains(self.client.get(reverse("student:module_detail", args=[module.pk])), "placeholder generator, not by AI")
        s.source = "claude-sonnet-5-5"
        s.save()
        self.assertContains(self.client.get(reverse("student:module_detail", args=[module.pk])), "drafted by AI")


class ClassResultsShowIdsTests(FilmsTestCase):
    def test_faculty_results_include_student_id(self):
        self.student.student_id = "2024-CCS1-0777"
        self.student.save()
        self.login(self.faculty)
        self.assertContains(self.client.get(reverse("faculty:course_results", args=[self.course.pk])), "2024-CCS1-0777")

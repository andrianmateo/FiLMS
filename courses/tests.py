import io
import json
import os
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from .models import Module, Question, ReviewStatus, Summary
from .services import ai, extract, workflow
from .testing import LONG_TEXT, FilmsTestCase, docx_bytes


# ------------------------------------------------------------------ extraction
class ExtractionTests(SimpleTestCase):
    def _write(self, suffix, data):
        f = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        f.write(data)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_docx(self):
        text = extract.extract_text(self._write(".docx", docx_bytes()))
        self.assertIn("primary key", text)

    def test_pdf(self):
        import pymupdf

        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 750), " ".join(LONG_TEXT), fontsize=11)
        data = doc.tobytes()
        text = extract.extract_text(self._write(".pdf", data))
        self.assertIn("foreign key", text)

    def test_pptx(self):
        from pptx import Presentation

        prs = Presentation()
        for sentence in LONG_TEXT[:4]:
            slide = prs.slides.add_slide(prs.slide_layouts[1])
            slide.shapes.title.text = "Databases"
            slide.placeholders[1].text = sentence
        buf = io.BytesIO()
        prs.save(buf)
        text = extract.extract_text(self._write(".pptx", buf.getvalue()))
        self.assertIn("Slide 1", text)
        self.assertIn("Normalization", text)

    def test_pdf_without_text_is_refused(self):
        import pymupdf

        doc = pymupdf.open()
        doc.new_page()
        with self.assertRaises(extract.ExtractionError) as ctx:
            extract.extract_text(self._write(".pdf", doc.tobytes()))
        self.assertIn("No readable text", str(ctx.exception))

    def test_corrupt_files_are_refused(self):
        for suffix in (".pdf", ".docx", ".pptx"):
            with self.assertRaises(extract.ExtractionError):
                extract.extract_text(self._write(suffix, b"this is not a real file at all, just plain text" * 10))

    def test_wrong_extension_is_refused(self):
        with self.assertRaises(extract.ExtractionError):
            extract.extract_text(self._write(".txt", b"hello"))


# ------------------------------------------------------------------ AI service
class AIParsingTests(SimpleTestCase):
    GOOD = {
        "questions": [
            {"type": "mcq", "question": "What is a primary key?", "choices": ["A", "B", "C", "D"], "answer_index": 2, "explanation": "x"},
            {"type": "tf", "statement": "A foreign key points to another table.", "answer": True, "explanation": "y"},
        ],
        "terms": [{"term": "Index", "definition": "Helps find rows faster."}],
    }

    def test_valid_items_are_kept(self):
        out = ai.clean_generated(self.GOOD)
        self.assertEqual([q["type"] for q in out], ["mcq", "tf", "term"])
        self.assertEqual(out[0]["correct_index"], 2)
        self.assertEqual(out[1]["correct_index"], 0)

    def test_bad_items_are_dropped(self):
        bad = {
            "questions": [
                {"type": "mcq", "question": "Only three choices?", "choices": ["a", "b", "c"], "answer_index": 0},
                {"type": "mcq", "question": "Duplicate choices?", "choices": ["a", "a", "b", "c"], "answer_index": 0},
                {"type": "mcq", "question": "Index out of range?", "choices": ["a", "b", "c", "d"], "answer_index": 7},
                {"type": "mcq", "question": "Boolean index?", "choices": ["a", "b", "c", "d"], "answer_index": True},
                {"type": "tf", "statement": "String answer?", "answer": "true"},
                {"type": "essay", "question": "Unknown type"},
                "not even a dict",
            ],
            "terms": [{"term": "", "definition": "x"}, {"term": "No definition"}],
        }
        self.assertEqual(ai.clean_generated(bad), [])

    def test_duplicates_are_removed(self):
        data = {"questions": [self.GOOD["questions"][0], self.GOOD["questions"][0]], "terms": []}
        self.assertEqual(len(ai.clean_generated(data)), 1)

    def test_json_inside_code_fence_or_chatter(self):
        raw = "Sure! Here you go:\n```json\n" + json.dumps(self.GOOD) + "\n```\nHope that helps."
        self.assertEqual(len(ai.clean_generated(ai._extract_json(raw))), 3)
        with self.assertRaises(ValueError):
            ai._extract_json("no json here")

    def test_split_text_chunks_and_truncates(self):
        text = "\n\n".join(["Paragraph number %d. " % i + "word " * 200 for i in range(40)])
        chunks, truncated = ai.split_text(text, size=3000, max_chunks=4)
        self.assertEqual(len(chunks), 4)
        self.assertTrue(truncated)
        self.assertTrue(all(len(c) <= 3200 for c in chunks))
        one, trunc = ai.split_text("Short module text.", size=3000, max_chunks=4)
        self.assertEqual(one, ["Short module text."])
        self.assertFalse(trunc)

    def test_distribute(self):
        self.assertEqual(ai._distribute(8, 3), [3, 3, 2])
        self.assertEqual(sum(ai._distribute(4, 6)), 4)


class ClaudeCallTests(FilmsTestCase):
    """The Claude path, with the network call replaced by a fake."""

    @override_settings(AI_MOCK=False, ANTHROPIC_API_KEY="test-key")
    def test_claude_path_builds_summary_and_questions(self):
        payload = json.dumps(
            {"questions": [{"type": "mcq", "question": "What is a primary key?", "choices": ["A", "B", "C", "D"], "answer_index": 1, "explanation": "e"}],
             "terms": [{"term": "Index", "definition": "Speeds up search."}]}
        )
        calls = []

        def fake(system, user, max_tokens):
            calls.append(system[:30])
            return "## Databases\nAbout data.\n\n## Key points\n- A\n- B" if "summar" in system.lower()[:60] else payload

        module = self.make_module()
        with mock.patch.object(ai, "_call_claude", side_effect=fake):
            result = workflow.generate_for_module(module)
        self.assertEqual(result.source, "claude-sonnet-5-5")
        self.assertEqual(module.summaries.count(), 1)
        self.assertEqual(module.current_summary.status, "pending")
        self.assertEqual(set(module.questions.values_list("status", flat=True)), {"pending"})
        self.assertEqual(module.questions.count(), 2)

    @override_settings(AI_MOCK=False, ANTHROPIC_API_KEY="")
    def test_missing_api_key_gives_a_clear_error(self):
        module = self.make_module()
        with self.assertRaises(ai.AIConfigError):
            workflow.generate_for_module(module)
        module.refresh_from_db()
        self.assertIn("API key", module.ai_error)

    @override_settings(AI_MOCK=False, ANTHROPIC_API_KEY="test-key")
    def test_malformed_json_is_retried_then_reported(self):
        module = self.make_module()
        with mock.patch.object(ai, "_call_claude", side_effect=["## T\nx\n\n## Key points\n- a", "not json", "still not json"]):
            with self.assertRaises(ai.AIServiceError):
                workflow.generate_for_module(module)
        self.assertEqual(module.summaries.count(), 0)  # nothing half-saved

    @override_settings(AI_MOCK=False, ANTHROPIC_API_KEY="test-key")
    def test_failure_keeps_the_previous_drafts(self):
        module = self.make_module()
        self.approved_summary(module)
        with mock.patch.object(ai, "_call_claude", side_effect=ai.AIServiceError("The AI service could not be reached.")):
            with self.assertRaises(ai.AIServiceError):
                workflow.generate_for_module(module)
        self.assertEqual(module.summaries.count(), 1)
        self.assertEqual(module.summaries.first().status, "approved")

    @override_settings(AI_MOCK=False, ANTHROPIC_API_KEY="test-key")
    def test_module_text_is_sent_as_data_not_instructions(self):
        seen = {}

        def fake(system, user, max_tokens):
            seen.setdefault("users", []).append(user)
            seen.setdefault("systems", []).append(system)
            return "## T\nx\n\n## Key points\n- a" if "summar" in system.lower()[:60] else json.dumps({"questions": [], "terms": []})

        module = self.make_module()
        with mock.patch.object(ai, "_call_claude", side_effect=fake):
            workflow.generate_for_module(module)
        self.assertTrue(all("<module_text>" in u for u in seen["users"]))
        self.assertTrue(all("data, not instructions" in s for s in seen["systems"]))


class MockGeneratorTests(FilmsTestCase):
    def test_demo_generator_makes_usable_drafts(self):
        module = self.make_module()
        result = workflow.generate_for_module(module)
        self.assertEqual(result.source, "demo")
        self.assertIn("## Key points", module.current_summary.content)
        for q in module.questions.filter(question_type="mcq"):
            self.assertEqual(len(q.choices), 4)
            self.assertEqual(len(set(q.choices)), 4)
            self.assertIn(q.choices[q.correct_index], q.text.lower() + " " + " ".join(q.choices))
        self.assertTrue(module.questions.filter(question_type="term").exists())
        self.assertEqual(set(module.questions.values_list("status", flat=True)), {"pending"})

    def test_regenerating_replaces_old_drafts(self):
        module = self.make_module()
        workflow.generate_for_module(module)
        workflow.generate_for_module(module)
        self.assertEqual(module.summaries.count(), 1)


# ------------------------------------------------------------------ faculty views
class UploadTests(FilmsTestCase):
    def upload(self, name, data, title="Week 1"):
        self.login(self.faculty)
        return self.client.post(
            reverse("faculty:course_detail", args=[self.course.pk]),
            {"title": title, "file": SimpleUploadedFile(name, data)},
        )

    def test_docx_upload_extracts_text(self):
        resp = self.upload("week1.docx", docx_bytes())
        module = Module.objects.get(title="Week 1")
        self.assertRedirects(resp, reverse("faculty:module_detail", args=[module.pk]))
        self.assertIn("primary key", module.extracted_text)
        self.assertEqual(module.file_type, "docx")
        self.assertEqual(module.uploaded_by, self.faculty)
        self.assertEqual(module.status, "published")

    def test_wrong_file_type_is_rejected(self):
        resp = self.upload("notes.txt", b"just text")
        self.assertContains(resp, "Only PDF, DOCX, and PPTX files are accepted")
        self.assertEqual(Module.objects.count(), 0)

    def test_fake_pdf_is_rejected(self):
        resp = self.upload("fake.pdf", b"This is a text file renamed to pdf" * 5)
        self.assertContains(resp, "not a real PDF")
        self.assertEqual(Module.objects.count(), 0)

    def test_file_without_text_is_rejected_and_cleaned_up(self):
        import pymupdf

        doc = pymupdf.open()
        doc.new_page()
        resp = self.upload("scan.pdf", doc.tobytes())
        self.assertContains(resp, "No readable text")
        self.assertEqual(Module.objects.count(), 0)

    @override_settings(MAX_UPLOAD_MB=0)
    def test_oversized_file_is_rejected(self):
        resp = self.upload("big.docx", docx_bytes())
        self.assertContains(resp, "larger than")

    def test_other_faculty_cannot_upload_to_this_course(self):
        self.login(self.faculty2)
        resp = self.client.post(reverse("faculty:course_detail", args=[self.course.pk]), {"title": "x", "file": SimpleUploadedFile("a.docx", docx_bytes())})
        self.assertEqual(resp.status_code, 404)


class FacultyReviewTests(FilmsTestCase):
    def setUp(self):
        super().setUp()
        self.module = self.make_module()
        workflow.generate_for_module(self.module)
        self.login(self.faculty)

    def test_generate_button_creates_pending_drafts(self):
        Summary.objects.all().delete()
        Question.objects.all().delete()
        resp = self.client.post(reverse("faculty:module_generate", args=[self.module.pk]))
        self.assertRedirects(resp, reverse("faculty:module_detail", args=[self.module.pk]))
        self.assertEqual(self.module.current_summary.status, "pending")

    def test_review_page_shows_source_and_draft(self):
        resp = self.client.get(reverse("faculty:module_detail", args=[self.module.pk]))
        self.assertContains(resp, "From your module")
        self.assertContains(resp, "Approve summary")
        self.assertContains(resp, "Demo generator")

    def test_approve_edit_reject_summary(self):
        s = self.module.current_summary
        self.client.post(reverse("faculty:summary_action", args=[s.pk, "approve"]))
        s.refresh_from_db()
        self.assertEqual((s.status, s.approved_by), ("approved", self.faculty))
        self.client.post(reverse("faculty:summary_edit", args=[s.pk]), {"content": "## Better\n- Fixed by teacher"})
        s.refresh_from_db()
        self.assertTrue(s.edited_by_faculty)
        self.assertIn("Fixed by teacher", s.content)
        self.client.post(reverse("faculty:summary_action", args=[s.pk, "reject"]))
        s.refresh_from_db()
        self.assertEqual((s.status, s.approved_by), ("rejected", None))

    def test_unknown_action_changes_nothing(self):
        s = self.module.current_summary
        self.client.post(reverse("faculty:summary_action", args=[s.pk, "explode"]))
        s.refresh_from_db()
        self.assertEqual(s.status, "pending")

    def test_actions_need_post(self):
        s = self.module.current_summary
        self.assertEqual(self.client.get(reverse("faculty:summary_action", args=[s.pk, "approve"])).status_code, 405)

    def test_approve_all_and_single_question_actions(self):
        n = self.module.questions.count()
        self.client.post(reverse("faculty:questions_approve_all", args=[self.module.pk]))
        self.assertEqual(self.module.questions.filter(status="approved").count(), n)
        q = self.module.questions.first()
        self.client.post(reverse("faculty:question_action", args=[q.pk, "reject"]))
        q.refresh_from_db()
        self.assertEqual(q.status, "rejected")
        self.client.post(reverse("faculty:question_action", args=[q.pk, "delete"]))
        self.assertFalse(Question.objects.filter(pk=q.pk).exists())

    def test_edit_multiple_choice_question(self):
        q = self.module.questions.filter(question_type="mcq").first()
        resp = self.client.post(
            reverse("faculty:question_edit", args=[q.pk]),
            {"text": "Edited question?", "choice_1": "w", "choice_2": "x", "choice_3": "y", "choice_4": "z", "correct": "3", "explanation": "because", "save_approve": "1"},
        )
        self.assertEqual(resp.status_code, 302)
        q.refresh_from_db()
        self.assertEqual((q.text, q.choices, q.correct_index, q.status, q.edited_by_faculty), ("Edited question?", ["w", "x", "y", "z"], 3, "approved", True))

    def test_edit_rejects_duplicate_choices(self):
        q = self.module.questions.filter(question_type="mcq").first()
        resp = self.client.post(
            reverse("faculty:question_edit", args=[q.pk]),
            {"text": "Edited?", "choice_1": "same", "choice_2": "same", "choice_3": "y", "choice_4": "z", "correct": "0", "explanation": ""},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "four different choices")

    def test_edit_term_and_true_false(self):
        t = self.module.questions.filter(question_type="term").first()
        resp = self.client.post(reverse("faculty:question_edit", args=[t.pk]), {"text": "New term", "answer_text": "New meaning"})
        self.assertEqual(resp.status_code, 302)
        t.refresh_from_db()
        self.assertEqual((t.text, t.answer_text), ("New term", "New meaning"))
        tf = Question.objects.create(module=self.module, question_type="tf", text="A statement.", choices=["True", "False"], correct_index=0)
        self.client.post(reverse("faculty:question_edit", args=[tf.pk]), {"text": "A changed statement.", "correct": "1", "explanation": ""})
        tf.refresh_from_db()
        self.assertEqual(tf.correct_index, 1)

    def test_other_faculty_cannot_touch_this_module(self):
        s = self.module.current_summary
        q = self.module.questions.first()
        self.login(self.faculty2)
        for url, method in [
            (reverse("faculty:module_detail", args=[self.module.pk]), "get"),
            (reverse("faculty:module_generate", args=[self.module.pk]), "post"),
            (reverse("faculty:module_delete", args=[self.module.pk]), "post"),
            (reverse("faculty:summary_action", args=[s.pk, "approve"]), "post"),
            (reverse("faculty:question_action", args=[q.pk, "approve"]), "post"),
            (reverse("faculty:course_results", args=[self.course.pk]), "get"),
        ]:
            resp = getattr(self.client, method)(url)
            self.assertEqual(resp.status_code, 404, url)
        s.refresh_from_db()
        self.assertEqual(s.status, "pending")

    def test_hide_and_delete_module(self):
        self.client.post(reverse("faculty:module_visibility", args=[self.module.pk]))
        self.module.refresh_from_db()
        self.assertEqual(self.module.status, "hidden")
        path = self.module.file.path
        self.assertTrue(os.path.exists(path))
        with self.captureOnCommitCallbacks(execute=True):  # file removal happens once the delete is committed
            self.client.post(reverse("faculty:module_delete", args=[self.module.pk]))
        self.assertFalse(Module.objects.filter(pk=self.module.pk).exists())
        self.assertFalse(os.path.exists(path))

    def test_ai_failure_message_is_shown_to_faculty(self):
        with override_settings(AI_MOCK=False, ANTHROPIC_API_KEY=""):
            resp = self.client.post(reverse("faculty:module_generate", args=[self.module.pk]), follow=True)
        self.assertContains(resp, "No Anthropic API key is set")
        self.assertContains(resp, "The last AI attempt failed")


# ------------------------------------------------------------------ what students can see
class StudentVisibilityTests(FilmsTestCase):
    def setUp(self):
        super().setUp()
        self.module = self.make_module()
        workflow.generate_for_module(self.module)

    def test_pending_ai_drafts_are_invisible_to_students(self):
        self.login(self.student)
        resp = self.client.get(reverse("student:module_detail", args=[self.module.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "No summary yet")
        self.assertNotContains(resp, "Demo summary")
        self.assertContains(resp, "Needs at least")  # games locked: nothing approved

    def test_approved_summary_appears_with_ai_notice(self):
        s = self.module.current_summary
        s.approve(self.faculty)
        self.login(self.student)
        resp = self.client.get(reverse("student:module_detail", args=[self.module.pk]))
        self.assertContains(resp, "Key points")
        self.assertContains(resp, "checked by")  # wording depends on the source; see accounts/test_students.py

    def test_rejected_summary_is_not_shown(self):
        s = self.module.current_summary
        s.reject()
        self.login(self.student)
        self.assertContains(self.client.get(reverse("student:module_detail", args=[self.module.pk])), "No summary yet")

    def test_hidden_module_is_not_reachable(self):
        self.module.status = "hidden"
        self.module.save()
        self.login(self.student)
        self.assertEqual(self.client.get(reverse("student:module_detail", args=[self.module.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("module_file", args=[self.module.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("student:course_detail", args=[self.course.pk])), self.module.title)

    def test_unenrolled_student_gets_404(self):
        self.login(self.outsider)
        self.assertEqual(self.client.get(reverse("student:module_detail", args=[self.module.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("student:course_detail", args=[self.course.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("module_file", args=[self.module.pk])).status_code, 404)

    def test_student_cannot_use_faculty_urls(self):
        self.login(self.student)
        s = self.module.current_summary
        self.assertEqual(self.client.post(reverse("faculty:summary_action", args=[s.pk, "approve"])).status_code, 403)
        s.refresh_from_db()
        self.assertEqual(s.status, "pending")

    def test_downloads_follow_the_same_rules(self):
        self.login(self.student)
        resp = self.client.get(reverse("module_file", args=[self.module.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("attachment", resp["Content-Disposition"])
        self.login(self.faculty2)
        self.assertEqual(self.client.get(reverse("module_file", args=[self.module.pk])).status_code, 404)
        self.login(self.faculty)
        self.assertEqual(self.client.get(reverse("module_file", args=[self.module.pk])).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("module_file", args=[self.module.pk])).status_code, 302)

    def test_html_in_module_text_is_escaped_in_the_summary(self):
        s = self.module.current_summary
        s.content = "## <script>alert(1)</script>\n- <b>bold</b> & more"
        s.save()
        s.approve(self.faculty)
        self.login(self.student)
        body = self.client.get(reverse("student:module_detail", args=[self.module.pk])).content.decode()
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertIn("&lt;script&gt;", body)

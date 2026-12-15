from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import cast
from unittest.mock import patch

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, CommandError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from pywebpush import WebPushException

from apps.accounts.models import User
from .grading import grade_written_answer

from .models import (
    Certificate,
    Assessment,
    AssessmentAttempt,
    AssessmentAnswer,
    AssessmentAnswerOverride,
    AssessmentQuestion,
    Question,
    QuestionBank,
    QuestionOption,
    Branch,
    Cohort,
    Program,
    Curriculum,
    CurriculumTopic,
    CurriculumVersion,
    Enrollment,
    Notification,
    PushSubscription,
    Session,
    Attendance,
    GraduationRequirements,
)


class WrittenGradingTests(SimpleTestCase):
    def test_weighted_phrases_are_normalized_and_awarded_once(self):
        rubric = [{"phrase": "Serve others", "weight": "2"}, {"phrase": "Faith", "weight": "1"}]
        score, results = grade_written_answer("We SERVE   OTHERS and serve others faithfully.", rubric, Decimal("9"))
        self.assertEqual(score, Decimal("6.00"))
        self.assertEqual([item["matched"] for item in results], [True, False])

    def test_unicode_normalization_and_empty_answer(self):
        rubric = [{"phrase": "café", "weight": "1"}, {"phrase": "care", "weight": "1"}]
        self.assertEqual(grade_written_answer("CAFE\u0301 and care", rubric, Decimal("3"))[0], Decimal("3.00"))
        self.assertEqual(grade_written_answer("", rubric, Decimal("3"))[0], Decimal("0.00"))


class CertificateBrandingTests(SimpleTestCase):
    @patch("apps.core.certificates.canvas.Canvas")
    def test_generated_certificate_uses_training_hub_brand(self, canvas_class):
        from .certificates import render_certificate_pdf

        certificate = SimpleNamespace(
            certificate_number="TEST-1", student_name="Student", cohort_name="Cohort",
            branch_name="Branch", issued_at=date(2026, 12, 14), verification_code="reference",
        )
        render_certificate_pdf(certificate, "https://example.test/verify")
        canvas = canvas_class.return_value
        canvas.setAuthor.assert_called_once_with("Training Hub")
        self.assertTrue(any(call.args[-1] == "TRAINING HUB" for call in canvas.drawCentredString.call_args_list))


class ProgramModelTests(TestCase):
    def test_program_ownership_and_cohort_scope(self):
        branch = Branch.objects.create(name="Program branch")
        other_branch = Branch.objects.create(name="Other program branch")
        global_program = Program.objects.create(name="Global Training")
        branch_program = Program.objects.create(name="Workers Training", branch=branch)
        Cohort.objects.create(name="Global cohort", branch=other_branch, program=global_program)
        Cohort.objects.create(name="Branch cohort", branch=branch, program=branch_program)
        with self.assertRaises(DjangoValidationError):
            Cohort.objects.create(name="Wrong branch", branch=other_branch, program=branch_program)
        branch_program.branch = other_branch
        with self.assertRaises(DjangoValidationError):
            branch_program.save()

    def test_program_names_are_unique_within_scope(self):
        branch = Branch.objects.create(name="Name branch")
        other_branch = Branch.objects.create(name="Other name branch")
        Program.objects.create(name="Workers", branch=branch)
        Program.objects.create(name="Workers", branch=other_branch)
        Program.objects.create(name="Workers")
        with self.assertRaises(DjangoValidationError):
            Program.objects.create(name="workers", branch=branch)
        with self.assertRaises(DjangoValidationError):
            Program.objects.create(name="workers")


class ProgramMigrationTests(TransactionTestCase):
    def test_existing_cohorts_are_backfilled_without_changing_history(self):
        executor = MigrationExecutor(connection)
        previous = [("core", "0014_notificationpreferences_pushsubscription_and_more")]
        current = [("core", "0020_theory_question_label")]
        executor.migrate(previous)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(current))
        old_apps = executor.loader.project_state(previous).apps
        branch = old_apps.get_model("core", "Branch").objects.create(name="Existing branch")
        cohort = old_apps.get_model("core", "Cohort").objects.create(
            branch_id=branch.pk, name="Existing cohort", curriculum_snapshot={"title": "Historic"},
        )
        session = old_apps.get_model("core", "Session").objects.create(
            cohort_id=cohort.pk, title="Existing session", date=date(2026, 12, 14),
            start_time=time(10), end_time=time(11),
        )
        executor = MigrationExecutor(connection)
        executor.migrate(current)
        new_apps = executor.loader.project_state(current).apps
        migrated = new_apps.get_model("core", "Cohort").objects.get(pk=cohort.pk)
        self.assertEqual(migrated.program.name, "Membership Training")
        self.assertIsNone(migrated.program.branch_id)
        self.assertEqual(migrated.curriculum_snapshot, {"title": "Historic"})
        self.assertTrue(new_apps.get_model("core", "Session").objects.filter(pk=session.pk, cohort_id=cohort.pk).exists())
        migration = import_module("apps.core.migrations.0015_program_cohort_program")
        migration.assign_membership_program(new_apps, SimpleNamespace(connection=connection))
        self.assertEqual(new_apps.get_model("core", "Program").objects.filter(name="Membership Training", branch__isnull=True).count(), 1)


class SharedCohortMigrationTests(TransactionTestCase):
    def test_existing_shared_assessments_keep_their_branch_and_questions(self):
        previous = [("core", "0016_shared_cohort")]
        current = [("core", "0020_theory_question_label")]
        executor = MigrationExecutor(connection)
        executor.migrate(previous)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(current))
        old_apps = executor.loader.project_state(previous).apps
        branch = old_apps.get_model("core", "Branch").objects.create(name="Existing shared branch")
        program = old_apps.get_model("core", "Program").objects.create(name="Existing shared program")
        cohort = old_apps.get_model("core", "Cohort").objects.create(branch_id=branch.pk, program_id=program.pk, name="Existing shared cohort", is_shared=True, timezone="UTC")
        bank = old_apps.get_model("core", "QuestionBank").objects.create(branch_id=branch.pk)
        question = old_apps.get_model("core", "Question").objects.create(bank_id=bank.pk, prompt="Historical question")
        assessment = old_apps.get_model("core", "Assessment").objects.create(branch_id=branch.pk, cohort_id=cohort.pk, title="Historical exam", duration_seconds=60)
        old_apps.get_model("core", "AssessmentQuestion").objects.create(assessment_id=assessment.pk, question_id=question.pk)
        executor = MigrationExecutor(connection)
        executor.migrate(current)
        new_apps = executor.loader.project_state(current).apps
        self.assertEqual(new_apps.get_model("core", "Cohort").objects.get(pk=cohort.pk).branch_id, branch.pk)
        self.assertEqual(new_apps.get_model("core", "Assessment").objects.get(pk=assessment.pk).branch_id, branch.pk)
        self.assertEqual(new_apps.get_model("core", "QuestionBank").objects.get(pk=bank.pk).branch_id, branch.pk)
        self.assertTrue(new_apps.get_model("core", "AssessmentQuestion").objects.filter(assessment_id=assessment.pk, question_id=question.pk).exists())


class ProgramAPITests(APITestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Training branch")
        self.other_branch = Branch.objects.create(name="Other training branch")
        self.admin = User.objects.create_user(username="program-admin", application_role=User.ApplicationRole.BRANCH_ADMIN, branch=self.branch)
        self.super_admin = User.objects.create_user(username="program-super", application_role=User.ApplicationRole.SUPER_ADMIN)
        self.instructor = User.objects.create_user(username="program-instructor", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.branch)
        self.global_program = Program.objects.create(name="Global Leadership")
        self.other_program = Program.objects.create(name="Other Leadership", branch=self.other_branch)

    def test_branch_admin_can_create_only_own_branch_programs(self):
        self.client.force_login(self.admin)
        response = self.client.post("/api/programs/", {"name": "Workers Training"}, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(response.json()["branch"], self.branch.pk)
        self.assertEqual(self.client.post("/api/programs/", {"name": "Global", "branch": None}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/programs/", {"name": "Other", "branch": self.other_branch.pk}, format="json").status_code, 400)
        ids = {item["id"] for item in self.client.get("/api/programs/").json()}
        self.assertIn(self.global_program.pk, ids)
        self.assertIn(response.json()["id"], ids)
        self.assertNotIn(self.other_program.pk, ids)
        self.assertEqual(self.client.patch(f"/api/programs/{self.other_program.pk}/", {"name": "Changed"}, format="json").status_code, 404)
        self.assertEqual(self.client.patch(f"/api/programs/{self.global_program.pk}/", {"name": "Changed"}, format="json").status_code, 403)

    def test_super_admin_can_manage_global_programs_instructor_cannot(self):
        self.client.force_login(self.super_admin)
        response = self.client.post("/api/programs/", {"name": "Deacons Training", "branch": None}, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertIsNone(response.json()["branch"])
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get("/api/programs/").status_code, 403)
        self.assertEqual(self.client.post("/api/programs/", {"name": "Denied"}, format="json").status_code, 403)

    def test_cohort_program_assignment_respects_scope(self):
        self.client.force_login(self.admin)
        response = self.client.post("/api/cohorts/", {"name": "Global program cohort", "program": self.global_program.pk}, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(response.json()["program"], self.global_program.pk)
        response = self.client.post("/api/cohorts/", {"name": "Forbidden program cohort", "program": self.other_program.pk}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_existing_cohort_program_is_locked_after_draft(self):
        cohort = Cohort.objects.create(name="Historic program cohort", branch=self.branch, program=self.global_program)
        Cohort.objects.filter(pk=cohort.pk).update(status=Cohort.Status.ACTIVE)
        branch_program = Program.objects.create(name="Local training", branch=self.branch)
        self.client.force_login(self.admin)
        response = self.client.patch(f"/api/cohorts/{cohort.pk}/", {"program": branch_program.pk}, format="json")
        self.assertEqual(response.status_code, 400)
        cohort.refresh_from_db()
        self.assertEqual(cohort.program_id, self.global_program.pk)
        cohort.program = branch_program
        with self.assertRaises(DjangoValidationError):
            cohort.save()

    def test_program_names_and_ownership_cannot_be_changed_to_conflicting_values(self):
        self.client.force_login(self.super_admin)
        other = Program.objects.create(name="Other central program")
        duplicate = self.client.post("/api/programs/", {"name": "global leadership", "branch": None}, format="json")
        self.assertEqual(duplicate.status_code, 400)
        moved = self.client.patch(f"/api/programs/{other.pk}/", {"branch": self.branch.pk}, format="json")
        self.assertEqual(moved.status_code, 400)


class WrittenAssessmentAPITests(APITestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Written assessment branch")
        self.instructor = User.objects.create_user(username="written-instructor", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.branch)
        self.student = User.objects.create_user(username="written-student", branch=self.branch)
        self.cohort = Cohort.objects.create(branch=self.branch, name="Written cohort", instructor=self.instructor)
        Enrollment.objects.create(cohort=self.cohort, student=self.student)

    def create_published_written_assessment(self):
        self.client.force_login(self.instructor)
        question = self.client.post("/api/question-bank/questions/", {
            "prompt": "What matters?", "question_type": "WRITTEN",
            "rubric": [{"phrase": "serve others", "weight": "2"}, {"phrase": "faith", "weight": "1"}],
        }, format="json")
        self.assertEqual(question.status_code, 201, question.json())
        assessment = self.client.post("/api/assessments/", {
            "title": "Written assessment", "assessment_type": "QUIZ", "cohort": self.cohort.pk,
            "duration_seconds": 300, "questions": [{"question": question.json()["id"], "points": "9.00"}],
        }, format="json")
        self.assertEqual(assessment.status_code, 201, assessment.json())
        self.assertEqual(self.client.post(f"/api/assessments/{assessment.json()['id']}/publish/").status_code, 200)
        return question.json()["id"], assessment.json()["id"]

    def test_written_answer_is_scored_from_snapshot_and_override_is_audited(self):
        question_id, assessment_id = self.create_published_written_assessment()
        changed = self.client.patch(f"/api/question-bank/questions/{question_id}/", {
            "rubric": [{"phrase": "different", "weight": "1"}],
        }, format="json")
        self.assertEqual(changed.status_code, 200, changed.json())
        self.client.force_login(self.student)
        started = self.client.post(f"/api/student/assessments/{assessment_id}/attempts/")
        self.assertEqual(started.status_code, 201, started.json())
        self.assertEqual(started.json()["question"]["question_type_snapshot"], "WRITTEN")
        self.assertNotIn("rubric", started.json()["question"])
        attempt_id = started.json()["id"]
        submitted = self.client.post(f"/api/student/attempts/{attempt_id}/", {
            "assessment_question": started.json()["question"]["id"], "text_answer": "We SERVE   OTHERS faithfully.", "action": "submit",
        }, format="json")
        self.assertEqual(submitted.status_code, 200, submitted.json())
        self.assertIsNone(submitted.json()["score"])
        self.assertEqual(submitted.json()["answers"][0]["text_answer"], "We SERVE   OTHERS faithfully.")
        self.assertNotIn("rubric_results", submitted.json()["answers"][0])
        self.client.force_login(self.instructor)
        reviewed = self.client.get(f"/api/assessments/{assessment_id}/attempts/").json()[0]
        answer = reviewed["answers"][0]
        self.assertEqual(Decimal(str(reviewed["score"])), Decimal("6.00"))
        self.assertEqual([item["matched"] for item in answer["rubric_results"]], [True, False])
        path = f"/api/assessments/{assessment_id}/attempts/{attempt_id}/answers/{answer['id']}/override/"
        self.assertEqual(self.client.post(path, {"new_points": "10", "reason": "Too high"}, format="json").status_code, 400)
        override = self.client.post(path, {"new_points": "7.50", "reason": "Equivalent wording"}, format="json")
        self.assertEqual(override.status_code, 200, override.json())
        self.assertEqual(Decimal(str(override.json()["attempt_score"])), Decimal("7.50"))
        self.assertEqual(AssessmentAnswerOverride.objects.get().reason, "Equivalent wording")
        audited = self.client.get(f"/api/assessments/{assessment_id}/attempts/").json()[0]["answers"][0]
        self.assertEqual(Decimal(str(audited["automatic_points"])), Decimal("6.00"))
        self.assertEqual(audited["overrides"][0]["reason"], "Equivalent wording")
        self.assertEqual(audited["overrides"][0]["changed_by"], self.instructor.username)
        other_branch = Branch.objects.create(name="Another written branch")
        other_admin = User.objects.create_user(username="written-other-admin", application_role=User.ApplicationRole.BRANCH_ADMIN, branch=other_branch)
        self.client.force_login(other_admin)
        self.assertEqual(self.client.post(path, {"new_points": "9", "reason": "Denied"}, format="json").status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(path, {"new_points": "9", "reason": "Denied"}, format="json").status_code, 403)
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.post(f"/api/assessments/{assessment_id}/release-results/").status_code, 200)
        self.client.force_login(self.student)
        released = self.client.get(f"/api/student/attempts/{attempt_id}/").json()
        self.assertEqual(Decimal(released["score"]), Decimal("7.50"))
        self.client.force_login(self.instructor)
        corrected = self.client.post(path, {"new_points": "8.00", "reason": "Correction after release"}, format="json")
        self.assertEqual(corrected.status_code, 200, corrected.json())
        self.assertEqual(AssessmentAnswerOverride.objects.count(), 2)
        self.client.force_login(self.student)
        self.assertEqual(Decimal(self.client.get(f"/api/student/attempts/{attempt_id}/").json()["score"]), Decimal("8.00"))

    def test_written_rubric_is_required_and_phrases_must_be_unique(self):
        self.client.force_login(self.instructor)
        for rubric in ([], [{"phrase": "FAITH", "weight": "1"}, {"phrase": "faith", "weight": "2"}]):
            response = self.client.post("/api/question-bank/questions/", {
                "prompt": "Explain", "question_type": "WRITTEN", "rubric": rubric,
            }, format="json")
            self.assertEqual(response.status_code, 400)

    def test_theory_question_is_available_in_quizzes_and_examinations(self):
        question_id, _ = self.create_published_written_assessment()
        self.assertEqual(Question.Type.WRITTEN.label, "Theory (written answer)")
        examination = self.client.post("/api/assessments/", {
            "title": "Examination with theory", "assessment_type": "EXAM", "cohort": self.cohort.pk,
            "duration_seconds": 300, "questions": [{"question": question_id}],
        }, format="json")
        self.assertEqual(examination.status_code, 201, examination.json())
        self.assertEqual(self.client.post(f"/api/assessments/{examination.json()['id']}/publish/").status_code, 200)

    def test_saved_written_answer_is_scored_on_timeout(self):
        _, assessment_id = self.create_published_written_assessment()
        self.client.force_login(self.student)
        started = self.client.post(f"/api/student/assessments/{assessment_id}/attempts/").json()
        attempt_id = started["id"]
        saved = self.client.post(f"/api/student/attempts/{attempt_id}/", {"text_answer": "faith", "action": "save"}, format="json")
        self.assertEqual(saved.status_code, 200, saved.json())
        AssessmentAttempt.objects.filter(pk=attempt_id).update(deadline_at=timezone.now() - timedelta(seconds=1))
        response = self.client.get(f"/api/student/attempts/{attempt_id}/")
        self.assertEqual(response.json()["status"], "TIMED_OUT")
        self.assertEqual(AssessmentAttempt.objects.get(pk=attempt_id).score, Decimal("3.00"))

    def test_override_updates_live_results_without_rewriting_finalized_history(self):
        _, assessment_id = self.create_published_written_assessment()
        self.client.force_login(self.student)
        attempt = self.client.post(f"/api/student/assessments/{assessment_id}/attempts/").json()
        self.client.post(f"/api/student/attempts/{attempt['id']}/", {"text_answer": "faith", "action": "submit"}, format="json")
        self.client.force_login(self.instructor)
        answer = self.client.get(f"/api/assessments/{assessment_id}/attempts/").json()[0]["answers"][0]
        admin = User.objects.create_user(username="written-admin", application_role=User.ApplicationRole.BRANCH_ADMIN, branch=self.branch)
        self.client.force_login(admin)
        requirements = self.client.put(f"/api/cohorts/{self.cohort.pk}/graduation-requirements/", {
            "minimum_attendance": 0, "minimum_assessment_score": 0, "required_assessments": [assessment_id],
        }, format="json")
        self.assertEqual(requirements.status_code, 200, requirements.json())
        finalized = self.client.post(f"/api/cohorts/{self.cohort.pk}/results/finalize/")
        self.assertEqual(finalized.status_code, 201, finalized.json())
        previous_average = finalized.json()["report"]["students"][0]["assessment_average"]
        path = f"/api/assessments/{assessment_id}/attempts/{attempt['id']}/answers/{answer['id']}/override/"
        self.assertEqual(self.client.post(path, {"new_points": "9", "reason": "Corrected"}, format="json").status_code, 200)
        live = self.client.get(f"/api/cohorts/{self.cohort.pk}/results/").json()
        history = self.client.get(f"/api/cohorts/{self.cohort.pk}/results/history/").json()
        self.assertEqual(live["students"][0]["assessment_average"], 100.0)
        self.assertEqual(history[0]["report"]["students"][0]["assessment_average"], previous_average)


class AssessmentAPITests(APITestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Assessment branch")
        self.instructor = User.objects.create_user(username="assessment-instructor", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.branch)
        self.student = User.objects.create_user(username="assessment-student", application_role=User.ApplicationRole.STUDENT, branch=self.branch)
        self.cohort = Cohort.objects.create(branch=self.branch, name="Assessment cohort", instructor=self.instructor)
        Enrollment.objects.create(cohort=self.cohort, student=self.student)

    def test_instructor_can_only_read_assigned_cohorts(self):
        other = Cohort.objects.create(branch=self.branch, name="Other cohort")
        self.client.force_login(self.instructor)
        response = self.client.get("/api/cohorts/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()], [self.cohort.pk])
        self.assertEqual(self.client.get(f"/api/cohorts/{other.pk}/").status_code, 404)
        self.assertEqual(self.client.patch(f"/api/cohorts/{self.cohort.pk}/", {"name": "Changed"}).status_code, 403)
        self.assertEqual(self.client.post("/api/cohorts/", {"name": "Created"}).status_code, 403)

    def test_session_login_and_mutation_with_csrf_cookie(self):
        self.instructor.set_password("test-password-123")
        self.instructor.save()
        client = Client(enforce_csrf_checks=True)
        response = client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        token = response.cookies["csrftoken"].value
        response = client.post("/api/accounts/login/", {"username": self.instructor.username, "password": "test-password-123"}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        token = client.cookies["csrftoken"].value
        self.assertEqual(client.post("/api/accounts/logout/", HTTP_X_CSRFTOKEN=token).status_code, 204)

    def test_logout_accepts_matching_browser_origin_and_rejects_other_origins(self):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="testserver:5173")
        client.force_login(self.instructor)
        token = client.get("/api/health/").cookies["csrftoken"].value
        rejected = client.post("/api/accounts/logout/", HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN="http://other.example")
        self.assertEqual(rejected.status_code, 403)
        self.assertTrue(client.get("/api/accounts/me/").json()["id"] == self.instructor.pk)
        accepted = client.post("/api/accounts/logout/", HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN="http://testserver:5173")
        self.assertEqual(accepted.status_code, 204)
        self.assertIn(client.get("/api/accounts/me/").status_code, (401, 403))

    def published_assessment(self, timing_mode=Assessment.TimingMode.WHOLE, count=1):
        bank = QuestionBank.objects.create(branch=self.branch)
        assessment = Assessment.objects.create(
            branch=self.branch, cohort=self.cohort, title="Test assessment", timing_mode=timing_mode,
            duration_seconds=300 if timing_mode == Assessment.TimingMode.WHOLE else None,
        )
        for position in range(count):
            question = Question.objects.create(bank=bank, prompt=f"Question {position}")
            correct = QuestionOption.objects.create(question=question, text="Correct", position=0, is_correct=True)
            other = QuestionOption.objects.create(question=question, text="Other", position=1)
            AssessmentQuestion.objects.create(
                assessment=assessment, question=question, position=position, time_limit_seconds=10,
                prompt_snapshot=question.prompt, question_type_snapshot=question.question_type,
                options_snapshot=[{"id": correct.pk, "text": correct.text}, {"id": other.pk, "text": other.text}],
                correct_option_ids_snapshot=[correct.pk],
            )
        assessment.status = Assessment.Status.PUBLISHED
        assessment.save()
        return assessment

    def test_per_question_timeout_does_not_apply_late_answer_to_next_question(self):
        assessment = self.published_assessment(Assessment.TimingMode.PER_QUESTION, count=2)
        self.client.force_login(self.student)
        response = self.client.post(f"/api/student/assessments/{assessment.pk}/attempts/")
        attempt = AssessmentAttempt.objects.get(pk=response.json()["id"])
        attempt.current_question_deadline_at = timezone.now() - timedelta(seconds=1)
        attempt.save(update_fields=("current_question_deadline_at",))
        option_id = response.json()["question"]["options"][0]["id"]
        response = self.client.post(f"/api/student/attempts/{attempt.pk}/", {"selected_option_ids": [option_id]}, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        self.assertEqual(response.json()["current_question_position"], 1)
        self.assertFalse(AssessmentAnswer.objects.filter(attempt=attempt).exists())
        attempt.refresh_from_db()
        attempt.current_question_deadline_at = timezone.now() - timedelta(seconds=30)
        attempt.save(update_fields=("current_question_deadline_at",))
        response = self.client.get(f"/api/student/attempts/{attempt.pk}/")
        self.assertEqual(response.json()["status"], AssessmentAttempt.Status.TIMED_OUT)
        self.assertEqual(AssessmentAnswer.objects.filter(attempt=attempt).count(), 2)

    def test_enrollment_attempt_limit_and_release_lock(self):
        assessment = self.published_assessment()
        outsider = User.objects.create_user(username="outsider", application_role=User.ApplicationRole.STUDENT, branch=self.branch)
        self.client.force_login(outsider)
        self.assertEqual(self.client.post(f"/api/student/assessments/{assessment.pk}/attempts/").status_code, 400)
        self.client.force_login(self.student)
        started = self.client.post(f"/api/student/assessments/{assessment.pk}/attempts/").json()
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.post(f"/api/assessments/{assessment.pk}/release-results/").status_code, 400)
        self.assertEqual(self.client.get(f"/api/student/attempts/{started['id']}/").status_code, 404)
        self.client.force_login(self.student)
        self.client.post(f"/api/student/attempts/{started['id']}/", {"action": "submit"}, format="json")
        self.assertEqual(self.client.post(f"/api/student/assessments/{assessment.pk}/attempts/").status_code, 400)
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.post(f"/api/assessments/{assessment.pk}/release-results/").status_code, 200)
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(f"/api/student/assessments/{assessment.pk}/attempts/").status_code, 400)

    def test_published_snapshot_is_unchanged_when_question_bank_is_edited(self):
        assessment = self.published_assessment()
        item = AssessmentQuestion.objects.get(assessment=assessment)
        self.client.force_login(self.instructor)
        response = self.client.patch(f"/api/question-bank/questions/{item.question.pk}/", {"prompt": "Changed prompt"}, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        response = self.client.patch(f"/api/assessments/{assessment.pk}/", {"title": "Changed"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.client.force_login(self.student)
        response = self.client.post(f"/api/student/assessments/{assessment.pk}/attempts/")
        self.assertEqual(response.json()["question"]["prompt"], "Question 0")

    def test_isolation_and_new_draft_version(self):
        assessment = self.published_assessment()
        other_branch = Branch.objects.create(name="Other branch")
        other_admin = User.objects.create_user(username="other-admin", application_role=User.ApplicationRole.BRANCH_ADMIN, branch=other_branch)
        other_instructor = User.objects.create_user(username="other-teacher", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.branch)
        self.client.force_login(other_admin)
        self.assertEqual(self.client.get(f"/api/assessments/{assessment.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/question-bank/questions/{AssessmentQuestion.objects.get(assessment=assessment).question.pk}/").status_code, 404)
        self.client.force_login(other_instructor)
        self.assertEqual(self.client.get(f"/api/assessments/{assessment.pk}/").status_code, 404)
        self.client.force_login(self.instructor)
        response = self.client.post(f"/api/assessments/{assessment.pk}/new-version/")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(response.json()["status"], Assessment.Status.DRAFT)
        self.assertEqual(len(response.json()["question_details"]), 1)
        self.assertNotEqual(response.json()["id"], assessment.pk)

    def test_published_assessment_can_be_unpublished_before_attempts(self):
        assessment = self.published_assessment()
        self.client.force_login(self.instructor)

        response = self.client.post(f"/api/assessments/{assessment.pk}/unpublish/")

        self.assertEqual(response.status_code, 200, response.json())
        self.assertEqual(response.json()["status"], Assessment.Status.DRAFT)
        assessment.refresh_from_db()
        self.assertEqual(assessment.status, Assessment.Status.DRAFT)

    def test_published_assessment_cannot_be_unpublished_after_attempt_starts(self):
        assessment = self.published_assessment()
        self.client.force_login(self.student)
        attempt = self.client.post(f"/api/student/assessments/{assessment.pk}/attempts/")
        self.assertEqual(attempt.status_code, 201, attempt.json())

        self.client.force_login(self.instructor)
        response = self.client.post(f"/api/assessments/{assessment.pk}/unpublish/")

        self.assertEqual(response.status_code, 400, response.json())
        assessment.refresh_from_db()
        self.assertEqual(assessment.status, Assessment.Status.PUBLISHED)

    def test_deadline_and_author_review_score(self):
        assessment = self.published_assessment()
        self.client.force_login(self.student)
        response = self.client.post(f"/api/student/assessments/{assessment.pk}/attempts/")
        attempt = response.json()
        self.client.post(f"/api/student/attempts/{attempt['id']}/", {
            "selected_option_ids": [attempt["question"]["options"][0]["id"]],
        }, format="json")
        self.client.force_login(self.instructor)
        review = self.client.get(f"/api/assessments/{assessment.pk}/attempts/")
        self.assertEqual(review.json()[0]["score"], 1)
        self.assertEqual(review.json()[0]["answers"][0]["is_correct"], True)
        Assessment.objects.filter(pk=assessment.pk).update(deadline_at=timezone.now() - timedelta(seconds=1), attempt_limit=2)
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(f"/api/student/assessments/{assessment.pk}/attempts/").status_code, 400)

    def test_answer_cannot_reference_another_assessments_question(self):
        assessment = self.published_assessment()
        question = AssessmentQuestion.objects.get(assessment=assessment)
        other = Assessment.objects.create(branch=self.branch, cohort=self.cohort, title="Other", duration_seconds=60)
        other_question = AssessmentQuestion.objects.create(assessment=other, question=question.question)
        attempt = AssessmentAttempt.objects.create(assessment=assessment, student=self.student, attempt_number=1)
        with self.assertRaises(DjangoValidationError):
            AssessmentAnswer.objects.create(attempt=attempt, assessment_question=other_question)

    def test_author_publish_attempt_and_release(self):
        self.client.force_login(self.instructor)
        question_response = self.client.post("/api/question-bank/questions/", {
            "prompt": "Select both correct answers",
            "question_type": "MULTIPLE",
            "options": [
                {"text": "First", "is_correct": True},
                {"text": "Second", "is_correct": True},
                {"text": "Third", "is_correct": False},
            ],
        }, format="json")
        self.assertEqual(question_response.status_code, 201, question_response.json())
        question = question_response.json()
        response = self.client.post("/api/assessments/", {
            "title": "Quiz", "cohort": self.cohort.pk, "duration_seconds": 300,
            "questions": [{"question": question["id"]}],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        assessment_id = response.json()["id"]
        response = self.client.post(f"/api/assessments/{assessment_id}/publish/")
        self.assertEqual(response.status_code, 200, response.json())

        self.client.force_login(self.student)
        response = self.client.post(f"/api/student/assessments/{assessment_id}/attempts/")
        self.assertEqual(response.status_code, 201, response.json())
        attempt = response.json()
        self.assertNotIn("correct_option_ids", attempt["question"])
        response = self.client.post(f"/api/student/attempts/{attempt['id']}/", {
            "selected_option_ids": [question["options"][0]["id"]],
        }, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        self.assertIsNone(response.json()["score"])
        self.assertIsNone(response.json()["answers"][0]["correct_option_ids"])
        self.assertEqual(AssessmentAttempt.objects.get(pk=attempt["id"]).score, 0)

        self.client.force_login(self.instructor)
        response = self.client.post(f"/api/assessments/{assessment_id}/release-results/")
        self.assertEqual(response.status_code, 200, response.json())
        self.client.force_login(self.student)
        response = self.client.get(f"/api/student/attempts/{attempt['id']}/")
        self.assertEqual(response.json()["score"], "0.00")
        self.assertEqual(Assessment.objects.get(pk=assessment_id).status, Assessment.Status.PUBLISHED)

    def test_theory_is_not_a_new_assessment_type(self):
        self.client.force_login(self.instructor)

        response = self.client.post("/api/assessments/", {
            "title": "Written reflection",
            "cohort": self.cohort.pk,
            "assessment_type": "THEORY",
            "duration_seconds": 600,
        }, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("assessment_type", response.json())

    def test_legacy_theory_assessment_remains_readable_and_new_version_requires_type(self):
        assessment = self.published_assessment()
        Assessment.objects.filter(pk=assessment.pk).update(assessment_type="THEORY")
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(f"/api/assessments/{assessment.pk}/").json()["assessment_type"], "THEORY")
        path = f"/api/assessments/{assessment.pk}/new-version/"
        self.assertEqual(self.client.post(path, {}, format="json").status_code, 400)
        response = self.client.post(path, {"assessment_type": "EXAM"}, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(response.json()["assessment_type"], "EXAM")
        self.assertEqual(len(response.json()["question_details"]), 1)
        assessment.refresh_from_db()
        self.assertEqual(assessment.assessment_type, "THEORY")

    def test_legacy_draft_needs_a_current_type_before_publication(self):
        assessment = self.published_assessment()
        Assessment.objects.filter(pk=assessment.pk).update(assessment_type="THEORY", status="DRAFT", published_at=None)
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.post(f"/api/assessments/{assessment.pk}/publish/").status_code, 400)
        changed = self.client.patch(f"/api/assessments/{assessment.pk}/", {"assessment_type": "QUIZ"}, format="json")
        self.assertEqual(changed.status_code, 200, changed.json())
        self.assertEqual(self.client.post(f"/api/assessments/{assessment.pk}/publish/").status_code, 200)


class CertificateAPITests(APITestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Certificate branch")
        self.admin = User.objects.create_user(
            username="certificate-admin",
            application_role=User.ApplicationRole.BRANCH_ADMIN,
            branch=self.branch,
        )
        self.student = User.objects.create_user(
            username="certificate-student",
            first_name="Amina",
            last_name="Mensah",
            application_role=User.ApplicationRole.STUDENT,
            branch=self.branch,
        )
        self.instructor = User.objects.create_user(
            username="certificate-instructor",
            application_role=User.ApplicationRole.INSTRUCTOR,
            branch=self.branch,
        )
        self.cohort = Cohort.objects.create(
            branch=self.branch,
            name="Certificate cohort",
            instructor=self.instructor,
        )
        Enrollment.objects.create(cohort=self.cohort, student=self.student)
        session = Session.objects.create(
            cohort=self.cohort,
            title="Completed class",
            date=timezone.localdate(),
            start_time=time(10),
            end_time=time(11),
            status=Session.Status.COMPLETED,
        )
        Attendance.objects.create(
            session=session,
            student=self.student,
            status=Attendance.Status.PRESENT,
        )

        bank = QuestionBank.objects.create(branch=self.branch)
        question = Question.objects.create(bank=bank, prompt="Certificate result question")
        self.assessment = Assessment.objects.create(
            branch=self.branch,
            cohort=self.cohort,
            title="Required quiz",
            duration_seconds=300,
        )
        AssessmentQuestion.objects.create(assessment=self.assessment, question=question)
        self.assessment.status = Assessment.Status.PUBLISHED
        self.assessment.save()
        AssessmentAttempt.objects.create(
            assessment=self.assessment,
            student=self.student,
            attempt_number=1,
            status=AssessmentAttempt.Status.SUBMITTED,
            score=90,
            max_score=100,
        )
        requirements = GraduationRequirements.objects.create(
            cohort=self.cohort,
            minimum_attendance=80,
            minimum_assessment_score=70,
        )
        requirements.required_assessments.add(self.assessment)
        self.client.force_login(self.admin)

    def certificate_path(self):
        return f"/api/cohorts/{self.cohort.pk}/certificates/"

    def upload(self, student_id=None, content=b"%PDF-1.4\n%%EOF\n"):
        return self.client.post(self.certificate_path(), {
            "student": student_id or self.student.pk,
            "file": SimpleUploadedFile("certificate.pdf", content, content_type="application/pdf"),
        }, format="multipart")

    def test_instructor_can_upload_for_enrolled_student_without_requirements(self):
        GraduationRequirements.objects.filter(cohort=self.cohort).delete()
        self.client.force_login(self.instructor)
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.json())
        certificate = Certificate.objects.get(cohort=self.cohort, student=self.student)
        self.assertEqual(certificate.student_name, "Amina Mensah")
        self.assertTrue(response.json()["has_uploaded_pdf"])
        self.assertIsNone(response.json()["verification_url"])
        self.assertEqual(self.client.get(self.certificate_path()).status_code, 200)
        self.assertEqual(self.upload().status_code, 400)
        with self.assertRaises(DjangoValidationError):
            certificate.delete()

    def test_uploaded_pdf_download_is_scoped(self):
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.json())
        certificate = Certificate.objects.get(pk=response.json()["id"])
        self.client.force_login(self.student)
        self.assertEqual(len(self.client.get("/api/student/certificates/").json()), 1)
        download = self.client.get(f"/api/certificates/{certificate.pk}/download/")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download["Content-Type"], "application/pdf")
        self.assertEqual(b"".join(getattr(download, "streaming_content")), b"%PDF-1.4\n%%EOF\n")
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(f"/api/certificates/{certificate.pk}/download/").status_code, 200)
        outsider = User.objects.create_user(username="certificate-outsider", application_role=User.ApplicationRole.STUDENT, branch=self.branch)
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(f"/api/certificates/{certificate.pk}/download/").status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(f"/api/certificates/verify/{certificate.verification_code}/").status_code, 404)

    def test_upload_rejects_invalid_file_unenrolled_student_and_other_roles(self):
        self.assertEqual(self.upload(content=b"not a PDF").status_code, 400)
        self.assertEqual(self.upload(content=b"%PDF-" + b"x" * (10 * 1024 * 1024)).status_code, 400)
        outsider = User.objects.create_user(username="unenrolled", application_role=User.ApplicationRole.STUDENT, branch=self.branch)
        self.assertEqual(self.upload(student_id=outsider.pk).status_code, 400)
        self.client.force_login(self.student)
        self.assertEqual(self.upload().status_code, 403)
        other_instructor = User.objects.create_user(username="other-instructor", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.branch)
        self.client.force_login(other_instructor)
        self.assertEqual(self.upload().status_code, 404)

    def test_legacy_generated_certificates_remain_downloadable_and_verifiable(self):
        certificate = Certificate.objects.create(
            cohort=self.cohort, student=self.student, student_name="Amina Mensah", cohort_name=self.cohort.name,
            branch_name=self.branch.name, attendance_percentage=90, assessment_average=90,
            minimum_attendance=80, minimum_assessment_score=70, issued_by=self.admin,
        )
        self.client.force_login(self.student)
        response = self.client.get(f"/api/certificates/{certificate.pk}/download/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(b"".join(getattr(response, "streaming_content")).startswith(b"%PDF-"))
        self.client.logout()
        self.assertEqual(self.client.get(f"/api/certificates/verify/{certificate.verification_code}/").status_code, 200)


class GraduationResultsAPITests(APITestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Results branch")
        self.admin = User.objects.create_user(username="results-admin", application_role=User.ApplicationRole.BRANCH_ADMIN, branch=self.branch)
        self.instructor = User.objects.create_user(username="results-instructor", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.branch)
        self.student = User.objects.create_user(username="results-student", application_role=User.ApplicationRole.STUDENT, branch=self.branch)
        self.cohort = Cohort.objects.create(branch=self.branch, name="Results cohort", instructor=self.instructor)
        Enrollment.objects.create(cohort=self.cohort, student=self.student)
        bank = QuestionBank.objects.create(branch=self.branch)
        question = Question.objects.create(bank=bank, prompt="Results question")
        self.assessment = Assessment.objects.create(branch=self.branch, cohort=self.cohort, title="Test assessment", duration_seconds=300)
        AssessmentQuestion.objects.create(assessment=self.assessment, question=question)
        self.assessment.status = Assessment.Status.PUBLISHED
        self.assessment.save()
        self.session = Session.objects.create(
            cohort=self.cohort, title="Class", date=timezone.localdate(),
            start_time=time(10), end_time=time(11), status=Session.Status.COMPLETED,
        )
        Attendance.objects.create(session=self.session, student=self.student, status=Attendance.Status.PRESENT)
        self.client.force_login(self.admin)

    def configure(self):
        return self.client.put(f"/api/cohorts/{self.cohort.pk}/graduation-requirements/", {
            "minimum_attendance": "80.00", "minimum_assessment_score": "70.00",
            "required_assessments": [self.assessment.pk],
        }, format="json")

    def test_latest_score_and_finalized_history(self):
        self.assertEqual(self.configure().status_code, 200)
        AssessmentAttempt.objects.create(assessment=self.assessment, student=self.student, attempt_number=1,
                                         status=AssessmentAttempt.Status.SUBMITTED, score=90, max_score=100)
        latest = AssessmentAttempt.objects.create(assessment=self.assessment, student=self.student, attempt_number=2,
                                                  status=AssessmentAttempt.Status.SUBMITTED, score=60, max_score=100)
        report_path = f"/api/cohorts/{self.cohort.pk}/results/"
        response = self.client.get(report_path)
        self.assertEqual(response.status_code, 200, response.json())
        row = response.json()["students"][0]
        self.assertEqual(row["assessment_average"], 60.0)
        self.assertEqual(row["attendance_percentage"], 100.0)
        self.assertEqual(row["eligibility"], "INELIGIBLE")
        frozen = self.client.post(f"{report_path}finalize/")
        self.assertEqual(frozen.status_code, 201, frozen.json())
        latest.score = Decimal("95")
        latest.save()
        self.assertEqual(self.client.get(report_path).json()["students"][0]["eligibility"], "ELIGIBLE")
        history = self.client.get(f"{report_path}history/")
        self.assertEqual(history.json()[0]["report"]["students"][0]["assessment_average"], 60.0)
        self.assertEqual(self.client.post(f"{report_path}finalize/").status_code, 201)
        self.assertEqual(len(self.client.get(f"{report_path}history/").json()), 2)

    def test_missing_data_and_authorization(self):
        self.assertEqual(self.configure().status_code, 200)
        path = f"/api/cohorts/{self.cohort.pk}/results/"
        self.assertEqual(self.client.get(path).json()["students"][0]["eligibility"], "INCOMPLETE")
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.configure().status_code, 403)
        self.assertEqual(self.client.post(f"{path}finalize/").status_code, 403)
        other_branch = Branch.objects.create(name="Other results branch")
        other_admin = User.objects.create_user(username="other-results-admin", application_role=User.ApplicationRole.BRANCH_ADMIN, branch=other_branch)
        self.client.force_login(other_admin)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(path).status_code, 403)

    def test_requirements_reject_other_cohort_assessments_and_invalid_thresholds(self):
        other = Cohort.objects.create(branch=self.branch, name="Other cohort")
        other_assessment = Assessment.objects.create(branch=self.branch, cohort=other, title="Other", duration_seconds=60)
        response = self.client.put(f"/api/cohorts/{self.cohort.pk}/graduation-requirements/", {
            "minimum_attendance": 101, "minimum_assessment_score": 70, "required_assessments": [other_assessment.pk],
        }, format="json")
        self.assertEqual(response.status_code, 400)
        response = self.client.put(f"/api/cohorts/{self.cohort.pk}/graduation-requirements/", {
            "minimum_attendance": 80, "minimum_assessment_score": 70, "required_assessments": [other_assessment.pk],
        }, format="json")
        self.assertEqual(response.status_code, 400)

    def test_student_summary_excludes_excused_and_requires_attendance(self):
        self.assertEqual(self.configure().status_code, 200)
        AssessmentAttempt.objects.create(assessment=self.assessment, student=self.student, attempt_number=1,
                                         status=AssessmentAttempt.Status.SUBMITTED, score=75, max_score=100)
        excused = Session.objects.create(
            cohort=self.cohort, title="Excused", date=timezone.localdate(),
            start_time=time(12), end_time=time(13), status=Session.Status.COMPLETED,
        )
        Attendance.objects.create(session=excused, student=self.student, status=Attendance.Status.EXCUSED)
        path = f"/api/cohorts/{self.cohort.pk}/results/students/{self.student.pk}/"
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["student"]["attendance_percentage"], 100.0)
        self.assertEqual(response.json()["student"]["eligibility"], "ELIGIBLE")
        Attendance.objects.filter(session=self.session).update(status=Attendance.Status.EXCUSED)
        response = self.client.get(path)
        self.assertIsNone(response.json()["student"]["attendance_percentage"])
        self.assertEqual(response.json()["student"]["eligibility"], "INCOMPLETE")

    def test_equal_assessment_weight_and_published_assessment_scope(self):
        other = Cohort.objects.create(branch=self.branch, name="Another cohort")
        question = AssessmentQuestion.objects.get(assessment=self.assessment).question
        other_assessment = Assessment.objects.create(branch=self.branch, cohort=other, title="Other published", duration_seconds=60)
        AssessmentQuestion.objects.create(assessment=other_assessment, question=question)
        other_assessment.status = Assessment.Status.PUBLISHED
        other_assessment.save()
        path = f"/api/cohorts/{self.cohort.pk}/graduation-requirements/"
        response = self.client.put(path, {
            "minimum_attendance": 100, "minimum_assessment_score": 75, "required_assessments": [other_assessment.pk],
        }, format="json")
        self.assertEqual(response.status_code, 400)
        second = Assessment.objects.create(branch=self.branch, cohort=self.cohort, title="Second", duration_seconds=60)
        AssessmentQuestion.objects.create(assessment=second, question=question)
        second.status = Assessment.Status.PUBLISHED
        second.save()
        response = self.client.put(path, {
            "minimum_attendance": 100, "minimum_assessment_score": 75, "required_assessments": [self.assessment.pk, second.pk],
        }, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        AssessmentAttempt.objects.create(assessment=self.assessment, student=self.student, attempt_number=1,
                                         status=AssessmentAttempt.Status.SUBMITTED, score=1, max_score=2)
        AssessmentAttempt.objects.create(assessment=second, student=self.student, attempt_number=1,
                                         status=AssessmentAttempt.Status.TIMED_OUT, score=10, max_score=10)
        row = self.client.get(f"/api/cohorts/{self.cohort.pk}/results/").json()["students"][0]
        self.assertEqual(row["assessment_average"], 75.0)
        self.assertEqual(row["eligibility"], "ELIGIBLE")

    def test_curriculum_change_invalidates_topic_requirement(self):
        curriculum = Curriculum.objects.create(branch=self.branch, name="Results curriculum")
        version = CurriculumVersion.objects.create(curriculum=curriculum, version_number=1)
        topic = CurriculumTopic.objects.create(version=version, title="Topic")
        version.status = CurriculumVersion.Status.PUBLISHED
        version.save()
        self.cohort.curriculum_version = version
        self.cohort.save()
        question = AssessmentQuestion.objects.get(assessment=self.assessment).question
        topic_assessment = Assessment.objects.create(branch=self.branch, curriculum_topic=topic, title="Topic quiz", duration_seconds=60)
        AssessmentQuestion.objects.create(assessment=topic_assessment, question=question)
        topic_assessment.status = Assessment.Status.PUBLISHED
        topic_assessment.save()
        response = self.client.put(f"/api/cohorts/{self.cohort.pk}/graduation-requirements/", {
            "minimum_attendance": 80, "minimum_assessment_score": 70, "required_assessments": [topic_assessment.pk],
        }, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        AssessmentAttempt.objects.create(assessment=topic_assessment, student=self.student, attempt_number=1,
                                         status=AssessmentAttempt.Status.SUBMITTED, score=100, max_score=100)
        self.cohort.curriculum_version = None
        self.cohort.save()
        row = self.client.get(f"/api/cohorts/{self.cohort.pk}/results/").json()["students"][0]
        self.assertEqual(row["eligibility"], "INCOMPLETE")
        self.assertIsNone(row["assessments"][0]["score_percentage"])


class BranchModelTests(TestCase):
    def test_branch_is_active_by_default(self):
        branch = Branch.objects.create(name="Central")

        self.assertTrue(branch.is_active)

    def test_branch_string_representation_is_name(self):
        branch = Branch(name="North")

        self.assertEqual(str(branch), "North")

    def test_branch_names_must_be_unique(self):
        Branch.objects.create(name="Central")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Branch.objects.create(name="Central")

    def test_branches_are_ordered_by_name(self):
        Branch.objects.create(name="West")
        Branch.objects.create(name="Central")

        self.assertEqual(
            list(Branch.objects.values_list("name", flat=True)),
            ["Central", "West"],
        )


class SharedCohortAPITests(APITestCase):
    def setUp(self):
        self.host = Branch.objects.create(name="Shared host", timezone="Africa/Accra")
        self.other = Branch.objects.create(name="Shared participant")
        self.outside = Branch.objects.create(name="Outside branch")
        self.program = Program.objects.create(name="Global course")
        self.local_program = Program.objects.create(name="Local course", branch=self.host)
        self.super_admin = User.objects.create_user(username="shared-super", application_role=User.ApplicationRole.SUPER_ADMIN)
        self.host_admin = User.objects.create_user(username="shared-host-admin", application_role=User.ApplicationRole.BRANCH_ADMIN, branch=self.host)
        self.instructor = User.objects.create_user(username="shared-teacher", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.host)
        self.host_student = User.objects.create_user(username="shared-host-student", branch=self.host)
        self.other_student = User.objects.create_user(username="shared-other-student", branch=self.other)
        self.outside_student = User.objects.create_user(username="shared-outside-student", branch=self.outside)
        self.payload = {
            "name": "Shared cohort", "program": self.program.pk,
            "is_shared": True, "participating_branches": [self.host.pk, self.other.pk],
            "timezone": "America/New_York", "instructor": self.instructor.pk,
        }

    def test_create_and_enroll_only_selected_branches(self):
        self.client.force_login(self.super_admin)
        response = self.client.post("/api/cohorts/", self.payload, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertTrue(response.json()["is_shared"])
        self.assertEqual(set(response.json()["participating_branches"]), {self.host.pk, self.other.pk})
        cohort_id = response.json()["id"]
        for student in (self.host_student, self.other_student):
            self.assertEqual(self.client.post(f"/api/cohorts/{cohort_id}/enrollments/", {"student": student.pk}, format="json").status_code, 201)
        self.assertEqual(self.client.post(f"/api/cohorts/{cohort_id}/enrollments/", {"student": self.outside_student.pk}, format="json").status_code, 400)
        self.assertIn(cohort_id, [item["id"] for item in self.client.get(f"/api/cohorts/?branch={self.other.pk}").json()])
        with self.assertRaises(DjangoValidationError):
            Enrollment.objects.create(cohort_id=cohort_id, student=self.outside_student)
        cohort = Cohort.objects.get(pk=cohort_id)
        assessment = Assessment.objects.create(cohort=cohort, title="Shared assessment", duration_seconds=60)
        certificate = Certificate.objects.create(cohort=cohort, student=self.other_student, student_name="Learner", cohort_name=cohort.name, branch_name=self.other.name, pdf_data=b"%PDF-test", issued_by=self.super_admin)
        self.client.force_login(self.host_admin)
        self.assertEqual(self.client.get(f"/api/cohorts/{cohort_id}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/assessments/{assessment.pk}/").status_code, 404)
        self.assertNotIn(assessment.pk, [item["id"] for item in self.client.get("/api/assessments/").json()])
        self.assertEqual(self.client.get(f"/api/certificates/{certificate.pk}/download/").status_code, 403)
        self.assertEqual(self.client.post("/api/assessments/", {"cohort": cohort_id, "title": "Denied", "duration_seconds": 60}, format="json").status_code, 400)
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(f"/api/cohorts/{cohort_id}/").status_code, 200)

    def test_only_super_admin_can_create_shared_and_selection_is_fixed(self):
        self.client.force_login(self.host_admin)
        self.assertEqual(self.client.post("/api/cohorts/", self.payload, format="json").status_code, 400)
        self.client.force_login(self.super_admin)
        for changes in (
            {"program": self.local_program.pk},
            {"participating_branches": [self.host.pk]},
            {"branch": self.host.pk},
            {"timezone": "not/a-timezone"},
        ):
            response = self.client.post("/api/cohorts/", {**self.payload, **changes}, format="json")
            self.assertEqual(response.status_code, 400, response.json())
        response = self.client.post("/api/cohorts/", self.payload, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        cohort_id = response.json()["id"]
        self.assertEqual(self.client.patch(f"/api/cohorts/{cohort_id}/", {"participating_branches": [self.host.pk, self.outside.pk]}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(f"/api/cohorts/{cohort_id}/", {"timezone": "UTC"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(f"/api/cohorts/{cohort_id}/", {"is_shared": False}, format="json").status_code, 400)

    def test_shared_session_uses_cohort_timezone(self):
        self.client.force_login(self.super_admin)
        created = self.client.post("/api/cohorts/", self.payload, format="json")
        self.assertEqual(created.status_code, 201, created.json())
        cohort_id = created.json()["id"]
        self.assertEqual(self.client.post(f"/api/cohorts/{cohort_id}/enrollments/", {"student": self.other_student.pk}, format="json").status_code, 201)
        response = self.client.post(f"/api/cohorts/{cohort_id}/sessions/", {
            "title": "Shared session", "date": "2026-01-02", "start_time": "18:00", "end_time": "19:00",
        }, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(response.json()["timezone"], "America/New_York")
        self.client.force_login(self.other_student)
        with patch("apps.core.views.timezone.now", return_value=timezone.make_aware(datetime(2026, 1, 2, 20, 0))):
            response = self.client.get("/api/student/sessions/")
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["timezone"], "America/New_York")
        with patch("apps.core.management.commands.send_session_reminders.timezone.now", return_value=timezone.make_aware(datetime(2026, 1, 2, 20, 0))):
            call_command("send_session_reminders", stdout=StringIO())
        reminder = Notification.objects.get(recipient=self.other_student, session_id=response.json()[0]["id"])
        self.assertIn("America/New_York", reminder.message)

    def test_shared_assessment_uses_isolated_cohort_question_bank(self):
        self.client.force_login(self.super_admin)
        response = self.client.post("/api/cohorts/", self.payload, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        cohort_id = response.json()["id"]
        self.assertIsNone(response.json()["branch"])
        self.assertEqual(self.client.post(f"/api/cohorts/{cohort_id}/enrollments/", {"student": self.other_student.pk}, format="json").status_code, 201)
        self.client.force_login(self.instructor)
        question = self.client.post(f"/api/question-bank/questions/?cohort={cohort_id}", {
            "prompt": "Shared question", "question_type": "SINGLE",
            "options": [{"text": "Yes", "is_correct": True}, {"text": "No", "is_correct": False}],
        }, format="json")
        self.assertEqual(question.status_code, 201, question.json())
        self.assertEqual(question.json()["cohort"], cohort_id)
        self.assertIsNone(question.json()["branch"])
        assessment = self.client.post("/api/assessments/", {
            "title": "Shared quiz", "cohort": cohort_id, "duration_seconds": 300,
            "questions": [{"question": question.json()["id"]}],
        }, format="json")
        self.assertEqual(assessment.status_code, 201, assessment.json())
        self.assertIsNone(assessment.json()["branch"])
        self.assertEqual(self.client.post(f"/api/assessments/{assessment.json()['id']}/publish/").status_code, 200)
        self.client.force_login(self.super_admin)
        requirements = self.client.put(f"/api/cohorts/{cohort_id}/graduation-requirements/", {
            "minimum_attendance": 0, "minimum_assessment_score": 0, "required_assessments": [assessment.json()["id"]],
        }, format="json")
        self.assertEqual(requirements.status_code, 200, requirements.json())
        report = self.client.get(f"/api/cohorts/{cohort_id}/results/")
        self.assertEqual(report.status_code, 200, report.json())
        self.assertEqual(report.json()["cohort"]["branch"], "Organization-wide")
        finalized = self.client.post(f"/api/cohorts/{cohort_id}/results/finalize/")
        self.assertEqual(finalized.status_code, 201, finalized.json())
        certificate = self.client.post(f"/api/cohorts/{cohort_id}/certificates/", {
            "student": self.other_student.pk,
            "file": SimpleUploadedFile("certificate.pdf", b"%PDF-1.4\n%%EOF\n", content_type="application/pdf"),
        }, format="multipart")
        self.assertEqual(certificate.status_code, 201, certificate.json())
        self.assertEqual(certificate.json()["branch_name"], self.other.name)
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.post(f"/api/student/assessments/{assessment.json()['id']}/attempts/").status_code, 201)
        self.client.force_login(self.host_admin)
        self.assertEqual(self.client.get(f"/api/question-bank/questions/?cohort={cohort_id}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/question-bank/questions/{question.json()['id']}/").status_code, 404)

    def test_instructor_from_any_participating_branch_can_be_assigned(self):
        instructor = User.objects.create_user(username="shared-other-teacher", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.other)
        outsider = User.objects.create_user(username="shared-outside-teacher", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.outside)
        self.client.force_login(self.super_admin)
        denied = self.client.post("/api/cohorts/", {**self.payload, "instructor": outsider.pk}, format="json")
        self.assertEqual(denied.status_code, 400)
        created = self.client.post("/api/cohorts/", {**self.payload, "instructor": instructor.pk}, format="json")
        self.assertEqual(created.status_code, 201, created.json())
        self.assertIsNone(created.json()["branch"])
        self.client.force_login(instructor)
        self.assertEqual(self.client.get(f"/api/cohorts/{created.json()['id']}/").status_code, 200)

    def test_shared_question_banks_are_isolated_between_cohorts(self):
        instructor = User.objects.create_user(username="shared-other-teacher", application_role=User.ApplicationRole.INSTRUCTOR, branch=self.other)
        self.client.force_login(self.super_admin)
        first = self.client.post("/api/cohorts/", self.payload, format="json").json()
        second = self.client.post("/api/cohorts/", {**self.payload, "name": "Another shared cohort", "instructor": instructor.pk}, format="json").json()
        self.client.force_login(instructor)
        question = self.client.post(f"/api/question-bank/questions/?cohort={second['id']}", {
            "prompt": "Private question", "question_type": "SINGLE",
            "options": [{"text": "Yes", "is_correct": True}, {"text": "No", "is_correct": False}],
        }, format="json")
        self.assertEqual(question.status_code, 201, question.json())
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(f"/api/question-bank/questions/?cohort={second['id']}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/question-bank/questions/{question.json()['id']}/").status_code, 404)
        denied = self.client.post("/api/assessments/", {
            "title": "Wrong cohort", "cohort": first["id"], "duration_seconds": 300,
            "questions": [{"question": question.json()["id"]}],
        }, format="json")
        self.assertEqual(denied.status_code, 400)


class CohortAPITests(APITestCase):
    def setUp(self):
        self.central = Branch.objects.create(name="Central")
        self.north = Branch.objects.create(name="North")
        self.branch_admin = User.objects.create_user(
            username="central-admin",
            password="SecurePass123!",
            application_role=User.ApplicationRole.BRANCH_ADMIN,
            branch=self.central,
        )
        self.north_admin = User.objects.create_user(
            username="north-admin",
            password="SecurePass123!",
            application_role=User.ApplicationRole.BRANCH_ADMIN,
            branch=self.north,
        )
        self.super_admin = User.objects.create_user(
            username="super-admin",
            password="SecurePass123!",
            application_role=User.ApplicationRole.SUPER_ADMIN,
        )
        self.instructor = User.objects.create_user(
            username="central-instructor",
            password="SecurePass123!",
            application_role=User.ApplicationRole.INSTRUCTOR,
            branch=self.central,
        )
        self.north_instructor = User.objects.create_user(
            username="north-instructor",
            password="SecurePass123!",
            application_role=User.ApplicationRole.INSTRUCTOR,
            branch=self.north,
        )
        self.student = User.objects.create_user(
            username="central-student",
            password="SecurePass123!",
            application_role=User.ApplicationRole.STUDENT,
            branch=self.central,
        )
        self.north_student = User.objects.create_user(
            username="north-student",
            password="SecurePass123!",
            application_role=User.ApplicationRole.STUDENT,
            branch=self.north,
        )

    def create_cohort(self, **overrides):
        values = {
            "branch": self.central,
            "name": "July Membership Class",
            "description": "A cohort for the July membership class.",
            "start_date": "2026-07-01",
            "end_date": "2026-07-31",
            "instructor": self.instructor,
        }
        values.update(overrides)
        return Cohort.objects.create(**values)

    def create_published_curriculum_version(self):
        curriculum = Curriculum.objects.create(
            branch=self.central,
            name="Central Foundations",
        )
        version = CurriculumVersion.objects.create(
            curriculum=curriculum,
            version_number=1,
        )
        CurriculumTopic.objects.create(version=version, title="Introduction")
        version.status = CurriculumVersion.Status.PUBLISHED
        version.save()
        return version

    def test_branch_admin_creates_cohort_in_assigned_branch(self):
        self.client.force_login(self.branch_admin)

        response = self.client.post(
            "/api/cohorts/",
            {
                "name": "July Membership Class",
                "description": "A cohort for the July membership class.",
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "instructor": self.instructor.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["branch"], self.central.pk)
        self.assertEqual(response.json()["status"], Cohort.Status.DRAFT)

    def test_branch_admin_can_save_incomplete_draft(self):
        self.client.force_login(self.branch_admin)

        response = self.client.post("/api/cohorts/", {}, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["name"], "")
        self.assertEqual(response.json()["status"], Cohort.Status.DRAFT)

    def test_branch_admin_cannot_create_cohort_for_another_branch(self):
        self.client.force_login(self.branch_admin)

        response = self.client.post(
            "/api/cohorts/",
            {
                "branch": self.north.pk,
                "name": "North Membership Class",
                "description": "A cohort in another branch.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Cohort.objects.exists())

    def test_branch_admin_lists_and_filters_only_own_cohorts(self):
        central_cohort = self.create_cohort()
        north_cohort = self.create_cohort(
            branch=self.north,
            name="North Membership Class",
            instructor=self.north_instructor,
        )
        self.client.force_login(self.branch_admin)

        response = self.client.get("/api/cohorts/?status=DRAFT&search=July")

        self.assertEqual(response.status_code, 200)
        ids = {cohort["id"] for cohort in response.json()}
        self.assertEqual(ids, {central_cohort.pk})
        self.assertNotIn(north_cohort.pk, ids)

    def test_invalid_cohort_filter_returns_bad_request(self):
        self.client.force_login(self.branch_admin)

        response = self.client.get("/api/cohorts/?start_date_after=not-a-date")

        self.assertEqual(response.status_code, 400)

    def test_branch_admin_cannot_read_other_branch_cohort_detail(self):
        cohort = self.create_cohort(
            branch=self.north,
            name="North Membership Class",
            instructor=self.north_instructor,
        )
        self.client.force_login(self.branch_admin)

        response = self.client.get(f"/api/cohorts/{cohort.pk}/")

        self.assertEqual(response.status_code, 404)

    def test_shared_cohort_is_not_visible_to_branch_admins(self):
        program = Program.objects.create(name="Shared training")
        cohort = self.create_cohort(program=program, is_shared=True, timezone="UTC")
        cohort.participating_branches.add(self.central, self.north)
        for admin in (self.branch_admin, self.north_admin):
            self.client.force_login(admin)
            self.assertEqual(self.client.get(f"/api/cohorts/{cohort.pk}/").status_code, 404)
            self.assertNotIn(cohort.pk, [item["id"] for item in self.client.get("/api/cohorts/").json()])
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(f"/api/cohorts/{cohort.pk}/").status_code, 200)
        self.client.force_login(self.super_admin)
        self.assertEqual(self.client.get(f"/api/cohorts/{cohort.pk}/").status_code, 200)

    def test_shared_cohort_requires_global_program_and_timezone(self):
        local_program = Program.objects.create(name="Branch training", branch=self.central)
        with self.assertRaises(DjangoValidationError):
            self.create_cohort(program=local_program, is_shared=True, timezone="UTC")
        global_program = Program.objects.create(name="Global training")
        with self.assertRaises(DjangoValidationError):
            self.create_cohort(program=global_program, is_shared=True, timezone="invalid-zone")

    def test_instructor_must_be_assigned_to_cohort_branch(self):
        self.client.force_login(self.branch_admin)

        response = self.client.post(
            "/api/cohorts/",
            {
                "name": "Wrong Instructor Cohort",
                "instructor": self.north_instructor.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("instructor", response.json())

    def test_ready_status_requires_details_instructor_and_student(self):
        cohort = self.create_cohort(instructor=None)
        self.client.force_login(self.branch_admin)

        response = self.client.patch(
            f"/api/cohorts/{cohort.pk}/",
            {"status": Cohort.Status.READY},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        cohort.refresh_from_db()
        self.assertEqual(cohort.status, Cohort.Status.DRAFT)

    def test_cohort_becomes_ready_after_enrolling_same_branch_student(self):
        cohort = self.create_cohort()
        curriculum_version = self.create_published_curriculum_version()
        self.client.force_login(self.branch_admin)

        enroll_response = self.client.post(
            f"/api/cohorts/{cohort.pk}/enrollments/",
            {"student": self.student.pk},
            format="json",
        )
        ready_response = self.client.patch(
            f"/api/cohorts/{cohort.pk}/",
            {
                "status": Cohort.Status.READY,
                "curriculum_version": curriculum_version.pk,
            },
            format="json",
        )

        self.assertEqual(enroll_response.status_code, 201)
        self.assertEqual(ready_response.status_code, 200)
        self.assertEqual(ready_response.json()["status"], Cohort.Status.READY)
        self.assertEqual(ready_response.json()["student_count"], 1)

    def test_cross_branch_student_cannot_be_enrolled(self):
        cohort = self.create_cohort()
        self.client.force_login(self.branch_admin)

        response = self.client.post(
            f"/api/cohorts/{cohort.pk}/enrollments/",
            {"student": self.north_student.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Enrollment.objects.filter(cohort=cohort).exists())

    def test_non_student_cannot_be_enrolled(self):
        cohort = self.create_cohort()
        self.client.force_login(self.branch_admin)

        response = self.client.post(
            f"/api/cohorts/{cohort.pk}/enrollments/",
            {"student": self.instructor.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Enrollment.objects.filter(cohort=cohort).exists())

    def test_ready_cohort_cannot_remove_its_last_student(self):
        curriculum_version = self.create_published_curriculum_version()
        cohort = self.create_cohort(
            status=Cohort.Status.DRAFT,
            curriculum_version=curriculum_version,
        )
        Enrollment.objects.create(cohort=cohort, student=self.student)
        cohort.status = Cohort.Status.READY
        cohort.save()
        self.client.force_login(self.branch_admin)

        response = self.client.delete(
            f"/api/cohorts/{cohort.pk}/enrollments/{self.student.pk}/"
        )

        self.assertEqual(response.status_code, 400)
        self.assertTrue(Enrollment.objects.filter(cohort=cohort, student=self.student).exists())

    def test_super_admin_can_list_cohorts_across_branches(self):
        central_cohort = self.create_cohort()
        north_cohort = self.create_cohort(
            branch=self.north,
            name="North Membership Class",
            instructor=self.north_instructor,
        )
        self.client.force_login(self.super_admin)

        response = self.client.get("/api/cohorts/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {cohort["id"] for cohort in response.json()},
            {central_cohort.pk, north_cohort.pk},
        )


class CurriculumAPITests(APITestCase):
    def setUp(self):
        self.central = Branch.objects.create(name="Central")
        self.north = Branch.objects.create(name="North")
        self.branch_admin = User.objects.create_user(
            username="central-admin",
            password="SecurePass123!",
            application_role=User.ApplicationRole.BRANCH_ADMIN,
            branch=self.central,
        )
        self.north_admin = User.objects.create_user(
            username="north-admin",
            password="SecurePass123!",
            application_role=User.ApplicationRole.BRANCH_ADMIN,
            branch=self.north,
        )
        self.instructor = User.objects.create_user(
            username="central-instructor",
            password="SecurePass123!",
            application_role=User.ApplicationRole.INSTRUCTOR,
            branch=self.central,
        )
        self.student = User.objects.create_user(
            username="central-student",
            password="SecurePass123!",
            application_role=User.ApplicationRole.STUDENT,
            branch=self.central,
        )

    def create_published_curriculum(self, name="Membership Foundations", branch=None):
        branch = branch or self.central
        admin = self.branch_admin if branch == self.central else self.north_admin
        self.client.force_login(admin)
        curriculum_response = self.client.post(
            "/api/curricula/",
            {"name": name, "description": "Core membership learning."},
            format="json",
        )
        self.assertEqual(curriculum_response.status_code, 201)
        curriculum_id = curriculum_response.json()["id"]

        versions_response = self.client.get(f"/api/curricula/{curriculum_id}/versions/")
        self.assertEqual(versions_response.status_code, 200)
        version_id = versions_response.json()[0]["id"]
        draft_update_response = self.client.patch(
            f"/api/curricula/{curriculum_id}/versions/{version_id}/",
            {
                "topics": [
                    {
                        "title": "The Church",
                        "description": "Understand the church and its mission.",
                        "notes": "Branch-editable facilitator notes.",
                        "position": 0,
                        "objectives": [
                            {"text": "Describe the purpose of the church.", "position": 0}
                        ],
                        "lessons": [
                            {
                                "title": "A shared calling",
                                "description": "An introduction to shared service.",
                                "position": 0,
                                "materials": [
                                    {
                                        "title": "Reading guide",
                                        "url": "https://example.org/reading-guide",
                                        "material_type": "ARTICLE",
                                        "position": 0,
                                    }
                                ],
                            }
                        ],
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(draft_update_response.status_code, 200)
        publish_response = self.client.post(
            f"/api/curricula/{curriculum_id}/versions/{version_id}/publish/",
            format="json",
        )
        self.assertEqual(publish_response.status_code, 200)
        return Curriculum.objects.get(pk=curriculum_id), CurriculumVersion.objects.get(pk=version_id)

    def create_ready_cohort(self, curriculum_version=None, curriculum=None):
        cohort_response = self.client.post(
            "/api/cohorts/",
            {
                "name": "Foundations Cohort",
                "description": "A cohort for curriculum visibility tests.",
                "start_date": "2026-07-01",
                "end_date": "2026-08-31",
                "instructor": self.instructor.pk,
                **({"curriculum_version": curriculum_version.pk} if curriculum_version else {}),
                **({"curriculum": curriculum.pk} if curriculum else {}),
            },
            format="json",
        )
        cohort_id = cohort_response.json()["id"]
        enrollment_response = self.client.post(
            f"/api/cohorts/{cohort_id}/enrollments/",
            {"student": self.student.pk},
            format="json",
        )
        ready_response = self.client.patch(
            f"/api/cohorts/{cohort_id}/",
            {"status": Cohort.Status.READY},
            format="json",
        )
        self.assertEqual(cohort_response.status_code, 201)
        self.assertEqual(enrollment_response.status_code, 201)
        self.assertEqual(ready_response.status_code, 200)
        return cohort_id

    def test_branch_admin_can_assign_curriculum_after_cohort_is_ready(self):
        self.client.force_login(self.branch_admin)
        cohort_id = self.create_ready_cohort()
        curriculum_response = self.client.post(
            "/api/curricula/",
            {"name": "New Foundations", "description": "Staff-only teaching guidance."},
            format="json",
        )

        response = self.client.patch(
            f"/api/cohorts/{cohort_id}/",
            {"curriculum": curriculum_response.json()["id"]},
            format="json",
        )

        self.assertEqual(curriculum_response.status_code, 201)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["curriculum_title"], "New Foundations")

    def test_instructor_can_create_assessment_for_assigned_curriculum_topic(self):
        curriculum, published = self.create_published_curriculum()
        self.create_ready_cohort(published, curriculum)
        topic = published.topics.get()
        self.client.force_login(self.instructor)

        curricula_response = self.client.get("/api/curricula/")
        assessment_response = self.client.post(
            "/api/assessments/",
            {
                "curriculum_topic": topic.pk,
                "title": "Topic assessment",
                "duration_seconds": 600,
            },
            format="json",
        )
        assessments_response = self.client.get("/api/assessments/")

        self.assertEqual(curricula_response.status_code, 200)
        self.assertEqual([item["id"] for item in curricula_response.json()], [curriculum.pk])
        self.assertEqual(assessment_response.status_code, 201)
        self.assertEqual(assessments_response.status_code, 200)
        self.assertEqual([item["id"] for item in assessments_response.json()], [assessment_response.json()["id"]])

    def test_student_sees_only_activated_topics_and_assignments(self):
        curriculum, published = self.create_published_curriculum()
        cohort_id = self.create_ready_cohort(published, curriculum)
        topic = published.topics.get()
        assignment_response = self.client.post(
            f"/api/curricula/{curriculum.pk}/assignments/",
            {"title": "Reflection", "instructions": "Write a short reflection."},
            format="json",
        )
        self.assertEqual(assignment_response.status_code, 201)
        bank = QuestionBank.objects.create(branch=self.central)
        question = Question.objects.create(bank=bank, prompt="What is the church?")
        assessment = Assessment.objects.create(
            branch=self.central,
            curriculum_topic=topic,
            title="Topic quiz",
            duration_seconds=600,
        )
        AssessmentQuestion.objects.create(assessment=assessment, question=question)
        assessment.status = Assessment.Status.PUBLISHED
        assessment.save()

        self.client.force_login(self.student)
        initial_response = self.client.get("/api/student/curricula/")
        inactive_assessments_response = self.client.get("/api/student/assessments/")
        self.assertEqual(initial_response.status_code, 200)
        self.assertEqual(initial_response.json()[0]["topics"], [])
        self.assertEqual(initial_response.json()[0]["assignments"], [])
        self.assertEqual(inactive_assessments_response.status_code, 200)
        self.assertEqual(inactive_assessments_response.json(), [])

        self.client.force_login(self.branch_admin)
        topic_response = self.client.patch(
            f"/api/curricula/{curriculum.pk}/topics/{topic.pk}/",
            {"is_active": True},
            format="json",
        )
        assignment_id = assignment_response.json()["id"]
        activate_assignment_response = self.client.patch(
            f"/api/curricula/{curriculum.pk}/assignments/{assignment_id}/",
            {"is_active": True},
            format="json",
        )

        self.client.force_login(self.student)
        active_response = self.client.get("/api/student/curricula/")
        active_assessments_response = self.client.get("/api/student/assessments/")

        self.assertEqual(topic_response.status_code, 200)
        self.assertEqual(activate_assignment_response.status_code, 200)
        self.assertEqual(active_response.status_code, 200)
        self.assertEqual(active_response.json()[0]["title"], curriculum.name)
        self.assertEqual(active_response.json()[0]["topics"][0]["title"], "The Church")
        self.assertNotIn("notes", active_response.json()[0]["topics"][0])
        self.assertEqual(active_response.json()[0]["assignments"][0]["title"], "Reflection")
        self.assertEqual(active_response.json()[0]["assignments"][0]["instructions"], "Write a short reflection.")
        self.assertEqual(active_assessments_response.status_code, 200)
        self.assertEqual(active_assessments_response.json(), [])

    def test_instructor_sees_curriculum_note_in_assigned_cohort_snapshot(self):
        curriculum, published = self.create_published_curriculum()
        cohort_id = self.create_ready_cohort(published)

        self.client.force_login(self.instructor)
        response = self.client.get(f"/api/cohorts/{cohort_id}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["curriculum_snapshot"]["curriculum_note"], curriculum.description)

    def test_student_curricula_response_contains_titles_only(self):
        curriculum, published = self.create_published_curriculum()
        cohort_id = self.create_ready_cohort(published)

        self.client.force_login(self.student)
        response = self.client.get("/api/student/curricula/")
        cohort_response = self.client.get(f"/api/cohorts/{cohort_id}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["title"], curriculum.name)
        self.assertEqual(response.json()[0]["topics"], [])
        self.assertEqual(response.json()[0]["assignments"], [])
        self.assertNotIn("curriculum_note", response.json()[0])
        self.assertEqual(cohort_response.status_code, 403)

    def test_branch_admin_creates_curriculum_and_initial_draft(self):
        self.client.force_login(self.branch_admin)

        curriculum_response = self.client.post(
            "/api/curricula/",
            {"name": "Foundations"},
            format="json",
        )
        curriculum_id = curriculum_response.json()["id"]
        version_response = self.client.get(f"/api/curricula/{curriculum_id}/versions/")

        self.assertEqual(curriculum_response.status_code, 201)
        self.assertEqual(curriculum_response.json()["branch"], self.central.pk)
        self.assertEqual(version_response.status_code, 200)
        self.assertEqual(version_response.json()[0]["version_number"], 1)
        self.assertEqual(version_response.json()[0]["status"], CurriculumVersion.Status.DRAFT)

    def test_branch_admin_cannot_read_other_branch_curriculum(self):
        other = Curriculum.objects.create(branch=self.north, name="North Curriculum")
        self.client.force_login(self.branch_admin)

        response = self.client.get(f"/api/curricula/{other.pk}/")

        self.assertEqual(response.status_code, 404)

    def test_published_version_is_immutable_and_next_version_clones_content(self):
        curriculum, published = self.create_published_curriculum()
        self.client.force_login(self.branch_admin)

        immutable_response = self.client.patch(
            f"/api/curricula/{curriculum.pk}/versions/{published.pk}/",
            {"change_note": "Try to rewrite history"},
            format="json",
        )
        next_version_response = self.client.post(
            f"/api/curricula/{curriculum.pk}/versions/",
            {"change_note": "Updated lesson notes"},
            format="json",
        )

        self.assertEqual(immutable_response.status_code, 400)
        self.assertEqual(next_version_response.status_code, 201)
        self.assertEqual(next_version_response.json()["version_number"], 2)
        self.assertEqual(next_version_response.json()["topics"][0]["title"], "The Church")
        self.assertEqual(next_version_response.json()["topics"][0]["lessons"][0]["materials"][0]["url"], "https://example.org/reading-guide")

    def test_cohort_ready_snapshot_stays_unchanged_after_curriculum_edit(self):
        curriculum, published = self.create_published_curriculum()
        self.client.force_login(self.branch_admin)
        cohort_response = self.client.post(
            "/api/cohorts/",
            {
                "name": "Foundations Cohort",
                "description": "Ready cohort with a frozen learning plan.",
                "start_date": "2026-07-01",
                "end_date": "2026-08-31",
                "instructor": self.instructor.pk,
                "curriculum_version": published.pk,
            },
            format="json",
        )
        cohort_id = cohort_response.json()["id"]
        enrollment_response = self.client.post(
            f"/api/cohorts/{cohort_id}/enrollments/",
            {"student": self.student.pk},
            format="json",
        )
        ready_response = self.client.patch(
            f"/api/cohorts/{cohort_id}/",
            {"status": Cohort.Status.READY},
            format="json",
        )
        self.assertEqual(cohort_response.status_code, 201)
        self.assertEqual(enrollment_response.status_code, 201)
        self.assertEqual(ready_response.status_code, 200)
        cohort = Cohort.objects.get(pk=cohort_id)
        original_snapshot = cast(dict, cohort.curriculum_snapshot)
        self.assertEqual(original_snapshot["topics"][0]["title"], "The Church")

        next_version_response = self.client.post(
            f"/api/curricula/{curriculum.pk}/versions/",
            {"change_note": "Rename topic for future cohorts"},
            format="json",
        )
        next_version_id = next_version_response.json()["id"]
        updated_tree = next_version_response.json()["topics"]
        updated_tree[0]["title"] = "Life in the Church"
        edit_response = self.client.patch(
            f"/api/curricula/{curriculum.pk}/versions/{next_version_id}/",
            {"topics": updated_tree},
            format="json",
        )
        change_cohort_response = self.client.patch(
            f"/api/cohorts/{cohort_id}/",
            {"curriculum_version": next_version_id},
            format="json",
        )

        cohort.refresh_from_db()
        self.assertEqual(next_version_response.status_code, 201)
        self.assertEqual(edit_response.status_code, 200)
        self.assertEqual(change_cohort_response.status_code, 400)
        self.assertEqual(getattr(cohort, "curriculum_version_id", None), published.pk)
        self.assertEqual(cohort.curriculum_snapshot, original_snapshot)

    def test_cohort_cannot_use_another_branches_curriculum(self):
        _, north_version = self.create_published_curriculum(
            name="North Curriculum",
            branch=self.north,
        )
        self.client.force_login(self.branch_admin)

        response = self.client.post(
            "/api/cohorts/",
            {
                "name": "Wrong Curriculum",
                "curriculum_version": north_version.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("curriculum_version", response.json())


class SessionAttendanceAPITests(APITestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Central")
        self.other_branch = Branch.objects.create(name="North")
        self.branch_admin = User.objects.create_user(
            username="branch-admin",
            password="SecurePass123!",
            application_role=User.ApplicationRole.BRANCH_ADMIN,
            branch=self.branch,
        )
        self.super_admin = User.objects.create_user(
            username="super-admin",
            password="SecurePass123!",
            application_role=User.ApplicationRole.SUPER_ADMIN,
        )
        self.instructor = User.objects.create_user(
            username="assigned-instructor",
            password="SecurePass123!",
            application_role=User.ApplicationRole.INSTRUCTOR,
            branch=self.branch,
        )
        self.other_instructor = User.objects.create_user(
            username="other-instructor",
            password="SecurePass123!",
            application_role=User.ApplicationRole.INSTRUCTOR,
            branch=self.branch,
        )
        self.student = User.objects.create_user(
            username="student-one",
            password="SecurePass123!",
            application_role=User.ApplicationRole.STUDENT,
            branch=self.branch,
        )
        self.other_student = User.objects.create_user(
            username="student-two",
            password="SecurePass123!",
            application_role=User.ApplicationRole.STUDENT,
            branch=self.branch,
        )
        today = timezone.localdate()
        self.cohort = Cohort.objects.create(
            branch=self.branch,
            name="Attendance cohort",
            description="Session and attendance tests.",
            start_date=today - timedelta(days=2),
            end_date=today + timedelta(days=20),
            instructor=self.instructor,
        )
        self.other_cohort = Cohort.objects.create(
            branch=self.branch,
            name="Other instructor cohort",
            description="Not assigned to the primary instructor.",
            start_date=today - timedelta(days=2),
            end_date=today + timedelta(days=20),
            instructor=self.other_instructor,
        )
        Enrollment.objects.create(cohort=self.cohort, student=self.student)

    def create_session(self, **overrides):
        values = {
            "cohort": self.cohort,
            "title": "Foundations session",
            "description": "A class meeting.",
            "date": timezone.localdate(),
            "start_time": time(18, 0),
            "end_time": time(19, 30),
            "status": Session.Status.SCHEDULED,
            "created_by": self.instructor,
        }
        values.update(overrides)
        return Session.objects.create(**values)

    def test_assigned_instructor_can_create_and_edit_cohort_session(self):
        self.client.force_login(self.instructor)
        create_response = self.client.post(
            f"/api/cohorts/{self.cohort.pk}/sessions/",
            {
                "title": "Foundations session",
                "description": "A class meeting.",
                "date": timezone.localdate().isoformat(),
                "start_time": "18:00",
                "end_time": "19:30",
            },
            format="json",
        )
        session_id = create_response.json()["id"]
        update_response = self.client.patch(
            f"/api/cohorts/{self.cohort.pk}/sessions/{session_id}/",
            {"status": Session.Status.COMPLETED},
            format="json",
        )

        self.assertEqual(create_response.status_code, 201)
        self.assertEqual(create_response.json()["timezone"], "Africa/Accra")
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.json()["status"], Session.Status.COMPLETED)

    def test_instructor_cannot_access_an_unassigned_cohort_sessions(self):
        self.client.force_login(self.instructor)

        response = self.client.get(f"/api/cohorts/{self.other_cohort.pk}/sessions/")

        self.assertEqual(response.status_code, 404)

    def test_cohort_notifications_are_limited_to_enrolled_students(self):
        self.client.force_login(self.other_instructor)
        forbidden = self.client.post(
            f"/api/cohorts/{self.cohort.pk}/notifications/",
            {"title": "Class update", "message": "The venue has changed."},
            format="json",
        )
        self.assertEqual(forbidden.status_code, 404)

        self.client.force_login(self.instructor)
        sent = self.client.post(
            f"/api/cohorts/{self.cohort.pk}/notifications/",
            {"title": "Class update", "message": "The venue has changed."},
            format="json",
        )
        self.assertEqual(sent.status_code, 201)
        self.assertEqual(sent.json()["recipients"], 1)

        self.client.force_login(self.student)
        inbox = self.client.get("/api/notifications/")
        self.assertEqual(inbox.status_code, 200)
        self.assertEqual([item["title"] for item in inbox.json()], ["Class update"])

        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get("/api/notifications/").json(), [])

    def test_notification_preferences_and_read_state_are_private(self):
        self.client.force_login(self.student)
        preferences = self.client.patch("/api/notifications/settings/", {"messages_enabled": False}, format="json")
        self.assertEqual(preferences.status_code, 200)
        self.client.force_login(self.instructor)
        sent = self.client.post(f"/api/cohorts/{self.cohort.pk}/notifications/", {
            "title": "Class update", "message": "New venue."
        }, format="json")
        self.assertEqual(sent.json()["recipients"], 0)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get("/api/notifications/").json(), [])
        self.client.patch("/api/notifications/settings/", {"messages_enabled": True}, format="json")
        self.client.force_login(self.instructor)
        self.client.post(f"/api/cohorts/{self.cohort.pk}/notifications/", {
            "title": "Class update", "message": "New venue."
        }, format="json")
        self.client.force_login(self.student)
        notification = self.client.get("/api/notifications/").json()[0]
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.post(f"/api/notifications/{notification['id']}/read/").status_code, 404)
        self.client.force_login(self.student)
        marked = self.client.post(f"/api/notifications/{notification['id']}/read/")
        self.assertEqual(marked.status_code, 200)
        self.assertIsNotNone(marked.json()["read_at"])

    def test_push_subscription_rejects_non_push_endpoints(self):
        self.client.force_login(self.student)
        response = self.client.post("/api/notifications/subscriptions/", {
            "endpoint": "https://127.0.0.1/admin/", "keys": {"p256dh": "key", "auth": "key"},
        }, format="json")
        self.assertEqual(response.status_code, 400)

    def test_vapid_key_generation_does_not_overwrite_private_key(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "vapid.pem"
            output = StringIO()
            call_command("generate_web_push_keys", str(path), stdout=output)
            original = path.read_bytes()
            self.assertIn(b"PRIVATE KEY", original)
            self.assertIn("WEB_PUSH_PUBLIC_KEY=", output.getvalue())
            with self.assertRaises(CommandError):
                call_command("generate_web_push_keys", str(path), stdout=StringIO())
            self.assertEqual(path.read_bytes(), original)

    @override_settings(WEB_PUSH_PUBLIC_KEY="public", WEB_PUSH_PRIVATE_KEY="private", WEB_PUSH_SUBJECT="mailto:admin@example.com")
    def test_browser_push_is_sent_only_after_opt_in(self):
        self.client.force_login(self.student)
        subscribed = self.client.post("/api/notifications/subscriptions/", {
            "endpoint": "https://fcm.googleapis.com/fcm/send/test",
            "keys": {"p256dh": "public-key", "auth": "auth-key"},
        }, format="json")
        self.assertEqual(subscribed.status_code, 201)
        self.assertTrue(PushSubscription.objects.filter(user=self.student).exists())
        self.client.force_login(self.instructor)
        with patch("apps.core.notifications.webpush") as send_push:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(f"/api/cohorts/{self.cohort.pk}/notifications/", {
                    "title": "Private update", "message": "Confidential details"
                }, format="json")
            self.assertEqual(response.status_code, 201)
            send_push.assert_called_once()
            self.assertNotIn("Confidential details", send_push.call_args.kwargs["data"])

        self.client.force_login(self.student)
        self.client.patch("/api/notifications/settings/", {"push_enabled": False}, format="json")
        self.client.force_login(self.instructor)
        with patch("apps.core.notifications.webpush") as send_push:
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(f"/api/cohorts/{self.cohort.pk}/notifications/", {
                    "title": "Another update", "message": "Details"
                }, format="json")
            send_push.assert_not_called()

    @override_settings(WEB_PUSH_PUBLIC_KEY="public", WEB_PUSH_PRIVATE_KEY="private", WEB_PUSH_SUBJECT="mailto:admin@example.com")
    def test_expired_push_subscription_is_removed_without_losing_inbox_message(self):
        self.client.force_login(self.student)
        self.client.post("/api/notifications/subscriptions/", {
            "endpoint": "https://fcm.googleapis.com/fcm/send/expired",
            "keys": {"p256dh": "public-key", "auth": "auth-key"},
        }, format="json")
        self.client.force_login(self.instructor)
        with patch("apps.core.notifications.webpush", side_effect=WebPushException("expired", response=SimpleNamespace(status_code=410))):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(f"/api/cohorts/{self.cohort.pk}/notifications/", {
                    "title": "Update", "message": "Check the inbox."
                }, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertFalse(PushSubscription.objects.filter(user=self.student).exists())
        self.client.force_login(self.student)
        self.assertEqual([item["title"] for item in self.client.get("/api/notifications/").json()], ["Update"])

    def test_session_reminders_are_deduplicated_and_respect_opt_out(self):
        today = timezone.localdate()
        now = timezone.make_aware(datetime.combine(today, time(12)))
        session = self.create_session(title="Upcoming class", date=today + timedelta(days=1), start_time=time(10), end_time=time(11))
        self.create_session(title="Too far away", date=today + timedelta(days=2))
        self.create_session(title="Cancelled", status=Session.Status.CANCELLED)
        Enrollment.objects.create(cohort=self.cohort, student=self.other_student)
        self.client.force_login(self.other_student)
        self.client.patch("/api/notifications/settings/", {"reminders_enabled": False}, format="json")

        with patch("apps.core.management.commands.send_session_reminders.timezone.now", return_value=now):
            call_command("send_session_reminders")
            call_command("send_session_reminders")

        self.client.force_login(self.student)
        inbox = self.client.get("/api/notifications/").json()
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0]["kind"], "REMINDER")
        self.assertEqual(inbox[0]["session"], session.pk)
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get("/api/notifications/").json(), [])

    def test_student_upcoming_sessions_are_scoped_and_exclude_private_notes(self):
        today = timezone.localdate()
        now = timezone.make_aware(datetime.combine(today, time(12)))
        upcoming = self.create_session(title="Later today", teaching_note="Private note")
        tomorrow = self.create_session(title="Tomorrow", date=today + timedelta(days=1))
        self.create_session(title="Already ended", start_time=time(8), end_time=time(9))
        self.create_session(title="Cancelled", status=Session.Status.CANCELLED)
        self.create_session(title="Other cohort", cohort=self.other_cohort)
        self.client.force_login(self.student)

        with patch("apps.core.views.timezone.now", return_value=now):
            response = self.client.get("/api/student/sessions/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()], [upcoming.pk, tomorrow.pk])
        self.assertEqual(response.json()[0]["cohort_name"], self.cohort.name)
        self.assertEqual(response.json()[0]["timezone"], self.branch.timezone)
        self.assertNotIn("teaching_note", response.json()[0])

        self.client.force_login(self.other_student)
        with patch("apps.core.views.timezone.now", return_value=now):
            self.assertEqual(self.client.get("/api/student/sessions/").json(), [])
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get("/api/student/sessions/").status_code, 403)

    def test_student_upcoming_sessions_use_branch_timezone(self):
        self.branch.timezone = "America/Los_Angeles"
        self.branch.save()
        self.cohort.start_date = date(2026, 1, 1)
        self.cohort.end_date = date(2026, 1, 2)
        self.cohort.save()
        local_session = self.create_session(
            date=date(2026, 1, 1), start_time=time(17), end_time=time(18),
        )
        self.create_session(date=date(2026, 1, 1), start_time=time(14), end_time=time(15))
        now = timezone.make_aware(datetime(2026, 1, 2, 0, 30))
        self.client.force_login(self.student)

        with patch("apps.core.views.timezone.now", return_value=now):
            response = self.client.get("/api/student/sessions/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()], [local_session.pk])
        self.assertEqual(response.json()[0]["timezone"], "America/Los_Angeles")

    def test_session_assignment_visibility_and_private_teaching_note(self):
        session = self.create_session(teaching_note="Private facilitator guidance")
        path = f"/api/cohorts/{self.cohort.pk}/sessions/{session.pk}/assignments/"
        self.client.force_login(self.branch_admin)
        created = self.client.post(path, {"title": "Reflection", "instructions": "Write a response"}, format="json")
        self.assertEqual(created.status_code, 201)

        self.client.force_login(self.student)
        self.assertEqual(self.client.get("/api/student/assignments/").json(), [])
        self.assertEqual(self.client.get(f"/api/cohorts/{self.cohort.pk}/sessions/").status_code, 403)

        self.client.force_login(self.instructor)
        activated = self.client.patch(f"{path}{created.json()['id']}/", {"is_active": True}, format="json")
        self.assertEqual(activated.status_code, 200)
        self.client.force_login(self.student)
        assignments = self.client.get("/api/student/assignments/").json()
        self.assertEqual([assignment["title"] for assignment in assignments], ["Reflection"])
        self.assertNotIn("teaching_note", assignments[0])
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get("/api/student/assignments/").json(), [])
        self.client.force_login(self.other_instructor)
        self.assertEqual(self.client.patch(f"{path}{created.json()['id']}/", {"is_active": False}, format="json").status_code, 404)

    def test_assessment_session_must_belong_to_cohort(self):
        other_session = self.create_session(cohort=self.other_cohort)
        self.client.force_login(self.branch_admin)
        response = self.client.post("/api/assessments/", {
            "title": "Wrong session", "cohort": self.cohort.pk,
            "session": other_session.pk, "duration_seconds": 600,
        }, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("session", response.json())

    def test_session_assessment_copy_keeps_session(self):
        session = self.create_session()
        bank = QuestionBank.objects.create(branch=self.branch)
        question = Question.objects.create(bank=bank, prompt="Session question")
        assessment = Assessment.objects.create(
            branch=self.branch, cohort=self.cohort, session=session,
            title="Session quiz", duration_seconds=600,
        )
        AssessmentQuestion.objects.create(assessment=assessment, question=question)
        assessment.status = Assessment.Status.PUBLISHED
        assessment.save()
        self.client.force_login(self.branch_admin)

        response = self.client.post(f"/api/assessments/{assessment.pk}/new-version/")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["session"], session.pk)

    def test_admin_can_manage_sessions_within_its_branch(self):
        self.client.force_login(self.branch_admin)

        response = self.client.post(
            f"/api/cohorts/{self.cohort.pk}/sessions/",
            {
                "title": "Admin-created session",
                "date": timezone.localdate().isoformat(),
                "start_time": "17:00",
                "end_time": "18:00",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

    def test_invalid_time_order_is_rejected(self):
        self.client.force_login(self.instructor)

        response = self.client.post(
            f"/api/cohorts/{self.cohort.pk}/sessions/",
            {
                "title": "Invalid schedule",
                "date": timezone.localdate().isoformat(),
                "start_time": "19:30",
                "end_time": "18:00",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("end_time", response.json())

    def test_attendance_is_unique_and_can_be_updated(self):
        session = self.create_session(status=Session.Status.COMPLETED)
        self.client.force_login(self.instructor)
        path = f"/api/cohorts/{self.cohort.pk}/sessions/{session.pk}/attendance/"

        first_response = self.client.post(
            path,
            {"student": self.student.pk, "status": Attendance.Status.PRESENT},
            format="json",
        )
        duplicate_response = self.client.post(
            path,
            {"student": self.student.pk, "status": Attendance.Status.ABSENT},
            format="json",
        )
        update_response = self.client.patch(
            f"{path}{self.student.pk}/",
            {"status": Attendance.Status.LATE, "note": "Arrived after class began."},
            format="json",
        )

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(duplicate_response.status_code, 400)
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.json()["status"], Attendance.Status.LATE)
        self.assertEqual(Attendance.objects.filter(session=session, student=self.student).count(), 1)

    def test_attendance_rejects_non_enrolled_students(self):
        session = self.create_session()
        self.client.force_login(self.instructor)

        response = self.client.post(
            f"/api/cohorts/{self.cohort.pk}/sessions/{session.pk}/attendance/",
            {"student": self.other_student.pk, "status": Attendance.Status.PRESENT},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Attendance.objects.filter(session=session).exists())

    def test_cancelled_session_locks_attendance(self):
        session = self.create_session(status=Session.Status.CANCELLED)
        self.client.force_login(self.instructor)

        response = self.client.post(
            f"/api/cohorts/{self.cohort.pk}/sessions/{session.pk}/attendance/",
            {"student": self.student.pk, "status": Attendance.Status.PRESENT},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Attendance.objects.filter(session=session).exists())

    def test_cancelled_session_cannot_be_reopened(self):
        session = self.create_session(status=Session.Status.CANCELLED)
        self.client.force_login(self.instructor)

        response = self.client.patch(
            f"/api/cohorts/{self.cohort.pk}/sessions/{session.pk}/",
            {"status": Session.Status.SCHEDULED},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        session.refresh_from_db()
        self.assertEqual(session.status, Session.Status.CANCELLED)

    def test_attendance_report_counts_present_and_late_excludes_excused_and_future_sessions(self):
        today = timezone.localdate()
        sessions = [
            self.create_session(title=f"Completed {index}", date=today + timedelta(days=index), status=Session.Status.COMPLETED)
            for index in range(4)
        ]
        scheduled = self.create_session(
            title="Future session",
            date=today + timedelta(days=5),
            status=Session.Status.SCHEDULED,
        )
        for session, status in zip(
            sessions,
            (
                Attendance.Status.PRESENT,
                Attendance.Status.LATE,
                Attendance.Status.EXCUSED,
                Attendance.Status.ABSENT,
            ),
        ):
            Attendance.objects.create(session=session, student=self.student, status=status)
        self.client.force_login(self.instructor)

        response = self.client.get(f"/api/cohorts/{self.cohort.pk}/attendance-report/")
        report = response.json()
        student_report = report["students"][0]
        future_report = next(item for item in report["sessions"] if item["id"] == scheduled.pk)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(report["completed_session_count"], 4)
        self.assertEqual(student_report["attended_sessions"], 2)
        self.assertEqual(student_report["excused_sessions"], 1)
        self.assertEqual(student_report["attendance_percentage"], 66.7)
        self.assertEqual(future_report["status"], Session.Status.SCHEDULED)
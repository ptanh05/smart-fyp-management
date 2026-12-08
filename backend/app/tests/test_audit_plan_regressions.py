"""
Regression tests for Phase 6 & Phase 7 audit fixes in smart-fyp-management backend.
"""
import datetime
import json
import os
import tempfile
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from app.feature_models import Rubric
from app.models import (
    AcademicBatch,
    CouncilMember,
    CustomUser,
    DefenseCouncil,
    GraduationProject,
    ScoreChangeLog,
    Student,
    SupervisionTask,
    Supervisor,
    ThesisDeferralRequest,
)


class UserPortalAuditPlanRegressionsTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.batch = AcademicBatch.objects.create(
            batch_code="UREG_2026",
            batch_name="Đợt Hồi Quy User 2026",
            current_stage="PHASE_5_IN_PROGRESS",
            is_active=True,
            start_date=datetime.date(2026, 9, 1),
            end_date=datetime.date(2027, 2, 1),
        )
        self.admin = CustomUser.objects.create_user(
            username="ureg_admin",
            email="ureg_admin@utc.edu.vn",
            password="Password@123",
            user_type="admin",
            is_staff=True,
        )
        self.sup_user = CustomUser.objects.create_user(
            username="ureg_sup",
            email="ureg_sup@utc.edu.vn",
            password="Password@123",
            first_name="Thang",
            last_name="Vu Ba",
            user_type="supervisor",
        )
        self.sup = Supervisor.objects.create(user=self.sup_user, supervisor_id="UREG_GV01")

        self.stu1_user = CustomUser.objects.create_user(
            username="209800001",
            email="209800001@lms.utc.edu.vn",
            password="Password@123",
            first_name="An",
            last_name="Nguyen",
            user_type="student",
        )
        self.stu1 = Student.objects.create(
            user=self.stu1_user, registration_no="209800001", academic_batch=self.batch
        )
        self.stu2_user = CustomUser.objects.create_user(
            username="209800002",
            email="209800002@lms.utc.edu.vn",
            password="Password@123",
            first_name="Binh",
            last_name="Le",
            user_type="student",
        )
        self.stu2 = Student.objects.create(
            user=self.stu2_user, registration_no="209800002", academic_batch=self.batch
        )

        self.proj1 = GraduationProject.objects.create(
            student=self.stu1,
            supervisor=self.sup,
            batch=self.batch,
            topic_title_vi="Đề tài sinh viên 1",
            status="IN_PROGRESS",
            topic_review_status="APPROVED",
        )
        self.proj2 = GraduationProject.objects.create(
            student=self.stu2,
            supervisor=self.sup,
            batch=self.batch,
            topic_title_vi="Đề tài sinh viên 2",
            status="IN_PROGRESS",
            topic_review_status="APPROVED",
        )

    def test_views_media_blocks_env_basename_fallback_and_foreign_deferral(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            outlines_dir = os.path.join(tmpdir, "outlines")
            def_dir = os.path.join(tmpdir, "deferral_evidence")
            os.makedirs(outlines_dir, exist_ok=True)
            os.makedirs(def_dir, exist_ok=True)

            signed_name = f"{self.proj1.id}_signed.pdf"
            with open(os.path.join(outlines_dir, signed_name), "wb") as f:
                f.write(b"%PDF-1.4 secret outline")

            ev_rel = "deferral_evidence/stu1_secret.pdf"
            with open(os.path.join(tmpdir, ev_rel), "wb") as f:
                f.write(b"%PDF-1.4 medical cert")

            ThesisDeferralRequest.objects.create(
                project=self.proj1,
                student=self.stu1,
                reason="Lý do sức khỏe",
                evidence_file=ev_rel,
                status="PENDING",
            )

            token_stu2 = str(AccessToken.for_user(self.stu2_user))
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_stu2}")

            with override_settings(MEDIA_ROOT=tmpdir):
                # 1. Reading .env in BASE_DIR must NEVER succeed
                res_env = self.client.get("/media/.env")
                self.assertIn(res_env.status_code, (status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

                # 2. Basename fallback from chat_attachments/ into outlines/ must be blocked
                res_fallback = self.client.get(f"/media/chat_attachments/{signed_name}")
                self.assertIn(res_fallback.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

                # 3. Foreign student blocked from reading stu1's deferral_evidence/
                res_def = self.client.get(f"/media/{ev_rel}")
                self.assertEqual(res_def.status_code, status.HTTP_403_FORBIDDEN)

                # 4. Signed URL endpoint also enforces check_attachment_access
                res_signed = self.client.get("/api/media/signed-url/", {"file_path": ev_rel})
                if res_signed.status_code != status.HTTP_404_NOT_FOUND:
                    self.assertEqual(res_signed.status_code, status.HTTP_403_FORBIDDEN)

    def test_student_mark_task_notes_preserves_accepted_completion(self):
        task = SupervisionTask.objects.create(
            project=self.proj1,
            assigned_by=self.sup,
            title="Hoàn thiện chương 1",
            is_completed=True,
            review_verdict="ACCEPTED",
        )
        self.client.force_authenticate(user=self.stu1_user)
        res = self.client.patch(
            f"/app/student/tasks/{task.id}/complete/",
            {"student_notes": "Em đã bổ sung tài liệu tham khảo"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        task.refresh_from_db()
        self.assertTrue(task.is_completed)
        self.assertEqual(task.review_verdict, "ACCEPTED")
        self.assertIn("bổ sung", task.student_notes)

    def test_supervisor_confirm_topic_sets_gv_confirmed(self):
        batch3 = AcademicBatch.objects.create(
            batch_code="UREG_B3",
            batch_name="Đợt GĐ3",
            current_stage="PHASE_3_TOPIC",
            is_active=True,
        )
        stu3_u = CustomUser.objects.create_user(
            username="209800003", email="209800003@lms.utc.edu.vn", password="Password@123", user_type="student"
        )
        stu3 = Student.objects.create(user=stu3_u, registration_no="209800003", academic_batch=batch3)
        proj3 = GraduationProject.objects.create(
            student=stu3,
            supervisor=self.sup,
            batch=batch3,
            topic_title_vi="Đề tài mới GĐ3",
            status="TOPIC_DRAFT",
            topic_review_status="DRAFT",
        )
        self.client.force_authenticate(user=self.sup_user)
        res = self.client.post(
            "/app/graduation-project/confirm-topic/",
            {"project_id": proj3.id},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        proj3.refresh_from_db()
        self.assertEqual(proj3.topic_review_status, "GV_CONFIRMED")

    def test_admin_review_deferral_blocks_supervisor_403(self):
        deferral = ThesisDeferralRequest.objects.create(
            project=self.proj1,
            student=self.stu1,
            reason="Xin bảo lưu do hoàn cảnh gia đình",
            status="PENDING",
        )
        # Even the student's OWN supervisor must get 403 on admin review endpoint
        self.client.force_authenticate(user=self.sup_user)
        res = self.client.post(
            f"/app/admin/deferral-request/{deferral.id}/review/",
            {"decision": "APPROVED"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        deferral.refresh_from_db()
        self.assertEqual(deferral.status, "PENDING")

    def test_score_change_log_redacts_examiner_names_for_student(self):
        council = DefenseCouncil.objects.create(
            batch=self.batch,
            council_number=1,
            council_name="HĐ 1",
        )
        member = CouncilMember.objects.create(
            council=council, supervisor=self.sup, user=self.sup_user, role="CHAIR"
        )
        self.proj1.council = council
        self.proj1.save(update_fields=["council"])
        ScoreChangeLog.objects.create(
            project=self.proj1,
            council=council,
            member=member,
            change_type="COUNCIL_SCORE",
            old_value=json.dumps({"total": 7.5, "member_name": "Vu Ba Thang"}),
            new_value=json.dumps({"total": 8.5, "examiner": "Vu Ba Thang"}),
            reason="Cập nhật điểm",
            changed_by=self.sup_user,
        )

        self.client.force_authenticate(user=self.stu1_user)
        res = self.client.get(f"/app/council/projects/{self.proj1.id}/score-history/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        raw_payload = json.dumps(res.data, ensure_ascii=False, default=str)
        self.assertNotIn("Vu Ba Thang", raw_payload)

    def test_get_rubrics_filters_both_role_and_evaluator_role(self):
        Rubric.objects.create(name="Rubric GVHD", evaluator_role="SUPERVISOR", batch=self.batch, is_active=True)
        Rubric.objects.create(name="Rubric GVPB", evaluator_role="REVIEWER", batch=self.batch, is_active=True)
        self.client.force_authenticate(user=self.admin)

        res_role = self.client.get("/app/rubrics/", {"role": "SUPERVISOR", "batch_id": self.batch.id})
        self.assertEqual(res_role.status_code, status.HTTP_200_OK)
        names_role = [r["name"] for r in res_role.data]
        self.assertEqual(names_role, ["Rubric GVHD"])

        res_eval = self.client.get("/app/rubrics/", {"evaluator_role": "REVIEWER", "batch_id": self.batch.id})
        self.assertEqual(res_eval.status_code, status.HTTP_200_OK)
        names_eval = [r["name"] for r in res_eval.data]
        self.assertEqual(names_eval, ["Rubric GVPB"])

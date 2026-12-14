from rest_framework import status
from rest_framework.test import APITestCase, APIClient

from app.models import (
    AcademicBatch,
    CouncilLiveScore,
    CouncilMember,
    CourseClass,
    CustomUser,
    DefenseCouncil,
    EvaluationPolicy,
    FinalGradeSummary,
    GraduationProject,
    ProjectTopicArea,
    Student,
    Supervisor,
)


class GD6LiveFixesTests(APITestCase):
    client: APIClient

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.batch = AcademicBatch.objects.create(
            batch_code="GD6_FIX_2026",
            batch_name="Đợt Fix GĐ6",
            current_stage="PHASE_6_DEFENSE",
            is_active=True,
        )
        EvaluationPolicy.objects.create(
            batch=self.batch,
            weight_supervisor=0.3,
            weight_reviewer=0.2,
            weight_council=0.5,
        )
        self.topic_area = ProjectTopicArea.objects.create(
            name="AI & Data", code="AI_FIX", is_active=True
        )
        self.course_class = CourseClass.objects.create(
            batch=self.batch,
            class_code="CNTT.K63.01",
            class_name="CNTT K63",
            program_type="DAI_TRA",
        )

        self.sup = self._make_sup("gv_hd", "Huấn", "Vũ", "PGS.TS")
        self.chair = self._make_sup("gv_chair", "Long", "Nguyễn Văn", "TS")
        self.sec1 = self._make_sup("gv_sec1", "Ngân", "Trần Thị", "ThS")
        self.sec2 = self._make_sup("gv_sec2", "Dũng", "Bùi Ngọc", "ThS")
        self.mem1 = self._make_sup("gv_mem1", "Luyến", "Cao Thị", "TS")
        self.mem2 = self._make_sup("gv_mem2", "Thông", "Hoàng Văn", "TS")

        self.st_user = CustomUser.objects.create_user(
            username="999000001", email="999000001@lms.utc.edu.vn", password="x",
            first_name="Một", last_name="Nguyễn Test", user_type="student"
        )
        self.st = Student.objects.create(
            user=self.st_user, registration_no="999000001",
            academic_batch=self.batch, course_class=self.course_class
        )

        self.council = DefenseCouncil.objects.create(
            batch=self.batch, council_number=1, council_name="Hội đồng 1", defense_room="P301"
        )
        self.m_chair = CouncilMember.objects.create(council=self.council, supervisor=self.chair, user=self.chair.user, role="CHAIR")
        self.m_sec1 = CouncilMember.objects.create(council=self.council, supervisor=self.sec1, user=self.sec1.user, role="SECRETARY")
        self.m_sec2 = CouncilMember.objects.create(council=self.council, supervisor=self.sec2, user=self.sec2.user, role="SECRETARY")
        self.m_mem1 = CouncilMember.objects.create(council=self.council, supervisor=self.mem1, user=self.mem1.user, role="MEMBER")
        self.m_mem2 = CouncilMember.objects.create(council=self.council, supervisor=self.mem2, user=self.mem2.user, role="MEMBER")

        self.proj = GraduationProject.objects.create(
            student=self.st,
            supervisor=self.sup,
            reviewer=self.chair,
            council=self.council,
            batch=self.batch,
            topic_category=self.topic_area,
            topic_title_vi="Đề tài test GĐ6",
            status="DEFENSE_READY",
            is_eligible_for_defense=True,
            supervisor_score=8.5,
            reviewer_score=8.0,
        )

    def _make_sup(self, username, first_name, last_name, title):
        user = CustomUser.objects.create_user(
            username=username, email=f"{username}@utc.edu.vn", password="x",
            first_name=first_name, last_name=last_name, user_type="supervisor"
        )
        return Supervisor.objects.create(
            user=user, supervisor_id=username.upper(), academic_title=title, department_name="CNTT"
        )

    def test_no_premature_passed_on_partial_score_or_while_defending(self):
        # Bắt đầu với reviewer_score=None để kiểm tra GVPB chấm trên màn hình HĐ tự đồng bộ điểm GVPB
        self.proj.reviewer_score = None
        self.proj.save(update_fields=["reviewer_score"])

        # GVPB nằm trong Hội đồng 5 thành viên KHÔNG bị coi là xung đột lợi ích
        from app.services import CouncilConflictService
        coi = CouncilConflictService.check_council_conflicts(council_id=self.council.id)
        self.assertFalse(coi["has_conflict"])
        self.assertEqual(coi["total_conflicts"], 0)

        # Chair starts turn -> DEFENDING
        self.client.force_authenticate(user=self.chair.user)
        start_res = self.client.post(
            "/app/council/chair/set-defense-status/",
            {"council_id": self.council.id, "project_id": self.proj.id, "defense_status": "DEFENDING"},
            format="json",
        )
        self.assertEqual(start_res.status_code, status.HTTP_200_OK)

        # Chair IS GVPB -> được chấm điểm bảo vệ bình thường (200 OK) và hệ thống tự ngầm ghi nhận làm Điểm GVPB (20%)
        rev_score_res = self.client.post(
            "/app/council/submit-score/",
            {
                "council_id": self.council.id,
                "project_id": self.proj.id,
                "score_presentation": 2.0,
                "score_content": 2.5,
                "score_qa": 1.5,
                "score_demo": 1.5,
                "comments": "Phản biện đánh giá tốt",
            },
            format="json",
        )
        self.assertEqual(rev_score_res.status_code, status.HTTP_200_OK)
        self.assertTrue(rev_score_res.data.get("is_reviewer_score"))
        self.proj.refresh_from_db()
        self.assertEqual(self.proj.reviewer_score, 7.5)
        self.assertEqual(self.proj.reviewer_feedback, "Phản biện đánh giá tốt")
        # 4 thành viên còn lại chưa chấm -> council_avg_score chưa có (None) và chưa chuyển PASSED
        self.assertIsNone(rev_score_res.data["final_grade"]["council_avg_score"])
        self.assertEqual(self.proj.status, "DEFENDING")

        # First non-reviewer member scores 8.5 -> still DEFENDING (2/5)
        self.client.force_authenticate(user=self.sec1.user)
        s1 = self.client.post(
            "/app/council/submit-score/",
            {"council_id": self.council.id, "project_id": self.proj.id, "score_presentation": 2.5, "score_content": 2.5, "score_qa": 1.8, "score_demo": 1.7},
            format="json",
        )
        self.assertEqual(s1.status_code, status.HTTP_200_OK)
        self.proj.refresh_from_db()
        self.assertEqual(self.proj.status, "DEFENDING")

        # Remaining 3 non-reviewer members score 8.5 -> đủ 5/5 nhưng vẫn DEFENDING cho đến khi Chủ tịch kết thúc lượt
        for sup in (self.sec2, self.mem1, self.mem2):
            self.client.force_authenticate(user=sup.user)
            r = self.client.post(
                "/app/council/submit-score/",
                {"council_id": self.council.id, "project_id": self.proj.id, "score_presentation": 2.5, "score_content": 2.5, "score_qa": 1.8, "score_demo": 1.7},
                format="json",
            )
            self.assertEqual(r.status_code, status.HTTP_200_OK)

        self.proj.refresh_from_db()
        self.assertEqual(self.proj.status, "DEFENDING")
        # TB Hội đồng (50%) chia cho 4 thành viên còn lại = 8.5 (KHÔNG trộn 7.5 của GVPB vào TB Hội đồng)
        # Tổng điểm = 0.3 * 8.5 + 0.2 * 7.5 + 0.5 * 8.5 = 8.30
        summary = self.proj.final_grade_summary
        self.assertEqual(summary.reviewer_score, 7.5)
        self.assertEqual(summary.council_avg_score, 8.5)
        self.assertEqual(summary.final_score_10, 8.3)

        # Chair ends turn -> transitions cleanly to PASSED since 5/5 scored + summary exists
        self.client.force_authenticate(user=self.chair.user)
        end_res = self.client.post(
            "/app/council/chair/set-defense-status/",
            {"council_id": self.council.id, "project_id": self.proj.id, "defense_status": "DEFENDED"},
            format="json",
        )
        self.assertEqual(end_res.status_code, status.HTTP_200_OK)
        self.proj.refresh_from_db()
        self.assertEqual(self.proj.status, "PASSED")

        # Terminal means terminal: neither restart nor reset-to-waiting is allowed.
        restart_res = self.client.post(
            "/app/council/chair/set-defense-status/",
            {"council_id": self.council.id, "project_id": self.proj.id, "defense_status": "DEFENDING"},
            format="json",
        )
        self.assertEqual(restart_res.status_code, status.HTTP_409_CONFLICT)
        reset_res = self.client.post(
            "/app/council/chair/set-defense-status/",
            {"council_id": self.council.id, "project_id": self.proj.id, "defense_status": "WAITING"},
            format="json",
        )
        self.assertEqual(reset_res.status_code, status.HTTP_409_CONFLICT)
        self.proj.refresh_from_db()
        self.assertEqual(self.proj.status, "PASSED")

        # Even if another flow resets status to DEFENSE_READY, a fully-scored
        # project must NOT be able to start a new defense turn.
        type(self.proj).objects.filter(pk=self.proj.pk).update(status="DEFENSE_READY")
        reopen_res = self.client.post(
            "/app/council/chair/set-defense-status/",
            {"council_id": self.council.id, "project_id": self.proj.id, "defense_status": "DEFENDING"},
            format="json",
        )
        self.assertEqual(reopen_res.status_code, status.HTTP_409_CONFLICT)
        self.proj.refresh_from_db()
        self.assertEqual(self.proj.status, "DEFENSE_READY")
        type(self.proj).objects.filter(pk=self.proj.pk).update(status="PASSED")

        # Lock council -> live-session MUST return 200 (not 500 AttributeError on locked_at)
        lock_res = self.client.post(
            "/app/council/toggle-lock/",
            {"council_id": self.council.id, "lock": True},
            format="json",
        )
        self.assertEqual(lock_res.status_code, status.HTTP_200_OK)

        live_res = self.client.get(
            f"/app/council/live-session/?council_id={self.council.id}&batch_id={self.batch.id}"
        )
        self.assertEqual(live_res.status_code, status.HTTP_200_OK)
        self.assertTrue(live_res.data["council"]["is_locked"])

        # Export consolidated report -> 200 Excel (no ProgrammingError on missing legacy table)
        export_res = self.client.get("/app/export/consolidated-report/")
        self.assertEqual(export_res.status_code, status.HTTP_200_OK)
        self.assertIn("spreadsheetml.sheet", export_res["Content-Type"])

        # Export minutes PDF with 5/5 scores (including GVPB) -> 200 OK
        pdf_res = self.client.get(f"/app/council/{self.council.id}/export-minutes-pdf/")
        self.assertEqual(pdf_res.status_code, status.HTTP_200_OK)
        self.assertEqual(pdf_res["Content-Type"], "application/pdf")

        # Supervisor Excel progress report -> 200 OK (no ProgrammingError on missing legacy table)
        self.client.force_authenticate(user=self.sup.user)
        sup_rep_res = self.client.get("/app/export/report/")
        self.assertEqual(sup_rep_res.status_code, status.HTTP_200_OK)
        self.assertIn("spreadsheetml.sheet", sup_rep_res["Content-Type"])

        # Student profile exposes full grade breakdown & names for UTCEvaluationSheetModal
        self.client.force_authenticate(user=self.st_user)
        prof_res = self.client.get("/app/student/profile/")
        self.assertEqual(prof_res.status_code, status.HTTP_200_OK)
        gp = prof_res.data["graduation_project"]
        self.assertIn("Long", gp["reviewer_name"])
        self.assertEqual(gp["council_name"], "Hội đồng 1")
        self.assertIn("Long", gp["council_chair_name"])
        self.assertEqual(gp["final_grade"]["reviewer_score"], 7.5)
        self.assertEqual(gp["final_grade"]["council_avg_score"], 8.5)
        self.assertEqual(gp["final_grade"]["final_score_10"], 8.3)
        self.assertEqual(gp["final_grade"]["final_letter_grade"], "B+")

    def test_gvpb_scoring_last_after_defended_persists_when_notification_pref_table_missing(self):
        """
        Hồi quy lỗi production trên Neon PostgreSQL:
        - SV đã kết thúc bảo vệ (status=DEFENDED), 4/5 thành viên đã chấm, còn lại GVPB (5/5).
        - Bảng legacy app_notificationpreference KHÔNG tồn tại trên Neon.
        - Khi GVPB chấm cuối cùng (đủ 5/5 -> chuyển PASSED + gửi thông báo), phiếu chấm,
          reviewer_score, ma trận điểm (5/5) và chốt điểm PHẢI được lưu bền vững, không bị rollback!
        """
        from unittest.mock import patch
        from django.db import ProgrammingError
        from app.models import Notification
        from app import legacy_compat

        self.proj.status = "DEFENDED"
        self.proj.supervisor_score = 7.0
        self.proj.reviewer_score = None
        self.proj.save(update_fields=["status", "supervisor_score", "reviewer_score"])

        # 4 thành viên không phải GVPB chấm trước (8.0, 8.0, 7.7, 7.8 -> TB = 7.88)
        four_scores = [
            (self.sec1, 2.5, 2.5, 1.5, 1.5),
            (self.sec2, 2.5, 2.5, 1.5, 1.5),
            (self.mem1, 2.5, 2.5, 1.5, 1.2),
            (self.mem2, 2.5, 2.5, 1.5, 1.3),
        ]
        for sup, p, c, q, d in four_scores:
            self.client.force_authenticate(user=sup.user)
            r = self.client.post(
                "/app/council/submit-score/",
                {
                    "council_id": self.council.id,
                    "project_id": self.proj.id,
                    "score_presentation": p,
                    "score_content": c,
                    "score_qa": q,
                    "score_demo": d,
                },
                format="json",
            )
            self.assertEqual(r.status_code, status.HTTP_200_OK)

        # Giả lập Neon PostgreSQL: app_notificationpreference không tồn tại
        # (nếu code vẫn truy vấn bảng này -> nổ ProgrammingError để test bắt ngay)
        legacy_compat.reset_cache()
        with patch.object(legacy_compat, "legacy_table_exists", return_value=False), patch(
            "app.services.NotificationPreference.objects.get_or_create",
            side_effect=ProgrammingError('relation "app_notificationpreference" does not exist'),
        ) as mock_pref:
            self.client.force_authenticate(user=self.chair.user)
            res = self.client.post(
                "/app/council/submit-score/",
                {
                    "council_id": self.council.id,
                    "project_id": self.proj.id,
                    "score_presentation": 2.5,
                    "score_content": 2.5,
                    "score_qa": 1.5,
                    "score_demo": 1.5,
                },
                format="json",
            )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("is_reviewer_score"))
        self.assertIn("Tự động ghi nhận làm điểm GVPB 20%", res.data.get("message", ""))
        mock_pref.assert_not_called()

        # Xác nhận dữ liệu thực sự đã lưu vào DB
        self.proj.refresh_from_db()
        self.assertEqual(self.proj.reviewer_score, 8.0)
        self.assertEqual(self.proj.status, "PASSED")
        self.assertEqual(CouncilLiveScore.objects.filter(project=self.proj).count(), 5)
        self.assertTrue(
            CouncilLiveScore.objects.filter(project=self.proj, member=self.m_chair, total_score=8.0).exists()
        )
        summary = FinalGradeSummary.objects.get(project=self.proj)
        self.assertEqual(summary.reviewer_score, 8.0)
        self.assertEqual(summary.council_avg_score, 7.88)
        self.assertEqual(summary.final_score_10, 7.64)
        self.assertTrue(
            Notification.objects.filter(user=self.st_user, notification_type="evaluation_completed").exists()
        )

        # Ma trận điểm trên live-session phải hiện 5/5 và GVPB đã chấm 8.0đ
        live_res = self.client.get(
            f"/app/council/live-session/?council_id={self.council.id}&batch_id={self.batch.id}"
        )
        self.assertEqual(live_res.status_code, status.HTTP_200_OK)
        p_payload = live_res.data["projects"][0]
        self.assertEqual(p_payload["scoring_summary"]["submitted_count"], 5)
        self.assertEqual(p_payload["scoring_summary"]["total_eligible_members"], 5)
        gvpb_row = next(
            m for m in p_payload["scoring_summary"]["members_breakdown"] if m["member_id"] == self.m_chair.id
        )
        self.assertTrue(gvpb_row["is_reviewer"])
        self.assertTrue(gvpb_row["has_submitted"])
        self.assertEqual(gvpb_row["total_score"], 8.0)

        # Chốt điểm / Khóa điểm hội đồng phải thành công 200 OK
        with patch.object(legacy_compat, "legacy_table_exists", return_value=False):
            fin_res = self.client.post(
                "/app/council/finalize-scores/",
                {"council_id": self.council.id},
                format="json",
            )
        self.assertEqual(fin_res.status_code, status.HTTP_200_OK)
        self.council.refresh_from_db()
        self.assertTrue(self.council.is_finalized)

    def test_notification_error_never_rolls_back_submitted_score_or_poisons_atomic(self):
        """Lỗi khi gửi thông báo (hoặc truy vấn legacy table) tuyệt đối không được rollback điểm đã chấm."""
        from unittest.mock import patch
        from django.db import ProgrammingError, transaction
        from app.services import NotificationService
        from app import legacy_compat

        # 1) Savepoint isolation trong get_user_preferences ngay cả khi table check trả True nhưng query lỗi
        with transaction.atomic():
            with patch.object(legacy_compat, "legacy_table_exists", return_value=True), patch(
                "app.services.NotificationPreference.objects.get_or_create",
                side_effect=ProgrammingError("simulated db error"),
            ):
                prefs = NotificationService.get_user_preferences(self.st_user)
            self.assertIsNone(prefs)
            # Transaction bên ngoài vẫn sống và chạy query bình thường
            self.assertTrue(GraduationProject.objects.filter(pk=self.proj.pk).exists())

        # 2) Lỗi ở NotificationService.create_notification khi GVPB chấm cuối vẫn không làm mất điểm
        self.proj.status = "DEFENDED"
        self.proj.reviewer_score = None
        self.proj.save(update_fields=["status", "reviewer_score"])
        for sup in (self.sec1, self.sec2, self.mem1, self.mem2):
            CouncilLiveScore.objects.create(
                council=self.council,
                project=self.proj,
                member=CouncilMember.objects.get(council=self.council, supervisor=sup),
                score_presentation=2.5,
                score_content=2.5,
                score_qa=1.5,
                score_demo=1.5,
            )

        with patch.object(NotificationService, "create_notification", side_effect=RuntimeError("notify failed")):
            self.client.force_authenticate(user=self.chair.user)
            res = self.client.post(
                "/app/council/submit-score/",
                {
                    "council_id": self.council.id,
                    "project_id": self.proj.id,
                    "score_presentation": 2.5,
                    "score_content": 2.5,
                    "score_qa": 1.5,
                    "score_demo": 1.5,
                },
                format="json",
            )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.proj.refresh_from_db()
        self.assertEqual(self.proj.reviewer_score, 8.0)
        self.assertEqual(self.proj.status, "PASSED")
        self.assertEqual(CouncilLiveScore.objects.filter(project=self.proj).count(), 5)

"""Tests cho các mở rộng GĐ6: validate điểm, cổng trạng thái, chốt điểm, kết luận,
biên bản, sắp thứ tự, lịch sử điểm, chỉnh sửa sau bảo vệ và phúc khảo."""
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from app.models import (
    AcademicBatch,
    CouncilLiveScore,
    CouncilMember,
    CustomUser,
    DefenseCouncil,
    DefenseMinutes,
    EvaluationPolicy,
    GradeAppeal,
    GraduationProject,
    ScoreChangeLog,
    Student,
    Supervisor,
)


class GD6ExtensionsTests(APITestCase):
    client: APIClient

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.batch = AcademicBatch.objects.create(
            batch_code="GD6_EXT_2026", batch_name="Đợt GĐ6 mở rộng",
            current_stage="PHASE_6_DEFENSE", is_active=True,
        )
        EvaluationPolicy.objects.create(
            batch=self.batch, weight_supervisor=0.3, weight_reviewer=0.2, weight_council=0.5
        )
        self.sup = self._make_sup("ext_gvhd")
        self.reviewer = self._make_sup("ext_gvpb")
        self.chair = self._make_sup("ext_chair")
        self.sec = self._make_sup("ext_sec")
        self.mem = self._make_sup("ext_mem")
        self.outsider = self._make_sup("ext_out")

        self.st_user = CustomUser.objects.create_user(
            username="888000001", password="x", first_name="A", last_name="Nguyễn", user_type="student"
        )
        self.st = Student.objects.create(user=self.st_user, registration_no="888000001", academic_batch=self.batch)
        self.admin = CustomUser.objects.create_user(
            username="ext_admin", password="x", user_type="admin", is_staff=True
        )

        self.council = DefenseCouncil.objects.create(
            batch=self.batch, council_number=61, council_name="Hội đồng 61", defense_room="P601"
        )
        self.m_chair = CouncilMember.objects.create(council=self.council, supervisor=self.chair, user=self.chair.user, role="CHAIR")
        self.m_sec = CouncilMember.objects.create(council=self.council, supervisor=self.sec, user=self.sec.user, role="SECRETARY")
        self.m_mem = CouncilMember.objects.create(council=self.council, supervisor=self.mem, user=self.mem.user, role="MEMBER")

        self.proj = GraduationProject.objects.create(
            student=self.st, supervisor=self.sup, reviewer=self.reviewer, council=self.council,
            batch=self.batch, topic_title_vi="Đề tài mở rộng GĐ6", status="DEFENSE_READY",
            is_eligible_for_defense=True, supervisor_score=8.0, reviewer_score=8.0,
        )

    # ---------------------------------------------------------------- helpers
    def _make_sup(self, username):
        user = CustomUser.objects.create_user(
            username=username, password="x", first_name=username, last_name="GV", user_type="supervisor"
        )
        return Supervisor.objects.create(user=user, supervisor_id=username.upper(), department_name="CNTT")

    def _score_payload(self, **overrides):
        data = {
            "council_id": self.council.id, "project_id": self.proj.id,
            "score_presentation": 2.5, "score_content": 2.5, "score_qa": 1.5, "score_demo": 1.5,
        }
        data.update(overrides)
        return data

    def _score_all(self, total_parts=(2.5, 2.5, 1.5, 1.5)):
        for m in (self.m_chair, self.m_sec, self.m_mem):
            CouncilLiveScore.objects.create(
                council=self.council, project=self.proj, member=m,
                score_presentation=total_parts[0], score_content=total_parts[1],
                score_qa=total_parts[2], score_demo=total_parts[3],
            )

    def _set_status(self, value):
        self.proj.status = value
        self.proj.save(update_fields=["status"])

    # ------------------------------------------------------- submit-score
    def test_submit_score_rejects_out_of_scale_and_invalid_values(self):
        self._set_status("DEFENDING")
        self.client.force_authenticate(user=self.sec.user)
        for bad in (
            {"score_presentation": 3.5},
            {"score_qa": 2.1},
            {"score_demo": -0.5},
            {"score_content": "NaN"},
            {"score_content": "abc"},
        ):
            res = self.client.post("/app/council/submit-score/", self._score_payload(**bad), format="json")
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, bad)
        self.assertFalse(CouncilLiveScore.objects.filter(project=self.proj).exists())

    def test_submit_score_requires_defending_or_defended(self):
        self.client.force_authenticate(user=self.sec.user)
        res = self.client.post("/app/council/submit-score/", self._score_payload(), format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

        self._set_status("DEFENDING")
        res = self.client.post("/app/council/submit-score/", self._score_payload(), format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(
            ScoreChangeLog.objects.filter(project=self.proj, change_type="COUNCIL_SCORE").exists()
        )

    def test_submit_score_blocked_when_council_finalized(self):
        self._set_status("DEFENDED")
        self.council.is_finalized = True
        self.council.save(update_fields=["is_finalized"])
        self.client.force_authenticate(user=self.sec.user)
        res = self.client.post("/app/council/submit-score/", self._score_payload(), format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ----------------------------------------------------- finalize / lock
    def test_finalize_blocked_while_defending(self):
        self._set_status("DEFENDING")
        self._score_all()
        self.client.force_authenticate(user=self.chair.user)
        res = self.client.post("/app/council/finalize-scores/", {"council_id": self.council.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

    def test_finalize_promotes_defended_project(self):
        self._set_status("DEFENDED")
        self._score_all()
        self.client.force_authenticate(user=self.chair.user)
        res = self.client.post("/app/council/finalize-scores/", {"council_id": self.council.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.proj.refresh_from_db()
        self.council.refresh_from_db()
        self.assertEqual(self.proj.status, "PASSED")
        self.assertIsNotNone(self.proj.defense_ended_at)
        self.assertTrue(self.council.is_finalized)
        self.assertEqual(self.council.locked_by, self.chair.user)

    def test_finalize_requires_all_eligible_scores(self):
        self._set_status("DEFENDED")
        CouncilLiveScore.objects.create(
            council=self.council, project=self.proj, member=self.m_chair,
            score_presentation=2, score_content=2, score_qa=1, score_demo=1,
        )
        self.client.force_authenticate(user=self.chair.user)
        res = self.client.post("/app/council/finalize-scores/", {"council_id": self.council.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_non_admin_cannot_unlock_finalized_council(self):
        self.council.is_finalized = True
        self.council.save(update_fields=["is_finalized"])
        self.client.force_authenticate(user=self.chair.user)
        res = self.client.post("/app/council/toggle-lock/", {"council_id": self.council.id, "lock": "false"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            "/app/council/toggle-lock/",
            {"council_id": self.council.id, "lock": False, "reason": "Phúc khảo"}, format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.council.refresh_from_db()
        self.assertFalse(self.council.is_finalized)
        self.assertTrue(ScoreChangeLog.objects.filter(council=self.council, change_type="COUNCIL_UNLOCK").exists())

    # ------------------------------------------------------ assign-project
    def test_assign_project_permission(self):
        other = DefenseCouncil.objects.create(
            batch=self.batch, council_number=62, council_name="Hội đồng 62", defense_room="P602"
        )
        # Thành viên thường không được chuyển đồ án
        self.client.force_authenticate(user=self.mem.user)
        res = self.client.post("/app/council/assign-project/", {"project_id": self.proj.id, "council_id": other.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Đang bảo vệ -> 409 kể cả với admin
        self._set_status("DEFENDING")
        self.client.force_authenticate(user=self.admin)
        res = self.client.post("/app/council/assign-project/", {"project_id": self.proj.id, "council_id": other.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

        self._set_status("DEFENSE_READY")
        res = self.client.post("/app/council/assign-project/", {"project_id": self.proj.id, "council_id": other.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.proj.refresh_from_db()
        self.assertEqual(self.proj.council_id, other.id)

    # ------------------------------------------------------------ outcome
    def test_outcome_endpoint(self):
        url = f"/app/council/projects/{self.proj.id}/outcome/"
        self.client.force_authenticate(user=self.mem.user)
        res = self.client.post(url, {"outcome": "PASSED"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.sec.user)
        res = self.client.post(url, {"outcome": "PASSED"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)  # chưa bảo vệ xong

        self._set_status("PASSED")
        res = self.client.post(url, {"outcome": "FAILED"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)  # mâu thuẫn với điểm

        res = self.client.post(url, {"outcome": "PASSED_WITH_REVISIONS"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)  # thiếu yêu cầu/hạn

        past = (timezone.localdate() - timedelta(days=1)).isoformat()
        res = self.client.post(url, {
            "outcome": "PASSED_WITH_REVISIONS", "revision_requirements": "Sửa chương 3", "revision_deadline": past,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        future = (timezone.localdate() + timedelta(days=7)).isoformat()
        res = self.client.post(url, {
            "outcome": "PASSED_WITH_REVISIONS", "revision_requirements": "Sửa chương 3", "revision_deadline": future,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.proj.refresh_from_db()
        self.assertEqual(self.proj.defense_outcome, "PASSED_WITH_REVISIONS")
        self.assertEqual(self.proj.revision_deadline.isoformat(), future)
        self.assertTrue(ScoreChangeLog.objects.filter(project=self.proj, change_type="OUTCOME").exists())

    # ------------------------------------------------------------ minutes
    def test_minutes_get_and_put(self):
        url = f"/app/council/projects/{self.proj.id}/minutes/"
        self.client.force_authenticate(user=self.outsider.user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.mem.user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)
        res = self.client.put(url, {"questions": "Q1"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.sec.user)
        res = self.client.put(url, {"questions": "Q1", "answers": "A1", "conclusion": "Tốt"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["questions"], "Q1")
        self.assertEqual(DefenseMinutes.objects.get(project=self.proj).conclusion, "Tốt")

        self.council.is_finalized = True
        self.council.save(update_fields=["is_finalized"])
        res = self.client.put(url, {"questions": "Q2"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

    # ------------------------------------------------------------ reorder
    def test_reorder_projects(self):
        st2_user = CustomUser.objects.create_user(username="888000002", password="x", user_type="student")
        st2 = Student.objects.create(user=st2_user, registration_no="888000002", academic_batch=self.batch)
        proj2 = GraduationProject.objects.create(
            student=st2, supervisor=self.sup, council=self.council, batch=self.batch,
            topic_title_vi="Đề tài 2", status="DEFENSE_READY",
        )
        self.client.force_authenticate(user=self.mem.user)
        res = self.client.post("/app/council/reorder/", {"council_id": self.council.id, "project_ids": [proj2.id, self.proj.id]}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.chair.user)
        res = self.client.post("/app/council/reorder/", {"council_id": self.council.id, "project_ids": [proj2.id, proj2.id]}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        res = self.client.post("/app/council/reorder/", {"council_id": self.council.id, "project_ids": [proj2.id, self.proj.id]}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        proj2.refresh_from_db()
        self.proj.refresh_from_db()
        self.assertLess(proj2.defense_order, self.proj.defense_order)

    # ------------------------------------------------------ score history
    def test_score_history_visibility(self):
        self._set_status("DEFENDING")
        self.client.force_authenticate(user=self.sec.user)
        self.client.post("/app/council/submit-score/", self._score_payload(), format="json")

        url = f"/app/council/projects/{self.proj.id}/score-history/"
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res.data["items"]), 1)

        self.client.force_authenticate(user=self.st_user)
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.outsider.user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

    # ------------------------------------------- revision & supervisor approve
    def test_revision_flow(self):
        self.client.force_authenticate(user=self.st_user)
        res = self.client.post("/app/student/revision/", {"revision_note": "Đã sửa toàn bộ chương 3"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

        self.proj.status = "PASSED"
        self.proj.defense_outcome = "PASSED_WITH_REVISIONS"
        self.proj.revision_requirements = "Sửa chương 3"
        self.proj.revision_deadline = timezone.localdate() + timedelta(days=5)
        self.proj.save()

        # GVHD duyệt khi SV chưa nộp -> 409
        self.client.force_authenticate(user=self.sup.user)
        url = f"/app/supervisor/projects/{self.proj.id}/approve-revision/"
        self.assertEqual(self.client.post(url, {"approved": True}, format="json").status_code, status.HTTP_409_CONFLICT)

        self.client.force_authenticate(user=self.st_user)
        self.assertEqual(
            self.client.post("/app/student/revision/", {"revision_note": "ngắn"}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        res = self.client.post("/app/student/revision/", {"revision_note": "Đã sửa toàn bộ chương 3"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        # GV khác không được duyệt
        self.client.force_authenticate(user=self.outsider.user)
        self.assertEqual(self.client.post(url, {"approved": True}, format="json").status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.sup.user)
        res = self.client.post(url, {"approved": True}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.proj.refresh_from_db()
        self.assertIsNotNone(self.proj.revision_approved_at)

        self.client.force_authenticate(user=self.st_user)
        res = self.client.post("/app/student/revision/", {"revision_note": "Nộp lại thêm lần nữa"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

    # ------------------------------------------------------------ appeals
    def test_appeals_one_pending_at_a_time(self):
        self.client.force_authenticate(user=self.st_user)
        payload = {"appeal_type": "REVIEW", "reason": "Em đề nghị phúc khảo điểm hội đồng"}
        self.assertEqual(self.client.post("/app/student/appeals/", payload, format="json").status_code, status.HTTP_409_CONFLICT)

        self._set_status("FAILED")
        self.assertEqual(
            self.client.post("/app/student/appeals/", {"appeal_type": "REVIEW", "reason": "ngắn"}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post("/app/student/appeals/", {"appeal_type": "XYZ", "reason": payload["reason"]}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        res = self.client.post("/app/student/appeals/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        res = self.client.post("/app/student/appeals/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

        res = self.client.get("/app/student/appeals/")
        self.assertEqual(len(res.data["items"]), 1)
        self.assertEqual(GradeAppeal.objects.filter(project=self.proj, status="PENDING").count(), 1)

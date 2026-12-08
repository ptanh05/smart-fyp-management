"""
GĐ6 mở rộng: kết luận Hội đồng, nội dung biên bản, thứ tự bảo vệ, lịch sử điểm,
chỉnh sửa sau bảo vệ và phúc khảo / xin bảo vệ lại.
"""
import logging
from datetime import date

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    CouncilMember,
    DefenseCouncil,
    DefenseMinutes,
    GradeAppeal,
    GraduationProject,
    ScoreChangeLog,
)
from .services import NotificationService
from .views_utc import (
    DEFENSE_FINISHED_STATUSES,
    _can_manage_council,
    _is_admin_like,
)

logger = logging.getLogger(__name__)

OUTCOME_LABELS = dict(GraduationProject.DEFENSE_OUTCOME_CHOICES)


def _user_name(user):
    if not user:
        return None
    return user.get_full_name() or user.username


def _notify(user, title, message, action_url=None):
    if not user:
        return
    try:
        kwargs = {"user": user, "notification_type": "general", "title": title, "message": message}
        if action_url:
            kwargs["action_url"] = action_url
        NotificationService.create_notification(**kwargs)
    except Exception as exc:  # pragma: no cover - không để thông báo làm hỏng luồng chính
        logger.warning("GĐ6 notification failed: %s", exc)


def _get_project_with_council(project_id):
    project = get_object_or_404(
        GraduationProject.objects.select_related("council__batch", "batch", "student__user", "supervisor__user", "reviewer__user"),
        pk=project_id,
    )
    return project


def _serialize_minutes(minutes):
    if not minutes:
        return {"questions": "", "answers": "", "conclusion": "", "updated_at": None, "updated_by_name": None}
    return {
        "questions": minutes.questions,
        "answers": minutes.answers,
        "conclusion": minutes.conclusion,
        "updated_at": minutes.updated_at,
        "updated_by_name": _user_name(minutes.updated_by),
    }


def _serialize_revision(project):
    return {
        "project_id": project.id,
        "status": project.status,
        "defense_outcome": project.defense_outcome,
        "defense_outcome_label": OUTCOME_LABELS.get(project.defense_outcome or "", ""),
        "revision_requirements": project.revision_requirements,
        "revision_deadline": project.revision_deadline,
        "revision_submitted_at": project.revision_submitted_at,
        "revision_note": project.revision_note,
        "revision_approved_at": project.revision_approved_at,
    }


def serialize_appeal(appeal):
    return {
        "id": appeal.id,
        "project_id": appeal.project_id,
        "appeal_type": appeal.appeal_type,
        "appeal_type_label": appeal.get_appeal_type_display(),
        "reason": appeal.reason,
        "status": appeal.status,
        "status_label": appeal.get_status_display(),
        "decision_note": appeal.decision_note,
        "decided_by_name": _user_name(appeal.decided_by),
        "decided_at": appeal.decided_at,
        "created_at": appeal.created_at,
    }


def student_gd6_payload(project):
    """Bổ sung cho student/profile -> graduation_project."""
    if not project:
        return {}
    data = _serialize_revision(project)
    data.pop("project_id", None)
    data.pop("status", None)
    data["appeals"] = [serialize_appeal(a) for a in project.grade_appeals.select_related("decided_by").all()]
    return data


# ------------------------------------------------------------------------------
# 1. Kết luận của Hội đồng (Đạt / Đạt - yêu cầu chỉnh sửa / Không đạt)
# ------------------------------------------------------------------------------
class CouncilProjectOutcomeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        project = _get_project_with_council(project_id)
        council = project.council
        if not council:
            return Response({"detail": "Đồ án chưa được phân vào Hội đồng."}, status=status.HTTP_400_BAD_REQUEST)
        batch = council.batch or project.batch
        if batch and getattr(batch, "is_closed", False):
            return Response({"detail": "Đợt đồ án đã đóng, không thể thay đổi kết luận Hội đồng."}, status=status.HTTP_409_CONFLICT)
        if not _can_manage_council(request.user, council):
            return Response(
                {"detail": "Chỉ Chủ tịch hoặc Thư ký Hội đồng mới được ghi kết luận."},
                status=status.HTTP_403_FORBIDDEN,
            )

        outcome = str(request.data.get("outcome") or "").upper()
        if outcome not in {"PASSED", "PASSED_WITH_REVISIONS", "FAILED"}:
            return Response(
                {"detail": "Kết luận phải là PASSED, PASSED_WITH_REVISIONS hoặc FAILED."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if project.status not in DEFENSE_FINISHED_STATUSES:
            return Response(
                {"detail": "Chỉ ghi kết luận sau khi sinh viên đã bảo vệ xong.", "error": "defense_not_finished"},
                status=status.HTTP_409_CONFLICT,
            )
        # Kết luận phải nhất quán với kết quả điểm (nếu đã có)
        if project.status == "FAILED" and outcome != "FAILED":
            return Response(
                {"detail": "Điểm tổng kết của sinh viên không đạt, kết luận phải là 'Không đạt'."},
                status=status.HTTP_409_CONFLICT,
            )
        if project.status == "PASSED" and outcome == "FAILED":
            return Response(
                {"detail": "Điểm tổng kết của sinh viên đạt. Muốn đánh trượt cần xử lý qua phúc khảo/Admin."},
                status=status.HTTP_409_CONFLICT,
            )

        requirements = str(request.data.get("revision_requirements") or "").strip()
        deadline_raw = request.data.get("revision_deadline")
        deadline = None
        if outcome == "PASSED_WITH_REVISIONS":
            if not requirements:
                return Response({"detail": "Vui lòng nhập nội dung yêu cầu chỉnh sửa."}, status=status.HTTP_400_BAD_REQUEST)
            try:
                deadline = date.fromisoformat(str(deadline_raw))
            except (TypeError, ValueError):
                return Response(
                    {"detail": "Hạn nộp bản chỉnh sửa không hợp lệ (định dạng YYYY-MM-DD)."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            from .utils.batch_progress import vietnam_local_date
            if deadline < vietnam_local_date():
                return Response({"detail": "Hạn nộp bản chỉnh sửa phải từ hôm nay trở đi."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            requirements = ""

        with transaction.atomic():
            old = {
                "defense_outcome": project.defense_outcome,
                "revision_requirements": project.revision_requirements,
                "revision_deadline": project.revision_deadline,
            }
            project.defense_outcome = outcome
            project.revision_requirements = requirements
            project.revision_deadline = deadline
            if outcome != "PASSED_WITH_REVISIONS" or requirements != (old.get("revision_requirements") or ""):
                project.revision_submitted_at = None
                project.revision_note = ""
                project.revision_approved_at = None
            project.save(update_fields=[
                "defense_outcome", "revision_requirements", "revision_deadline",
                "revision_submitted_at", "revision_note", "revision_approved_at",
            ])
            ScoreChangeLog.record(
                "OUTCOME", project=project, council=council, changed_by=request.user,
                old=old, new={"defense_outcome": outcome, "revision_requirements": requirements, "revision_deadline": deadline},
            )

        if project.student and project.student.user:
            msg = f"Hội đồng {council.council_name} kết luận: {OUTCOME_LABELS[outcome]}."
            if outcome == "PASSED_WITH_REVISIONS":
                msg += f" Hạn nộp bản chỉnh sửa: {deadline.strftime('%d/%m/%Y')}."
            _notify(project.student.user, "Kết luận của Hội đồng bảo vệ", msg, action_url="/student/dashboard")

        return Response({
            "message": f"Đã ghi kết luận: {OUTCOME_LABELS[outcome]}.",
            "project_id": project.id,
            "defense_outcome": project.defense_outcome,
            "status": project.status,
            "revision_requirements": project.revision_requirements,
            "revision_deadline": project.revision_deadline,
        }, status=status.HTTP_200_OK)


# ------------------------------------------------------------------------------
# 2. Nội dung biên bản (câu hỏi / trả lời / kết luận)
# ------------------------------------------------------------------------------
class CouncilProjectMinutesAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def _check_access(self, request, project):
        council = project.council
        if not council:
            return None, Response({"detail": "Đồ án chưa được phân vào Hội đồng."}, status=status.HTTP_400_BAD_REQUEST)
        is_member = CouncilMember.objects.filter(council=council, user=request.user).exists()
        if not is_member and not _is_admin_like(request.user):
            return None, Response(
                {"detail": "Chỉ thành viên Hội đồng mới được xem biên bản."}, status=status.HTTP_403_FORBIDDEN
            )
        return council, None

    def get(self, request, project_id):
        project = _get_project_with_council(project_id)
        council, err = self._check_access(request, project)
        if err:
            return err
        minutes = DefenseMinutes.objects.filter(project=project).select_related("updated_by").first()
        return Response(_serialize_minutes(minutes), status=status.HTTP_200_OK)

    def put(self, request, project_id):
        project = _get_project_with_council(project_id)
        council, err = self._check_access(request, project)
        if err:
            return err
        if not _can_manage_council(request.user, council):
            return Response(
                {"detail": "Chỉ Thư ký hoặc Chủ tịch Hội đồng mới được ghi biên bản."}, status=status.HTTP_403_FORBIDDEN
            )
        if council.is_finalized:
            return Response(
                {"detail": "Hội đồng đã chốt điểm, biên bản ở chế độ chỉ đọc.", "error": "council_finalized"},
                status=status.HTTP_409_CONFLICT,
            )
        fields = {}
        for key in ("questions", "answers", "conclusion"):
            val = request.data.get(key, None)
            if val is not None:
                val = str(val)
                if len(val) > 20000:
                    return Response({"detail": f"Nội dung '{key}' quá dài."}, status=status.HTTP_400_BAD_REQUEST)
                fields[key] = val
        minutes, _ = DefenseMinutes.objects.get_or_create(project=project, defaults={"council": council})
        for key, val in fields.items():
            setattr(minutes, key, val)
        minutes.council = council
        minutes.updated_by = request.user
        minutes.save()
        return Response(_serialize_minutes(minutes), status=status.HTTP_200_OK)

    patch = put


# ------------------------------------------------------------------------------
# 3. Sắp xếp thứ tự bảo vệ
# ------------------------------------------------------------------------------
class CouncilReorderProjectsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        council = get_object_or_404(DefenseCouncil, pk=request.data.get("council_id"))
        if not _can_manage_council(request.user, council):
            return Response(
                {"detail": "Chỉ Chủ tịch hoặc Thư ký Hội đồng mới được sắp xếp thứ tự bảo vệ."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if council.is_finalized:
            return Response(
                {"detail": "Hội đồng đã chốt điểm, không thể sắp xếp lại.", "error": "council_finalized"},
                status=status.HTTP_409_CONFLICT,
            )
        raw_ids = request.data.get("project_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            return Response({"detail": "project_ids phải là danh sách id đồ án."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            ids = [int(x) for x in raw_ids]
        except (TypeError, ValueError):
            return Response({"detail": "project_ids không hợp lệ."}, status=status.HTTP_400_BAD_REQUEST)
        if len(set(ids)) != len(ids):
            return Response({"detail": "project_ids bị trùng lặp."}, status=status.HTTP_400_BAD_REQUEST)

        council_ids = set(GraduationProject.objects.filter(council=council).values_list("id", flat=True))
        if not set(ids).issubset(council_ids):
            return Response({"detail": "Có đồ án không thuộc Hội đồng này."}, status=status.HTTP_400_BAD_REQUEST)
        # Đồ án không có trong danh sách được xếp cuối, giữ thứ tự cũ
        remaining = list(
            GraduationProject.objects.filter(council=council).exclude(id__in=ids)
            .order_by("defense_order", "id").values_list("id", flat=True)
        )
        final_order = ids + remaining
        with transaction.atomic():
            for idx, pid in enumerate(final_order, 1):
                GraduationProject.objects.filter(pk=pid).update(defense_order=idx)
        return Response({
            "message": "Đã cập nhật thứ tự bảo vệ.",
            "order": [{"project_id": pid, "defense_order": idx} for idx, pid in enumerate(final_order, 1)],
        }, status=status.HTTP_200_OK)


# ------------------------------------------------------------------------------
# 4. Lịch sử thay đổi điểm
# ------------------------------------------------------------------------------
def _redact_score_snapshot(val):
    import json as _json

    was_str = False
    parsed = val
    if isinstance(val, str):
        raw_s = val.strip()
        if not raw_s or raw_s[0] not in ("{", "["):
            return val
        try:
            parsed = _json.loads(raw_s)
            was_str = True
        except Exception:
            return val

    _SECRET_KEYS = {"member", "member_name", "evaluator", "evaluator_name", "examiner", "examiner_name", "changed_by_name"}

    def _clean(obj):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k in _SECRET_KEYS:
                    continue
                if k == "member_scores" and isinstance(v, list):
                    out[k] = [
                        {mk: mv for mk, mv in entry.items() if mk not in _SECRET_KEYS}
                        if isinstance(entry, dict) else entry
                        for entry in v
                    ]
                else:
                    out[k] = _clean(v)
            return out
        if isinstance(obj, list):
            return [_clean(item) for item in obj]
        return obj

    cleaned = _clean(parsed)
    return _json.dumps(cleaned, ensure_ascii=False) if was_str else cleaned


class ProjectScoreHistoryAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = _get_project_with_council(project_id)
        user = request.user
        allowed = (
            _is_admin_like(user)
            or (project.student and project.student.user_id == user.id)
            or (project.supervisor and project.supervisor.user_id == user.id)
            or (project.reviewer and project.reviewer.user_id == user.id)
            or (project.council_id and CouncilMember.objects.filter(council_id=project.council_id, user=user).exists())
        )
        if not allowed:
            return Response({"detail": "Bạn không có quyền xem lịch sử điểm của đồ án này."}, status=status.HTTP_403_FORBIDDEN)

        logs = ScoreChangeLog.objects.filter(project=project).select_related("changed_by", "member")
        if project.council_id:
            # Bao gồm cả log khóa/mở khóa/mở lại của Hội đồng
            from django.db.models import Q
            logs = ScoreChangeLog.objects.filter(
                Q(project=project) | Q(project__isnull=True, council_id=project.council_id)
            ).select_related("changed_by", "member")
        is_student = bool(project.student and project.student.user_id == user.id)
        items = []
        for log in logs[:500]:
            items.append({
                "id": log.id,
                "change_type": log.change_type,
                "change_type_label": log.get_change_type_display(),
                "old_value": _redact_score_snapshot(log.old_value) if is_student else log.old_value,
                "new_value": _redact_score_snapshot(log.new_value) if is_student else log.new_value,
                "reason": log.reason,
                # Ẩn danh người chấm với sinh viên
                "changed_by_name": None if is_student else _user_name(log.changed_by),
                "member_role": log.member.role if log.member_id else None,
                "created_at": log.created_at,
            })
        return Response({"project_id": project.id, "items": items}, status=status.HTTP_200_OK)


# ------------------------------------------------------------------------------
# 5–6. Chỉnh sửa sau bảo vệ (SV nộp, GVHD duyệt)
# ------------------------------------------------------------------------------
def _student_project(request):
    student = getattr(request.user, "student_profile", None)
    if not student:
        return None, Response({"detail": "Chỉ dành cho sinh viên."}, status=status.HTTP_403_FORBIDDEN)
    project = (
        GraduationProject.objects.filter(student=student)
        .select_related("council", "supervisor__user")
        .order_by("-created_at").first()
    )
    if not project:
        return None, Response({"detail": "Bạn chưa có đồ án."}, status=status.HTTP_404_NOT_FOUND)
    return project, None


class StudentRevisionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project, err = _student_project(request)
        if err:
            return err
        return Response(_serialize_revision(project), status=status.HTTP_200_OK)

    def post(self, request):
        project, err = _student_project(request)
        if err:
            return err
        if project.defense_outcome != "PASSED_WITH_REVISIONS":
            return Response(
                {"detail": "Hội đồng không yêu cầu chỉnh sửa đối với đồ án của bạn."}, status=status.HTTP_409_CONFLICT
            )
        if project.revision_approved_at:
            return Response({"detail": "Bản chỉnh sửa đã được GVHD xác nhận."}, status=status.HTTP_409_CONFLICT)
        note = str(request.data.get("revision_note") or "").strip()
        if len(note) < 10:
            return Response(
                {"detail": "Vui lòng mô tả các nội dung đã chỉnh sửa (tối thiểu 10 ký tự)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        project.revision_note = note
        project.revision_submitted_at = timezone.now()
        project.save(update_fields=["revision_note", "revision_submitted_at"])
        from .utils.batch_progress import vietnam_local_date
        late = bool(project.revision_deadline and vietnam_local_date() > project.revision_deadline)
        if project.supervisor and project.supervisor.user:
            _notify(
                project.supervisor.user,
                "Sinh viên đã nộp bản chỉnh sửa sau bảo vệ",
                f"SV {project.student.user.get_full_name()} đã nộp bản chỉnh sửa theo yêu cầu Hội đồng"
                + (" (nộp muộn)." if late else "."),
            )
        data = _serialize_revision(project)
        data["is_late"] = late
        data["message"] = "Đã nộp bản chỉnh sửa. Vui lòng chờ GVHD xác nhận."
        return Response(data, status=status.HTTP_200_OK)


class SupervisorApproveRevisionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        project = _get_project_with_council(project_id)
        supervisor = getattr(request.user, "supervisor_profile", None)
        if not supervisor or project.supervisor_id != supervisor.id:
            return Response({"detail": "Chỉ GVHD của sinh viên mới được xác nhận bản chỉnh sửa."}, status=status.HTTP_403_FORBIDDEN)
        if project.defense_outcome != "PASSED_WITH_REVISIONS" or not project.revision_submitted_at:
            return Response({"detail": "Sinh viên chưa nộp bản chỉnh sửa."}, status=status.HTTP_409_CONFLICT)

        approved = request.data.get("approved", True)
        if isinstance(approved, str):
            approved = approved.strip().lower() in ["true", "1", "yes"]
        note = str(request.data.get("note") or "").strip()
        if approved:
            project.revision_approved_at = timezone.now()
            project.save(update_fields=["revision_approved_at"])
            title, msg = "Bản chỉnh sửa đã được xác nhận", "GVHD đã xác nhận bản chỉnh sửa sau bảo vệ của bạn."
        else:
            if not note:
                return Response({"detail": "Vui lòng nhập lý do yêu cầu sửa tiếp."}, status=status.HTTP_400_BAD_REQUEST)
            project.revision_submitted_at = None
            project.revision_approved_at = None
            project.save(update_fields=["revision_submitted_at", "revision_approved_at"])
            title, msg = "Bản chỉnh sửa cần bổ sung", f"GVHD yêu cầu chỉnh sửa tiếp: {note}"
        if project.student and project.student.user:
            _notify(project.student.user, title, msg)
        data = _serialize_revision(project)
        data["message"] = title
        return Response(data, status=status.HTTP_200_OK)


# ------------------------------------------------------------------------------
# 7. Phúc khảo / xin bảo vệ lại (phía sinh viên; Admin duyệt ở Admin portal)
# ------------------------------------------------------------------------------
class StudentGradeAppealAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project, err = _student_project(request)
        if err:
            return err
        items = [serialize_appeal(a) for a in project.grade_appeals.select_related("decided_by").all()]
        return Response({"items": items}, status=status.HTTP_200_OK)

    def post(self, request):
        project, err = _student_project(request)
        if err:
            return err
        if project.status not in {"PASSED", "FAILED"}:
            return Response(
                {"detail": "Chỉ được gửi đơn sau khi đã có kết quả bảo vệ."}, status=status.HTTP_409_CONFLICT
            )
        appeal_type = str(request.data.get("appeal_type") or "REVIEW").upper()
        if appeal_type not in {"REVIEW", "RE_DEFENSE"}:
            return Response({"detail": "Loại đơn không hợp lệ."}, status=status.HTTP_400_BAD_REQUEST)
        reason = str(request.data.get("reason") or "").strip()
        if len(reason) < 10:
            return Response({"detail": "Lý do phải có ít nhất 10 ký tự."}, status=status.HTTP_400_BAD_REQUEST)
        if len(reason) > 5000:
            return Response({"detail": "Lý do quá dài (tối đa 5000 ký tự)."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            GraduationProject.objects.select_for_update().filter(pk=project.pk).first()
            if GradeAppeal.objects.filter(project=project, status="PENDING").exists():
                return Response(
                    {"detail": "Bạn đang có một đơn chờ xử lý. Vui lòng đợi kết quả trước khi gửi đơn mới."},
                    status=status.HTTP_409_CONFLICT,
                )
            appeal = GradeAppeal.objects.create(
                project=project, requested_by=request.user, appeal_type=appeal_type, reason=reason
            )
        return Response(serialize_appeal(appeal), status=status.HTTP_201_CREATED)

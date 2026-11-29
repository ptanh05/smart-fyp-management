import json

from rest_framework import serializers
from ..models import (
    Supervisor,
    ProjectTopicArea,
    InternshipInfo,
    ProposedAllocation,
    GraduationProject,
    ThesisDeferralRequest,
    OutlineReview,
    WeeklyProgressReport,
    SupervisionMeetingLog,
    SupervisionTask,
    CouncilLiveScore,
    FinalGradeSummary,
    AcademicBatch,
    AuditLog,
    BatchMilestone,
    DefenseScheduleSlot,
)

class ProjectTopicAreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectTopicArea
        fields = ["id", "name", "code", "description"]


class SupervisorBriefSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    department = serializers.CharField(source="department_name", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    is_eligible_for_engineer = serializers.SerializerMethodField()
    topic_area_ids = serializers.SerializerMethodField()
    topic_areas = serializers.SerializerMethodField()

    class Meta:
        model = Supervisor
        fields = [
            "id",
            "supervisor_id",
            "full_name",
            "academic_title",
            "department",
            "phone_number",
            "username",
            "email",
            "is_external",
            "research_interest",
            "is_eligible_for_engineer",
            "topic_area_ids",
            "topic_areas",
        ]

    def get_full_name(self, obj):
        prefix = f"{obj.academic_title} " if obj.academic_title else ""
        return f"{prefix}{obj.user.get_full_name() or obj.user.username}".strip()

    def get_is_eligible_for_engineer(self, obj):
        title = obj.academic_title or ""
        doctoral_markers = ["TS", "TIẾN SĨ", "TIEN SI", "PGS", "GS", "GIÁO SƯ", "GIAO SU", "PHÓ GIÁO SƯ"]
        return any(marker in title.upper() for marker in doctoral_markers)

    def get_topic_area_ids(self, obj):
        # Ưu tiên dùng cache prefetch_related để tránh N+1 query
        links = obj.topic_area_links.all()
        if hasattr(links, "_prefetched_objects_cache"):
            return [link.topic_area_id for link in links]
        return [link.topic_area_id for link in links]

    def get_topic_areas(self, obj):
        links = obj.topic_area_links.all()
        if hasattr(links, "_prefetched_objects_cache"):
            return [link.topic_area.name for link in links]
        return [link.topic_area.name for link in links]


class SupervisorNestedSerializer(serializers.ModelSerializer):
    """Serializer rút gọn cho GV nhúng trong Đề tài.

    KHÔNG bao gồm `topic_area_ids` / `topic_areas` vì 2 field này chỉ dùng ở
    endpoint khảo sát nguyện vọng (`/student/assignment`). Nếu đưa vào đây thì
    mọi endpoint trả về danh sách đề tài sẽ phát sinh N+1 query vào bảng
    `app_supervisortopicarea`.
    """

    full_name = serializers.SerializerMethodField()
    department = serializers.CharField(source="department_name", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    is_eligible_for_engineer = serializers.SerializerMethodField()

    class Meta:
        model = Supervisor
        fields = [
            "id",
            "supervisor_id",
            "full_name",
            "academic_title",
            "department",
            "phone_number",
            "username",
            "email",
            "is_external",
            "research_interest",
            "is_eligible_for_engineer",
        ]

    def get_full_name(self, obj):
        prefix = f"{obj.academic_title} " if obj.academic_title else ""
        return f"{prefix}{obj.user.get_full_name() or obj.user.username}".strip()

    def get_is_eligible_for_engineer(self, obj):
        title = obj.academic_title or ""
        doctoral_markers = ["TS", "TIẾN SĨ", "TIEN SI", "PGS", "GS", "GIÁO SƯ", "GIAO SU", "PHÓ GIÁO SƯ"]
        return any(marker in title.upper() for marker in doctoral_markers)


class InternshipInfoSerializer(serializers.ModelSerializer):
    topic_direction_name = serializers.CharField(source="topic_direction.name", read_only=True, default="")
    preferred_supervisor = serializers.SerializerMethodField()
    preferred_supervisor_name = serializers.SerializerMethodField()
    preference_1 = serializers.SerializerMethodField()
    preference_1_name = serializers.SerializerMethodField()
    preference_2 = serializers.SerializerMethodField()
    preference_2_name = serializers.SerializerMethodField()
    preference_3 = serializers.SerializerMethodField()
    preference_3_name = serializers.SerializerMethodField()
    secondary_criteria_note = serializers.SerializerMethodField()

    class Meta:
        model = InternshipInfo
        fields = [
            "id",
            "student",
            "batch",
            "is_interning",
            "company_name",
            "topic_direction",
            "topic_direction_name",
            "preferred_supervisor",
            "preferred_supervisor_name",
            "preference_1",
            "preference_1_name",
            "preference_2",
            "preference_2_name",
            "preference_3",
            "preference_3_name",
            "secondary_criteria_note",
            "tentative_title",
            "submitted_at"
        ]
        read_only_fields = ["student", "submitted_at"]

    def _get_pref(self, obj):
        student = getattr(obj, "student", None)
        return getattr(student, "preference_record", None) if student else None

    def _format_sup_name(self, sup):
        if not sup:
            return ""
        prefix = f"{sup.academic_title} " if sup.academic_title else ""
        return f"{prefix}{sup.user.get_full_name() or sup.user.username}".strip()

    def get_preferred_supervisor(self, obj):
        pref = self._get_pref(obj)
        return pref.preference_1_id if (pref and pref.preference_1) else None

    def get_preferred_supervisor_name(self, obj):
        pref = self._get_pref(obj)
        return self._format_sup_name(pref.preference_1) if pref else ""

    def get_preference_1(self, obj):
        pref = self._get_pref(obj)
        return pref.preference_1_id if (pref and pref.preference_1) else None

    def get_preference_1_name(self, obj):
        pref = self._get_pref(obj)
        return self._format_sup_name(pref.preference_1) if pref else ""

    def get_preference_2(self, obj):
        pref = self._get_pref(obj)
        return pref.preference_2_id if (pref and pref.preference_2) else None

    def get_preference_2_name(self, obj):
        pref = self._get_pref(obj)
        return self._format_sup_name(pref.preference_2) if pref else ""

    def get_preference_3(self, obj):
        pref = self._get_pref(obj)
        return pref.preference_3_id if (pref and pref.preference_3) else None

    def get_preference_3_name(self, obj):
        pref = self._get_pref(obj)
        return self._format_sup_name(pref.preference_3) if pref else ""

    def get_secondary_criteria_note(self, obj):
        pref = self._get_pref(obj)
        return pref.sub_criteria if pref else ""

    def validate(self, attrs):
        is_interning = attrs.get("is_interning", False)
        company_name = attrs.get("company_name", "")
        if is_interning and not company_name:
            raise serializers.ValidationError({"company_name": "Vui lòng nhập tên công ty / doanh nghiệp đang thực tập."})
        return attrs


class OutlineReviewSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    student_reg_no = serializers.SerializerMethodField()
    topic_title = serializers.CharField(source="project.topic_title_vi", read_only=True, default="")
    group_name = serializers.CharField(source="review_group.name", read_only=True, default="")
    reviewer_name = serializers.SerializerMethodField()
    outline_file_url = serializers.SerializerMethodField()
    topic_review_status = serializers.CharField(source="project.topic_review_status", read_only=True, default="DRAFT")
    project_status = serializers.CharField(source="project.status", read_only=True, default="OUTLINE_PENDING")

    class Meta:
        model = OutlineReview
        fields = [
            "id",
            "project",
            "student_name",
            "student_reg_no",
            "topic_title",
            "group_name",
            "review_group",
            "reviewer",
            "reviewer_name",
            "outline_file",
            "outline_file_url",
            "verdict",
            "topic_review_status",
            "project_status",
            "comments",
            "submitted_at",
            "reviewed_at"
        ]
        read_only_fields = ["submitted_at", "reviewed_at"]

    def get_student_name(self, obj):
        if not obj.project or not obj.project.student or not obj.project.student.user:
            return ""
        u = obj.project.student.user
        if u.last_name and u.first_name:
            return f"{u.last_name} {u.first_name}".strip()
        return u.get_full_name() or u.username

    def get_student_reg_no(self, obj):
        if not obj.project or not obj.project.student:
            return ""
        return obj.project.student.registration_no or ""

    def get_reviewer_name(self, obj):
        if not obj.reviewer:
            return ""
        u = obj.reviewer.user
        prefix = f"{obj.reviewer.academic_title} " if obj.reviewer.academic_title else ""
        name = f"{u.last_name} {u.first_name}".strip() if (u.last_name and u.first_name) else (u.get_full_name() or u.username)
        return f"{prefix}{name}".strip()

    def get_outline_file_url(self, obj):
        if not obj.outline_file:
            return ""
        url = obj.outline_file.url
        request = self.context.get("request")
        if request and not (url.startswith("http://") or url.startswith("https://")):
            return request.build_absolute_uri(url)
        return url


class WeeklyProgressReportSerializer(serializers.ModelSerializer):
    supervisor_rating_display = serializers.CharField(source="get_supervisor_rating_display", read_only=True)

    class Meta:
        model = WeeklyProgressReport
        fields = [
            "id",
            "project",
            "week_number",
            "summary_content",
            "planned_tasks",
            "git_commit_link",
            "attached_file",
            "supervisor_feedback",
            "supervisor_rating",
            "supervisor_rating_display",
            "submitted_at",
            "reviewed_at"
        ]
        read_only_fields = ["submitted_at", "reviewed_at"]

    def validate_week_number(self, value):
        if value < 1 or value > 15:
            raise serializers.ValidationError("Tuần báo cáo phải nằm trong khoảng từ 1 đến 15.")
        return value


class SupervisionTaskSerializer(serializers.ModelSerializer):
    priority_display = serializers.CharField(source="get_priority_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    review_verdict_display = serializers.CharField(source="get_review_verdict_display", read_only=True)
    assigned_by_name = serializers.CharField(source="assigned_by.user.get_full_name", read_only=True)
    submission_history = serializers.SerializerMethodField()

    class Meta:
        model = SupervisionTask
        fields = [
            "id",
            "project",
            "meeting_log",
            "title",
            "description",
            "assigned_by",
            "assigned_by_name",
            "due_date",
            "priority",
            "priority_display",
            "status",
            "status_display",
            "is_completed",
            "completed_at",
            "student_notes",
            "deliverable_file",
            "deliverable_url",
            "review_verdict",
            "review_verdict_display",
            "supervisor_review_notes",
            "reviewed_at",
            "is_late",
            "submitted_at",
            "created_at",
            "updated_at",
            "submission_history",
        ]
        read_only_fields = ["assigned_by", "completed_at", "reviewed_at", "is_late", "submitted_at", "created_at", "updated_at"]

    def get_submission_history(self, obj):
        # Danh sách tổng hợp (dashboard GV) không cần lịch sử nộp → tránh N+1 truy vấn AuditLog
        if self.context.get("include_task_history") is False:
            return []
        history = []
        logs = AuditLog.objects.filter(
            field_name=f"task:{obj.id}",
            action_type__in=["task_submission", "task_review"],
        ).order_by("created_at")

        for log in logs:
            try:
                details = json.loads(log.new_value or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                details = {}
            history.append({
                "id": log.id,
                "event": details.get("event") or log.action_type.upper(),
                "description": log.description,
                "actor": details.get("actor") or (log.user.get_full_name() if log.user else "Hệ thống"),
                "notes": details.get("notes", ""),
                "file_url": details.get("file_url", ""),
                "deliverable_url": details.get("deliverable_url", ""),
                "is_late": bool(details.get("is_late", False)),
                "created_at": log.created_at,
            })

        # Backward compatibility for submissions created before history logging.
        if not history and obj.submitted_at:
            history.append({
                "id": f"legacy-{obj.id}",
                "event": "SUBMITTED",
                "description": "Sinh viên đã nộp sản phẩm nhiệm vụ",
                "actor": obj.project.student.user.get_full_name() or obj.project.student.user.username,
                "notes": obj.student_notes or "",
                "file_url": obj.deliverable_file.url if obj.deliverable_file else "",
                "deliverable_url": obj.deliverable_url or "",
                "is_late": obj.is_late,
                "created_at": obj.submitted_at,
            })
        return history


class SupervisionMeetingLogSerializer(serializers.ModelSerializer):
    meeting_type_display = serializers.CharField(source="get_meeting_type_display", read_only=True)
    supervisor_name = serializers.CharField(source="project.supervisor.user.get_full_name", read_only=True)
    tasks = SupervisionTaskSerializer(many=True, read_only=True)

    class Meta:
        model = SupervisionMeetingLog
        fields = [
            "id",
            "project",
            "meeting_date",
            "meeting_time",
            "meeting_type",
            "meeting_type_display",
            "location_or_link",
            "content_discussed",
            "supervisor_notes",
            "next_meeting_plan",
            "supervisor_name",
            "tasks",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]


class CouncilLiveScoreSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.user.get_full_name", read_only=True)
    member_role = serializers.CharField(source="member.get_role_display", read_only=True)

    class Meta:
        model = CouncilLiveScore
        fields = [
            "id",
            "council",
            "project",
            "member",
            "member_name",
            "member_role",
            "score_presentation",
            "score_content",
            "score_qa",
            "score_demo",
            "total_score",
            "comments",
            "created_at"
        ]
        read_only_fields = ["total_score", "created_at"]

    def validate(self, attrs):
        # Validate that individual component scores do not exceed maximum bounds
        p = float(attrs.get("score_presentation", 0.0))
        c = float(attrs.get("score_content", 0.0))
        q = float(attrs.get("score_qa", 0.0))
        d = float(attrs.get("score_demo", 0.0))

        if p < 0 or p > 3.0:
            raise serializers.ValidationError({"score_presentation": "Điểm thuyết trình tối đa 3.0 điểm."})
        if c < 0 or c > 3.0:
            raise serializers.ValidationError({"score_content": "Điểm nội dung tối đa 3.0 điểm."})
        if q < 0 or q > 2.0:
            raise serializers.ValidationError({"score_qa": "Điểm trả lời câu hỏi tối đa 2.0 điểm."})
        if d < 0 or d > 2.0:
            raise serializers.ValidationError({"score_demo": "Điểm sản phẩm demo tối đa 2.0 điểm."})

        return attrs


class FinalGradeSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = FinalGradeSummary
        fields = [
            "id",
            "supervisor_score",
            "reviewer_score",
            "council_avg_score",
            "final_score_10",
            "final_score_4",
            "final_letter_grade",
            "classification",
            "is_passed",
            "is_finalized",
            "notes",
            "updated_at"
        ]


class GraduationProjectDetailSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source="student.user.get_full_name", read_only=True, default="")
    student_reg_no = serializers.CharField(source="student.registration_no", read_only=True, default="")
    student_phone = serializers.CharField(source="student.phone_number", read_only=True, default="")
    student_email = serializers.CharField(source="student.user.email", read_only=True, default="")
    student_class = serializers.CharField(source="student.department", read_only=True, default="")
    supervisor = SupervisorNestedSerializer(read_only=True)
    reviewer = SupervisorNestedSerializer(read_only=True)
    council_name = serializers.CharField(source="council.council_name", read_only=True, default="")
    defense_room = serializers.CharField(source="council.defense_room", read_only=True, default="")
    session_date = serializers.DateField(source="council.session_date", read_only=True, default=None)
    session_time = serializers.CharField(source="council.get_session_time_display", read_only=True, default="")
    topic_category_name = serializers.CharField(source="topic_category.name", read_only=True, default="")
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    topic_review_status_display = serializers.CharField(source="get_topic_review_status_display", read_only=True)
    initial_eligibility_display = serializers.CharField(source="get_initial_eligibility_display", read_only=True)
    final_academic_eligibility_display = serializers.CharField(source="get_final_academic_eligibility_display", read_only=True)
    reviewer_verdict_display = serializers.CharField(source="get_reviewer_verdict_display", read_only=True)
    defense_status_display = serializers.CharField(source="get_defense_status_display", read_only=True)
    is_currently_defending = serializers.SerializerMethodField()
    task_stats = serializers.SerializerMethodField()
    tasks = SupervisionTaskSerializer(many=True, read_only=True)
    meeting_logs = SupervisionMeetingLogSerializer(many=True, read_only=True)
    outline_review = OutlineReviewSerializer(read_only=True)
    weekly_reports = WeeklyProgressReportSerializer(many=True, read_only=True)
    final_grade = FinalGradeSummarySerializer(source="final_grade_summary", read_only=True)
    signed_outline_file = serializers.SerializerMethodField()
    signed_outline_file_url = serializers.SerializerMethodField()
    supervisor_score_is_draft = serializers.SerializerMethodField()
    defense_schedule = serializers.SerializerMethodField()

    class Meta:
        model = GraduationProject
        fields = [
            "id",
            "student",
            "student_name",
            "student_reg_no",
            "student_phone",
            "student_email",
            "student_class",
            "supervisor",
            "reviewer",
            "council",
            "council_name",
            "defense_room",
            "session_date",
            "session_time",
            "defense_schedule",
            "batch",
            "topic_category",
            "topic_category_name",
            "topic_title_vi",
            "topic_title_en",
            "status",
            "status_display",
            "topic_review_status",
            "topic_review_status_display",
            "topic_revision_notes",
            "initial_eligibility",
            "initial_eligibility_display",
            "ineligibility_reason",
            "final_academic_eligibility",
            "final_academic_eligibility_display",
            "final_academic_notes",
            "defense_status",
            "defense_status_display",
            "is_currently_defending",
            "is_force_approved",
            "force_approved_at",
            "academic_clearance_status",
            "signed_outline_file",
            "signed_outline_file_url",
            "supervisor_score",
            "supervisor_feedback",
            "is_eligible_for_defense",
            "supervisor_score_is_draft",
            "reviewer_score",
            "reviewer_feedback",
            "reviewer_verdict",
            "reviewer_verdict_display",
            "task_stats",
            "tasks",
            "meeting_logs",
            "outline_review",
            "weekly_reports",
            "final_grade",
            "defense_order",
            "defense_started_at",
            "defense_ended_at",
            "defense_outcome",
            "revision_requirements",
            "revision_deadline",
            "revision_submitted_at",
            "revision_note",
            "revision_approved_at",
            "created_at",
            "updated_at"
        ]

    def get_signed_outline_file(self, obj):
        # `signed_outline_file` trên model là property trả về object stub, không serialize JSON được
        # (gây lỗi 500 với mọi đồ án đã nộp đề cương ký). Trả về URL dạng chuỗi như frontend đang dùng.
        return self.get_signed_outline_file_url(obj) or None

    def get_defense_schedule(self, obj):
        """Return the student's exact slot, not only the council-wide session."""
        try:
            slot = obj.schedule_slot
        except (DefenseScheduleSlot.DoesNotExist, AttributeError):
            slot = None

        council = slot.council if slot else obj.council
        if not slot and not council:
            return None

        def format_time(value):
            return value.strftime("%H:%M") if value else None

        defense_date = slot.slot_date if slot and slot.slot_date else (council.session_date if council else None)

        members = []
        if council:
            for member in council.members.all().order_by("id"):
                full_name = member.user.get_full_name() or member.user.username
                academic_title = getattr(member.supervisor, "academic_title", "") if member.supervisor_id else ""
                members.append({
                    "id": member.id,
                    "name": f"{academic_title} {full_name}".strip(),
                    "role": member.role,
                    "role_display": member.get_role_display(),
                })

        return {
            "slot_id": slot.id if slot else None,
            "order_number": slot.order_number if slot else None,
            "date": defense_date.isoformat() if defense_date else None,
            "start_time": format_time(slot.start_time) if slot else None,
            "end_time": format_time(slot.end_time) if slot else None,
            "room": (slot.room if slot and slot.room else (council.defense_room if council else "")) or "",
            "session": council.get_session_time_display() if council else "",
            "council_id": council.id if council else None,
            "council_name": council.council_name if council else "",
            "is_finalized": bool(council.is_finalized) if council else False,
            "members": members,
        }

    def get_signed_outline_file_url(self, obj):
        path = str(obj.outline_pdf_path or "").strip()
        if not path:
            return ""
        if path.startswith(("http://", "https://", "/")):
            return path
        try:
            from django.core.files.storage import default_storage
            return default_storage.url(path)
        except Exception:
            return f"/media/{path}"

    def get_supervisor_score_is_draft(self, obj):
        if obj.supervisor_score is None:
            return True
        finalized_in_audit = AuditLog.objects.filter(
            action_type="supervisor_evaluation_finalized",
            field_name=f"project:{obj.id}",
        ).exists()
        try:
            finalized_in_summary = obj.final_grade_summary.supervisor_score is not None
        except Exception:
            finalized_in_summary = False
        return not (finalized_in_audit or finalized_in_summary)

    def get_is_currently_defending(self, obj):
        if obj.defense_status == "DEFENDING" or obj.status == "DEFENDING":
            return True
        if not getattr(obj, "council_id", None) or not obj.council:
            return False
        override = getattr(obj.council, "_current_defending_project", None)
        if override is not None:
            defending_p = obj.council.projects.filter(status="DEFENDING").first()
            if defending_p:
                return defending_p.id == obj.id
            return getattr(override, "id", None) == obj.id
        return False

    def get_task_stats(self, obj):
        tasks = list(obj.tasks.all())
        total = len(tasks)
        completed = sum(1 for t in tasks if t.is_completed)
        in_progress = sum(1 for t in tasks if t.status == "IN_PROGRESS" and not t.is_completed)
        todo = sum(1 for t in tasks if t.status == "TODO" and not t.is_completed)
        rate = round((completed / total * 100), 1) if total > 0 else 0
        return {
            "total": total,
            "completed": completed,
            "in_progress": in_progress,
            "todo": todo,
            "completion_rate": rate
        }


class ProposedAllocationSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source="student.user.get_full_name", read_only=True)
    student_reg_no = serializers.CharField(source="student.registration_no", read_only=True)
    student_cpa = serializers.FloatField(source="student.cpa", read_only=True)
    student_program = serializers.CharField(source="student.get_degree_program_display", read_only=True)
    supervisor_name = serializers.SerializerMethodField()
    supervisor_title = serializers.CharField(source="supervisor.academic_title", read_only=True)

    class Meta:
        model = ProposedAllocation
        fields = [
            "id",
            "batch",
            "student",
            "student_name",
            "student_reg_no",
            "student_cpa",
            "student_program",
            "supervisor",
            "supervisor_name",
            "supervisor_title",
            "matched_preference",
            "match_score",
            "is_overridden",
            "override_reason",
            "created_at",
        ]

    def get_supervisor_name(self, obj):
        prefix = f"{obj.supervisor.academic_title} " if obj.supervisor.academic_title else ""
        return f"{prefix}{obj.supervisor.user.get_full_name() or obj.supervisor.user.username}".strip()


class ThesisDeferralRequestSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source="student.user.get_full_name", read_only=True)
    student_reg_no = serializers.CharField(source="student.registration_no", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    evidence_file_url = serializers.SerializerMethodField()
    reviewed_by_name = serializers.CharField(source="reviewed_by.get_full_name", read_only=True)

    class Meta:
        model = ThesisDeferralRequest
        fields = [
            "id",
            "project",
            "student",
            "student_name",
            "student_reg_no",
            "reason",
            "evidence_file",
            "evidence_file_url",
            "status",
            "status_display",
            "admin_notes",
            "supervisor_feedback",
            "supervisor_reviewed_at",
            "created_by_admin",
            "submitted_at",
            "reviewed_at",
            "reviewed_by",
            "reviewed_by_name",
        ]
        read_only_fields = ["submitted_at", "reviewed_at", "reviewed_by", "supervisor_reviewed_at"]

    def get_evidence_file_url(self, obj):
        if obj.evidence_file:
            return obj.evidence_file.url
        return ""


class BatchMilestoneSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    days_left = serializers.SerializerMethodField()

    class Meta:
        model = BatchMilestone
        fields = [
            "id",
            "batch",
            "name",
            "stage_number",
            "start_date",
            "end_date",
            "description",
            "order_index",
            "is_active",
            "status",
            "days_left",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def get_status(self, obj):
        from app.utils.batch_progress import compute_milestone_status
        return compute_milestone_status(obj)

    def validate(self, attrs):
        stage_num = attrs.get("stage_number", getattr(self.instance, "stage_number", None))
        if stage_num is not None and not (1 <= int(stage_num) <= 6):
            raise serializers.ValidationError({"stage_number": "Giai đoạn phải nằm trong khoảng từ 1 đến 6."})
        start = attrs["start_date"] if "start_date" in attrs else getattr(self.instance, "start_date", None)
        end = attrs["end_date"] if "end_date" in attrs else getattr(self.instance, "end_date", None)
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "Thời gian kết thúc không được nhỏ hơn thời gian bắt đầu."})
        return attrs

    def get_days_left(self, obj):
        from app.utils.batch_progress import compute_milestone_days_left
        return compute_milestone_days_left(obj.end_date)


class AcademicBatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = AcademicBatch
        fields = [
            "id",
            "batch_code",
            "batch_name",
            "program_type",
            "current_stage",
            "start_date",
            "end_date",
            "is_active",
            "is_closed",
            "supplementary_open",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs):
        from django.utils import timezone

        is_create = self.instance is None
        dates_touched = "start_date" in attrs or "end_date" in attrs
        if not (is_create or dates_touched):
            return attrs

        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        errors = {}
        if not start:
            errors["start_date"] = "Ngày bắt đầu là bắt buộc."
        if not end:
            errors["end_date"] = "Ngày kết thúc dự kiến là bắt buộc."
        if errors:
            raise serializers.ValidationError(errors)

        start_changed = is_create or start != getattr(self.instance, "start_date", None)
        if start_changed and start < timezone.localdate():
            errors["start_date"] = "Ngày bắt đầu không được nằm trong quá khứ."
        if (end - start).days < 50:
            errors["end_date"] = "Ngày kết thúc phải cách ngày bắt đầu ít nhất 50 ngày."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


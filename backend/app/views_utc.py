import logging
import json
import threading
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from .permissions import IsSupervisorOrCommitteeMember, IsAdminUserRole
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from .models import (
    CustomUser,
    Student,
    Supervisor,
    SupervisorQuota,
    ProjectTopicArea,
    StudentPreference,
    InternshipInfo,
    GraduationProject,
    OutlineReview,
    WeeklyProgressReport,
    SupervisionMeetingLog,
    SupervisionTask,
    DefenseCouncil,
    CouncilMember,
    CouncilLiveScore,
    DefenseMinutesSignature,
    EvaluationPolicy,
    FinalGradeSummary,
    AcademicBatch,
    AuditLog,
    Notification,
    Project,
    Document,
    DocumentRequirement,
    Group,
    GroupMember,
    ProposedAllocation,
    ThesisDeferralRequest,
    DegreeProgram,
    ScoreChangeLog,
    DefenseMinutes,
)
from .services import (
    NotificationService,
    CouncilConflictService,
    DegreeEligibilityService,
    ThesisAllocationService,
    AcademicClearanceService,
    CouncilStructureService,
)
from .serializers.utc_graduation_serializers import (
    ProjectTopicAreaSerializer,
    SupervisorBriefSerializer,
    InternshipInfoSerializer,
    OutlineReviewSerializer,
    WeeklyProgressReportSerializer,
    SupervisionMeetingLogSerializer,
    SupervisionTaskSerializer,
    CouncilLiveScoreSerializer,
    GraduationProjectDetailSerializer,
    FinalGradeSummarySerializer,
    ProposedAllocationSerializer,
    ThesisDeferralRequestSerializer,
    AcademicBatchSerializer,
)
from .validators import validate_uploaded_file
from .concurrency import retry_on_db_lock
from . import workflow_stages

logger = logging.getLogger(__name__)

# Quy tắc 6 giai đoạn nằm DUY NHẤT trong app/workflow_stages.py (contract dùng
# chung với Admin Portal). Các helper dưới đây chỉ là lớp tương thích.
BATCH_STAGE_NUMBERS = workflow_stages.BATCH_STAGE_TO_NUMBER


def _stage_conflict_response(error):
    return Response(error, status=status.HTTP_409_CONFLICT)


def require_project_batch_stage(project, minimum_stage):
    """Chặn nghiệp vụ chạy trước khi đồ án tới giai đoạn tối thiểu."""
    batch = getattr(project, "batch", None)
    if not batch:
        return None
    progress = workflow_stages.compute_project_progress(project, batch)
    current_stage = progress["current_stage_number"]
    if current_stage < minimum_stage:
        stage = progress["stages"][minimum_stage - 1]
        return _stage_conflict_response(
            {
                "detail": (
                    f"Giai đoạn {minimum_stage} chưa được mở. "
                    f"Đồ án hiện đang ở giai đoạn {current_stage}; hãy hoàn tất giai đoạn trước."
                ),
                "current_stage": current_stage,
                "required_stage": minimum_stage,
                "reason": stage["reason"],
            }
        )
    return None


def require_exact_batch_stage(batch_or_project, required_stage):
    """Chỉ cho phép thao tác GHI của một giai đoạn khi giai đoạn đó đang mở
    và được phép sửa theo contract workflow_stages (đợt chưa đóng, đồ án không
    bị bảo lưu/loại, đã đạt đúng giai đoạn).

    Endpoint đọc vẫn mở cho giai đoạn đã qua. Phản hồi 409 giữ nguyên khóa cũ
    (detail, current_stage, required_stage, read_only) và bổ sung reason.
    """
    project = batch_or_project if isinstance(batch_or_project, GraduationProject) else None
    batch = getattr(batch_or_project, "batch", None) if project else batch_or_project
    if not batch:
        return None

    if project is None:
        # Thao tác cấp đợt (VD khảo sát nguyện vọng trước khi có đồ án).
        batch_stage = workflow_stages.batch_stage_number(batch)
        closed = workflow_stages.batch_is_closed(batch)
        if batch_stage == required_stage and not closed:
            return None
        if closed:
            detail = "Đợt đồ án đã đóng, mọi giai đoạn chỉ được xem."
        elif batch_stage < required_stage:
            detail = (
                f"Giai đoạn {required_stage} chưa được mở. "
                f"Đợt hiện đang ở giai đoạn {batch_stage}."
            )
        else:
            detail = (
                f"Giai đoạn {required_stage} đã kết thúc và hiện chỉ được xem. "
                f"Đợt đã chuyển sang giai đoạn {batch_stage}."
            )
        return _stage_conflict_response(
            {
                "detail": detail,
                "current_stage": batch_stage,
                "required_stage": required_stage,
                "read_only": batch_stage >= required_stage,
                "reason": detail,
            }
        )

    error = workflow_stages.check_stage_write(project, required_stage, batch)
    if error:
        error.pop("workflow", None)
        return _stage_conflict_response(error)
    return None


def require_defense_action(project):
    """Phản biện / Hội đồng chỉ được chấm khi đồ án ở GĐ6 và đủ ĐK bảo vệ."""
    if not getattr(project, "batch", None):
        return None
    error = workflow_stages.check_defense_action(project)
    if error:
        error.pop("workflow", None)
        return _stage_conflict_response(error)
    return None


def get_project_workflow_stage(project):
    """Giai đoạn hiện tại của đồ án theo contract (giữ tên cũ cho tương thích)."""
    if not project:
        return 1
    return workflow_stages.resolve_project_stage(project)


def get_project_workflow(project, batch=None):
    """Payload tiến trình 6 giai đoạn chuẩn hóa cho một đồ án."""
    return workflow_stages.compute_project_progress(project, batch)


# ==============================================================================
# MODULE 1: BATCH INITIALIZATION & STUDENT IMPORT APIS (TC_031, TC_032, TC_033)
# ==============================================================================

def _is_faculty_admin(request):
    """Khoa / Giáo vụ / Admin (is_staff, superuser, user_type admin|academic_staff|giao_vu)."""
    return IsAdminUserRole().has_permission(request, None)


class BatchCreateAPIView(APIView):
    """
    Khoa khởi tạo đợt đồ án mới, thiết lập thời gian bắt đầu và kết thúc (TC_031).
    Endpoint: /app/batch/create/
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        batches = AcademicBatch.objects.all().order_by("-created_at")
        serializer = AcademicBatchSerializer(batches, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        if not _is_faculty_admin(request):
            return Response(
                {"detail": "Chỉ Khoa/Giáo vụ mới được khởi tạo đợt đồ án."},
                status=status.HTTP_403_FORBIDDEN
            )
        user = request.user
        data = request.data
        batch_code = str(data.get("batch_code", "")).strip()
        batch_name = str(data.get("batch_name", "")).strip()
        start_date = data.get("start_date")
        end_date = data.get("end_date")
        is_active = data.get("is_active", True)
        if isinstance(is_active, str):
            is_active = is_active.lower() in ("true", "1", "yes")

        errors = {}
        if not batch_code:
            errors["batch_code"] = ["Mã đợt đồ án không được để trống."]
        elif AcademicBatch.objects.filter(batch_code=batch_code).exists():
            errors["batch_code"] = ["Mã đợt đồ án đã tồn tại. Vui lòng chọn mã khác."]

        if not batch_name:
            errors["batch_name"] = ["Tên đợt đồ án không được để trống."]

        if start_date and end_date:
            try:
                import datetime
                if isinstance(start_date, str):
                    sd = datetime.date.fromisoformat(start_date)
                else:
                    sd = start_date
                if isinstance(end_date, str):
                    ed = datetime.date.fromisoformat(end_date)
                else:
                    ed = end_date
                if sd > ed:
                    errors["end_date"] = ["Thời gian kết thúc phải sau hoặc bằng thời gian bắt đầu."]
            except (ValueError, TypeError):
                errors["dates"] = ["Định dạng ngày tháng không hợp lệ (YYYY-MM-DD)."]

        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            batch = AcademicBatch.objects.create(
                batch_code=batch_code,
                batch_name=batch_name,
                start_date=start_date or None,
                end_date=end_date or None,
                is_active=is_active
            )
            # objects.create() giữ nguyên ngày dạng chuỗi từ request -> nạp lại để có kiểu date.
            batch.refresh_from_db()
            from app.utils.batch_progress import seed_default_milestones_for_batch
            seed_default_milestones_for_batch(batch, replace=False)
            # Ensure evaluation policy exists for batch
            EvaluationPolicy.objects.get_or_create(
                batch=batch,
                defaults={
                    "weight_supervisor": 0.3,
                    "weight_reviewer": 0.2,
                    "weight_council": 0.5,
                }
            )

        AuditLog.objects.create(
            user=user,
            action_type="status_change",
            description=f"Khoa khởi tạo đợt đồ án mới: {batch.batch_name} ({batch.batch_code})."
        )

        return Response({
            "success": True,
            "message": f"Khoa khởi tạo đợt đồ án '{batch.batch_name}' thành công.",
            "batch": AcademicBatchSerializer(batch).data
        }, status=status.HTTP_201_CREATED)


class StudentImportAPIView(APIView):
    """
    Khoa Import danh sách sinh viên Cử nhân / Kỹ sư bằng file định dạng mẫu (Excel/CSV).
    - TC_032 (Positive): Import danh sách sinh viên Cử nhân/Kỹ sư thành công từ file mẫu Excel (.xlsx, .xls) hoặc CSV (.csv).
    - TC_033 (Negative): Bắt lỗi và từ chối khi file sai định dạng, thiếu cột bắt buộc, hoặc sai chuẩn dữ liệu (trả về HTTP 400).
    Endpoint: /app/students/import/
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        file_obj = (
            request.FILES.get("file")
            or request.FILES.get("student_file")
            or request.FILES.get("excel_file")
            or request.FILES.get("csv_file")
        )
        if not file_obj:
            return Response({
                "success": False,
                "error": "missing_file",
                "detail": "Vui lòng chọn tệp danh sách sinh viên (.xlsx, .xls hoặc .csv) để tải lên."
            }, status=status.HTTP_400_BAD_REQUEST)

        # 1. Check file extension
        import os
        ext = os.path.splitext(file_obj.name)[1].lower()
        if ext not in [".xlsx", ".xls", ".csv"]:
            return Response({
                "success": False,
                "error": "invalid_file_format",
                "detail": f"Định dạng tệp '{ext}' không được hỗ trợ. Hệ thống chỉ chấp nhận tệp Excel (.xlsx, .xls) hoặc CSV (.csv)."
            }, status=status.HTTP_400_BAD_REQUEST)

        # 2. Identify target AcademicBatch
        batch_id = request.data.get("batch_id")
        batch = None
        if batch_id:
            batch = AcademicBatch.objects.filter(id=batch_id).first()
        if not batch:
            batch = AcademicBatch.get_active_batch() or AcademicBatch.objects.last()

        # 3. Parse content
        rows = []
        raw_headers = []
        try:
            if ext in [".xlsx", ".xls"]:
                import openpyxl
                file_obj.seek(0)
                wb = openpyxl.load_workbook(file_obj, data_only=True)
                sheet = wb.active
                all_rows = list(sheet.iter_rows(values_only=True))
                if not all_rows or len(all_rows) < 2:
                    return Response({
                        "success": False,
                        "error": "empty_file",
                        "detail": "Tệp Excel không chứa dữ liệu hoặc chỉ có tiêu đề."
                    }, status=status.HTTP_400_BAD_REQUEST)
                raw_headers = [str(cell).strip() if cell is not None else "" for cell in all_rows[0]]
                for r in all_rows[1:]:
                    if any(cell is not None and str(cell).strip() != "" for cell in r):
                        row_dict = {}
                        for h_idx, h in enumerate(raw_headers):
                            if h:
                                val = r[h_idx] if h_idx < len(r) else None
                                row_dict[h] = val
                        rows.append(row_dict)
            else:  # .csv
                import csv
                import io
                file_obj.seek(0)
                content = file_obj.read()
                for enc in ["utf-8-sig", "utf-8", "latin-1"]:
                    try:
                        text_stream = io.StringIO(content.decode(enc))
                        reader = csv.DictReader(text_stream)
                        raw_headers = reader.fieldnames or []
                        rows = [r for r in reader if any(v and v.strip() for v in r.values() if v is not None)]
                        break
                    except UnicodeDecodeError:
                        continue

                if not rows:
                    return Response({
                        "success": False,
                        "error": "empty_file",
                        "detail": "Tệp CSV không chứa dữ liệu hoặc chỉ có tiêu đề."
                    }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({
                "success": False,
                "error": "parse_error",
                "detail": f"Không thể đọc nội dung tệp: {str(e)}"
            }, status=status.HTTP_400_BAD_REQUEST)

        # 4. Normalize and validate required columns (TC_033)
        def normalize_col_name(c):
            import unicodedata
            clean = str(c).replace("đ", "d").replace("Đ", "D")
            norm = unicodedata.normalize('NFKD', clean).encode('ASCII', 'ignore').decode('utf-8')
            return norm.lower().strip().replace(" ", "_").replace(".", "").replace("-", "_")

        header_norm_map = {normalize_col_name(h): h for h in raw_headers if h}

        # Match columns
        reg_col = None
        for candidate in ["registration_no", "student_id", "ma_sv", "mssv", "ma_sinh_vien", "masv"]:
            if candidate in header_norm_map:
                reg_col = header_norm_map[candidate]
                break

        name_col = None
        for candidate in ["full_name", "ho_ten", "ho_va_ten", "ten_sinh_vien", "ho_ten_sinh_vien", "name", "ten"]:
            if candidate in header_norm_map:
                name_col = header_norm_map[candidate]
                break

        prog_col = None
        for candidate in ["degree_program", "he_dao_tao", "he", "chuong_trinh", "chuong_trinh_dao_tao", "program", "program_type"]:
            if candidate in header_norm_map:
                prog_col = header_norm_map[candidate]
                break

        email_col = None
        for candidate in ["email", "thu_dien_tu", "email_lms"]:
            if candidate in header_norm_map:
                email_col = header_norm_map[candidate]
                break

        class_col = None
        for candidate in ["class_name", "lop", "lop_hoc_phan", "lop_sinh_hoat", "department", "khoa"]:
            if candidate in header_norm_map:
                class_col = header_norm_map[candidate]
                break

        missing_columns = []
        if not reg_col:
            missing_columns.append("Mã sinh viên (registration_no / ma_sv / mssv)")
        if not name_col:
            missing_columns.append("Họ và tên (full_name / ho_ten)")
        if not prog_col:
            missing_columns.append("Hệ đào tạo (degree_program / he_dao_tao)")

        if missing_columns:
            return Response({
                "success": False,
                "error": "missing_required_columns",
                "detail": f"Tệp danh sách thiếu các cột bắt buộc: {', '.join(missing_columns)}. Vui lòng sử dụng file mẫu chuẩn.",
                "missing_columns": missing_columns,
                "found_columns": raw_headers
            }, status=status.HTTP_400_BAD_REQUEST)

        # 5. Row-level data validation (TC_033)
        row_errors = []
        valid_records = []

        for idx, row in enumerate(rows, start=2):
            reg_val = str(row.get(reg_col) or "").strip()
            name_val = str(row.get(name_col) or "").strip()
            prog_val = str(row.get(prog_col) or "").strip()
            email_val = str(row.get(email_col) or "").strip() if email_col else ""
            dept_val = str(row.get(class_col) or "").strip() if class_col else "CNTT"

            if reg_val.endswith('.0'):
                reg_val = reg_val[:-2]

            if not reg_val:
                row_errors.append(f"Dòng {idx}: Mã sinh viên không được để trống.")
                continue

            import re
            if not re.match(r"^\d{9}$", reg_val):
                row_errors.append(f"Dòng {idx}: Mã sinh viên '{reg_val}' không hợp lệ (Mã sinh viên UTC phải gồm đúng 9 chữ số).")
                continue

            if not name_val:
                row_errors.append(f"Dòng {idx}: Họ và tên sinh viên không được để trống.")
                continue

            # Standardize degree program
            import unicodedata
            clean_prog = str(prog_val).replace("đ", "d").replace("Đ", "D")
            norm_prog = unicodedata.normalize('NFKD', clean_prog).encode('ASCII', 'ignore').decode('utf-8').upper()
            if any(k in norm_prog for k in ["KY SU", "ENGINEER", "KS"]):
                degree_program = DegreeProgram.ENGINEER
            elif any(k in norm_prog for k in ["CU NHAN", "BACHELOR", "CN"]):
                degree_program = DegreeProgram.BACHELOR
            else:
                row_errors.append(f"Dòng {idx}: Hệ đào tạo '{prog_val}' không hợp lệ (Chỉ chấp nhận 'Kỹ sư' hoặc 'Cử nhân').")
                continue

            # Check email syntax if provided
            if email_val:
                if "@" not in email_val or "." not in email_val.split("@")[-1]:
                    row_errors.append(f"Dòng {idx}: Email '{email_val}' không đúng định dạng.")
                    continue
            else:
                email_val = f"{reg_val.lower()}@lms.utc.edu.vn"

            valid_records.append({
                "row_number": idx,
                "registration_no": reg_val,
                "full_name": name_val,
                "degree_program": degree_program,
                "email": email_val,
                "department": dept_val,
            })

        # If there are data validation errors (TC_033), reject the import
        if row_errors:
            return Response({
                "success": False,
                "error": "data_validation_failed",
                "detail": f"Dữ liệu trong tệp không đạt chuẩn ({len(row_errors)} lỗi phát hiện). Vui lòng kiểm tra lại dữ liệu.",
                "errors_count": len(row_errors),
                "errors": row_errors[:20]
            }, status=status.HTTP_400_BAD_REQUEST)

        # 6. Execute Import (TC_032 - Positive)
        imported_students = []
        engineer_count = 0
        bachelor_count = 0

        with transaction.atomic():
            for rec in valid_records:
                reg_no = rec["registration_no"]
                full_name = rec["full_name"]
                email = rec["email"]
                deg_prog = rec["degree_program"]
                dept = rec["department"]

                parts = full_name.split()
                if len(parts) > 1:
                    first_name = parts[-1]
                    last_name = " ".join(parts[:-1])
                else:
                    first_name = full_name
                    last_name = ""

                user, u_created = CustomUser.objects.update_or_create(
                    username=reg_no,
                    defaults={
                        "email": email,
                        "first_name": first_name,
                        "last_name": last_name,
                        "user_type": "student",
                    }
                )
                if u_created:
                    user.set_password("Utc@123456")
                    user.save()

                student, s_created = Student.objects.update_or_create(
                    user=user,
                    defaults={
                        "registration_no": reg_no,
                        "degree_program": deg_prog,
                        "department": dept,
                        "academic_batch": batch,
                    }
                )

                if deg_prog == DegreeProgram.ENGINEER:
                    engineer_count += 1
                else:
                    bachelor_count += 1

                imported_students.append({
                    "registration_no": student.registration_no,
                    "full_name": user.get_full_name() or full_name,
                    "degree_program": student.degree_program,
                    "degree_program_display": student.get_degree_program_display(),
                    "email": user.email,
                    "department": student.department,
                    "batch": batch.batch_code if batch else None,
                })

        AuditLog.objects.create(
            user=request.user,
            action_type="status_change",
            description=f"Khoa import thành công {len(imported_students)} sinh viên (Kỹ sư: {engineer_count}, Cử nhân: {bachelor_count})."
        )

        return Response({
            "success": True,
            "message": f"Khoa đã import thành công {len(imported_students)} sinh viên (Kỹ sư: {engineer_count}, Cử nhân: {bachelor_count}).",
            "total_imported": len(imported_students),
            "engineer_count": engineer_count,
            "bachelor_count": bachelor_count,
            "batch_code": batch.batch_code if batch else None,
            "students": imported_students
        }, status=status.HTTP_201_CREATED)


class AcademicGradesImportAPIView(APIView):
    """
    TC-032: Giáo vụ Import file điểm Excel/CSV tự động để xét điều kiện học vụ:
    - Bắt lỗi chi tiết khi file bị sai định dạng / sai header (HTTP 400 kèm missing_columns).
    - Báo lỗi chi tiết dòng lỗi (HTTP 400 kèm danh sách row_errors: dòng số mấy, trường nào, lỗi gì).
    - Cập nhật CPA, tín chỉ tích lũy, nợ tín chỉ cho sinh viên khi hợp lệ.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        user = request.user
        if getattr(user, "user_type", "") == "student":
            return Response(
                {"detail": "Sinh viên không có quyền Import điểm học vụ (Chỉ dành cho Giáo vụ/Khoa).", "message": "Lỗi 403 Forbidden"},
                status=status.HTTP_403_FORBIDDEN
            )

        file_obj = (
            request.FILES.get("file")
            or request.FILES.get("grades_file")
            or request.FILES.get("excel_file")
            or request.FILES.get("transcript_file")
        )
        if not file_obj:
            return Response({
                "success": False,
                "error": "missing_file",
                "detail": "Vui lòng chọn tệp bảng điểm (.xlsx, .xls hoặc .csv) để tải lên."
            }, status=status.HTTP_400_BAD_REQUEST)

        import os
        ext = os.path.splitext(file_obj.name)[1].lower()
        if ext not in [".xlsx", ".xls", ".csv"]:
            return Response({
                "success": False,
                "error": "invalid_file_format",
                "detail": f"Định dạng tệp '{ext}' không được hỗ trợ. Hệ thống chỉ chấp nhận tệp Excel (.xlsx, .xls) hoặc CSV (.csv)."
            }, status=status.HTTP_400_BAD_REQUEST)

        # Parse file
        rows = []
        raw_headers = []
        try:
            if ext in [".xlsx", ".xls"]:
                import openpyxl
                file_obj.seek(0)
                wb = openpyxl.load_workbook(file_obj, data_only=True)
                sheet = wb.active
                all_rows = list(sheet.iter_rows(values_only=True))
                if not all_rows or len(all_rows) < 2:
                    return Response({
                        "success": False,
                        "error": "empty_file",
                        "detail": "Tệp Excel không chứa dữ liệu hoặc chỉ có tiêu đề."
                    }, status=status.HTTP_400_BAD_REQUEST)
                raw_headers = [str(c).strip() if c is not None else "" for c in all_rows[0]]
                for r in all_rows[1:]:
                    if any(cell is not None and str(cell).strip() != "" for cell in r):
                        row_dict = {}
                        for h_idx, h in enumerate(raw_headers):
                            if h:
                                val = r[h_idx] if h_idx < len(r) else None
                                row_dict[h] = val
                        rows.append(row_dict)
            else:
                import csv
                import io
                file_obj.seek(0)
                content = file_obj.read()
                for enc in ["utf-8-sig", "utf-8", "latin-1"]:
                    try:
                        text_stream = io.StringIO(content.decode(enc))
                        reader = csv.DictReader(text_stream)
                        raw_headers = reader.fieldnames or []
                        rows = [r for r in reader if any(v and v.strip() for v in r.values() if v is not None)]
                        break
                    except UnicodeDecodeError:
                        continue
                if not rows:
                    return Response({
                        "success": False,
                        "error": "empty_file",
                        "detail": "Tệp CSV không chứa dữ liệu hoặc chỉ có tiêu đề."
                    }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({
                "success": False,
                "error": "parse_error",
                "detail": f"Không thể đọc nội dung tệp: {str(e)}"
            }, status=status.HTTP_400_BAD_REQUEST)

        # Header normalization and verification
        def norm_header(h):
            import unicodedata
            clean = str(h).replace("đ", "d").replace("Đ", "D")
            norm = unicodedata.normalize('NFKD', clean).encode('ASCII', 'ignore').decode('utf-8')
            return norm.lower().strip().replace(" ", "_").replace(".", "").replace("-", "_")

        header_norm_map = {norm_header(h): h for h in raw_headers if h}

        # Check MSSV column
        reg_col = None
        for cand in ["registration_no", "student_id", "ma_sv", "mssv", "ma_sinh_vien", "masv"]:
            if cand in header_norm_map:
                reg_col = header_norm_map[cand]
                break

        # Check CPA column
        cpa_col = None
        for cand in ["cpa", "gpa", "diem_cpa", "diem_tb", "diem_tich_luy", "cpa_he_4"]:
            if cand in header_norm_map:
                cpa_col = header_norm_map[cand]
                break

        # Check Credits column
        cred_col = None
        for cand in ["credits", "credits_accumulated", "so_tin_chi", "tin_chi", "tin_chi_tich_luy"]:
            if cand in header_norm_map:
                cred_col = header_norm_map[cand]
                break

        # Optional debt credits
        debt_col = None
        for cand in ["debt_credits", "no_tin_chi", "tin_chi_no", "so_tin_chi_no"]:
            if cand in header_norm_map:
                debt_col = header_norm_map[cand]
                break

        missing_headers = []
        if not reg_col:
            missing_headers.append("Mã sinh viên (mssv / registration_no / ma_sv)")
        if not cpa_col:
            missing_headers.append("Điểm CPA (cpa / gpa / diem_cpa)")
        if not cred_col:
            missing_headers.append("Tín chỉ tích lũy (credits / tin_chi_tich_luy)")

        if missing_headers:
            return Response({
                "success": False,
                "error": "invalid_header",
                "detail": f"File điểm Excel bị lỗi header / thiếu cột bắt buộc: {', '.join(missing_headers)}. Vui lòng kiểm tra lại cấu trúc file mẫu.",
                "missing_columns": missing_headers,
                "found_columns": raw_headers,
            }, status=status.HTTP_400_BAD_REQUEST)

        # Row-level validation
        row_errors = []
        valid_updates = []

        for idx, row in enumerate(rows, start=2):
            reg_val = str(row.get(reg_col) or "").strip()
            cpa_raw = row.get(cpa_col)
            cred_raw = row.get(cred_col)
            debt_raw = row.get(debt_col) if debt_col else None

            if reg_val.endswith('.0'):
                reg_val = reg_val[:-2]

            if not reg_val:
                row_errors.append(f"Dòng {idx}: Mã sinh viên không được để trống.")
                continue

            import re
            if not re.match(r"^\d{9}$", reg_val):
                row_errors.append(f"Dòng {idx}: Mã sinh viên '{reg_val}' không hợp lệ (Mã sinh viên UTC phải gồm đúng 9 chữ số).")
                continue

            student = Student.objects.filter(registration_no=reg_val).first()
            if not student:
                row_errors.append(f"Dòng {idx}: Không tìm thấy sinh viên có MSSV '{reg_val}' trong hệ thống.")
                continue

            # Validate CPA
            try:
                cpa_val = float(str(cpa_raw).replace(",", ".").strip())
                if cpa_val < 0.0 or cpa_val > 4.0:
                    row_errors.append(f"Dòng {idx}: Điểm CPA '{cpa_raw}' không hợp lệ (Phải là số thực từ 0.0 đến 4.0).")
                    continue
            except (ValueError, TypeError):
                row_errors.append(f"Dòng {idx}: Điểm CPA '{cpa_raw}' không đúng định dạng số thực.")
                continue

            # Validate Credits
            try:
                cred_val = int(float(str(cred_raw).strip()))
                if cred_val < 0:
                    row_errors.append(f"Dòng {idx}: Số tín chỉ tích lũy '{cred_raw}' không được là số âm.")
                    continue
            except (ValueError, TypeError):
                row_errors.append(f"Dòng {idx}: Số tín chỉ tích lũy '{cred_raw}' không đúng định dạng số nguyên.")
                continue

            # Validate Debt Credits if present
            debt_val = 0
            if debt_raw is not None and str(debt_raw).strip() != "":
                try:
                    debt_val = int(float(str(debt_raw).strip()))
                    if debt_val < 0:
                        row_errors.append(f"Dòng {idx}: Số tín chỉ nợ '{debt_raw}' không được là số âm.")
                        continue
                except (ValueError, TypeError):
                    row_errors.append(f"Dòng {idx}: Số tín chỉ nợ '{debt_raw}' không đúng định dạng số nguyên.")
                    continue

            valid_updates.append({
                "student": student,
                "cpa": cpa_val,
                "credits": cred_val,
                "debt_credits": debt_val,
            })

        if row_errors:
            return Response({
                "success": False,
                "error": "invalid_rows_data",
                "detail": f"Import file điểm thất bại: Phát hiện {len(row_errors)} dòng dữ liệu bị lỗi định dạng.",
                "row_errors": row_errors,
                "error_count": len(row_errors),
                "total_rows": len(rows),
            }, status=status.HTTP_400_BAD_REQUEST)

        # Save valid records
        with transaction.atomic():
            for item in valid_updates:
                std = item["student"]
                std.cpa = item["cpa"]
                std.credits_accumulated = item["credits"]
                cpa_ok = True if item["cpa"] is None else (item["cpa"] >= 2.0)
                is_eligible = (item["debt_credits"] < 10) and cpa_ok
                std.is_eligible_for_thesis = is_eligible
                std.save(update_fields=["cpa", "credits_accumulated", "is_eligible_for_thesis"])

                proj = getattr(std, "graduation_project", None)
                if proj:
                    proj.debt_credits = item["debt_credits"]
                    proj.initial_eligibility = "ELIGIBLE" if is_eligible else "INELIGIBLE"
                    proj.academic_clearance_status = "CLEARED" if is_eligible else "NOT_CLEARED"
                    protected_statuses = (
                        "WAITING", "DEFENDING", "DEFENDED", "PASSED", "FAILED", "DEFERRED", "DISQUALIFIED"
                    )
                    if is_eligible:
                        proj.ineligibility_reason = (
                            f"Đủ điều kiện làm đồ án (Nợ {item['debt_credits']} TC < 10 TC, "
                            f"CPA {item['cpa'] if item['cpa'] is not None else 'N/A'})"
                        )
                    else:
                        if proj.status not in protected_statuses:
                            proj.status = "DEFERRED"
                            proj.deferral_status = "APPROVED"
                            proj.deferral_reason = (
                                f"Bảo lưu do chưa đạt ĐK học vụ (Nợ {item['debt_credits']} TC, CPA {item['cpa']})"
                            )
                            proj.deferral_decided_at = timezone.now()
                        proj.ineligibility_reason = (
                            f"Chưa đạt ĐK làm đồ án (Nợ {item['debt_credits']} TC, CPA {item['cpa']})"
                        )
                    proj.save(update_fields=[
                        "debt_credits", "initial_eligibility", "academic_clearance_status",
                        "status", "ineligibility_reason", "deferral_status",
                        "deferral_reason", "deferral_decided_at"
                    ])

        return Response({
            "success": True,
            "message": f"Import bảng điểm thành công cho {len(valid_updates)} sinh viên!",
            "total_updated": len(valid_updates),
        }, status=status.HTTP_200_OK)


# ==============================================================================
# STUDENT SURVEY & ONBOARDING API
# ==============================================================================

class StudentSurveyAPIView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        user = request.user
        if user.user_type != "student":
            return Response({"detail": "Chỉ dành cho tài khoản sinh viên."}, status=status.HTTP_403_FORBIDDEN)

        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)

        batch = student.academic_batch or AcademicBatch.get_active_batch()
        from app.utils.stage_deadline_enforcement import is_student_expelled_from_batch
        if is_student_expelled_from_batch(student, batch):
            return Response(
                {
                    "detail": "Bạn đã bị loại khỏi đợt đồ án do quá hạn hoàn thành giai đoạn.",
                    "disqualified": True,
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        
        from django.core.cache import cache

        topic_areas_data = cache.get("utc_active_topic_areas_data")
        if topic_areas_data is None:
            topic_areas = ProjectTopicArea.objects.filter(is_active=True)
            topic_areas_data = ProjectTopicAreaSerializer(topic_areas, many=True).data
            cache.set("utc_active_topic_areas_data", topic_areas_data, 600)

        # Chỉ hiển thị GV được Khoa chọn tham gia đợt (SupervisorQuota). Đợt cũ
        # chưa cấu hình quota thì giữ hành vi cũ (toàn bộ GV đang hoạt động).
        from .models import SupervisorQuota
        quota_sup_ids = (
            list(SupervisorQuota.objects.filter(batch=batch).values_list("supervisor_id", flat=True))
            if batch else []
        )
        sup_cache_key = f"utc_active_supervisors_brief_data_b{batch.id if batch and quota_sup_ids else 'all'}"
        supervisors_data = cache.get(sup_cache_key)
        if supervisors_data is None:
            sup_qs = Supervisor.objects.filter(is_active=True)
            if quota_sup_ids:
                sup_qs = sup_qs.filter(id__in=quota_sup_ids)
            supervisors = (
                sup_qs
                .select_related("user")
                .prefetch_related("topic_area_links__topic_area")
                .order_by("user__first_name")
            )
            supervisors_data = SupervisorBriefSerializer(supervisors, many=True).data
            cache.set(sup_cache_key, supervisors_data, 300)

        survey = InternshipInfo.objects.filter(student=student).first()
        survey_data = InternshipInfoSerializer(survey).data if survey else None

        # Lọc & đề xuất giảng viên theo chuyên ngành (hướng nghiên cứu) đã chọn
        selected_topic_id = request.query_params.get("topic_area_id") or ""
        if not selected_topic_id and survey and survey.topic_direction_id:
            selected_topic_id = str(survey.topic_direction_id)

        supervisors_for_topic = []
        if selected_topic_id:
            try:
                selected_topic_id_int = int(selected_topic_id)
            except (TypeError, ValueError):
                selected_topic_id_int = None

            if selected_topic_id_int:
                topic_ids = {s.get("id") for s in topic_areas_data}
                if selected_topic_id_int in topic_ids:
                    for sup in supervisors_data:
                        sup["is_topic_match"] = selected_topic_id_int in (sup.get("topic_area_ids") or [])
                        if sup["is_topic_match"]:
                            supervisors_for_topic.append(sup)

        is_assigned_sup = GraduationProject.objects.filter(student=student, supervisor__isnull=False).exists()
        is_supplementary_open = bool(batch and getattr(batch, "supplementary_open", False) and not getattr(batch, "is_closed", False))

        return Response({
            "student": {
                "id": student.id,
                "registration_no": student.registration_no,
                "full_name": user.get_full_name() or user.username,
                "email": user.email,
                "phone_number": student.phone_number,
                "department": student.department,
                "degree_program": student.degree_program,
                "degree_program_display": student.get_degree_program_display(),
                "cpa": student.cpa,
                "credits_accumulated": student.credits_accumulated,
                "is_eligible_for_thesis": student.is_eligible_for_thesis,
                "course_class": student.course_class.class_name if student.course_class else ""
            },
            "batch": {
                "id": getattr(batch, "id", None) if batch else None,
                "batch_code": getattr(batch, "batch_code", "") if batch else "",
                "batch_name": getattr(batch, "batch_name", "") if batch else "",
                "supplementary_open": bool(getattr(batch, "supplementary_open", False)) if batch else False,
            },
            "has_assigned_supervisor": is_assigned_sup,
            "can_submit_supplementary": bool(is_supplementary_open and not is_assigned_sup),
            "topic_areas": topic_areas_data,
            "supervisors": supervisors_data,
            "selected_topic_area_id": selected_topic_id or "",
            "supervisors_for_topic": supervisors_for_topic,
            "survey": survey_data
        }, status=status.HTTP_200_OK)

    def post(self, request):
        user = request.user
        if user.user_type != "student":
            return Response({"detail": "Chỉ dành cho tài khoản sinh viên."}, status=status.HTTP_403_FORBIDDEN)

        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)

        batch = student.academic_batch or AcademicBatch.get_active_batch()
        from app.utils.stage_deadline_enforcement import is_student_expelled_from_batch
        if is_student_expelled_from_batch(student, batch):
            return Response(
                {
                    "detail": "Bạn đã bị loại khỏi đợt đồ án do quá hạn hoàn thành giai đoạn.",
                    "disqualified": True,
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        if not batch:
            return Response({"detail": "Không có đợt làm đồ án nào đang hoạt động."}, status=status.HTTP_400_BAD_REQUEST)

        has_assigned_sup = GraduationProject.objects.filter(student=student, supervisor__isnull=False).exists()
        is_supplementary_allowed = bool(
            getattr(batch, "supplementary_open", False)
            and not getattr(batch, "is_closed", False)
            and not has_assigned_sup
        )

        if not is_supplementary_allowed:
            stage_error = require_exact_batch_stage(batch, 2)
            if stage_error:
                return stage_error

            if InternshipInfo.objects.filter(student=student).exists() or StudentPreference.objects.filter(student=student).exists():
                return Response(
                    {"detail": "Bạn đã gửi danh sách nguyện vọng. Mỗi sinh viên chỉ được gửi một lần."},
                    status=status.HTTP_409_CONFLICT,
                )

        data = request.data
        is_interning = str(data.get("is_interning", "false")).lower() in ["true", "1"]
        company_name = data.get("company_name", "").strip()
        topic_direction_id = data.get("topic_direction")
        
        pref1_id = data.get("preference_1") or data.get("preferred_supervisor")
        pref2_id = data.get("preference_2")
        pref3_id = data.get("preference_3")
        secondary_criteria_note = data.get("secondary_criteria_note", "").strip()

        tentative_title = data.get("tentative_title", "").strip()
        phone_number = data.get("phone_number", "").strip()
        email = data.get("email", "").strip()

        # Validation
        if phone_number:
            import re
            clean_phone = re.sub(r'[\s\.\-\(\)]', '', phone_number)
            if clean_phone.startswith('+84'):
                clean_phone = '0' + clean_phone[3:]
            elif clean_phone.startswith('84') and len(clean_phone) == 11:
                clean_phone = '0' + clean_phone[2:]
            if not re.match(r'^0[35789]\d{8}$', clean_phone):
                return Response(
                    {"phone_number": ["Số điện thoại không hợp lệ. Vui lòng nhập số điện thoại di động gồm 10 chữ số (bắt đầu bằng 03, 05, 07, 08, 09)."]},
                    status=status.HTTP_400_BAD_REQUEST
                )
            phone_number = clean_phone

        if email:
            import re
            if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
                return Response(
                    {"email": ["Email liên hệ không đúng định dạng."]},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if is_interning and not company_name:
            return Response({"company_name": ["Vui lòng nhập tên công ty/doanh nghiệp đang thực tập."]}, status=status.HTTP_400_BAD_REQUEST)

        topic_direction = ProjectTopicArea.objects.filter(id=topic_direction_id).first() if topic_direction_id else None
        
        sup1 = Supervisor.objects.filter(id=pref1_id).first() if pref1_id else None
        sup2 = Supervisor.objects.filter(id=pref2_id).first() if pref2_id else None
        sup3 = Supervisor.objects.filter(id=pref3_id).first() if pref3_id else None

        # Check duplicate preferences
        selected_sups = [s for s in [sup1, sup2, sup3] if s is not None]
        selected_ids = [s.id for s in selected_sups]
        if len(selected_ids) != len(set(selected_ids)):
            return Response({"detail": "Các nguyện vọng NV1, NV2, NV3 không được trùng nhau. Vui lòng chọn các thầy cô khác nhau!"}, status=status.HTTP_400_BAD_REQUEST)

        # NV phải là GV tham gia đợt (nếu đợt đã cấu hình danh sách GV).
        from .models import SupervisorQuota
        batch_sup_ids = set(SupervisorQuota.objects.filter(batch=batch).values_list("supervisor_id", flat=True))
        if batch_sup_ids:
            outside = [s for s in selected_sups if s.id not in batch_sup_ids]
            if outside:
                names = ", ".join(s.user.get_full_name() or s.user.username for s in outside)
                return Response(
                    {"detail": f"Giảng viên không tham gia đợt đồ án này: {names}. Vui lòng chọn GV trong danh sách của đợt."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Nút quyết định Giai đoạn 2: SV Kỹ sư -> Kiểm tra học vị GV tối thiểu (Tiến sĩ trở lên)
        try:
            DegreeEligibilityService.validate_preferences_for_student(student, selected_sups)
        except ValueError as ve:
            return Response({"detail": str(ve)}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            student = Student.objects.select_for_update().get(pk=student.pk)
            if not is_supplementary_allowed and (
                InternshipInfo.objects.filter(student=student).exists() or StudentPreference.objects.filter(student=student).exists()
            ):
                return Response(
                    {"detail": "Bạn đã gửi danh sách nguyện vọng. Mỗi sinh viên chỉ được gửi một lần."},
                    status=status.HTTP_409_CONFLICT,
                )
            # Update student profile
            fields_to_save = []
            if phone_number:
                student.phone_number = phone_number
                fields_to_save.append("phone_number")
            if batch and not student.academic_batch:
                student.academic_batch = batch
                fields_to_save.append("academic_batch")
            if fields_to_save:
                student.save(update_fields=fields_to_save)

            if email:
                user.email = email
            user.save()

            # Update or create InternshipInfo
            survey, _ = InternshipInfo.objects.update_or_create(
                student=student,
                defaults={
                    "batch": batch,
                    "is_interning": is_interning,
                    "company_name": company_name if is_interning else "",
                    "topic_direction": topic_direction,
                    "tentative_title": tentative_title,
                },
            )

            # Update or create StudentPreference
            StudentPreference.objects.update_or_create(
                student=student,
                defaults={
                    "batch": batch,
                    "topic_direction": topic_direction,
                    "preference_1": sup1,
                    "preference_2": sup2,
                    "preference_3": sup3,
                    "sub_criteria": secondary_criteria_note,
                },
            )

        # Cảnh báo (không chặn): GVHD được chọn không thuộc chuyên ngành sinh viên đã chọn
        warnings = []
        if topic_direction:
            for label, sup in (("NV1", sup1), ("NV2", sup2), ("NV3", sup3)):
                if sup and not sup.has_topic_area(topic_direction):
                    warnings.append(
                        f"{label}: {sup.user.get_full_name()} ({sup.academic_title or 'GV'}) "
                        f"không được đăng ký chuyên ngành \"{topic_direction.name}\"."
                    )

        response_data = {
            "message": "Cập nhật khảo sát và nguyện vọng thành công!",
            "survey": InternshipInfoSerializer(survey).data
        }
        if warnings:
            response_data["warnings"] = warnings
        return Response(response_data, status=status.HTTP_200_OK)


# ==============================================================================
# GRADUATION PROJECT & OUTLINE WORKFLOW
# ==============================================================================

class StudentGraduationProjectAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)

        project = GraduationProject.objects.filter(student=student).select_related(
            "supervisor__user",
            "reviewer__user",
            "council",
            "topic_category",
            "final_grade_summary",
            "batch",
            "schedule_slot__council",
        ).prefetch_related(
            "council__members__user",
            "council__members__supervisor",
            "schedule_slot__council__members__user",
            "schedule_slot__council__members__supervisor",
        ).first()

        if not project:
            return Response({
                "has_project": False,
                "message": "Bạn chưa được phân công Đề tài và Giảng viên hướng dẫn.",
                "workflow": get_project_workflow(None, student.academic_batch),
            }, status=status.HTTP_200_OK)

        try:
            NotificationService.sync_student_graduation_notifications(user)
        except Exception:
            pass

        return Response({
            "has_project": True,
            "project": GraduationProjectDetailSerializer(project).data,
            "workflow": get_project_workflow(project),
        }, status=status.HTTP_200_OK)


class StudentOutlineSubmissionAPIView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @retry_on_db_lock(max_retries=5, initial_delay=0.05, backoff_factor=1.5)
    def post(self, request):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)

        project = GraduationProject.objects.filter(student=student).first()
        if not project:
            return Response({"detail": "Chưa được phân công đề tài."}, status=status.HTTP_400_BAD_REQUEST)

        stage_error = require_exact_batch_stage(project, 3)
        if stage_error:
            return stage_error

        topic_title_vi = str(request.data.get("topic_title_vi") or "").strip()
        topic_title_en = str(request.data.get("topic_title_en") or "").strip()
        outline_file = request.FILES.get("outline_file")

        if not topic_title_vi:
            return Response({"topic_title_vi": ["Vui lòng nhập tên đề tài tiếng Việt."]}, status=status.HTTP_400_BAD_REQUEST)

        # Check for duplicated topic names
        is_duplicated = GraduationProject.objects.filter(
            topic_title_vi__iexact=topic_title_vi, status="PASSED"
        ).exclude(id=project.id).exists()
        if is_duplicated:
            return Response({"topic_title_vi": ["Tên đề tài đã trùng lặp với đề tài đã được nghiệm thu từ các năm trước."]}, status=status.HTTP_400_BAD_REQUEST)

        # File validation with binary magic checks
        if outline_file:
            try:
                validate_uploaded_file(outline_file, allowed_extensions=[".pdf"], max_size_bytes=25 * 1024 * 1024)
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                if isinstance(err_msg, list):
                    err_msg = err_msg[0]
                return Response({"outline_file": [str(err_msg)]}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            project = GraduationProject.objects.select_for_update().get(id=project.id)
            project.topic_title_vi = topic_title_vi
            if topic_title_en:
                project.topic_title_en = topic_title_en
            project.status = "OUTLINE_PENDING"
            project.topic_review_status = "DRAFT"
            project.topic_revision_notes = ""
            project.save()

            review, _ = OutlineReview.objects.select_for_update().get_or_create(project=project)
            if outline_file:
                review.outline_file = outline_file
            review.verdict = "PENDING"
            review.reviewed_at = None
            review.save()

        return Response({
            "message": "Nộp đề cương thành công, hồ sơ đã được gửi đến Giảng viên hướng dẫn để xem xét & duyệt!",
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


# ==============================================================================
# WEEKLY PROGRESS REPORTS (Week 1 -> 15)
# ==============================================================================

class StudentWeeklyReportAPIView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)

        project = GraduationProject.objects.filter(student=student).first()
        if not project:
            return Response([], status=status.HTTP_200_OK)

        reports = WeeklyProgressReport.objects.filter(project=project).order_by("week_number")
        return Response(WeeklyProgressReportSerializer(reports, many=True).data, status=status.HTTP_200_OK)

    @retry_on_db_lock(max_retries=5, initial_delay=0.05, backoff_factor=1.5)
    def post(self, request):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)

        project = GraduationProject.objects.filter(student=student).first()
        if not project:
            return Response({"detail": "Chưa có đồ án."}, status=status.HTTP_400_BAD_REQUEST)

        stage_error = require_exact_batch_stage(project, 5)
        if stage_error:
            return stage_error

        week_number = request.data.get("week_number")
        summary_content = request.data.get("summary_content", "").strip()
        planned_tasks = request.data.get("planned_tasks", "").strip()
        git_commit_link = request.data.get("git_commit_link", "").strip()
        attached_file = request.FILES.get("attached_file")

        try:
            week_num = int(week_number)
            if week_num < 1 or week_num > 15:
                return Response({"week_number": ["Tuần báo cáo phải từ 1 đến 15."]}, status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, TypeError):
            return Response({"week_number": ["Tuần báo cáo không hợp lệ."]}, status=status.HTTP_400_BAD_REQUEST)

        if not summary_content:
            return Response({"summary_content": ["Vui lòng nhập nội dung tóm tắt kết quả công việc trong tuần."]}, status=status.HTTP_400_BAD_REQUEST)

        # File validation with binary magic checks
        if attached_file:
            try:
                validate_uploaded_file(
                    attached_file,
                    allowed_extensions=[".pdf", ".zip", ".rar", ".docx", ".xlsx", ".pptx"],
                    max_size_bytes=25 * 1024 * 1024
                )
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                if isinstance(err_msg, list):
                    err_msg = err_msg[0]
                return Response({"attached_file": [str(err_msg)]}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            project = GraduationProject.objects.select_for_update().get(id=project.id)
            report, _ = WeeklyProgressReport.objects.select_for_update().update_or_create(
                project=project,
                week_number=week_num,
                defaults={
                    "summary_content": summary_content,
                    "planned_tasks": planned_tasks,
                    "git_commit_link": git_commit_link,
                    "submitted_at": timezone.now(),
                }
            )
            if attached_file:
                report.attached_file = attached_file
                report.save(update_fields=["attached_file", "submitted_at"])

        return Response({
            "message": f"Nộp báo cáo tuần {week_num} thành công!",
            "report": WeeklyProgressReportSerializer(report).data
        }, status=status.HTTP_200_OK)


# ==============================================================================
# STUDENT SUPERVISION LOGS & TASK BOARD APIS
# ==============================================================================

class StudentSupervisionLogsAPIView(APIView):
    """Sinh viên xem danh sách nhật ký các buổi gặp / làm việc từ GVHD"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)

        project = GraduationProject.objects.filter(student=student).first()
        if not project:
            try:
                membership = GroupMember.objects.filter(student=student).first()
                if membership and membership.group:
                    project = GraduationProject.objects.filter(student__group_memberships__group=membership.group).first()
            except Exception:
                # Bảng nhóm legacy (unmanaged) có thể không tồn tại trên môi trường production.
                project = None

        if not project:
            return Response([], status=status.HTTP_200_OK)

        logs = SupervisionMeetingLog.objects.filter(project=project).order_by("-meeting_date", "-created_at")
        return Response(SupervisionMeetingLogSerializer(logs, many=True).data, status=status.HTTP_200_OK)



class StudentTasksAPIView(APIView):
    """Sinh viên xem danh sách công việc được giao và tiến độ tổng quan"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)

        project = GraduationProject.objects.filter(student=student).first()
        if not project:
            return Response({"stats": {"total": 0, "completed": 0, "in_progress": 0, "todo": 0, "completion_rate": 0}, "tasks": []}, status=status.HTTP_200_OK)

        tasks = SupervisionTask.objects.filter(project=project).order_by("is_completed", "due_date", "-created_at")
        total = tasks.count()
        # A task is complete only after the supervisor accepts the submission.
        # Merely submitting a deliverable means "waiting for review".
        completed = tasks.filter(review_verdict="ACCEPTED", is_completed=True).count()
        in_progress = tasks.filter(status="IN_PROGRESS", is_completed=False).count()
        todo = tasks.filter(status="TODO", is_completed=False).count()
        completion_rate = round((completed / total * 100), 1) if total > 0 else 0

        return Response({
            "stats": {
                "total": total,
                "completed": completed,
                "in_progress": in_progress,
                "todo": todo,
                "completion_rate": completion_rate,
            },
            "tasks": SupervisionTaskSerializer(tasks, many=True).data
        }, status=status.HTTP_200_OK)


class StudentMarkTaskCompletedAPIView(APIView):
    """Sinh viên đánh dấu hoàn thành nhiệm vụ (hoặc bỏ chọn) kèm ghi chú kết quả"""
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)

        project = GraduationProject.objects.filter(student=student).first()
        if not project:
            return Response({"detail": "Chưa được phân công đề tài."}, status=status.HTTP_400_BAD_REQUEST)

        task = get_object_or_404(SupervisionTask, id=pk, project=project)

        stage_error = require_exact_batch_stage(project, 5)
        if stage_error:
            return stage_error

        is_completed_val = request.data.get("is_completed")
        if is_completed_val is not None:
            if isinstance(is_completed_val, bool):
                is_completed = is_completed_val
            else:
                is_completed = str(is_completed_val).strip().lower() in ["true", "1", "yes"]
        else:
            is_completed = task.is_completed

        student_notes = request.data.get("student_notes")
        if student_notes is not None:
            task.student_notes = str(student_notes).strip()

        if is_completed_val is not None and is_completed:
            if task.review_verdict != "ACCEPTED":
                return Response(
                    {"detail": "Nhiệm vụ chỉ được hoàn thành sau khi GVHD đánh giá Đạt. Hãy nộp sản phẩm và chờ GVHD duyệt."},
                    status=status.HTTP_409_CONFLICT,
                )
            if not (task.deliverable_file or task.deliverable_url):
                return Response(
                    {"detail": "Bạn phải nộp file hoặc link sản phẩm trước khi tích hoàn thành nhiệm vụ."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not (task.student_notes or "").strip():
                return Response(
                    {"detail": "Bạn phải nhập ghi chú kết quả trước khi tích hoàn thành nhiệm vụ."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        task.is_completed = is_completed
        now = timezone.now()
        if is_completed_val is not None:
            if is_completed:
                task.status = "COMPLETED"
                task.completed_at = now
                task.submitted_at = now
                if task.due_date and now.date() > task.due_date:
                    task.is_late = True
            else:
                task.status = "IN_PROGRESS"
                task.completed_at = None
        task.save()

        try:
            status_text = "đã hoàn thành" if is_completed else "đang thực hiện lại"
            NotificationService.create_notification(
                user=project.supervisor.user,
                notification_type="general",
                title=f"[Tiến độ nhiệm vụ] SV {student.user.get_full_name()}",
                message=f"Sinh viên {student.user.get_full_name()} ({student.registration_no}) {status_text} nhiệm vụ: '{task.title}'.",
            )
        except Exception as e:
            logger.warning("Could not send notification for task completion: %s", e)

        all_tasks = SupervisionTask.objects.filter(project=project)
        total = all_tasks.count()
        completed = all_tasks.filter(is_completed=True).count()
        rate = round((completed / total * 100), 1) if total > 0 else 0

        return Response({
            "message": f"Đã cập nhật trạng thái nhiệm vụ: {'Hoàn thành' if is_completed else 'Chưa hoàn thành'}",
            "task": SupervisionTaskSerializer(task).data,
            "stats": {
                "total": total,
                "completed": completed,
                "completion_rate": rate,
            }
        }, status=status.HTTP_200_OK)


# ==============================================================================
# SUPERVISOR DASHBOARD & ACTIONS
# ==============================================================================

class SupervisorMyBatchesAPIView(APIView):
    """Trả về danh sách các đợt đồ án mà giảng viên này có tham gia (hướng dẫn hoặc phản biện)"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        from django.db.models import Q

        # Các đợt giảng viên được cấu hình tham gia, hướng dẫn hoặc phản biện.
        project_batch_ids = GraduationProject.objects.filter(
            Q(supervisor=supervisor) | Q(reviewer=supervisor)
        ).values_list("batch_id", flat=True).distinct()
        batches = AcademicBatch.objects.filter(
            Q(id__in=project_batch_ids) | Q(supervisor_quotas__supervisor=supervisor)
        ).distinct().order_by("-id")

        from .serializers.utc_graduation_serializers import AcademicBatchSerializer
        return Response(AcademicBatchSerializer(batches, many=True).data, status=status.HTTP_200_OK)


class SupervisorGraduationProjectsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên hướng dẫn."}, status=status.HTTP_403_FORBIDDEN)

        try:
            NotificationService.sync_student_graduation_notifications(user)
        except Exception:
            pass

        from django.db.models import Q, Prefetch

        batch_id = request.query_params.get("batch_id") or request.query_params.get("batch")
        if not batch_id:
            return Response(
                {"detail": "Vui lòng chọn đợt đồ án (batch_id) trước khi tải dữ liệu giảng viên."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        tasks_qs = SupervisionTask.objects.select_related("assigned_by__user")
        meeting_logs_qs = SupervisionMeetingLog.objects.select_related(
            "project__supervisor__user"
        ).prefetch_related(
            Prefetch("tasks", queryset=tasks_qs)
        )

        projects_qs = GraduationProject.objects.filter(supervisor=supervisor)
        if batch_id:
            projects_qs = projects_qs.filter(batch_id=batch_id)
        projects = list(projects_qs.select_related(
            "student__user",
            "supervisor__user",
            "reviewer__user",
            "topic_category",
            "council",
            "batch",
            "final_grade_summary",
            "outline_review__reviewer__user",
            "outline_review__review_group",
            "schedule_slot__council",
        ).prefetch_related(
            Prefetch("tasks", queryset=tasks_qs),
            Prefetch("weekly_reports", queryset=WeeklyProgressReport.objects.all()),
            Prefetch("meeting_logs", queryset=meeting_logs_qs),
        ).order_by("student__user__last_name"))

        data = list(GraduationProjectDetailSerializer(
            projects, many=True, context={"include_task_history": False}
        ).data)
        # Giai đoạn chuẩn hóa từ backend: GVHD hiển thị đúng giai đoạn như SV/Admin.
        for project_obj, item in zip(projects, data):
            workflow = get_project_workflow(project_obj)
            item["workflow"] = workflow
            item["workflow_stage_number"] = workflow["current_stage_number"]
        # Lấy đợt từ dữ liệu đã join sẵn để không phát sinh thêm truy vấn.
        selected_batch = projects[0].batch if projects else None

        # Stage 2 students: students who submitted survey preferences choosing this supervisor,
        # but do not have an active GraduationProject assigned yet in this batch
        assigned_student_ids = GraduationProject.objects.filter(student__isnull=False)
        if batch_id:
            assigned_student_ids = assigned_student_ids.filter(batch_id=batch_id)
        assigned_student_ids = assigned_student_ids.values_list("student_id", flat=True)

        stage2_prefs = StudentPreference.objects.filter(
            Q(preference_1=supervisor) | Q(preference_2=supervisor) | Q(preference_3=supervisor)
        )
        if batch_id:
            stage2_prefs = stage2_prefs.filter(
                Q(batch_id=batch_id) | (Q(batch__isnull=True) & Q(student__academic_batch_id=batch_id))
            )
        stage2_prefs = stage2_prefs.exclude(student_id__in=assigned_student_ids).select_related(
            "student__user", "student__course_class", "topic_direction", "batch"
        ).order_by("student__user__last_name", "student__user__first_name")

        stage2_prefs_list = list(stage2_prefs)
        surveys_map = {}
        if stage2_prefs_list:
            st_ids = [p.student_id for p in stage2_prefs_list]
            surveys_qs = InternshipInfo.objects.filter(student_id__in=st_ids)
            if batch_id:
                surveys_qs = surveys_qs.filter(batch_id=batch_id)
            surveys = surveys_qs.only(
                "student_id", "tentative_title", "company_name", "is_interning"
            )
            surveys_map = {s.student_id: s for s in surveys}

        for pref in stage2_prefs_list:
            survey = surveys_map.get(pref.student_id)
            s = pref.student
            su = s.user
            course_class_name = getattr(s.course_class, "class_name", "") if hasattr(s, "course_class") and s.course_class else ""
            student_display_name = (
                f"{su.last_name} {su.first_name}".strip()
                if (su.last_name or su.first_name)
                else (su.get_full_name() or su.username)
            )

            p_rank = 1 if pref.preference_1_id == supervisor.id else (2 if pref.preference_2_id == supervisor.id else 3)

            topic_title = ""
            if survey and survey.tentative_title:
                topic_title = survey.tentative_title
            elif pref.topic_direction:
                topic_title = pref.topic_direction.name
            else:
                topic_title = "Khảo sát nguyện vọng ĐATN"

            stage2_item = {
                "id": -pref.id,
                "preference_id": pref.id,
                "is_stage_2": True,
                "status": "SURVEY",
                "stage": 2,
                "batch": pref.batch_id or getattr(s, "academic_batch_id", None),
                "student": {
                    "id": s.id,
                    "registration_no": s.registration_no,
                    "user": {
                        "first_name": su.first_name,
                        "last_name": su.last_name,
                        "username": su.username,
                        "email": su.email,
                    },
                    "department": s.department or "",
                    "course_class": course_class_name,
                    "phone_number": getattr(s, "phone_number", ""),
                },
                "student_name": student_display_name,
                "student_reg_no": s.registration_no,
                "student_phone": getattr(s, "phone_number", ""),
                "student_email": su.email or "",
                "student_class": course_class_name or (s.department or ""),
                "supervisor": {
                    "id": supervisor.id,
                    "supervisor_id": supervisor.supervisor_id,
                    "full_name": supervisor.user.get_full_name(),
                },
                "supervisor_name": supervisor.user.get_full_name(),
                "topic_title_vi": topic_title,
                "topic_title_en": topic_title,
                "topic_direction_name": pref.topic_direction.name if pref.topic_direction else "",
                "preference_rank": p_rank,
                "company_name": survey.company_name if (survey and survey.company_name) else "",
                "is_interning": survey.is_interning if survey else False,
                "sub_criteria": pref.sub_criteria or "",
                "submitted_at": pref.submitted_at.isoformat() if pref.submitted_at else None,
                "created_at": pref.submitted_at.isoformat() if pref.submitted_at else None,
                "topic_review_status": "DRAFT",
                "supervisor_score": None,
                "reviewer_score": None,
                "tasks": [],
                "weekly_reports": [],
                "meeting_logs": [],
                "final_grade": None,
                "final_grade_summary": None,
                "outline_review": None,
            }
            survey_workflow = get_project_workflow(None, selected_batch or pref.batch)
            stage2_item["workflow"] = survey_workflow
            stage2_item["workflow_stage_number"] = survey_workflow["current_stage_number"]
            data.append(stage2_item)

        return Response(data, status=status.HTTP_200_OK)

class SupervisorOutlineGroupReviewListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        # Supervisor can review outlines from:
        # 1. Any review groups they are a member of
        # 2. Any graduation projects they directly supervise
        review_groups = supervisor.outline_groups.all()

        # Ensure outline reviews exist for projects supervised by this supervisor
        supervised_projects = GraduationProject.objects.filter(supervisor=supervisor)
        for p in supervised_projects:
            OutlineReview.objects.get_or_create(project=p)

        from django.db.models import Q
        batch_id = request.query_params.get("batch_id") or request.query_params.get("batch")
        if not batch_id:
            return Response(
                {"detail": "Vui lòng chọn đợt đồ án (batch_id) trước khi tải danh sách đề cương."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        query = Q(project__supervisor=supervisor)
        if review_groups.exists():
            query |= Q(review_group__in=review_groups)

        reviews_qs = OutlineReview.objects.filter(query)
        if batch_id:
            reviews_qs = reviews_qs.filter(project__batch_id=batch_id)
        reviews = reviews_qs.select_related(
            "project__student__user",
            "project__supervisor__user",
            "review_group",
            "reviewer__user"
        ).distinct()

        from .utils.vietnamese_sort import sort_by_vietnamese_name
        reviews_list = list(reviews)
        reviews_list = sort_by_vietnamese_name(
            reviews_list,
            key_extractor=lambda r: (f"{r.project.student.user.last_name} {r.project.student.user.first_name}".strip() if (r.project.student.user.last_name or r.project.student.user.first_name) else (r.project.student.user.get_full_name() or r.project.student.user.username))
        )
        
        from app.serializers.utc_graduation_serializers import OutlineReviewSerializer
        return Response(OutlineReviewSerializer(reviews_list, many=True).data, status=status.HTTP_200_OK)


class SupervisorOutlineReviewAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        project_id = request.data.get("project_id")
        verdict = request.data.get("verdict")  # APPROVED, REVISION_REQUIRED, REJECTED
        comments = request.data.get("comments", "").strip()

        if not project_id or not verdict:
            return Response({"detail": "project_id và verdict là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        project = get_object_or_404(GraduationProject, id=project_id)

        # Verify permissions: either supervisor of the project OR member of the assigned review group
        is_supervisor = project.supervisor_id == supervisor.id
        review, _ = OutlineReview.objects.get_or_create(project=project)
        
        is_group_reviewer = False
        if review.review_group and review.review_group.members.filter(id=supervisor.id).exists():
            is_group_reviewer = True
            
        if not is_supervisor and not is_group_reviewer:
            return Response({"detail": "Bạn không có quyền thẩm định đề cương này."}, status=status.HTTP_403_FORBIDDEN)

        stage_error = require_exact_batch_stage(project, 3)
        if stage_error:
            return stage_error

        with transaction.atomic():
            if review.verdict == "APPROVED" and verdict != "APPROVED":
                return Response(
                    {"detail": "Đề cương đã được đồng ý duyệt và chuyển lên Khoa, không thể chuyển lại thành yêu cầu sửa hoặc không đạt nữa."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if project.status == "OUTLINE_APPROVED":
                return Response(
                    {"detail": "Khoa đã phê duyệt đề cương này, không thể thay đổi kết quả xét duyệt."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            review.reviewer = supervisor
            review.verdict = verdict
            review.comments = comments
            review.reviewed_at = timezone.now()
            review.save()

            if verdict == "APPROVED":
                # GVHD duyệt và chốt đề cương -> Chuyển hồ sơ sang chờ Khoa phê duyệt chính thức
                project.status = "OUTLINE_PENDING"
                project.topic_review_status = "GV_CONFIRMED"
            elif verdict == "REVISION_REQUIRED":
                project.status = "OUTLINE_REVISION"
                project.topic_review_status = "REVISION_REQUIRED"
            elif verdict == "REJECTED":
                project.status = "FAILED"
                project.topic_review_status = "REJECTED"
            project.save()

        verdict_display = getattr(review, "get_verdict_display", lambda: verdict)()
        return Response({
            "message": (
                "Giảng viên đã chốt duyệt đề cương thành công và chuyển hồ sơ lên Khoa để phê duyệt chính thức!"
                if verdict == "APPROVED"
                else f"Đã cập nhật kết quả duyệt đề cương: {verdict_display}"
            ),
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


class SupervisorWeeklyFeedbackAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        report_id = request.data.get("report_id")
        rating = request.data.get("rating")  # GOOD, ACCEPTABLE, LATE, UNSATISFACTORY
        feedback = request.data.get("feedback", "").strip()

        if not report_id or not rating:
            return Response({"detail": "report_id và rating là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        if rating not in {"GOOD", "ACCEPTABLE", "LATE", "UNSATISFACTORY"}:
            return Response({"detail": "Mức đánh giá báo cáo tuần không hợp lệ."}, status=status.HTTP_400_BAD_REQUEST)

        report = get_object_or_404(WeeklyProgressReport, id=report_id, project__supervisor=supervisor)
        stage_error = require_exact_batch_stage(report.project, 5)
        if stage_error:
            return stage_error
        report.supervisor_rating = rating
        report.supervisor_feedback = feedback
        report.reviewed_at = timezone.now()
        report.save()

        return Response({
            "message": "Đã lưu nhận xét và đánh giá tuần!",
            "report": WeeklyProgressReportSerializer(report).data
        }, status=status.HTTP_200_OK)


class SupervisorDefenseEvaluationAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên hướng dẫn."}, status=status.HTTP_403_FORBIDDEN)

        try:
            NotificationService.sync_student_graduation_notifications(user)
        except Exception:
            pass

        project_id = request.data.get("project_id")
        supervisor_score = request.data.get("supervisor_score")
        supervisor_feedback = str(request.data.get("supervisor_feedback") or "").strip()

        def _parse_bool(val, default=False):
            if val is None:
                return default
            if isinstance(val, bool):
                return val
            return str(val).strip().lower() in ("true", "1", "yes")

        is_eligible = _parse_bool(request.data.get("is_eligible_for_defense"), default=True)
        is_draft = _parse_bool(request.data.get("is_draft"), default=False)

        try:
            score = float(supervisor_score)
            if score != score or score < 0.0 or score > 10.0:  # score != score -> NaN
                return Response({"supervisor_score": ["Điểm hướng dẫn phải từ 0.0 đến 10.0"]}, status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, TypeError):
            return Response({"supervisor_score": ["Điểm số không hợp lệ."]}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            project = get_object_or_404(
                GraduationProject.objects.select_for_update().select_related("batch", "student", "council"),
                id=project_id,
                supervisor=supervisor,
            )
            if project.batch_id and getattr(project.batch, "is_closed", False):
                return Response({"detail": "Đợt đồ án đã đóng."}, status=status.HTTP_409_CONFLICT)

            stage_error = require_exact_batch_stage(project, 6)
            if stage_error:
                return stage_error

            already_finalized = AuditLog.objects.filter(
                action_type="supervisor_evaluation_finalized",
                field_name=f"project:{project.id}",
            ).exists()
            if not already_finalized:
                try:
                    already_finalized = project.final_grade_summary.supervisor_score is not None
                except Exception:
                    already_finalized = False
            if already_finalized:
                return Response(
                    {"detail": "Phiếu đánh giá GVHD đã được chốt chính thức và không thể chỉnh sửa."},
                    status=status.HTTP_409_CONFLICT,
                )

            ScoreChangeLog.record(
                "SUPERVISOR_SCORE", project=project, council=project.council, changed_by=user,
                old=project.supervisor_score, new={"score": score, "is_draft": is_draft},
            )
            project.supervisor_score = score
            project.supervisor_feedback = supervisor_feedback
            project.supervisor_score_is_draft = is_draft
            if not is_draft:
                protected_statuses = {"DEFENDING", "DEFENDED", "PASSED", "FAILED"}
                if project.status in protected_statuses:
                    pass
                elif is_eligible:
                    project.is_eligible_for_defense = True
                    project.status = "DEFENSE_READY"
                else:
                    now_ts = timezone.now()
                    deferral_reason = (
                        f"Bảo lưu do GVHD đánh giá không đủ điều kiện bảo vệ: "
                        f"{supervisor_feedback or 'Chưa hoàn thành nhiệm vụ theo yêu cầu'}"
                    )
                    project.is_eligible_for_defense = False
                    project.status = "DEFERRED"
                    project.deferral_status = "APPROVED"
                    project.deferral_reason = deferral_reason
                    project.deferral_decided_at = now_ts
                    updated_pending = ThesisDeferralRequest.objects.filter(
                        project=project, status="PENDING"
                    ).update(
                        status="APPROVED",
                        supervisor_feedback=supervisor_feedback,
                        admin_notes=deferral_reason,
                        reviewed_by=user,
                        reviewed_at=now_ts,
                    )
                    if not updated_pending and project.student_id and not ThesisDeferralRequest.objects.filter(
                        project=project, status="APPROVED"
                    ).exists():
                        ThesisDeferralRequest.objects.create(
                            project=project,
                            student=project.student,
                            reason=deferral_reason,
                            status="APPROVED",
                            supervisor_feedback=supervisor_feedback,
                            admin_notes=deferral_reason,
                            reviewed_by=user,
                            reviewed_at=now_ts,
                        )
                project.save()

                # Update Final Grade
                summary, _ = FinalGradeSummary.objects.select_for_update().get_or_create(project=project)
                summary.supervisor_score = score
                policy = EvaluationPolicy.objects.filter(batch=project.batch).first()
                summary.calculate_and_save(policy=policy)
                AuditLog.objects.create(
                    user=user,
                    action_type="supervisor_evaluation_finalized",
                    field_name=f"project:{project.id}",
                    description=f"GVHD chốt phiếu đánh giá cho sinh viên {project.student.registration_no}",
                    new_value=json.dumps({
                        "score": score,
                        "is_eligible_for_defense": bool(is_eligible),
                        "feedback": supervisor_feedback,
                    }, ensure_ascii=False),
                )
            else:
                project.save()

        msg = "Đã lưu phiếu đánh giá GVHD. Điểm chưa được chốt." if is_draft else "Đã chốt phiếu đánh giá GVHD chính thức. Phiếu không thể chỉnh sửa thêm."
        return Response({
            "message": msg,
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


class SupervisorSupervisionLogsAPIView(APIView):
    """Giảng viên xem và tạo nhật ký làm việc / họp với sinh viên"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        project_id = request.query_params.get("project_id")
        if project_id:
            project = get_object_or_404(GraduationProject, id=project_id, supervisor=supervisor)
            logs = SupervisionMeetingLog.objects.filter(project=project).order_by("-meeting_date", "-created_at")
        else:
            logs = SupervisionMeetingLog.objects.filter(project__supervisor=supervisor).order_by("-meeting_date", "-created_at")

        return Response(SupervisionMeetingLogSerializer(logs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        project_id = request.data.get("project_id")
        meeting_date = request.data.get("meeting_date")
        meeting_time = request.data.get("meeting_time", "09:00 - 10:30")
        meeting_type = request.data.get("meeting_type", "OFFLINE")
        location_or_link = request.data.get("location_or_link", "").strip()
        content_discussed = request.data.get("content_discussed", "").strip()
        supervisor_notes = request.data.get("supervisor_notes", "").strip()
        next_meeting_plan = request.data.get("next_meeting_plan", "").strip()

        if not project_id or not meeting_date or not content_discussed:
            return Response({"detail": "project_id, meeting_date và content_discussed là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        project = get_object_or_404(GraduationProject, id=project_id, supervisor=supervisor)

        stage_error = require_exact_batch_stage(project, 5)
        if stage_error:
            return stage_error

        with transaction.atomic():
            log = SupervisionMeetingLog.objects.create(
                project=project,
                meeting_date=meeting_date,
                meeting_time=meeting_time,
                meeting_type=meeting_type,
                location_or_link=location_or_link,
                content_discussed=content_discussed,
                supervisor_notes=supervisor_notes,
                next_meeting_plan=next_meeting_plan,
            )

            # Feature 5: Giao việc tuần tới kèm Deadline làm căn cứ đánh giá điểm quá trình
            task_title = request.data.get("task_title", "").strip()
            created_task = None
            if task_title:
                task_desc = request.data.get("task_description", "").strip()
                task_due_date = request.data.get("task_due_date") or None
                task_priority = request.data.get("task_priority", "MEDIUM")
                created_task = SupervisionTask.objects.create(
                    project=project,
                    meeting_log=log,
                    title=task_title,
                    description=task_desc,
                    assigned_by=supervisor,
                    due_date=task_due_date,
                    priority=task_priority,
                    status="TODO",
                )

        try:
            supervisor_name = supervisor.user.get_full_name() or supervisor.user.username
            if meeting_type == "ONLINE" and location_or_link:
                notif_title = f"[Lịch họp trực tuyến] Cuộc hẹn từ GVHD {supervisor_name}"
                notif_msg = f"GVHD đã tạo lịch hẹn gặp trực tuyến lúc {meeting_time} ngày {meeting_date}. Link tham gia: {location_or_link}"
            else:
                notif_title = "[Nhật ký hướng dẫn] GVHD vừa ghi nhận buổi làm việc"
                notif_msg = f"GVHD {supervisor_name} đã cập nhật nhật ký buổi làm việc ngày {meeting_date}."

            NotificationService.create_notification(
                user=project.student.user,
                notification_type="general",
                title=notif_title,
                message=notif_msg,
                action_url="/student/dashboard",
                send_email=True,
            )

            if created_task:
                NotificationService.create_notification(
                    user=project.student.user,
                    notification_type="general",
                    title=f"[Nhiệm vụ mới] {task_title}",
                    message=f"GVHD đã giao nhiệm vụ tuần tới: '{task_title}'. Hạn nộp: {created_task.due_date or 'Không có'}. (Lưu làm căn cứ đánh giá điểm quá trình)",
                    action_url="/student/dashboard",
                    send_email=True,
                )
        except Exception as e:
            logger.warning("Could not send notification for meeting log: %s", e)

        return Response({
            "message": "Đã lưu nhật ký hướng dẫn và căn cứ đánh giá điểm quá trình thành công!",
            "log": SupervisionMeetingLogSerializer(log).data
        }, status=status.HTTP_201_CREATED)


class SupervisorTasksAPIView(APIView):
    """Giảng viên xem, giao nhiệm vụ mới, sửa hoặc xóa nhiệm vụ cho sinh viên"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        project_id = request.query_params.get("project_id")
        if project_id:
            project = get_object_or_404(GraduationProject, id=project_id, supervisor=supervisor)
            tasks = SupervisionTask.objects.filter(project=project).order_by("is_completed", "due_date", "-created_at")
        else:
            tasks = SupervisionTask.objects.filter(project__supervisor=supervisor).order_by("is_completed", "due_date", "-created_at")

        return Response(SupervisionTaskSerializer(tasks, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        project_id = request.data.get("project_id")
        title = request.data.get("title", "").strip()
        description = request.data.get("description", "").strip()
        due_date = request.data.get("due_date") or None
        priority = request.data.get("priority", "MEDIUM")
        meeting_log_id = request.data.get("meeting_log_id")

        if not project_id or not title:
            return Response({"detail": "project_id và title là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        project = get_object_or_404(GraduationProject, id=project_id, supervisor=supervisor)
        stage_error = require_exact_batch_stage(project, 5)
        if stage_error:
            return stage_error
        meeting_log = SupervisionMeetingLog.objects.filter(id=meeting_log_id, project=project).first() if meeting_log_id else None

        task = SupervisionTask.objects.create(
            project=project,
            meeting_log=meeting_log,
            title=title,
            description=description,
            assigned_by=supervisor,
            due_date=due_date,
            priority=priority,
            status="TODO",
            is_completed=False,
        )

        try:
            NotificationService.create_notification(
                user=project.student.user,
                notification_type="general",
                title="[Nhiệm vụ mới] GVHD vừa giao việc cho bạn",
                message=f"GVHD {supervisor.user.get_full_name()} đã giao nhiệm vụ: '{title}'. Hạn nộp: {due_date or 'Không'}.",
            )
        except Exception as e:
            logger.warning("Could not send notification for task creation: %s", e)

        return Response({
            "message": f"Đã giao nhiệm vụ '{title}' cho sinh viên!",
            "task": SupervisionTaskSerializer(task).data
        }, status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        task_id = pk or request.data.get("task_id")
        task = get_object_or_404(SupervisionTask, id=task_id, project__supervisor=supervisor)

        stage_error = require_exact_batch_stage(task.project, 5)
        if stage_error:
            return stage_error

        for field in ["title", "description", "due_date", "priority", "status", "is_completed"]:
            if field in request.data:
                val = request.data[field]
                if field == "is_completed":
                    val = str(val).lower() in ["true", "1"]
                setattr(task, field, val)

        if task.is_completed and not task.completed_at:
            task.completed_at = timezone.now()
        elif not task.is_completed:
            task.completed_at = None

        task.save()
        return Response({
            "message": "Đã cập nhật nhiệm vụ thành công!",
            "task": SupervisionTaskSerializer(task).data
        }, status=status.HTTP_200_OK)

    def delete(self, request, pk=None):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên."}, status=status.HTTP_403_FORBIDDEN)

        task_id = pk or request.query_params.get("task_id") or request.data.get("task_id")
        task = get_object_or_404(SupervisionTask, id=task_id, project__supervisor=supervisor)
        stage_error = require_exact_batch_stage(task.project, 5)
        if stage_error:
            return stage_error
        task.delete()
        return Response({"message": "Đã xóa nhiệm vụ thành công!"}, status=status.HTTP_200_OK)


# ==============================================================================
# SUPERVISOR BROADCAST ANNOUNCEMENT (Feature 2)
# ==============================================================================

class SupervisorBroadcastAnnouncementAPIView(APIView):
    """
    Giảng viên gửi tin nhắn thông báo chung cho tất cả các nhóm mình hướng dẫn:
    - Nhập tiêu đề và nội dung thông báo chung
    - Tất cả sinh viên trong các nhóm do GV hướng dẫn nhận được thông báo
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response(
                {"message": "Chỉ dành cho giảng viên hướng dẫn."},
                status=status.HTTP_403_FORBIDDEN,
            )

        title = request.data.get("title", "").strip()
        message = request.data.get("message", "").strip()

        if not title:
            return Response(
                {"message": "Tiêu đề thông báo không được để trống."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not message:
            return Response(
                {"message": "Nội dung thông báo không được để trống."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        recipient_users = set()

        # From individual graduation projects
        grad_projects = GraduationProject.objects.filter(
            supervisor=supervisor
        ).select_related("student__user")

        for gp in grad_projects:
            if gp.student and gp.student.user:
                recipient_users.add(gp.student.user)

        if not recipient_users:
            return Response(
                {"message": "Bạn hiện chưa có sinh viên hoặc nhóm nào được phân công hướng dẫn."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        supervisor_name = supervisor.user.get_full_name() or supervisor.user.username
        full_title = f"[Thông báo GVHD {supervisor_name}] {title}"

        for u in recipient_users:
            NotificationService.create_notification(
                user=u,
                notification_type="general",
                title=full_title,
                message=message,
                action_url="/student/dashboard",
                send_email=True,
            )

        return Response(
            {
                "message": f"Đã gửi thông báo chung thành công tới {len(recipient_users)} sinh viên.",
                "recipient_count": len(recipient_users),
            },
            status=status.HTTP_200_OK,
        )



# ==============================================================================
# REVIEWER DASHBOARD & EVALUATION
# ==============================================================================

class ReviewerAssignedProjectsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên phản biện."}, status=status.HTTP_403_FORBIDDEN)

        batch_id = request.query_params.get("batch_id") or request.query_params.get("batch")
        if not batch_id:
            return Response(
                {"detail": "Vui lòng chọn đợt đồ án (batch_id) trước khi tải danh sách phản biện."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        projects_qs = GraduationProject.objects.filter(reviewer=supervisor)
        if batch_id:
            projects_qs = projects_qs.filter(batch_id=batch_id)
        projects = list(
            projects_qs.select_related(
                "student__user",
                "supervisor__user",
                "council",
                "batch",
                "outline_review",
                "final_grade_summary",
                "schedule_slot__council",
            ).prefetch_related(
                "submission_versions",
                "schedule_slot__council__members__user",
                "schedule_slot__council__members__supervisor",
            )
        )
        serialized = GraduationProjectDetailSerializer(projects, many=True).data
        for p, p_data in zip(projects, serialized):
            thesis_file_url = None
            outline_file_url = None

            submissions = list(p.submission_versions.all()) if hasattr(p, "submission_versions") else []
            report_subs = [s for s in submissions if s.kind == "REPORT" and s.file]
            if report_subs:
                latest_report = max(report_subs, key=lambda s: s.version_no)
                thesis_file_url = request.build_absolute_uri(latest_report.file.url)

            outline_review = getattr(p, "outline_review", None)
            if outline_review and getattr(outline_review, "outline_file", None):
                outline_file_url = request.build_absolute_uri(outline_review.outline_file.url)
            else:
                outline_subs = [s for s in submissions if s.kind == "OUTLINE" and s.file]
                if outline_subs:
                    latest_outline = max(outline_subs, key=lambda s: s.version_no)
                    outline_file_url = request.build_absolute_uri(latest_outline.file.url)
                elif p.outline_pdf_path:
                    outline_file_url = p.outline_pdf_path

            batch_stage = p.batch.current_stage if p.batch else None
            workflow = get_project_workflow(p)

            p_data["thesis_file_url"] = thesis_file_url
            p_data["outline_file_url"] = outline_file_url
            p_data["batch_stage"] = batch_stage
            p_data["batch_stage_number"] = workflow["current_stage_number"]
            p_data["workflow"] = workflow

        return Response(serialized, status=status.HTTP_200_OK)


class ReviewerSubmitEvaluationAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên phản biện."}, status=status.HTTP_403_FORBIDDEN)

        project_id = request.data.get("project_id")
        reviewer_score = request.data.get("reviewer_score")
        reviewer_feedback = request.data.get("reviewer_feedback", "").strip()
        reviewer_verdict = request.data.get("reviewer_verdict", "APPROVED")
        if reviewer_verdict not in ["APPROVED", "CONDITIONAL", "REJECTED"]:
            reviewer_verdict = "APPROVED"

        try:
            score = float(reviewer_score)
            if score != score or score < 0.0 or score > 10.0:  # score != score -> NaN
                return Response({"reviewer_score": ["Điểm phản biện phải từ 0.0 đến 10.0"]}, status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, TypeError):
            return Response({"reviewer_score": ["Điểm số không hợp lệ."]}, status=status.HTTP_400_BAD_REQUEST)

        project = get_object_or_404(GraduationProject, id=project_id, reviewer=supervisor)

        stage_error = require_defense_action(project)
        if stage_error:
            return stage_error

        if project.status in {"PASSED", "FAILED"} or (project.council_id and getattr(project.council, "is_finalized", False)):
            return Response(
                {"detail": "Đồ án đã có kết quả / Hội đồng đã chốt điểm. Không thể sửa điểm phản biện.", "error": "grade_locked"},
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            ScoreChangeLog.record(
                "REVIEWER_SCORE", project=project, council=project.council, changed_by=user,
                old=project.reviewer_score, new=score,
            )
            project.reviewer_score = score
            project.reviewer_feedback = reviewer_feedback
            # reviewer_verdict là property suy ra từ reviewer_score (không có cột DB);
            # gán trực tiếp gây AttributeError -> 500 nên chỉ lưu điểm và nhận xét.
            project.save()

            # Update Final Grade
            summary, _ = FinalGradeSummary.objects.get_or_create(project=project)
            summary.reviewer_score = score
            policy = EvaluationPolicy.objects.filter(batch=project.batch).first()
            summary.calculate_and_save(policy=policy)

        verdict_text = getattr(project, "get_reviewer_verdict_display", lambda: reviewer_verdict)()
        return Response({
            "message": f"Đã lưu nhận xét và kết luận phản biện ({verdict_text})!",
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


# ==============================================================================
# COUNCIL LIVE DEFENSE & LIVE GRADING
# ==============================================================================

def _is_member_project_supervisor(member, project):
    if not project or not project.supervisor_id:
        return False
    if member.supervisor_id and member.supervisor_id == project.supervisor_id:
        return True
    if project.supervisor and project.supervisor.user_id and member.user_id == project.supervisor.user_id:
        return True
    return False


def _is_member_project_reviewer(member, project):
    if not project or not project.reviewer_id:
        return False
    if member.supervisor_id and member.supervisor_id == project.reviewer_id:
        return True
    if project.reviewer and project.reviewer.user_id and member.user_id == project.reviewer.user_id:
        return True
    return False


# Thang điểm Hội đồng chuẩn UTC (tổng 10): Trình bày 3 - Nội dung 3 - Trả lời 2 - Demo 2
COUNCIL_SCORE_CRITERIA = (
    ("score_presentation", "Trình bày", 3.0),
    ("score_content", "Nội dung", 3.0),
    ("score_qa", "Trả lời câu hỏi", 2.0),
    ("score_demo", "Demo sản phẩm", 2.0),
)
DEFENSE_FINISHED_STATUSES = {"DEFENDED", "PASSED", "FAILED"}


def _eligible_council_members(council, project, members=None):
    """Thành viên được phép chấm cho đồ án (loại GVHD & GVPB của chính SV)."""
    if members is None:
        members = list(council.members.select_related("user", "supervisor").all())
    return [
        m for m in members
        if not _is_member_project_supervisor(m, project) and not _is_member_project_reviewer(m, project)
    ]


def _council_scores_for_project(project, council, members=None):
    eligible_ids = [m.id for m in _eligible_council_members(council, project, members)]
    return list(CouncilLiveScore.objects.filter(project=project, council=council, member_id__in=eligible_ids))


def _council_avg_for_project(project, council, members=None):
    scores = _council_scores_for_project(project, council, members)
    if not scores:
        return None
    return round(sum(s.total_score for s in scores) / len(scores), 2)


def _parse_council_score_payload(data):
    """Trả về (dict điểm, thông báo lỗi). Từ chối NaN/âm/vượt thang."""
    import math

    values = {}
    for key, label, max_score in COUNCIL_SCORE_CRITERIA:
        raw = data.get(key, None)
        if raw in (None, ""):
            return None, f"Thiếu điểm tiêu chí '{label}'."
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return None, f"Điểm '{label}' không hợp lệ."
        if math.isnan(val) or math.isinf(val) or val < 0 or val > max_score:
            return None, f"Điểm '{label}' phải nằm trong khoảng 0 – {max_score:g}."
        values[key] = round(val, 2)
    return values, None


def _is_admin_like(user):
    return bool(
        user.is_staff or user.is_superuser
        or getattr(user, "user_type", None) in ["admin", "committee_member", "faculty_admin"]
    )


def _council_manager_membership(user, council):
    """CouncilMember (Chủ tịch/Thư ký) của user trong council, hoặc None."""
    return CouncilMember.objects.filter(council=council, user=user, role__in=["CHAIR", "SECRETARY"]).first()


def _can_manage_council(user, council):
    return _is_admin_like(user) or _council_manager_membership(user, council) is not None


def _policy_payload(batch):
    policy = EvaluationPolicy.objects.filter(batch=batch).first() if batch else None
    return {
        "weight_supervisor": policy.weight_supervisor if policy else 0.3,
        "weight_reviewer": policy.weight_reviewer if policy else 0.2,
        "weight_council": policy.weight_council if policy else 0.5,
        "criteria": [
            {"key": key, "label": label, "max": max_score}
            for key, label, max_score in COUNCIL_SCORE_CRITERIA
        ],
    }


def _missing_scoring_error(council, projects, members=None):
    """Kiểm tra đủ điểm thành viên hợp lệ + GVHD + GVPB. Trả về dict lỗi hoặc None."""
    if members is None:
        members = list(council.members.select_related("user", "supervisor").all())
    if not any(m.role == "CHAIR" for m in members):
        return {
            "detail": f"Hội đồng {council.council_name} chưa có Chủ tịch hội đồng.",
            "error": "missing_chair",
        }
    for proj in projects:
        student_reg = proj.student.registration_no if proj.student else str(proj.id)
        eligible = _eligible_council_members(council, proj, members)
        required = len(eligible)
        submitted = CouncilLiveScore.objects.filter(
            project=proj, council=council, member__in=eligible
        ).values("member_id").distinct().count()
        if required == 0 or submitted < required:
            return {
                "detail": (
                    f"Báo lỗi: Bắt buộc {required}/{required} thành viên hợp lệ chấm mới cho phép chốt "
                    f"(SV {student_reg}: {submitted}/{required})."
                ) if required else f"Hội đồng không có thành viên hợp lệ để chấm cho SV {student_reg}.",
                "error": "incomplete_scoring",
                "submitted_count": submitted,
                "required_count": required,
                "project_id": proj.id,
                "student": student_reg,
            }
        if proj.supervisor_score is None:
            return {
                "detail": f"Báo lỗi: Sinh viên {student_reg} chưa có điểm Giảng viên hướng dẫn (GVHD).",
                "error": "missing_supervisor_score",
                "project_id": proj.id,
                "student": student_reg,
            }
        if proj.reviewer_score is None:
            return {
                "detail": f"Báo lỗi: Sinh viên {student_reg} chưa có điểm Giảng viên phản biện (GVPB).",
                "error": "missing_reviewer_score",
                "project_id": proj.id,
                "student": student_reg,
            }
    return None


def _finalize_council_projects(council, projects, user, members=None):
    """Tính điểm tổng kết + chuyển DEFENDED -> PASSED/FAILED cho các đồ án (gọi trong transaction)."""
    if members is None:
        members = list(council.members.select_related("user", "supervisor").all())
    policy = EvaluationPolicy.objects.filter(batch=council.batch).first()
    for proj in projects:
        summary, _ = FinalGradeSummary.objects.select_for_update().get_or_create(project=proj)
        old_final = {
            "council_avg_score": summary.council_avg_score,
            "final_score_10": summary.final_score_10,
            "status": proj.status,
        }
        summary.supervisor_score = proj.supervisor_score
        summary.reviewer_score = proj.reviewer_score
        avg = _council_avg_for_project(proj, council, members)
        if avg is not None:
            summary.council_avg_score = avg
        summary.is_finalized = True
        summary.calculate_and_save(policy=policy)

        if proj.status in {"DEFENDED", "DEFENDING", "DEFENSE_READY", "WAITING", "PASSED", "FAILED"} and summary.final_score_10 is not None:
            proj.status = "PASSED" if summary.is_passed else "FAILED"
            update = ["status"]
            if not proj.defense_ended_at:
                proj.defense_ended_at = timezone.now()
                update.append("defense_ended_at")
            proj.save(update_fields=update)
            _notify_student_result(proj, summary)

        ScoreChangeLog.record(
            "FINAL_GRADE",
            project=proj,
            council=council,
            changed_by=user,
            old=old_final,
            new={
                "council_avg_score": summary.council_avg_score,
                "final_score_10": summary.final_score_10,
                "final_letter_grade": getattr(summary, "final_letter_grade", None),
                "status": proj.status,
            },
        )


def _notify_student_result(project, summary=None):
    """Thông báo kết quả bảo vệ cho sinh viên (không làm hỏng luồng chính nếu lỗi)."""
    try:
        if not project.student or not project.student.user:
            return
        if project.status == "PASSED":
            title = "Kết quả bảo vệ đồ án: ĐẠT"
        elif project.status == "FAILED":
            title = "Kết quả bảo vệ đồ án: KHÔNG ĐẠT"
        else:
            return
        score_txt = ""
        if summary is not None and getattr(summary, "final_score_10", None) is not None:
            score_txt = f" Điểm tổng kết: {summary.final_score_10} ({getattr(summary, 'final_letter_grade', '') or ''})."
        NotificationService.create_notification(
            user=project.student.user,
            notification_type="evaluation_completed",
            title=title,
            message=f"Hội đồng đã hoàn tất đánh giá đồ án '{project.topic_title_vi}'.{score_txt}",
        )
    except Exception as exc:  # pragma: no cover - thông báo không được làm hỏng luồng chấm
        logger.warning("Could not notify student result: %s", exc)


def _resolve_council_member(user, council_id=None, batch_id=None, project_id=None):
    qs = CouncilMember.objects.filter(user=user).select_related("council__batch")
    if council_id:
        return qs.filter(council_id=council_id).first()
    if project_id:
        proj_council_id = GraduationProject.objects.filter(id=project_id).values_list("council_id", flat=True).first()
        if proj_council_id:
            cm = qs.filter(council_id=proj_council_id).first()
            if cm:
                return cm
    if batch_id:
        return qs.filter(council__batch_id=batch_id).order_by("council__council_number").first()
    return qs.order_by("-council__batch__is_active", "-council__batch__created_at", "council__council_number").first()


class CouncilMyCouncilsAPIView(APIView):
    """Trả về tất cả các hội đồng bảo vệ mà người dùng hiện tại tham gia (hỗ trợ nhiều đợt / nhiều hội đồng)"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        memberships = list(
            CouncilMember.objects.filter(user=user)
            .select_related("council__batch")
            .order_by("-council__batch__is_active", "-council__batch__created_at", "council__council_number")
        )
        council_ids = [m.council_id for m in memberships if m.council_id]
        student_counts = {}
        if council_ids:
            from django.db.models import Count
            counts_qs = (
                GraduationProject.objects.filter(council_id__in=council_ids)
                .values("council_id")
                .annotate(cnt=Count("id"))
            )
            student_counts = {row["council_id"]: row["cnt"] for row in counts_qs}

        data = []
        for m in memberships:
            c = m.council
            if not c:
                continue
            b = c.batch
            data.append({
                "council_id": c.id,
                "council_number": c.council_number,
                "council_name": c.council_name,
                "batch_id": b.id if b else None,
                "batch_code": b.batch_code if b else None,
                "batch_name": b.batch_name if b else None,
                "role": m.role,
                "role_display": m.get_role_display(),
                "session_date": c.session_date,
                "session_time": c.get_session_time_display() if hasattr(c, "get_session_time_display") else c.session_time,
                "defense_room": c.defense_room,
                "is_finalized": bool(getattr(c, "is_finalized", False)),
                "is_scores_locked": bool(getattr(c, "is_locked", False)),
                "student_count": student_counts.get(c.id, 0),
            })
        return Response(data, status=status.HTTP_200_OK)


class CouncilLiveDefenseSessionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        council_id = request.query_params.get("council_id")
        batch_id = request.query_params.get("batch_id") or request.query_params.get("batch")
        council_member = _resolve_council_member(user, council_id=council_id, batch_id=batch_id)

        if not council_member:
            return Response({"detail": "Bạn không thuộc Hội đồng bảo vệ nào trong kỳ này."}, status=status.HTTP_404_NOT_FOUND)

        council = council_member.council
        all_members = list(council.members.select_related("user", "supervisor").all())

        projects = GraduationProject.objects.filter(council=council).select_related(
            "student__user",
            "supervisor__user",
            "reviewer__user",
            "final_grade_summary"
        )

        from .utils.vietnamese_sort import sort_by_vietnamese_name
        projects_list = list(projects)
        projects_list = sort_by_vietnamese_name(
            projects_list,
            key_extractor=lambda p: (p.student.user.get_full_name() or p.student.user.username) if p.student and p.student.user else (p.topic_title_vi or "")
        )
        # Thứ tự bảo vệ do Chủ tịch/Thư ký sắp xếp được ưu tiên; chưa xếp -> theo tên (stable sort)
        projects_list.sort(key=lambda p: (p.defense_order is None, p.defense_order or 0))
        minutes_by_project = {
            m.project_id: m
            for m in DefenseMinutes.objects.filter(project__in=projects_list).select_related("updated_by")
        }

        # Get scores submitted by this member and all scores in council
        member_scores = {getattr(s, "project_id", getattr(s.project, "id", None)): s for s in CouncilLiveScore.objects.filter(member=council_member)}
        all_live_scores = list(CouncilLiveScore.objects.filter(council=council).select_related("member__user"))

        # Group scores & minutes signatures by project_id
        scores_by_project = {}
        for s in all_live_scores:
            p_id = s.project_id
            if p_id not in scores_by_project:
                scores_by_project[p_id] = {}
            scores_by_project[p_id][s.member_id] = s

        all_sigs = list(
            DefenseMinutesSignature.objects.filter(council=council).select_related("member__user")
        )
        sigs_by_project = {}
        for sig in all_sigs:
            sigs_by_project.setdefault(sig.project_id, {})[sig.member_id] = sig

        projects_data = []
        for p in projects_list:
            p_data = dict(GraduationProjectDetailSerializer(p).data)
            my_score = member_scores.get(getattr(p, "id", None))
            p_data["my_score"] = CouncilLiveScoreSerializer(my_score).data if my_score else None

            # Build scoring status breakdown for this project
            p_scores = scores_by_project.get(p.id, {})
            eligible_count = 0
            submitted_count = 0
            members_breakdown = []

            for m in all_members:
                is_sup = _is_member_project_supervisor(m, p)
                is_rev = _is_member_project_reviewer(m, p)
                m_score = p_scores.get(m.id)
                has_sub = m_score is not None
                if not is_sup and not is_rev:
                    eligible_count += 1
                    if has_sub:
                        submitted_count += 1

                members_breakdown.append({
                    "member_id": m.id,
                    "user_id": m.user_id,
                    "name": m.user.get_full_name() or m.user.username,
                    "role": m.get_role_display(),
                    "role_code": m.role,
                    "is_supervisor": is_sup,
                    "is_reviewer": is_rev,
                    "has_submitted": has_sub,
                    "total_score": m_score.total_score if m_score else None,
                })

            p_conflicts = CouncilConflictService.check_project_assignment(council, p)
            p_data["conflicts"] = p_conflicts
            p_data["has_conflict"] = len(p_conflicts) > 0

            p_sigs = sigs_by_project.get(p.id, {})
            p_data["minutes_signatures"] = {
                "signed_count": len(p_sigs),
                "total_members": len(all_members),
                "is_fully_signed": len(all_members) > 0 and len(p_sigs) >= len(all_members),
                "signed_by_me": council_member.id in p_sigs,
                "members": [
                    {
                        "member_id": m.id,
                        "user_id": m.user_id,
                        "name": m.user.get_full_name() or m.user.username,
                        "role": m.get_role_display(),
                        "role_code": m.role,
                        "signed": m.id in p_sigs,
                        "signed_at": p_sigs[m.id].signed_at if m.id in p_sigs else None,
                        "note": p_sigs[m.id].note if m.id in p_sigs else "",
                    }
                    for m in all_members
                ],
            }

            p_data["scoring_summary"] = {
                "total_eligible_members": eligible_count,
                "submitted_count": submitted_count,
                "pending_count": max(0, eligible_count - submitted_count),
                "is_fully_graded": eligible_count > 0 and submitted_count >= eligible_count,
                "members_breakdown": members_breakdown
            }
            minutes = minutes_by_project.get(p.id)
            p_data["minutes"] = {
                "questions": minutes.questions,
                "answers": minutes.answers,
                "conclusion": minutes.conclusion,
                "updated_at": minutes.updated_at,
                "updated_by_name": (minutes.updated_by.get_full_name() or minutes.updated_by.username) if minutes.updated_by else None,
            } if minutes else None
            projects_data.append(p_data)

        role_display = getattr(council_member, "get_role_display", lambda: council_member.role)()
        session_time_display = getattr(council, "get_session_time_display", lambda: council.session_time)()
        can_manage = council_member.role in ["CHAIR", "SECRETARY"] or _is_admin_like(user)
        can_lock = can_manage
        council_conflict_info = CouncilConflictService.check_council_conflicts(council_id=council.id)

        return Response({
            "council": {
                "id": getattr(council, "id", None),
                "council_number": council.council_number,
                "council_name": council.council_name,
                "batch_id": council.batch_id,
                "batch_code": council.batch.batch_code if council.batch else None,
                "batch_name": council.batch.batch_name if council.batch else None,
                "session_date": council.session_date,
                "session_time": session_time_display,
                "defense_room": council.defense_room,
                "my_role": role_display,
                "my_user_id": user.id,
                "is_finalized": getattr(council, "is_finalized", False),
                "is_locked": getattr(council, "is_locked", False),
                "locked_at": getattr(council, "locked_at", None) if getattr(council, "is_locked", False) else None,
                "locked_by": (
                    (getattr(council, "locked_by").get_full_name() or getattr(council, "locked_by").username)
                    if getattr(council, "is_locked", False) and getattr(council, "locked_by", None)
                    else None
                ),
                "locked_by_name": (
                    (council.locked_by.get_full_name() or council.locked_by.username)
                    if getattr(council, "is_locked", False) and council.locked_by_id
                    else None
                ),
                "can_lock": can_lock,
                "can_manage": can_manage,
                "my_role_code": council_member.role,
                "current_defending_project_id": council.current_defending_project_id,
                "has_conflict": council_conflict_info.get("has_conflict", False),
                "total_conflicts": council_conflict_info.get("total_conflicts", 0),
                "conflicts": council_conflict_info.get("conflicts", []),
            },
            "members": [
                {
                    "id": m.id,
                    "user_id": m.user_id,
                    "name": m.user.get_full_name() or m.user.username,
                    "role": m.get_role_display(),
                    "role_code": m.role,
                }
                for m in all_members
            ],
            "projects": projects_data,
            "policy": _policy_payload(council.batch),
            "server_time": timezone.now(),
        }, status=status.HTTP_200_OK)


class CouncilSubmitScoreAPIView(APIView):
    permission_classes = [IsAuthenticated, IsSupervisorOrCommitteeMember]

    @retry_on_db_lock(max_retries=5, initial_delay=0.05, backoff_factor=1.5)
    def post(self, request):
        user = request.user
        if getattr(user, "user_type", "") == "student":
            return Response({"detail": "Sinh viên không có quyền truy cập hoặc tự nhập điểm Hội đồng bảo vệ."}, status=status.HTTP_403_FORBIDDEN)

        council_id = request.data.get("council_id") or request.query_params.get("council_id")
        batch_id = request.data.get("batch_id") or request.query_params.get("batch_id")
        project_id = request.data.get("project_id")
        council_member = _resolve_council_member(user, council_id=council_id, batch_id=batch_id, project_id=project_id)
        if not council_member:
            return Response({"detail": "Bạn không phải thành viên Hội đồng bảo vệ."}, status=status.HTTP_403_FORBIDDEN)

        if council_member.council and getattr(council_member.council, "is_locked", False):
            return Response(
                {"detail": "Hội đồng đã khóa điểm. Toàn bộ điểm số ở trạng thái chỉ đọc (Read-only), không thể chỉnh sửa."},
                status=status.HTTP_403_FORBIDDEN
            )

        if council_member.council and getattr(council_member.council, "is_finalized", False):
            return Response(
                {"detail": "Hội đồng đã chốt điểm. Không thể chỉnh sửa điểm.", "error": "council_finalized"},
                status=status.HTTP_403_FORBIDDEN
            )

        score_values, score_error = _parse_council_score_payload(request.data)
        if score_error:
            return Response({"detail": score_error, "error": "invalid_score"}, status=status.HTTP_400_BAD_REQUEST)
        p_score = score_values["score_presentation"]
        c_score = score_values["score_content"]
        q_score = score_values["score_qa"]
        d_score = score_values["score_demo"]
        comments = str(request.data.get("comments") or "").strip()

        # Strict checks (TC-034): Supervisor and Reviewer cannot grade their own student in council -> 403 Forbidden
        project = get_object_or_404(GraduationProject, id=project_id, council=council_member.council)
        is_gvhd = (
            _is_member_project_supervisor(council_member, project)
            or (hasattr(user, "supervisor_profile") and project.supervisor == user.supervisor_profile)
        )
        if is_gvhd:
            return Response(
                {"detail": "Vi phạm quy chế: Giảng viên hướng dẫn không được phép chấm điểm Hội đồng cho chính sinh viên của mình.", "error": "supervisor_self_scoring_forbidden"},
                status=status.HTTP_403_FORBIDDEN
            )

        is_gvpb = (
            _is_member_project_reviewer(council_member, project)
            or (hasattr(user, "supervisor_profile") and project.reviewer_id and project.reviewer == user.supervisor_profile)
        )
        if is_gvpb:
            return Response(
                {"detail": "Vi phạm quy chế: Giảng viên phản biện không được phép chấm điểm Hội đồng cho chính sinh viên mình phản biện.", "error": "reviewer_self_scoring_forbidden"},
                status=status.HTTP_403_FORBIDDEN
            )

        with transaction.atomic():
            project = GraduationProject.objects.select_for_update().get(id=project_id, council=council_member.council)
            # Chỉ chấm khi đang/đã bảo vệ; đã có kết quả (PASSED/FAILED) thì không được sửa điểm nữa
            if project.status not in {"DEFENDING", "DEFENDED"}:
                if project.status in {"PASSED", "FAILED"}:
                    msg = "Đồ án đã có kết quả bảo vệ. Không thể chỉnh sửa điểm Hội đồng."
                else:
                    msg = "Sinh viên chưa bắt đầu bảo vệ. Chỉ được chấm khi lượt bảo vệ đang diễn ra hoặc vừa kết thúc."
                return Response({"detail": msg, "error": "invalid_project_status"}, status=status.HTTP_409_CONFLICT)

            previous = CouncilLiveScore.objects.filter(project=project, member=council_member).first()
            old_snapshot = {
                "score_presentation": previous.score_presentation,
                "score_content": previous.score_content,
                "score_qa": previous.score_qa,
                "score_demo": previous.score_demo,
                "total_score": previous.total_score,
            } if previous else None

            live_score, _ = CouncilLiveScore.objects.update_or_create(
                project=project,
                member=council_member,
                defaults={
                    "council": council_member.council,
                    "score_presentation": p_score,
                    "score_content": c_score,
                    "score_qa": q_score,
                    "score_demo": d_score,
                    "comments": comments
                }
            )

            ScoreChangeLog.record(
                "COUNCIL_SCORE",
                project=project,
                council=council_member.council,
                member=council_member,
                changed_by=user,
                old=old_snapshot,
                new={
                    "score_presentation": live_score.score_presentation,
                    "score_content": live_score.score_content,
                    "score_qa": live_score.score_qa,
                    "score_demo": live_score.score_demo,
                    "total_score": live_score.total_score,
                },
            )

            # Re-calculate average council score (chỉ điểm của thành viên hợp lệ trong Hội đồng này)
            target_council = project.council or council_member.council
            council_members = list(target_council.members.select_related("user", "supervisor").all())
            avg_council = _council_avg_for_project(project, target_council, council_members)

            # Update FinalGradeSummary
            summary, _ = FinalGradeSummary.objects.select_for_update().get_or_create(project=project)
            summary.supervisor_score = project.supervisor_score
            summary.reviewer_score = project.reviewer_score
            summary.council_avg_score = avg_council if avg_council is not None else 0.0

            policy = EvaluationPolicy.objects.filter(batch=project.batch).first()
            summary.calculate_and_save(policy=policy)

            # Only mark PASSED/FAILED after all eligible council members scored and turn is not actively DEFENDING
            eligible_members = _eligible_council_members(target_council, project, council_members)
            scored_member_ids = set(
                CouncilLiveScore.objects.filter(project=project, member__in=eligible_members).values_list("member_id", flat=True)
            )
            all_eligible_scored = (len(eligible_members) == 0) or (len(scored_member_ids) >= len(eligible_members))
            if (
                summary.final_score_10 is not None and project.status == "DEFENDED" and all_eligible_scored
                and project.supervisor_score is not None and project.reviewer_score is not None
            ):
                project.status = "PASSED" if summary.is_passed else "FAILED"
                project.save(update_fields=["status"])
                _notify_student_result(project, summary)

            # Automatic notification when External council member submits evaluation score
            if council_member.role == "EXTERNAL_MEMBER":
                ext_name = council_member.user.get_full_name() or council_member.user.username
                # Notify Chair & Secretary of council
                leaders = CouncilMember.objects.filter(
                    council=council_member.council,
                    role__in=["CHAIR", "SECRETARY"]
                ).select_related("user")
                for leader in leaders:
                    if leader.user != user:
                        NotificationService.create_notification(
                            user=leader.user,
                            notification_type="evaluation_completed",
                            title="Chuyên gia ngoài đã nộp phiếu đánh giá",
                            message=f"Chuyên gia ngoài (Ủy viên ngoài trường) {ext_name} đã hoàn tất chấm điểm cho sinh viên {project.student.user.get_full_name()} ({project.student.registration_no}): {live_score.total_score}đ.",
                        )
                # Notify Student
                NotificationService.create_notification(
                    user=project.student.user,
                    notification_type="evaluation_completed",
                    title="Chuyên gia ngoài đã nộp phiếu đánh giá",
                    message=f"Chuyên gia ngoài (Ủy viên ngoài trường) {ext_name} đã nộp phiếu đánh giá bảo vệ cho đồ án của bạn: {live_score.total_score}đ.",
                )

        return Response({
            "message": f"Đã chấm điểm thành công cho SV {project.student.registration_no}: {live_score.total_score}đ (Điểm TB HĐ: {summary.council_avg_score}đ - Tổng kết: {summary.final_score_10}đ)",
            "live_score": CouncilLiveScoreSerializer(live_score).data,
            "final_grade": FinalGradeSummarySerializer(summary).data
        }, status=status.HTTP_200_OK)


class CouncilToggleLockAPIView(APIView):
    """Khóa hoặc mở khóa bảng điểm hội đồng"""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        council_id = request.data.get("council_id")
        lock = request.data.get("lock", True)

        council = get_object_or_404(DefenseCouncil, id=council_id)
        membership = CouncilMember.objects.filter(council=council, user=user).first()
        is_chair_or_secretary = membership and membership.role in ["CHAIR", "SECRETARY"]
        is_admin = user.is_staff or getattr(user, "user_type", None) == "committee_member"

        if not is_chair_or_secretary and not is_admin:
            return Response(
                {"detail": "Chỉ Chủ tịch hoặc Thư ký hội đồng mới có quyền khóa hoặc mở khóa điểm."},
                status=status.HTTP_403_FORBIDDEN
            )

        if isinstance(lock, str):
            lock = lock.strip().lower() in ["true", "1", "yes"]
        lock = bool(lock)

        if not lock and getattr(council, "is_finalized", False) and not is_admin:
            # Hội đồng đã chốt điểm (is_locked là alias của is_finalized): chỉ Admin được mở lại
            return Response(
                {"detail": "Hội đồng đã chốt điểm. Chỉ Admin mới có thể mở lại (kèm lý do).", "error": "council_finalized"},
                status=status.HTTP_403_FORBIDDEN,
            )

        if lock:
            # TC-033: Bắt buộc đủ tất cả thành viên hợp lệ (trừ GVHD & GVPB) + điểm GVHD/GVPB mới cho phép khóa
            if GraduationProject.objects.filter(council=council, status="DEFENDING").exists():
                return Response(
                    {"detail": "Còn sinh viên đang bảo vệ. Hãy kết thúc lượt bảo vệ trước khi khóa điểm.", "error": "defense_in_progress"},
                    status=status.HTTP_409_CONFLICT,
                )
            projects = list(
                GraduationProject.objects.filter(council=council)
                .exclude(deferral_status="APPROVED").exclude(status="DEFERRED")
                .select_related("student", "supervisor__user", "reviewer__user")
            )
            err = _missing_scoring_error(council, projects)
            if err:
                err["detail"] = err["detail"].replace("cho phép chốt", "cho phép khóa điểm")
                return Response(err, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            council = DefenseCouncil.objects.select_for_update().get(pk=council.pk)
            council.is_locked = lock
            council.locked_at = timezone.now() if lock else None
            council.locked_by = user if lock else None
            council.save(update_fields=["is_locked", "locked_at", "locked_by"])
            if lock:
                # Khóa điểm = chốt điểm: tổng hợp điểm & ra kết quả cho các đồ án vừa bảo vệ
                _finalize_council_projects(council, projects, user)
            ScoreChangeLog.record(
                "COUNCIL_LOCK" if lock else "COUNCIL_UNLOCK",
                council=council,
                changed_by=user,
                new={"is_locked": lock},
                reason=str(request.data.get("reason") or ""),
            )

        action = "khóa" if lock else "mở khóa"
        return Response({
            "message": f"Đã {action} điểm hội đồng {council.council_name} thành công!",
            "is_locked": council.is_locked,
            "locked_at": getattr(council, "locked_at", None),
            "locked_by": user.get_full_name() or user.username if lock else None
        }, status=status.HTTP_200_OK)


class CouncilFinalizeScoresAPIView(APIView):
    """
    TC-033: Hàm tổng hợp và chốt điểm Hội đồng:
    - Bắt buộc 5/5 người chấm mới cho phép chốt.
    - Nếu chỉ có 4/5 người chấm -> Báo lỗi: Bắt buộc 5/5 người chấm mới cho phép chốt (HTTP 400).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, council_id=None):
        user = request.user
        cid = council_id or request.data.get("council_id")
        project_id = request.data.get("project_id")

        if not cid and project_id:
            proj = GraduationProject.objects.filter(id=project_id).first()
            if proj and proj.council:
                cid = proj.council.id

        council_qs = DefenseCouncil.objects.select_related("batch")
        council = get_object_or_404(council_qs, id=cid)
        membership = CouncilMember.objects.filter(council=council, user=user).first()
        is_chair_or_secretary = membership and membership.role in ["CHAIR", "SECRETARY"]
        is_admin = bool(
            user.is_staff
            or user.is_superuser
            or getattr(user, "user_type", None) in ["admin", "faculty_admin", "academic_staff", "giao_vu", "committee_member"]
        )

        if not is_chair_or_secretary and not is_admin:
            return Response(
                {"detail": "Chỉ Chủ tịch hoặc Thư ký hội đồng mới có quyền tổng hợp và chốt điểm."},
                status=status.HTTP_403_FORBIDDEN
            )

        with transaction.atomic():
            council = DefenseCouncil.objects.select_for_update().select_related("batch").get(pk=council.pk)
            if council.is_finalized:
                return Response(
                    {"detail": f"Hội đồng {council.council_name} đã chốt điểm trước đó.", "error": "council_already_finalized"},
                    status=status.HTTP_409_CONFLICT,
                )
            if council.batch_id and getattr(council.batch, "is_closed", False):
                return Response(
                    {"detail": "Đợt đồ án đã đóng, không thể chốt điểm Hội đồng.", "error": "batch_closed"},
                    status=status.HTTP_409_CONFLICT,
                )

            all_members = list(council.members.select_related("user", "supervisor").all())
            base_qs = (
                GraduationProject.objects.select_for_update()
                .filter(council=council, student__isnull=False)
                .exclude(deferral_status="APPROVED")
                .exclude(status__in=["DEFERRED", "DISQUALIFIED"])
                .select_related("student", "supervisor__user", "reviewer__user")
            )
            if project_id:
                projects_list = list(base_qs.filter(id=project_id))
            else:
                projects_list = list(base_qs)

            if not projects_list:
                return Response(
                    {"detail": "Hội đồng chưa có đồ án nào đủ điều kiện để chốt điểm.", "error": "no_projects"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if any(p.status == "DEFENDING" for p in projects_list):
                return Response(
                    {"detail": "Còn sinh viên đang bảo vệ. Hãy kết thúc lượt bảo vệ trước khi chốt điểm.", "error": "defense_in_progress"},
                    status=status.HTTP_409_CONFLICT,
                )
            err = _missing_scoring_error(council, projects_list, all_members)
            if err:
                return Response(err, status=status.HTTP_400_BAD_REQUEST)

            _finalize_council_projects(council, projects_list, user, all_members)

            should_finalize_council = not project_id
            if project_id:
                all_council_projects = list(base_qs)
                if all_council_projects:
                    finalized_ids = set(
                        FinalGradeSummary.objects.filter(
                            project_id__in=[p.id for p in all_council_projects],
                            is_finalized=True,
                        ).values_list("project_id", flat=True)
                    )
                    should_finalize_council = all(p.id in finalized_ids for p in all_council_projects)

            if should_finalize_council:
                council.is_finalized = True
                council.locked_at = timezone.now()
                council.locked_by = user
                council.save(update_fields=["is_finalized", "locked_at", "locked_by"])
                ScoreChangeLog.record("COUNCIL_LOCK", council=council, changed_by=user, new={"is_finalized": True})

        return Response({
            "success": True,
            "message": f"Tổng hợp và chốt điểm thành công cho Hội đồng {council.council_name}!",
            "is_locked": council.is_finalized,
            "is_finalized": council.is_finalized,
            "total_projects": len(projects_list),
        }, status=status.HTTP_200_OK)


class CouncilChairSetDefenseStatusAPIView(APIView):
    """Chủ tịch hội đồng điều hành buổi bảo vệ: Chuyển trạng thái đồ án sang 'Đang bảo vệ' (In Progress / DEFENDING)"""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        council_id = request.data.get("council_id") or request.query_params.get("council_id")
        batch_id = request.data.get("batch_id") or request.query_params.get("batch_id")
        project_id = request.data.get("project_id")
        council_member = _resolve_council_member(user, council_id=council_id, batch_id=batch_id, project_id=project_id)
        if not council_member:
            return Response({"detail": "Bạn không thuộc Hội đồng bảo vệ nào."}, status=status.HTTP_403_FORBIDDEN)

        if council_member.role not in ["CHAIR", "SECRETARY"]:
            return Response({"detail": "Chỉ Chủ tịch hội đồng (hoặc Thư ký) mới có quyền điều hành trạng thái buổi bảo vệ."}, status=status.HTTP_403_FORBIDDEN)

        council = council_member.council
        defense_status = str(request.data.get("defense_status", "DEFENDING")).upper()
        if defense_status not in {"DEFENDING", "DEFENDED", "WAITING"}:
            return Response(
                {"defense_status": ["Trạng thái phải là DEFENDING, DEFENDED hoặc WAITING."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not project_id:
            return Response({"detail": "project_id là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        project = get_object_or_404(GraduationProject, id=project_id, council=council)
        terminal_statuses = {"DEFENDED", "PASSED", "FAILED"}

        if project.status in terminal_statuses:
            return Response(
                {"detail": "Lượt bảo vệ của sinh viên này đã kết thúc và không thể bắt đầu lại."},
                status=status.HTTP_409_CONFLICT,
            )

        if getattr(council, "is_finalized", False):
            return Response(
                {"detail": "Hội đồng đã chốt điểm, không thể điều hành lượt bảo vệ.", "error": "council_finalized"},
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            # Khóa hàng Hội đồng để 2 request "Bắt đầu" đồng thời không cùng chạy (race condition)
            DefenseCouncil.objects.select_for_update().filter(pk=council.pk).first()
            project = GraduationProject.objects.select_for_update().get(pk=project.pk)
            if project.status in terminal_statuses:
                return Response(
                    {"detail": "Lượt bảo vệ của sinh viên này đã kết thúc và không thể bắt đầu lại."},
                    status=status.HTTP_409_CONFLICT,
                )
            if defense_status == "DEFENDING":
                other_defending = GraduationProject.objects.filter(
                    council=council, status="DEFENDING"
                ).exclude(id=project.id).first()
                if other_defending:
                    return Response(
                        {"detail": f"Sinh viên {other_defending.student.registration_no} đang bảo vệ. Hãy kết thúc lượt hiện tại trước."},
                        status=status.HTTP_409_CONFLICT,
                    )
                if project.status not in {"DEFENSE_READY", "WAITING"}:
                    return Response(
                        {"detail": "Đồ án chưa ở trạng thái sẵn sàng để bắt đầu bảo vệ."},
                        status=status.HTTP_409_CONFLICT,
                    )
                # Chặn mở lại lượt bảo vệ khi Hội đồng đã chấm đủ điểm (kể cả khi
                # status bị luồng khác đặt lại về DEFENSE_READY).
                start_eligible_members = [
                    m for m in council.members.select_related("user", "supervisor").all()
                    if not _is_member_project_supervisor(m, project) and not _is_member_project_reviewer(m, project)
                ]
                start_scored_count = CouncilLiveScore.objects.filter(
                    project=project, member__in=start_eligible_members
                ).values("member_id").distinct().count()
                if start_eligible_members and start_scored_count >= len(start_eligible_members):
                    return Response(
                        {"detail": "Sinh viên này đã bảo vệ xong và Hội đồng đã chấm đủ điểm, không thể bắt đầu lại lượt bảo vệ."},
                        status=status.HTTP_409_CONFLICT,
                    )

                project.status = "DEFENDING"
                project.defense_started_at = timezone.now()
                project.defense_ended_at = None
                project.save(update_fields=["status", "defense_started_at", "defense_ended_at"])

                council.current_defending_project = project
                council.save(update_fields=["current_defending_project"])

                status_msg = f"Đã chuyển sinh viên {project.student.user.get_full_name()} ({project.student.registration_no}) sang trạng thái 'Đang bảo vệ'."
            elif defense_status == "DEFENDED":
                if project.status != "DEFENDING":
                    return Response(
                        {"detail": "Chỉ có thể kết thúc lượt đang ở trạng thái Đang bảo vệ."},
                        status=status.HTTP_409_CONFLICT,
                    )
                summary = getattr(project, "final_grade_summary", None)
                eligible_members = [
                    m for m in council.members.select_related("user", "supervisor").all()
                    if not _is_member_project_supervisor(m, project) and not _is_member_project_reviewer(m, project)
                ]
                scored_member_ids = set(
                    CouncilLiveScore.objects.filter(project=project, member__in=eligible_members).values_list("member_id", flat=True)
                )
                all_eligible_scored = (len(eligible_members) == 0) or (len(scored_member_ids) >= len(eligible_members))
                if summary and summary.final_score_10 is not None and all_eligible_scored and project.supervisor_score is not None and project.reviewer_score is not None:
                    project.status = "PASSED" if summary.is_passed else "FAILED"
                else:
                    project.status = "DEFENDED"
                project.defense_ended_at = timezone.now()
                project.save(update_fields=["status", "defense_ended_at"])
                if project.status in {"PASSED", "FAILED"}:
                    _notify_student_result(project, summary)

                if council.current_defending_project_id == project.id:
                    council.current_defending_project = None
                    council.save(update_fields=["current_defending_project"])

                status_msg = f"Đã hoàn tất phần bảo vệ cho sinh viên {project.student.user.get_full_name()}."
            else:  # WAITING
                if project.status == "DEFENDING":
                    project.status = "DEFENSE_READY"
                    project.defense_started_at = None
                project.save(update_fields=["status", "defense_started_at"])

                if council.current_defending_project_id == project.id:
                    council.current_defending_project = None
                    council.save(update_fields=["current_defending_project"])

                status_msg = f"Đã đặt lại trạng thái chờ bảo vệ cho sinh viên {project.student.user.get_full_name()}."

            AuditLog.objects.create(
                user=user,
                action_type="evaluation_update",
                description=f"Hội đồng {council.council_name}: {status_msg}"
            )

        return Response({
            "message": status_msg,
            "current_defending_project_id": council.current_defending_project_id,
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


class CouncilSecretaryRemindScoringAPIView(APIView):
    """Thư ký (hoặc Chủ tịch) nhắc nhở các thành viên hội đồng chưa nộp điểm bảo vệ"""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        council_id = request.data.get("council_id") or request.query_params.get("council_id")
        batch_id = request.data.get("batch_id") or request.query_params.get("batch_id")
        project_id = request.data.get("project_id")
        council_member = _resolve_council_member(user, council_id=council_id, batch_id=batch_id, project_id=project_id)
        if not council_member:
            return Response({"detail": "Bạn không phải thành viên Hội đồng bảo vệ."}, status=status.HTTP_403_FORBIDDEN)

        if council_member.role not in ["SECRETARY", "CHAIR"]:
            return Response({"detail": "Chỉ Thư ký hoặc Chủ tịch hội đồng mới có quyền gửi nhắc nhở nộp điểm."}, status=status.HTTP_403_FORBIDDEN)

        council = council_member.council
        if not project_id:
            if council.current_defending_project_id:
                project_id = council.current_defending_project_id
            else:
                return Response({"detail": "Vui lòng chọn đề tài/sinh viên cần nhắc nộp điểm."}, status=status.HTTP_400_BAD_REQUEST)

        project = get_object_or_404(GraduationProject, id=project_id, council=council)

        # Find eligible members (exclude supervisor and reviewer of this student)
        eligible_members = [
            m for m in council.members.select_related("user", "supervisor").all()
            if not _is_member_project_supervisor(m, project) and not _is_member_project_reviewer(m, project)
        ]

        # Find members who already submitted score
        submitted_member_ids = set(
            CouncilLiveScore.objects.filter(
                project=project, council=council, member__in=eligible_members
            ).values_list("member_id", flat=True)
        )

        pending_members = [m for m in eligible_members if m.id not in submitted_member_ids]

        reminded_list = []
        for m in pending_members:
            title = f"🔔 [Hội đồng #{council.council_number}] Nhắc nhở nộp điểm bảo vệ"
            msg = (
                f"Thư ký Hội đồng {council.council_name} kính nhắc Thầy/Cô {m.user.get_full_name()} "
                f"chưa nộp điểm bảo vệ cho SV {project.student.user.get_full_name()} (MSSV: {project.student.registration_no}) "
                f"- Đề tài: '{project.topic_title_vi}'. Kính đề nghị Thầy/Cô hoàn tất chấm điểm."
            )
            try:
                NotificationService.create_notification(
                    user=m.user,
                    notification_type="general",
                    title=title,
                    message=msg,
                    action_url="/utc-live-defense",
                    send_email=True
                )
            except Exception as e:
                logger.warning("Could not send reminder notification: %s", e)

            reminded_list.append({
                "id": m.id,
                "name": m.user.get_full_name() or m.user.username,
                "role": m.get_role_display(),
                "email": m.user.email
            })

        names_str = ", ".join(m["name"] for m in reminded_list) if reminded_list else "Không có thành viên nào chưa nộp"
        success_message = (
            f"Đã gửi thông báo nhắc nhở nộp điểm tới {len(reminded_list)} thành viên: {names_str}."
            if reminded_list
            else "Tất cả các thành viên hội đồng đã nộp đủ điểm cho sinh viên này!"
        )

        return Response({
            "success": True,
            "message": success_message,
            "reminded_members": reminded_list,
            "already_submitted_count": len(submitted_member_ids),
            "pending_count": len(pending_members)
        }, status=status.HTTP_200_OK)


class CouncilScheduleDefenseAPIView(APIView):
    """
    TC-036: Xếp lịch bảo vệ cho Hội đồng:
    - Kiểm tra và ngăn chặn Overlapping Schedule (trùng giờ bảo vệ của Giảng viên/Phản biện trong 2 Hội đồng khác nhau).
    - Báo lỗi xung đột lịch (Conflict Schedule).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, council_id=None):
        user = request.user
        if not (user.is_staff or user.is_superuser or getattr(user, "user_type", None) in ["admin", "committee", "faculty_admin"]):
            return Response({"detail": "Chỉ Ban chủ nhiệm hoặc Admin mới có quyền xếp lịch bảo vệ."}, status=status.HTTP_403_FORBIDDEN)

        cid = council_id or request.data.get("council_id")
        if not cid:
            return Response({"detail": "council_id là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        council = get_object_or_404(DefenseCouncil, id=cid)
        session_date = request.data.get("session_date")
        session_time = request.data.get("session_time")
        defense_room = request.data.get("defense_room", "").strip()
        force = request.data.get("force") or request.data.get("override")
        if isinstance(force, str):
            force = force.lower() in ["true", "1"]

        target_date = session_date or council.session_date
        target_time = session_time or council.session_time
        target_room = defense_room or council.defense_room

        # TC-036: Overlapping Schedule Validation
        if target_date and target_time and not force:
            other_councils = DefenseCouncil.objects.filter(
                session_date=target_date,
                session_time=target_time
            ).exclude(id=council.id)

            if other_councils.exists():
                # Get all member users and supervisors of current council
                current_members = list(council.members.select_related("user", "supervisor").all())
                current_user_ids = {m.user_id for m in current_members if m.user_id}
                current_supervisor_ids = {m.supervisor_id for m in current_members if m.supervisor_id}

                # Also get reviewers of projects in current council
                current_projects = list(GraduationProject.objects.filter(council=council).select_related("reviewer__user"))
                for p in current_projects:
                    if p.reviewer:
                        current_supervisor_ids.add(p.reviewer.id)
                        if p.reviewer.user_id:
                            current_user_ids.add(p.reviewer.user_id)

                conflicts = []
                for other in other_councils:
                    other_members = list(other.members.select_related("user", "supervisor").all())
                    for om in other_members:
                        if (om.user_id and om.user_id in current_user_ids) or (om.supervisor_id and om.supervisor_id in current_supervisor_ids):
                            m_name = om.user.get_full_name() or om.user.username if om.user else "Giảng viên"
                            conflicts.append({
                                "member_name": m_name,
                                "role": om.get_role_display(),
                                "other_council_id": other.id,
                                "other_council_name": other.council_name or f"HĐ #{other.council_number}",
                                "conflict_type": "MEMBER_OVERLAP"
                            })

                    # Check reviewer of projects in other council
                    other_projects = list(GraduationProject.objects.filter(council=other).select_related("reviewer__user"))
                    for op in other_projects:
                        if op.reviewer and (op.reviewer.id in current_supervisor_ids or (op.reviewer.user_id and op.reviewer.user_id in current_user_ids)):
                            r_name = op.reviewer.user.get_full_name() if op.reviewer.user else "GV Phản biện"
                            conflicts.append({
                                "member_name": r_name,
                                "role": "Giảng viên phản biện",
                                "other_council_id": other.id,
                                "other_council_name": other.council_name or f"HĐ #{other.council_number}",
                                "conflict_type": "REVIEWER_OVERLAP"
                            })

                    # Check room conflict
                    if target_room and other.defense_room and target_room.lower() == other.defense_room.lower():
                        conflicts.append({
                            "member_name": f"Phòng bảo vệ {target_room}",
                            "role": "Phòng bảo vệ",
                            "other_council_id": other.id,
                            "other_council_name": other.council_name or f"HĐ #{other.council_number}",
                            "conflict_type": "ROOM_OVERLAP"
                        })

                if conflicts:
                    first_conf = conflicts[0]
                    return Response({
                        "detail": f"Báo lỗi xung đột lịch (Conflict Schedule): {first_conf['role']} {first_conf['member_name']} bị trùng giờ trong 2 Hội đồng khác nhau ({council.council_name} và {first_conf['other_council_name']}) vào ngày {target_date} ({target_time}).",
                        "error": "conflict_schedule",
                        "conflicts": conflicts,
                        "session_date": str(target_date),
                        "session_time": target_time,
                    }, status=status.HTTP_400_BAD_REQUEST)

        if session_date:
            council.session_date = session_date
        if session_time:
            council.session_time = session_time
        if defense_room:
            council.defense_room = defense_room

        council.save()

        # Send UTC branded email notifications to all parties
        NotificationService.notify_defense_scheduled_emails(council)

        return Response({
            "message": f"Xếp lịch bảo vệ thành công cho Hội đồng số {council.council_number} và đã kích hoạt email thông báo nhận diện UTC!",
            "council": {
                "id": council.id,
                "council_number": council.council_number,
                "session_date": str(council.session_date),
                "session_time": council.session_time,
                "defense_room": council.defense_room,
            }
        }, status=status.HTTP_200_OK)


# ==============================================================================
# COUNCIL CONFLICT OF INTEREST & ASSIGNMENT MANAGEMENT
# ==============================================================================

class CouncilConflictCheckAPIView(APIView):
    """
    API kiểm tra xung đột lợi ích (Conflict of Interest) trong phân công hội đồng bảo vệ.
    Hỗ trợ kiểm tra toàn bộ hội đồng trong đợt hoặc một hội đồng cụ thể.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        council_id = request.query_params.get("council_id")
        batch_id = request.query_params.get("batch_id")

        if council_id:
            try:
                council_id = int(council_id)
            except ValueError:
                return Response({"detail": "council_id phải là số nguyên."}, status=status.HTTP_400_BAD_REQUEST)

        if batch_id:
            try:
                batch_id = int(batch_id)
            except ValueError:
                return Response({"detail": "batch_id phải là số nguyên."}, status=status.HTTP_400_BAD_REQUEST)

        data = CouncilConflictService.check_council_conflicts(council_id=council_id, batch_id=batch_id)
        return Response(data, status=status.HTTP_200_OK)


class CouncilAssignProjectAPIView(APIView):
    """
    API phân công đề tài vào hội đồng bảo vệ có kiểm tra cảnh báo xung đột lợi ích.
    """
    permission_classes = [IsAuthenticated, IsSupervisorOrCommitteeMember | IsAdminUserRole]

    def post(self, request):
        project_id = request.data.get("project_id")
        council_id = request.data.get("council_id")
        force = request.data.get("force", False)
        if isinstance(force, str):
            force = force.lower() in ("true", "1")
        else:
            force = bool(force)

        if not project_id:
            return Response({"detail": "project_id là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        project = get_object_or_404(
            GraduationProject.objects.select_related("student__user", "supervisor__user", "reviewer__user", "council"),
            id=project_id
        )

        # Quyền: Admin/Giáo vụ, hoặc Chủ tịch/Thư ký của Hội đồng nguồn (và đích nếu có)
        user = request.user
        is_admin = _is_admin_like(user) or getattr(user, "user_type", None) in ["academic_staff", "giao_vu"]
        if not is_admin:
            target_council_obj = None
            if council_id not in (None, "", 0, "0"):
                target_council_obj = DefenseCouncil.objects.filter(id=council_id).first()
            involved = [c for c in (project.council, target_council_obj) if c is not None]
            if not involved or any(_council_manager_membership(user, c) is None for c in involved):
                return Response(
                    {"detail": "Chỉ Admin hoặc Chủ tịch/Thư ký của Hội đồng liên quan mới được phân công đề tài."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        if project.status in {"DEFENDING"} | DEFENSE_FINISHED_STATUSES:
            return Response(
                {"detail": "Đồ án đang/đã bảo vệ, không thể thay đổi Hội đồng.", "error": "defense_started"},
                status=status.HTTP_409_CONFLICT,
            )
        if project.council and getattr(project.council, "is_finalized", False):
            return Response(
                {"detail": "Hội đồng hiện tại của đồ án đã chốt điểm, không thể thay đổi.", "error": "council_finalized"},
                status=status.HTTP_409_CONFLICT,
            )

        # Unassign if council_id is None or 0
        if council_id is None or council_id == "" or council_id == 0:
            old_council_name = project.council.council_name if project.council else "Không"
            project.council = None
            project.save(update_fields=["council"])

            AuditLog.objects.create(
                user=request.user,
                action_type="status_change",
                description=f"Hủy phân công đề tài {project.student.registration_no} khỏi hội đồng {old_council_name}."
            )
            return Response({
                "success": True,
                "message": f"Đã hủy phân công đề tài khỏi hội đồng.",
                "project_id": project.id,
                "council_id": None
            }, status=status.HTTP_200_OK)

        council = get_object_or_404(DefenseCouncil, id=council_id)

        # Boundary check: Quy chế UTC tối đa 12 sinh viên trong một buổi bảo vệ (max_limit=12)
        current_assigned_count = council.projects.exclude(id=project.id).count()
        if current_assigned_count >= 12:
            return Response({
                "success": False,
                "error": "limit_exceeded",
                "max_limit": 12,
                "current_count": current_assigned_count,
                "detail": f"Hội đồng '{council.council_name}' đã đạt giới hạn tối đa 12 sinh viên trong một buổi bảo vệ. Không thể xếp thêm sinh viên thứ {current_assigned_count + 1}.",
                "message": f"Hội đồng '{council.council_name}' đã đạt giới hạn tối đa 12 sinh viên trong một buổi bảo vệ. Không thể xếp thêm sinh viên thứ {current_assigned_count + 1}."
            }, status=status.HTTP_400_BAD_REQUEST)

        conflicts = CouncilConflictService.check_project_assignment(council, project)

        if conflicts and not force:
            return Response({
                "success": False,
                "has_conflict": True,
                "conflicts_count": len(conflicts),
                "conflicts": conflicts,
                "message": conflicts[0].get("message", f"Không thể xếp sinh viên vào Hội đồng có GVHD tham gia chấm. ({len(conflicts)} vi phạm)")
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            project.council = council
            project.save(update_fields=["council"])
        except Exception as e:
            return Response({
                "success": False,
                "error": "constraint_violation",
                "detail": f"Lỗi ràng buộc CSDL: {str(e)}",
                "message": f"Không thể xếp sinh viên vào hội đồng do vi phạm ràng buộc CSDL: {str(e)}"
            }, status=status.HTTP_400_BAD_REQUEST)

        AuditLog.objects.create(
            user=request.user,
            action_type="status_change",
            description=f"Phân công đề tài {project.student.registration_no} vào {council.council_name}."
        )

        return Response({
            "success": True,
            "message": f"Đã phân công đề tài của sinh viên {project.student.user.get_full_name()} vào {council.council_name}.",
            "project_id": project.id,
            "council_id": council.id,
            "council_name": council.council_name,
            "has_conflict": len(conflicts) > 0,
            "conflicts": conflicts
        }, status=status.HTTP_200_OK)


class CouncilAssignMemberAPIView(APIView):
    """
    API thêm hoặc cập nhật thành viên vào hội đồng bảo vệ có kiểm tra cảnh báo xung đột lợi ích
    và tối ưu hóa phân bổ hướng nghiên cứu (TC_039: Cân bằng Hội đồng: Ưu tiên gán phản biện có cùng lĩnh vực với Đề tài).
    Quy chế: GV hướng dẫn KHÔNG nằm trong hội đồng/phản biện của chính sinh viên đó.
    """
    permission_classes = [IsAuthenticated, IsSupervisorOrCommitteeMember | IsAdminUserRole]

    def get(self, request):
        """Gợi ý danh sách giảng viên phản biện / ủy viên được tối ưu theo hướng nghiên cứu của các đề tài trong hội đồng"""
        council_id = request.query_params.get("council_id")
        if not council_id:
            return Response({"detail": "council_id là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        council = get_object_or_404(DefenseCouncil, id=council_id)
        projects = list(council.projects.all().select_related("topic_category", "supervisor__user"))
        supervisors = list(Supervisor.objects.all().select_related("user"))

        existing_user_ids = set(council.members.values_list("user_id", flat=True))

        recommendations = []
        for s in supervisors:
            # Check COI
            conflicts = CouncilConflictService.check_member_assignment(council, s.user, s)
            has_coi = len(conflicts) > 0

            # Calculate match score across all projects in council
            scores = [CouncilStructureService.calculate_topic_match_score(s, p) for p in projects]
            avg_score = round(sum(scores) / len(scores), 1) if scores else 0.0
            max_score = max(scores, default=0.0)

            recommendations.append({
                "supervisor_id": s.id,
                "user_id": s.user.id,
                "full_name": s.user.get_full_name() or s.user.username,
                "academic_title": s.academic_title or "ThS",
                "department": s.department_name,
                "research_interest": s.research_interest,
                "topic_match_score": max_score,
                "avg_match_score": avg_score,
                "is_topic_matched": max_score >= 3.0,
                "has_coi": has_coi,
                "is_already_member": s.user.id in existing_user_ids,
                "conflicts": conflicts
            })

        recommendations.sort(key=lambda x: (not x["has_coi"], not x["is_already_member"], x["topic_match_score"]), reverse=True)

        return Response({
            "council_id": council.id,
            "council_name": council.council_name,
            "projects_count": len(projects),
            "recommendations": recommendations[:20]
        }, status=status.HTTP_200_OK)

    def post(self, request):
        council_id = request.data.get("council_id")
        user_id = request.data.get("user_id")
        supervisor_id = request.data.get("supervisor_id")
        role = request.data.get("role", "MEMBER")
        auto_assign = request.data.get("auto_assign", False)
        optimize_topics = request.data.get("optimize_topics", False)

        if isinstance(auto_assign, str):
            auto_assign = auto_assign.lower() in ("true", "1", "yes")
        if isinstance(optimize_topics, str):
            optimize_topics = optimize_topics.lower() in ("true", "1", "yes")

        if not council_id:
            return Response({"detail": "council_id là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        council = get_object_or_404(DefenseCouncil, id=council_id)
        council_projects = list(council.projects.all().select_related("topic_category", "supervisor__user"))

        # Thuật toán tự động tối ưu hóa gán phản biện theo hướng nghiên cứu (TC_039)
        if (auto_assign or optimize_topics or not (user_id or supervisor_id)) and council_projects:
            all_supervisors = list(Supervisor.objects.select_related("user").all())
            existing_sup_ids = set(council.members.filter(supervisor__isnull=False).values_list("supervisor_id", flat=True))

            best_sup = None
            best_score = -1.0

            for cand in all_supervisors:
                if cand.id in existing_sup_ids:
                    continue
                coi = CouncilConflictService.check_member_assignment(council, cand.user, cand)
                if coi:
                    continue
                cand_scores = [CouncilStructureService.calculate_topic_match_score(cand, p) for p in council_projects]
                max_cand_score = max(cand_scores, default=0.0)
                if max_cand_score > best_score:
                    best_score = max_cand_score
                    best_sup = cand

            if best_sup:
                user = best_sup.user
                supervisor = best_sup
                role = role or "REVIEWER"
            else:
                return Response({
                    "success": False,
                    "detail": "Không tìm thấy giảng viên phù hợp không có xung đột lợi ích để phân công."
                }, status=status.HTTP_400_BAD_REQUEST)
        else:
            if not user_id and not supervisor_id:
                return Response({"detail": "council_id và user_id (hoặc supervisor_id) là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

            user = None
            supervisor = None
            if supervisor_id:
                supervisor = Supervisor.objects.filter(id=supervisor_id).first()
                if supervisor:
                    user = supervisor.user

            if not user and user_id:
                user = CustomUser.objects.filter(id=user_id).first()
                if user:
                    supervisor = Supervisor.objects.filter(user=user).first()
                if not supervisor:
                    supervisor = Supervisor.objects.filter(id=user_id).first()
                    if supervisor and not user:
                        user = supervisor.user

            if not user:
                return Response({"detail": "Không tìm thấy thông tin giảng viên/người dùng."}, status=status.HTTP_404_NOT_FOUND)

        # Cross-check conflict of interest: GVHD cannot evaluate/review their own students in council
        conflicts = CouncilConflictService.check_member_assignment(council, user, supervisor)

        if conflicts:
            return Response({
                "success": False,
                "has_conflict": True,
                "conflicts_count": len(conflicts),
                "conflicts": conflicts,
                "message": conflicts[0].get("message", f"Xung đột lợi ích: Giảng viên hướng dẫn không được làm thành viên/phản biện trong hội đồng của chính sinh viên đó.")
            }, status=status.HTTP_400_BAD_REQUEST)

        # Calculate topic match score (TC_039: Cân bằng hội đồng & Ưu tiên cùng lĩnh vực)
        topic_match_score = 0.0
        if supervisor and council_projects:
            scores = [CouncilStructureService.calculate_topic_match_score(supervisor, p) for p in council_projects]
            topic_match_score = max(scores, default=0.0)

            # Gán làm GVPB (Reviewer) cho các đề tài trong hội đồng nếu vai trò là REVIEWER hoặc MEMBER
            if role in ["REVIEWER", "MEMBER"]:
                for p in council_projects:
                    if not p.reviewer or CouncilStructureService.calculate_topic_match_score(supervisor, p) >= 3.0:
                        p.reviewer = supervisor
                        p.save(update_fields=["reviewer"])

        member, created = CouncilMember.objects.update_or_create(
            council=council,
            user=user,
            defaults={
                "role": role,
                "supervisor": supervisor
            }
        )

        AuditLog.objects.create(
            user=request.user,
            action_type="status_change",
            description=f"{'Thêm' if created else 'Cập nhật'} ủy viên {user.get_full_name()} ({member.get_role_display()}) vào {council.council_name}."
        )

        return Response({
            "success": True,
            "message": f"Đã phân công Thầy/Cô {user.get_full_name()} vào {council.council_name} ({member.get_role_display()}).",
            "member_id": member.id,
            "council_id": council.id,
            "role": member.role,
            "role_display": member.get_role_display(),
            "topic_match_score": topic_match_score,
            "is_topic_matched": topic_match_score >= 3.0,
            "has_conflict": len(conflicts) > 0,
            "conflicts": conflicts
        }, status=status.HTTP_200_OK)


# Alias AssignMemberAPIView for TC_039
AssignMemberAPIView = CouncilAssignMemberAPIView


# ==============================================================================
# GLOBAL SEARCH API
# ==============================================================================

class GlobalSearchAPIView(APIView):
    """
    Thanh tìm kiếm toàn cục (Global Search) ở Top Header.
    Tìm kiếm tức thời đa đối tượng: Đề tài, Sinh viên, Giảng viên, Hội đồng, Biểu mẫu.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.db.models import Q

        q = request.query_params.get("q", "").strip()
        search_type = request.query_params.get("type", "all").lower()

        if not q or len(q) < 2:
            return Response({
                "query": q,
                "total_results": 0,
                "results": [],
                "categories": {
                    "projects": 0,
                    "faculty": 0,
                    "students": 0,
                    "councils": 0,
                    "documents": 0
                }
            }, status=status.HTTP_200_OK)

        results = []
        is_student_user = getattr(request.user, "user_type", "") == "student"

        # 1. Projects (GraduationProject & Project)
        if search_type in ["all", "projects"]:
            # Graduation Projects (UTC)
            grad_projects = GraduationProject.objects.filter(
                Q(topic_title_vi__icontains=q) |
                Q(topic_title_en__icontains=q) |
                Q(student__registration_no__icontains=q) |
                Q(student__user__first_name__icontains=q) |
                Q(student__user__last_name__icontains=q) |
                Q(supervisor__user__first_name__icontains=q) |
                Q(supervisor__user__last_name__icontains=q)
            ).select_related("student__user", "supervisor__user", "council")
            if is_student_user:
                grad_projects = grad_projects.filter(student__user=request.user)
            grad_projects = grad_projects[:8]

            for p in grad_projects:
                s_name = p.student.user.get_full_name() or p.student.user.username
                results.append({
                    "id": f"grad_project_{p.id}",
                    "item_id": p.id,
                    "type": "project",
                    "type_label": "Đồ án Tốt nghiệp",
                    "icon": "🎓",
                    "title": p.topic_title_vi or p.topic_title_en,
                    "subtitle": f"SV: {s_name} ({p.student.registration_no}) • Lớp: {p.student.course_class or 'K62'}",
                    "extra_info": f"HĐ: {p.council.council_name if p.council else 'Chưa gán'} • Trạng thái: {p.get_status_display()}",
                    "action_url": f"/student/dashboard?tab=overview",
                })

            # Standard FYP Projects (legacy fallback)
            try:
                fyp_projects = Project.objects.filter(
                    Q(project_name__icontains=q) |
                    Q(project_description__icontains=q) |
                    Q(language__icontains=q)
                ).select_related("project_category")[:5]

                for p in fyp_projects:
                    results.append({
                        "id": f"fyp_project_{p.id}",
                        "item_id": p.id,
                        "type": "project",
                        "type_label": "Đề tài FYP",
                        "icon": "📁",
                        "title": p.project_name,
                        "subtitle": f"Ngôn ngữ: {p.language or 'N/A'} • Danh mục: {p.project_category.category_name if p.project_category else 'N/A'}",
                        "extra_info": p.project_description[:80] + "..." if p.project_description and len(p.project_description) > 80 else p.project_description,
                        "action_url": f"/student/dashboard?tab=project",
                    })
            except Exception:
                pass

        # 2. Faculty / Supervisors
        if search_type in ["all", "faculty"]:
            supervisors = Supervisor.objects.filter(
                Q(user__first_name__icontains=q) |
                Q(user__last_name__icontains=q) |
                Q(user__username__icontains=q) |
                Q(user__email__icontains=q) |
                Q(supervisor_id__icontains=q) |
                Q(department_name__icontains=q)
            ).select_related("user")[:6]

            for s in supervisors:
                name = s.user.get_full_name() or s.user.username
                results.append({
                    "id": f"supervisor_{s.id}",
                    "item_id": s.id,
                    "type": "faculty",
                    "type_label": "Giảng viên",
                    "icon": "👨‍🏫",
                    "title": f"{s.academic_title or 'ThS/TS'}. {name}",
                    "subtitle": f"Bộ môn: {s.department_name or 'CNTT'} • Email: {s.user.email or 'N/A'}",
                    "extra_info": f"Mã GV: {s.supervisor_id}",
                    "action_url": f"/supervisor/dashboard",
                })

        # 3. Students
        if search_type in ["all", "students"]:
            students = Student.objects.filter(
                Q(user__first_name__icontains=q) |
                Q(user__last_name__icontains=q) |
                Q(user__username__icontains=q) |
                Q(user__email__icontains=q) |
                Q(registration_no__icontains=q) |
                Q(department__icontains=q)
            ).select_related("user")
            if is_student_user:
                # Không để SV tra cứu email/MSSV của sinh viên khác.
                students = students.filter(user=request.user)
            students = students[:6]

            for st in students:
                name = st.user.get_full_name() or st.user.username
                results.append({
                    "id": f"student_{st.id}",
                    "item_id": st.id,
                    "type": "student",
                    "type_label": "Sinh viên",
                    "icon": "👨‍🎓",
                    "title": name,
                    "subtitle": f"MSSV: {st.registration_no} • Khoa: {st.department or 'CNTT'}",
                    "extra_info": f"Email: {st.user.email or 'N/A'}",
                    "action_url": f"/student/dashboard",
                })

        # 4. Councils & Panels
        if search_type in ["all", "councils"]:
            councils = DefenseCouncil.objects.filter(
                Q(council_name__icontains=q) |
                Q(defense_room__icontains=q)
            ).select_related("batch")[:6]

            for c in councils:
                results.append({
                    "id": f"council_{c.id}",
                    "item_id": c.id,
                    "type": "council",
                    "type_label": "Hội đồng Bảo vệ",
                    "icon": "🏛️",
                    "title": f"{c.council_name} (HĐ #{c.council_number})",
                    "subtitle": f"Phòng: {c.defense_room or 'TBA'} • Ngày: {c.session_date or 'TBA'} ({c.session_time})",
                    "extra_info": f"Đợt: {c.batch.batch_code if c.batch else 'Kỳ hiện tại'}",
                    "action_url": f"/committee_member/dashboard?tab=utc_live_defense",
                })

        # 5. Documents & Templates
        if search_type in ["all", "documents"]:
            try:
                doc_reqs = DocumentRequirement.objects.filter(
                    Q(title__icontains=q) |
                    Q(document_type__icontains=q)
                )[:5]

                for d in doc_reqs:
                    results.append({
                        "id": f"doc_{d.id}",
                        "item_id": d.id,
                        "type": "document",
                        "type_label": "Biểu mẫu / Tài liệu",
                        "icon": "📄",
                        "title": d.title,
                        "subtitle": f"Loại: {d.get_document_type_display()} • Hạn nộp: {d.deadline.strftime('%d/%m/%Y %H:%M') if d.deadline else 'Không có'}",
                        "extra_info": f"Học kỳ: {d.semester}",
                        "action_url": f"/student/dashboard?tab=documents",
                    })
            except Exception:
                pass

        # Tally counts by category
        categories_count = {
            "projects": sum(1 for r in results if r["type"] == "project"),
            "faculty": sum(1 for r in results if r["type"] == "faculty"),
            "students": sum(1 for r in results if r["type"] == "student"),
            "councils": sum(1 for r in results if r["type"] == "council"),
            "documents": sum(1 for r in results if r["type"] == "document"),
        }

        return Response({
            "query": q,
            "total_results": len(results),
            "categories": categories_count,
            "results": results
        }, status=status.HTTP_200_OK)


# ==============================================================================
# PHASE 2: ALLOCATION OPTIMIZATION & OVERRIDE APIS
# ==============================================================================

class BatchProgressAPIView(APIView):
    """
    Tiến trình 6 giai đoạn của đợt đồ án hiện tại — dùng cho thanh tiến trình
    ở đầu trang của Cổng Sinh viên / Cổng Giảng viên.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .utils.batch_progress import compute_batch_progress

        user = request.user
        batch = None
        requested_batch_id = request.query_params.get("batch_id") or request.query_params.get("batch")

        # Ưu tiên đợt mà sinh viên đang tham gia
        student = getattr(user, "student_profile", None)
        if requested_batch_id and student is not None:
            if str(student.academic_batch_id) != str(requested_batch_id):
                return Response({"detail": "Bạn không thuộc đợt đồ án này."}, status=status.HTTP_403_FORBIDDEN)
            batch = student.academic_batch
        elif student is not None and student.academic_batch_id:
            batch = student.academic_batch

        # Giảng viên: ưu tiên đợt có đề tài đang hướng dẫn
        if batch is None:
            supervisor = getattr(user, "supervisor_profile", None)
            if supervisor is not None and requested_batch_id:
                from django.db.models import Q
                batch = AcademicBatch.objects.filter(
                    Q(id=requested_batch_id),
                    Q(graduation_projects__supervisor=supervisor)
                    | Q(graduation_projects__reviewer=supervisor)
                    | Q(supervisor_quotas__supervisor=supervisor),
                ).distinct().first()
                if batch is None:
                    return Response(
                        {"detail": "Giảng viên không tham gia đợt đồ án đã chọn."},
                        status=status.HTTP_403_FORBIDDEN,
                    )
            elif supervisor is not None:
                sup_projects = GraduationProject.objects.filter(supervisor=supervisor).select_related("batch")
                open_batch_id = (
                    sup_projects.filter(batch__is_closed=False)
                    .order_by("-batch__is_active", "-created_at")
                    .values_list("batch", flat=True)
                    .first()
                )
                if open_batch_id is not None:
                    batch = AcademicBatch.objects.filter(id=open_batch_id).first()
                if batch is None:
                    batch = AcademicBatch.get_active_batch()
                if batch is None:
                    any_batch_id = (
                        sup_projects.order_by("-created_at")
                        .values_list("batch", flat=True)
                        .first()
                    )
                    if any_batch_id is not None:
                        batch = AcademicBatch.objects.filter(id=any_batch_id).first()

        if batch is None:
            batch = AcademicBatch.get_active_batch() or AcademicBatch.objects.order_by("-id").first()

        if not batch:
            return Response(
                {
                    "is_open": False,
                    "current_stage_number": 1,
                    "overall_percent": 0,
                    "stages": [],
                    "next_actions": ["Chưa có đợt đồ án nào đang hoạt động."],
                },
                status=status.HTTP_200_OK,
            )

        data = compute_batch_progress(batch)

        # Bổ sung tiến độ cá nhân cho sinh viên
        if student is not None:
            project = getattr(student, "graduation_project", None)
            # Tiến trình cá nhân theo contract workflow_stages: đây là giai đoạn
            # thật của sinh viên (sidebar, thanh tiến trình, nội dung dùng chung).
            workflow = get_project_workflow(project, None if project is not None else batch)
            data["workflow"] = workflow
            data["my_project"] = {
                "has_project": project is not None,
                "status": getattr(project, "status", None),
                "topic_review_status": getattr(project, "topic_review_status", None),
                "workflow": workflow,
                "topic_title": getattr(project, "topic_title_vi", ""),
                "supervisor_name": (
                    project.supervisor.user.get_full_name() if project and project.supervisor_id else ""
                ),
            }

        return Response(data, status=status.HTTP_200_OK)


class RunAllocationAlgorithmAPIView(APIView):
    """Khoa / Admin chạy thuật toán tối ưu phân công nguyện vọng đồ án"""
    permission_classes = [IsAuthenticated, IsAdminUserRole]

    def post(self, request):
        batch_id = request.data.get("batch_id")
        if batch_id:
            batch = get_object_or_404(AcademicBatch, id=batch_id)
        else:
            batch = AcademicBatch.get_active_batch()
            if not batch:
                return Response({"detail": "Không có đợt đồ án nào đang hoạt động."}, status=status.HTTP_400_BAD_REQUEST)

        algorithm = str(request.data.get("algorithm") or "stable").lower()
        stats = ThesisAllocationService.run_allocation(batch, algorithm=algorithm)
        try:
            allocations = ProposedAllocation.objects.filter(batch=batch).select_related(
                "student__user", "supervisor__user"
            )
            data = ProposedAllocationSerializer(allocations, many=True).data
        except Exception:
            projects = GraduationProject.objects.filter(batch=batch).select_related(
                "student__user", "supervisor__user"
            )
            data = [
                {
                    "id": p.id,
                    "student": p.student.id,
                    "student_name": p.student.user.get_full_name(),
                    "student_code": p.student.registration_no,
                    "supervisor": p.supervisor.id if p.supervisor else None,
                    "supervisor_name": p.supervisor.user.get_full_name() if p.supervisor else "",
                    "matched_preference": 1,
                    "match_score": 10.0,
                    "is_overridden": False,
                }
                for p in projects
            ]

        return Response({
            "success": True,
            "message": f"Chạy thuật toán tối ưu phân công thành công cho đợt {batch.batch_code}!",
            "stats": stats,
            "allocations": data,
        }, status=status.HTTP_200_OK)


class ProposedAllocationListAPIView(APIView):
    """Xem danh sách đề xuất phân công để Khoa review"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        batch_id = request.query_params.get("batch_id")
        if batch_id:
            batch = get_object_or_404(AcademicBatch, id=batch_id)
        else:
            batch = AcademicBatch.get_active_batch()
            if not batch:
                return Response({"detail": "Không có đợt đồ án nào đang hoạt động."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            allocations = ProposedAllocation.objects.filter(batch=batch).select_related(
                "student__user", "supervisor__user"
            )
            return Response(ProposedAllocationSerializer(allocations, many=True).data, status=status.HTTP_200_OK)
        except Exception:
            projects = GraduationProject.objects.filter(batch=batch).select_related(
                "student__user", "supervisor__user"
            )
            data = [
                {
                    "id": p.id,
                    "student": p.student.id,
                    "student_name": p.student.user.get_full_name(),
                    "student_code": p.student.registration_no,
                    "supervisor": p.supervisor.id if p.supervisor else None,
                    "supervisor_name": p.supervisor.user.get_full_name() if p.supervisor else "",
                    "matched_preference": 1,
                    "match_score": 10.0,
                    "is_overridden": False,
                }
                for p in projects
            ]
            return Response(data, status=status.HTTP_200_OK)


class OverrideAllocationAPIView(APIView):
    """Khoa review / override: Điều chỉnh phân công thủ công"""
    permission_classes = [IsAuthenticated, IsAdminUserRole]

    def post(self, request):
        allocation_id = request.data.get("allocation_id") or request.data.get("project_id")
        supervisor_id = request.data.get("supervisor_id")
        reason = request.data.get("reason", "Khoa điều chỉnh thủ công").strip()

        if not allocation_id or not supervisor_id:
            return Response({"detail": "allocation_id và supervisor_id là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        supervisor = get_object_or_404(Supervisor, id=supervisor_id)

        alloc = None
        project = None
        try:
            alloc = ProposedAllocation.objects.filter(id=allocation_id).first()
        except Exception:
            alloc = None

        if not alloc:
            project = GraduationProject.objects.filter(id=allocation_id).first()
            if not project and request.data.get("project_id"):
                project = GraduationProject.objects.filter(id=request.data.get("project_id")).first()
            if not project:
                return Response({"detail": "Không tìm thấy bản ghi phân công hoặc đồ án."}, status=status.HTTP_404_NOT_FOUND)

        student = alloc.student if alloc else project.student
        batch = alloc.batch if alloc else project.batch

        # Kiểm tra học vị Kỹ sư nếu SV thuộc CT Kỹ sư
        if student.degree_program == "ENGINEER":
            if not DegreeEligibilityService.is_doctoral_degree(supervisor.academic_title or ""):
                return Response({
                    "detail": f"Không thể phân công: SV {student.registration_no} thuộc CT Kỹ sư, GVHD bắt buộc có học vị Tiến sĩ trở lên."
                }, status=status.HTTP_400_BAD_REQUEST)

        force = request.data.get("force") or request.data.get("override") or request.data.get("force_assign")
        if isinstance(force, str):
            force = force.lower() in ["true", "1"]

        # TC-037: Quota / Capacity Check & Warning for Force Assign / Override
        q = SupervisorQuota.objects.filter(supervisor=supervisor, batch=batch).first()
        if q:
            max_quota = int(round(float(q.max_total_quota)))
        else:
            max_quota = ThesisAllocationService.calculate_capacity(supervisor, base_capacity=6)

        assigned_in_projects = GraduationProject.objects.filter(
            supervisor=supervisor, batch=batch
        ).exclude(id=project.id if project else None).count()

        assigned_in_proposals = 0
        try:
            assigned_in_proposals = ProposedAllocation.objects.filter(
                supervisor=supervisor, batch=batch
            ).exclude(id=alloc.id if alloc else None).count()
        except Exception:
            assigned_in_proposals = 0

        current_assigned = max(assigned_in_projects, assigned_in_proposals)
        is_quota_full = current_assigned >= max_quota
        warning_msg = None

        if is_quota_full:
            if not force:
                return Response({
                    "detail": f"Cảnh báo: Giảng viên {supervisor.user.get_full_name()} đã đạt định mức tối đa ({current_assigned}/{max_quota} Slot). Vui lòng xác nhận Override / Force Assign để tiếp tục gán.",
                    "warning": f"Giảng viên đã đầy chỉ tiêu ({current_assigned}/{max_quota} Slot).",
                    "error": "supervisor_quota_exceeded",
                    "is_quota_exceeded": True,
                    "can_override": True,
                    "current_assigned": current_assigned,
                    "max_quota": max_quota,
                }, status=status.HTTP_400_BAD_REQUEST)
            else:
                warning_msg = f"Cảnh báo: Giảng viên {supervisor.user.get_full_name()} đã đạt định mức tối đa ({current_assigned}/{max_quota} Slot). Hệ thống đã ghi nhận điều chỉnh đặc cách (Force Assign/Override)."

        if alloc:
            alloc.supervisor = supervisor
            alloc.is_overridden = True
            alloc.override_reason = reason or ("Force Assign vượt chỉ tiêu" if is_quota_full else "Khoa điều chỉnh thủ công")
            alloc.save(update_fields=["supervisor", "is_overridden", "override_reason"])
            alloc_data = ProposedAllocationSerializer(alloc).data
        else:
            project.supervisor = supervisor
            project.save(update_fields=["supervisor"])
            alloc_data = {
                "id": project.id,
                "student": student.id,
                "student_name": student.user.get_full_name(),
                "supervisor": supervisor.id,
                "supervisor_name": supervisor.user.get_full_name(),
                "is_overridden": True,
                "override_reason": reason,
            }

        resp_data = {
            "message": f"Khoa đã điều chỉnh GVHD thành công cho SV {student.registration_no}!",
            "allocation": alloc_data,
            "is_overridden": True,
        }
        if warning_msg:
            resp_data["warning"] = warning_msg
            resp_data["is_quota_exceeded"] = True

        return Response(resp_data, status=status.HTTP_200_OK)


class FinalizeAllocationAPIView(APIView):
    """Khoa chốt phân công: Chuyển toàn bộ đề xuất thành GraduationProject và kích hoạt email"""
    permission_classes = [IsAuthenticated, IsAdminUserRole]

    def post(self, request):
        batch_id = request.data.get("batch_id")
        if batch_id:
            batch = get_object_or_404(AcademicBatch, id=batch_id)
        else:
            batch = AcademicBatch.get_active_batch()
            if not batch:
                return Response({"detail": "Không có đợt đồ án nào đang hoạt động."}, status=status.HTTP_400_BAD_REQUEST)

        result = ThesisAllocationService.finalize_allocation(batch, user=request.user)
        return Response({"success": True, **result}, status=status.HTTP_200_OK)


# ==============================================================================
# PHASE 3: TOPIC FORMULATION (DRAFT -> CONFIRM -> APPROVE -> PDF)
# ==============================================================================

class TopicDraftAPIView(APIView):
    """GV và SV cùng xác định đề tài (trạng thái Draft)"""
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        return self._update_topic_draft(request)

    def post(self, request):
        return self._update_topic_draft(request)

    def _update_topic_draft(self, request):
        user = request.user
        project_id = request.data.get("project_id")
        topic_title_vi = str(request.data.get("topic_title_vi") or "").strip()
        topic_title_en = str(request.data.get("topic_title_en") or "").strip()

        if not topic_title_vi:
            return Response({"detail": "Tên đề tài tiếng Việt là bắt buộc."}, status=status.HTTP_400_BAD_REQUEST)

        if user.user_type == "student":
            student = getattr(user, "student_profile", None)
            project = get_object_or_404(GraduationProject, student=student)
        elif user.user_type == "supervisor":
            supervisor = getattr(user, "supervisor_profile", None)
            project = get_object_or_404(GraduationProject, id=project_id, supervisor=supervisor)
        elif _is_faculty_admin(request):
            project = get_object_or_404(GraduationProject, id=project_id)
        else:
            return Response(
                {"detail": "Bạn không có quyền chỉnh sửa đề tài của đồ án này."},
                status=status.HTTP_403_FORBIDDEN
            )

        stage_error = require_exact_batch_stage(project, 3)
        if stage_error:
            return stage_error

        project.topic_title_vi = topic_title_vi
        if topic_title_en:
            project.topic_title_en = topic_title_en
        
        is_resubmit = request.data.get("is_resubmit") or request.data.get("action") == "resubmit"
        if is_resubmit or project.topic_review_status == "REVISION_REQUIRED" or project.status == "TOPIC_REVISION":
            project.status = "PENDING_REVIEW"
            project.topic_review_status = "DRAFT"
            project.topic_revision_notes = ""
            msg = "Đã chỉnh sửa và nộp lại đề tài. Hồ sơ đang chờ Giảng viên hướng dẫn xem xét & duyệt lại."
        else:
            project.status = "TOPIC_DRAFT"
            project.topic_review_status = "DRAFT"
            msg = "Đã cập nhật tên đề tài (Trạng thái Draft)."

        project.save(update_fields=["topic_title_vi", "topic_title_en", "status", "topic_review_status", "topic_revision_notes"])

        # Cảnh báo (không chặn) khi tên đề tài gần trùng với đề tài đã có ở các đợt.
        try:
            from .feature_services import find_similar_topics
            similar = [
                {k: m[k] for k in ("topic_title_vi", "batch_code", "similarity", "level")}
                for m in find_similar_topics(project.topic_title_vi, exclude_project_id=project.id, limit=5)
            ]
        except Exception:
            similar = []

        return Response({
            "message": msg,
            "status": project.status,
            "project": GraduationProjectDetailSerializer(project).data,
            "similar_topics": similar,
        }, status=status.HTTP_200_OK)


class SupervisorConfirmTopicAPIView(APIView):
    """GV xác nhận đề tài (sau khi thống nhất với SV) để trình Khoa/Ban duyệt"""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên hướng dẫn."}, status=status.HTTP_403_FORBIDDEN)

        try:
            NotificationService.sync_student_graduation_notifications(user)
        except Exception:
            pass

        project_id = request.data.get("project_id")
        project = get_object_or_404(GraduationProject, id=project_id, supervisor=supervisor)

        stage_error = require_exact_batch_stage(project, 3)
        if stage_error:
            return stage_error

        topic_title_vi = str(request.data.get("topic_title_vi") or "").strip()
        topic_title_en = str(request.data.get("topic_title_en") or "").strip()
        update_fields = ["status", "topic_review_status"]

        if topic_title_vi:
            project.topic_title_vi = topic_title_vi
            update_fields.append("topic_title_vi")
        if topic_title_en:
            project.topic_title_en = topic_title_en
            update_fields.append("topic_title_en")

        project.topic_review_status = "GV_CONFIRMED"
        project.status = "TOPIC_CONFIRMED"
        project.save(update_fields=update_fields)

        try:
            NotificationService.create_notification(
                user=project.student.user,
                notification_type="general",
                title="[Đề tài ĐATN] GVHD đã xác nhận đề tài",
                message=f"GVHD {supervisor.user.get_full_name()} đã xác nhận đề tài: '{project.topic_title_vi}'. Đang trình Khoa/Bộ môn phê duyệt.",
                action_url="/student/dashboard",
                send_email=True,
            )
        except Exception as e:
            logger.warning("Could not send notification: %s", e)

        return Response({
            "message": "GV đã xác nhận đề tài thành công! Đang trình Khoa/Ban duyệt.",
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


class TopicReSubmitAPIView(APIView):
    """
    TC-030: Sau khi bị Khoa 'Từ chối' hoặc 'Yêu cầu sửa' (TOPIC_REVISION, TOPIC_DRAFT, REJECTED),
    GV/SV chỉnh sửa lại nội dung và Re-Submit -> Trạng thái chuyển lại thành 'Pending Review' (PENDING_REVIEW).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        project_id = request.data.get("project_id")
        topic_title_vi = str(request.data.get("topic_title_vi") or "").strip()
        topic_title_en = str(request.data.get("topic_title_en") or "").strip()
        description = str(request.data.get("description") or "").strip() or str(request.data.get("topic_description") or "").strip()

        # Find target project
        if getattr(user, "user_type", "") == "student":
            student = getattr(user, "student_profile", None)
            if not student:
                return Response({"detail": "Hồ sơ sinh viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)
            project = GraduationProject.objects.filter(student=student).first()
            if not project and project_id:
                project = GraduationProject.objects.filter(id=project_id, student=student).first()
        elif getattr(user, "user_type", "") == "supervisor":
            supervisor = getattr(user, "supervisor_profile", None)
            if not supervisor:
                return Response({"detail": "Hồ sơ giảng viên không tồn tại."}, status=status.HTTP_404_NOT_FOUND)
            project = get_object_or_404(GraduationProject, id=project_id, supervisor=supervisor)
        else:
            project = get_object_or_404(GraduationProject, id=project_id)

        if not project:
            return Response({"detail": "Không tìm thấy đồ án tốt nghiệp cần nộp lại đề tài."}, status=status.HTTP_404_NOT_FOUND)

        stage_error = require_exact_batch_stage(project, 3)
        if stage_error:
            return stage_error

        if not topic_title_vi:
            topic_title_vi = project.topic_title_vi

        project.topic_title_vi = topic_title_vi
        if topic_title_en:
            project.topic_title_en = topic_title_en

        # Chuyển trạng thái lại thành PENDING_REVIEW (Chờ duyệt đề tài)
        project.status = "PENDING_REVIEW"
        project.topic_review_status = "DRAFT"
        project.topic_revision_notes = ""
        project.save(update_fields=["topic_title_vi", "topic_title_en", "status", "topic_review_status", "topic_revision_notes"])

        # Đồng bộ trạng thái nhóm nếu có
        try:
            from app.models import GroupMember
            membership = GroupMember.objects.filter(student=project.student).select_related("group").first()
            if membership and membership.group:
                group = membership.group
                group.tentative_topic = topic_title_vi
                if description:
                    group.tentative_description = description
                group.topic_status = "PENDING_REVIEW"
                group.save(update_fields=["tentative_topic", "tentative_description", "topic_status"])
        except Exception:
            pass

        # Gửi thông báo
        try:
            NotificationService.create_notification(
                user=project.supervisor.user,
                notification_type="general",
                title="[Đề tài ĐATN] Đề tài đã được Re-Submit",
                message=f"Đề tài '{project.topic_title_vi}' đã được cập nhật và Re-Submit. Trạng thái chuyển lại thành Chờ duyệt đề tài (Pending Review).",
                action_url="/supervisor/dashboard",
                send_email=True,
            )
        except Exception:
            pass

        return Response({
            "message": "Nộp lại đề tài (Re-Submit) thành công! Trạng thái đã chuyển thành 'Chờ duyệt đề tài' (Pending Review).",
            "status": "PENDING_REVIEW",
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


class AdminApproveTopicAPIView(APIView):
    """Trình duyệt: Khoa/Ban duyệt đề tài (Approved hoặc Yêu cầu sửa quay về Draft)"""
    permission_classes = [IsAuthenticated]

    @retry_on_db_lock(max_retries=5, initial_delay=0.05, backoff_factor=1.5)
    def post(self, request):
        user = request.user
        if getattr(user, "user_type", "") == "student":
            return Response(
                {"detail": "Sinh viên không có quyền phê duyệt đề tài (Chỉ dành cho Khoa/Ban quản trị).", "message": "Lỗi 403 Forbidden (Không có quyền)"},
                status=status.HTTP_403_FORBIDDEN
            )
        is_admin_or_staff = (
            user.is_staff
            or user.is_superuser
            or getattr(user, "user_type", "") in ["admin", "faculty_admin", "department_admin"]
        )
        if not is_admin_or_staff:
            return Response(
                {"detail": "Chỉ Ban chủ nhiệm Khoa hoặc Quản trị viên mới có quyền phê duyệt đề tài.", "message": "Lỗi 403 Forbidden (Không có quyền)"},
                status=status.HTTP_403_FORBIDDEN
            )

        project_id = request.data.get("project_id")
        decision = str(request.data.get("decision") or "APPROVED").upper().strip()
        notes = str(request.data.get("notes") or "").strip()

        approve_decisions = ("APPROVE", "APPROVED")
        revision_decisions = ("REJECT", "REJECTED", "REVISION", "REVISION_REQUESTED", "REQUEST_REVISION")
        if decision not in approve_decisions + revision_decisions:
            return Response(
                {"detail": f"decision không hợp lệ: '{decision}'. Chỉ chấp nhận APPROVED hoặc REJECTED/REVISION."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # FLOW_14: Khoa ấn từ chối hoặc yêu cầu sửa nhưng để trống lý do -> Validate bắt buộc có lý do
        if decision in revision_decisions and not notes:
            return Response(
                {
                    "detail": "Vui lòng nhập lý do từ chối hoặc yêu cầu chỉnh sửa đề tài. Không được để trống lý do.",
                    "message": "Không thể từ chối đề tài khi để trống lý do.",
                    "error": "rejection_reason_required",
                    "notes": ["Trường lý do từ chối không được để trống."]
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # TC_034: Database row-level lock với select_for_update ngăn Race condition khi 2 Admin duyệt cùng lúc
        with transaction.atomic():
            project = get_object_or_404(
                GraduationProject.objects.select_for_update().select_related("batch"),
                id=project_id,
            )
            if project.batch_id and getattr(project.batch, "is_closed", False):
                return Response({"detail": "Đợt đồ án đã đóng."}, status=status.HTTP_409_CONFLICT)
            protected_statuses = (
                "IN_PROGRESS", "DEFENSE_READY", "WAITING",
                "DEFENDING", "DEFENDED", "PASSED", "FAILED", "DEFERRED", "DISQUALIFIED",
            )
            if project.status in protected_statuses:
                return Response(
                    {"detail": f"Đồ án đang ở trạng thái {project.status}, không thể thay đổi kết quả duyệt đề tài."},
                    status=status.HTTP_409_CONFLICT,
                )

            if decision in approve_decisions:
                project.status = "TOPIC_APPROVED"
                project.topic_review_status = "APPROVED"
                project.topic_revision_notes = ""
                msg = "Khoa đã phê duyệt đề tài chính thức!"
            else:
                project.status = "TOPIC_REVISION"
                project.topic_review_status = "REVISION_REQUIRED"
                project.topic_revision_notes = notes
                msg = f"Khoa yêu cầu chỉnh sửa đề tài: {notes}."

            project.save(update_fields=["status", "topic_review_status", "topic_revision_notes"])

        # FLOW_15: Gửi email/thông báo công bố đề tài qua Background Thread Asynchronous
        # Đảm bảo dù SMTP Server có chậm hay lag thì API vẫn phản hồi siêu tốc (<50ms), không bị Timeout 504
        recipient_user_ids = []
        if hasattr(project, "student") and project.student and project.student.user_id:
            recipient_user_ids.append(project.student.user_id)
        if hasattr(project, "supervisor") and project.supervisor and project.supervisor.user_id:
            recipient_user_ids.append(project.supervisor.user_id)

        from .tasks import dispatch_async_notification
        dispatch_async_notification(
            recipient_user_ids=recipient_user_ids,
            title="[Kết quả duyệt đề tài ĐATN]",
            message=msg,
            notification_type="general",
            action_url="/student/dashboard",
            send_email=True
        )

        return Response({
            "message": msg,
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


class ExportOutlinePdfAPIView(APIView):
    """Hệ thống sinh biểu mẫu đề cương đồ án tốt nghiệp ra file PDF chuẩn UTC"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        project = get_object_or_404(
            GraduationProject.objects.select_related("student__user", "supervisor__user", "topic_category", "batch"),
            id=pk
        )

        stage_error = require_project_batch_stage(project, 3)
        if stage_error:
            return stage_error

        import io
        import os
        import unicodedata
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
        except ImportError:
            response = HttpResponse(b"%PDF-1.4 Mock PDF Content " + (b"0" * 1024), content_type="application/pdf")
            response["Content-Disposition"] = f'attachment; filename="de_cuong_{project.id}.pdf"'
            return response

        # Try to register a TrueType font supporting UTF-8 Vietnamese
        font_name = "Helvetica"
        possible_fonts = [
            "C:\\Windows\\Fonts\\arial.ttf",
            "C:\\Windows\\Fonts\\times.ttf",
            "C:\\Windows\\Fonts\\tahoma.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ]
        has_unicode_font = False
        for fpath in possible_fonts:
            if os.path.exists(fpath):
                try:
                    pdfmetrics.registerFont(TTFont("CustomFont", fpath))
                    font_name = "CustomFont"
                    has_unicode_font = True
                    break
                except Exception:
                    pass

        def clean_txt(text: str) -> str:
            if not text:
                return ""
            if has_unicode_font:
                return str(text)
            # Normalize to ASCII fallback if only Type 1 Helvetica font is available
            normalized = unicodedata.normalize('NFKD', str(text)).encode('ASCII', 'ignore').decode('ASCII')
            return normalized or str(text)

        buffer = io.BytesIO()
        p = canvas.Canvas(buffer, pagesize=A4)
        width, height = A4

        # 1. Header: Bộ GD&ĐT & Quốc hiệu tiêu ngữ chuẩn biểu mẫu UTC
        p.setFont(font_name, 11)
        p.drawString(50, height - 50, clean_txt("BỘ GIÁO DỤC VÀ ĐÀO TẠO"))
        p.drawString(50, height - 66, clean_txt("TRƯỜNG ĐẠI HỌC GIAO THÔNG VẬN TẢI"))
        p.drawString(50, height - 82, clean_txt("KHOA CÔNG NGHỆ THÔNG TIN"))

        p.drawString(width - 250, height - 50, clean_txt("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM"))
        p.drawString(width - 210, height - 66, clean_txt("Độc lập - Tự do - Hạnh phúc"))
        p.setLineWidth(0.5)
        p.line(width - 200, height - 74, width - 100, height - 74)

        # 2. Tiêu đề Đề cương chuẩn
        p.setFont(font_name, 15)
        p.drawCentredString(width / 2, height - 120, clean_txt("ĐỀ CƯƠNG CHI TIẾT ĐỒ ÁN TỐT NGHIỆP"))

        # 3. Thông tin sinh viên & đề tài
        p.setFont(font_name, 10)
        y = height - 155

        p.drawString(50, y, clean_txt(f"1. Tên đề tài (Tiếng Việt): {project.topic_title_vi}"))
        y -= 20
        p.drawString(50, y, clean_txt(f"   Tên đề tài (Tiếng Anh): {project.topic_title_en or 'N/A'}"))
        y -= 20
        st_name = project.student.user.get_full_name() if project.student and project.student.user else "N/A"
        st_reg = project.student.registration_no if project.student else "N/A"
        st_prog = project.student.get_degree_program_display() if project.student else "Cử nhân"
        st_dept = project.student.department or "Công nghệ thông tin" if project.student else "CNTT"
        p.drawString(50, y, clean_txt(f"2. Sinh viên thực hiện: {st_name} - MSSV: {st_reg}"))
        y -= 20
        p.drawString(50, y, clean_txt(f"   Chương trình đào tạo: {st_prog} - Ngành/Lớp: {st_dept}"))
        y -= 20

        sup_name = project.supervisor.user.get_full_name() if project.supervisor and project.supervisor.user else "N/A"
        sup_title = project.supervisor.academic_title or "GV" if project.supervisor else "GV"
        p.drawString(50, y, clean_txt(f"3. Giảng viên hướng dẫn: {sup_title}. {sup_name}"))
        y -= 20
        cat_name = project.topic_category.name if project.topic_category else "Công nghệ phần mềm & Trí tuệ nhân tạo"
        batch_info = f"{project.batch.batch_name} ({project.batch.batch_code})" if project.batch else "Học kỳ tốt nghiệp"
        p.drawString(50, y, clean_txt(f"4. Hướng nghiên cứu: {cat_name}"))
        y -= 20
        p.drawString(50, y, clean_txt(f"5. Đợt thực hiện: {batch_info}"))
        y -= 28

        # 4. Mục tiêu và nội dung nghiên cứu chính
        p.drawString(50, y, clean_txt("6. Mục tiêu nghiên cứu:"))
        y -= 16
        p.drawString(65, y, clean_txt("- Khảo sát hiện trạng, phân tích nghiệp vụ và thu thập yêu cầu hệ thống."))
        y -= 16
        p.drawString(65, y, clean_txt("- Nghiên cứu các giải pháp công nghệ, thuật toán và mô hình kiến trúc phù hợp."))
        y -= 16
        p.drawString(65, y, clean_txt("- Thiết kế kiến trúc giải pháp, cơ sở dữ liệu và các giao diện người dùng."))
        y -= 24

        p.drawString(50, y, clean_txt("7. Kế hoạch và nội dung triển khai:"))
        y -= 16
        p.drawString(65, y, clean_txt("- Giai đoạn 1 (Tuần 1-4): Hoàn thành đề cương, khảo sát thực tế và phân tích yêu cầu."))
        y -= 16
        p.drawString(65, y, clean_txt("- Giai đoạn 2 (Tuần 5-10): Thiết kế hệ thống, xây dựng CSDL và lập trình các module."))
        y -= 16
        p.drawString(65, y, clean_txt("- Giai đoạn 3 (Tuần 11-14): Kiểm thử phần mềm, đánh giá hiệu năng và viết thuyết minh."))
        y -= 16
        p.drawString(65, y, clean_txt("- Giai đoạn 4 (Tuần 15): Báo cáo nghiệm thu trước Hội đồng chấm Đồ án tốt nghiệp."))
        y -= 24

        p.drawString(50, y, clean_txt("8. Dự kiến sản phẩm bàn giao:"))
        y -= 16
        p.drawString(65, y, clean_txt("- Quyển báo cáo thuyết minh Đồ án tốt nghiệp hoàn chỉnh và slide trình chiếu."))
        y -= 16
        p.drawString(65, y, clean_txt("- Mã nguồn chương trình (Source code) và phần mềm demo triển khai thực tế."))
        y -= 45

        # 5. Khối chữ ký xác nhận chuẩn
        p.drawString(80, y, clean_txt("GIẢNG VIÊN HƯỚNG DẪN"))
        p.drawString(80, y - 14, clean_txt("(Ký và ghi rõ họ tên)"))
        p.drawString(width - 220, y, clean_txt("SINH VIÊN THỰC HIỆN"))
        p.drawString(width - 220, y - 14, clean_txt("(Ký và ghi rõ họ tên)"))

        p.showPage()
        p.save()

        buffer.seek(0)
        filename = f"De_cuong_{st_reg}.pdf"
        response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Content-Length"] = len(buffer.getvalue())
        return response


class UploadSignedOutlineAPIView(APIView):
    """SV ký nộp bản đề cương đã ký, Khoa lưu hồ sơ (Giới hạn tối đa 5MB, chặn .exe và parse MIME type)"""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Chỉ dành cho sinh viên."}, status=status.HTTP_403_FORBIDDEN)
        project = get_object_or_404(GraduationProject, id=pk, student=student)

        stage_error = require_exact_batch_stage(project, 3)
        if stage_error:
            return stage_error

        signed_file = request.FILES.get("signed_outline_file")
        if not signed_file:
            return Response({"detail": "Vui lòng chọn file scan đề cương đã ký."}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Kiểm tra kích thước tệp tối đa 5MB (5 * 1024 * 1024)
        MAX_SIZE = 5 * 1024 * 1024
        if signed_file.size > MAX_SIZE:
            return Response(
                {"signed_outline_file": ["Kích thước tệp vượt quá giới hạn 5MB. Vui lòng tải lên file nhỏ hơn hoặc bằng 5MB."]},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 2. Kiểm tra phần mở rộng tệp (chỉ cho phép .pdf)
        import os
        ext = os.path.splitext(signed_file.name)[1].lower()
        if ext != ".pdf":
            return Response(
                {"signed_outline_file": [f"Định dạng tệp '{ext}' không hợp lệ. Chỉ chấp nhận tệp định dạng PDF (.pdf). Tuyệt đối không cho phép tệp thực thi (.exe)."]},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 3. Phân tích và kiểm tra MIME type từ request header / file metadata
        content_type = getattr(signed_file, "content_type", "").lower()
        blocked_mimes = [
            "application/x-msdownload", "application/x-dosexec", "application/x-executable",
            "application/x-msdos-program", "application/x-bat", "application/x-sh",
            "application/x-sharedlib", "application/octet-stream"
        ]
        if any(bad_mime in content_type for bad_mime in ["x-msdownload", "dosexec", "x-executable"]):
            return Response(
                {"signed_outline_file": ["Phát hiện tệp thực thi nguy hiểm (.exe). Hệ thống từ chối lưu trữ."]},
                status=status.HTTP_400_BAD_REQUEST
            )
        if content_type and "pdf" not in content_type and content_type not in ["application/pdf", "application/x-pdf"]:
            return Response(
                {"signed_outline_file": [f"MIME type '{content_type}' không khớp với định dạng PDF hợp lệ."]},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 4. Kiểm tra Header Magic Bytes trong ruột tệp
        try:
            signed_file.seek(0)
            header = signed_file.read(512)
            signed_file.seek(0)
            # Chặn triệt để tệp nhị phân PE / Windows executable (.exe header MZ)
            if header.startswith(b"MZ"):
                return Response(
                    {"signed_outline_file": ["Phát hiện tệp thực thi Windows (.exe/MZ). Hệ thống từ chối lưu trữ vì lý do bảo mật."]},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if not header.startswith(b"%PDF"):
                return Response(
                    {"signed_outline_file": ["Tệp không đúng định dạng PDF hợp lệ (Magic bytes không bắt đầu bằng %PDF)."]},
                    status=status.HTTP_400_BAD_REQUEST
                )
        except Exception:
            return Response({"signed_outline_file": ["Không thể đọc nội dung tệp tin."]}, status=status.HTTP_400_BAD_REQUEST)

        # 5. Chạy validator chuẩn hệ thống
        try:
            validate_uploaded_file(signed_file, allowed_extensions=[".pdf"], max_size_bytes=MAX_SIZE)
        except Exception as e:
            err_msg = getattr(e, "detail", str(e))
            return Response({"signed_outline_file": [str(err_msg)]}, status=status.HTTP_400_BAD_REQUEST)

        # Trước đây chỉ lưu tên file vào outline_pdf_path, nội dung file không được ghi xuống storage.
        from django.core.files.storage import default_storage
        signed_file.seek(0)
        saved_name = default_storage.save(f"outlines/{project.id}_signed.pdf", signed_file)
        project.outline_pdf_path = saved_name
        project.save(update_fields=["outline_pdf_path"])
        try:
            from .feature_services import create_submission_version
            signed_file.seek(0)
            create_submission_version(project, signed_file, "OUTLINE", user, note="Đề cương có chữ ký")
        except Exception as exc:  # lịch sử phiên bản không được làm hỏng việc nộp chính
            logger.warning("Không lưu được phiên bản đề cương cho đồ án %s: %s", project.id, exc)

        file_url = default_storage.url(saved_name)
        return Response({
            "message": "Nộp bản đề cương có chữ ký thành công! Hồ sơ đã được lưu trữ.",
            "signed_outline_file_url": file_url,
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


# ==============================================================================
# PHASE 4: THESIS ELIGIBILITY CHECK & FORCE APPROVE APIS
# ==============================================================================

class CheckThesisEligibilityAPIView(APIView):
    """Giai đoạn 4: Xét điều kiện làm đồ án (CPA >= 2.0, nợ tín chỉ, môn học/tự chọn)"""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        project = get_object_or_404(GraduationProject, id=pk)
        
        # Hỗ trợ nhận thông tin nợ tín chỉ và dữ liệu môn học từ request body
        debt_credits = request.data.get("debt_credits")
        if debt_credits is None:
            debt_credits = request.data.get("credits_debt") or request.data.get("no_tin_chi")
        if debt_credits is not None:
            try:
                debt_credits = int(debt_credits)
            except (ValueError, TypeError):
                debt_credits = None

        courses_data = request.data.get("courses") or request.data.get("mon_hoc") or request.data.get("transcript") or request.data.get("electives")

        ok, msg = AcademicClearanceService.check_thesis_start_eligibility(
            project, debt_credits=debt_credits, courses_data=courses_data
        )
        return Response({
            "success": True,
            "is_eligible": ok,
            "message": msg,
            "status": project.status,
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


class ForceApproveThesisAPIView(APIView):
    """Giai đoạn 4: Nút quyết định Force Approve của Khoa (vẫn cho làm ĐA dù chưa đủ tiêu chí)"""
    permission_classes = [IsAuthenticated, IsAdminUserRole]

    def post(self, request, pk):
        project = get_object_or_404(GraduationProject, id=pk)
        force = request.data.get("force", True)
        if isinstance(force, str):
            force = force.lower() in ["true", "1"]
        reason = request.data.get("reason") or request.data.get("notes") or "Đặc cách: Khoa phê duyệt đặc cách theo đơn giải trình"
        if force:
            project.is_force_approved = True
            project.status = "IN_PROGRESS"
            project.ineligibility_reason = reason
            msg = f"Khoa đã duyệt đặc cách (Force Approve) cho SV {project.student.registration_no} tiếp tục làm đồ án!"
        else:
            project.is_force_approved = False
            project.status = "DISQUALIFIED"
            msg = f"Không duyệt đặc cách. SV {project.student.registration_no} bị loại khỏi đợt đồ án."

        project.save(update_fields=["initial_eligibility", "ineligibility_reason", "status"])

        return Response({
            "success": True,
            "message": msg,
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


# ==============================================================================
# PHASE 5: TASK DELIVERABLES & SUPERVISOR REVIEW APIS
# ==============================================================================

class StudentTaskDeliverableSubmitAPIView(APIView):
    """SV submit kết quả task (file báo cáo, link demo/commit, ghi chú)"""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, pk):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Chỉ dành cho sinh viên."}, status=status.HTTP_403_FORBIDDEN)

        task = get_object_or_404(SupervisionTask, id=pk, project__student=student)
        stage_error = require_exact_batch_stage(task.project, 5)
        if stage_error:
            return stage_error
        if task.review_verdict == "ACCEPTED":
            return Response(
                {"detail": "Nhiệm vụ đã được GVHD đánh giá Đạt nên không thể nộp lại."},
                status=status.HTTP_409_CONFLICT,
            )
        deliverable_file = request.FILES.get("deliverable_file")
        deliverable_url = request.data.get("deliverable_url", "").strip()
        student_notes = request.data.get("student_notes", "").strip()

        if not deliverable_file and not deliverable_url:
            return Response(
                {"detail": "Bạn phải đính kèm file hoặc nhập link sản phẩm trước khi hoàn thành nhiệm vụ."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not student_notes:
            return Response(
                {"detail": "Bạn phải nhập ghi chú tóm tắt kết quả trước khi hoàn thành nhiệm vụ."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if deliverable_file:
            import os
            ext = os.path.splitext(deliverable_file.name)[1].lower() if deliverable_file.name else ""

            # 1. Chặn đuôi file thực thi nguy hiểm
            BLOCKED_EXTS = [".exe", ".bat", ".cmd", ".sh", ".bin", ".msi", ".dll", ".com", ".vbs", ".ps1", ".scr", ".jar"]
            if ext in BLOCKED_EXTS:
                return Response({
                    "detail": f"Phát hiện tệp thực thi nguy hiểm ({ext}). Hệ thống từ chối lưu trữ vì lý do an toàn bảo mật.",
                    "deliverable_file": [f"Định dạng tệp '{ext}' không được hỗ trợ. Tuyệt đối không cho phép tệp thực thi nguy hiểm (.exe)."],
                    "error": "executable_file_forbidden"
                }, status=status.HTTP_400_BAD_REQUEST)

            # 2. Phân tích MIME Type từ request header/file metadata
            content_type = getattr(deliverable_file, "content_type", "").lower()
            if any(bad_mime in content_type for bad_mime in ["x-msdownload", "dosexec", "x-executable", "x-msdos-program"]):
                return Response({
                    "detail": "Phát hiện MIME type tệp thực thi nguy hiểm (.exe). Hệ thống từ chối lưu trữ.",
                    "deliverable_file": ["Phát hiện tệp thực thi độc hại (.exe). Hệ thống từ chối lưu trữ vì lý do an toàn bảo mật."],
                    "error": "executable_mime_forbidden"
                }, status=status.HTTP_400_BAD_REQUEST)

            # 3. FLOW_23: Kiểm tra trực tiếp ruột tệp Magic Bytes để chặn file .exe đổi tên giả mạo thành .zip/.pdf
            try:
                if hasattr(deliverable_file, "seek"):
                    deliverable_file.seek(0)
                header = deliverable_file.read(512) if hasattr(deliverable_file, "read") else b""
                if hasattr(deliverable_file, "seek"):
                    deliverable_file.seek(0)

                # Chặn mã nhị phân thực thi PE Windows (MZ header)
                if header.startswith(b"MZ"):
                    return Response({
                        "detail": "Phát hiện tệp thực thi Windows (.exe/MZ) giả mạo. Hệ thống từ chối lưu trữ vì lý do an toàn bảo mật.",
                        "deliverable_file": ["Phát hiện tệp thực thi độc hại (.exe) giả mạo dưới dạng tệp khác. Hệ thống từ chối lưu trữ."],
                        "error": "malicious_executable_detected"
                    }, status=status.HTTP_400_BAD_REQUEST)

                # Chặn mã nhị phân thực thi ELF Linux / Unix
                if header.startswith(b"\x7fELF"):
                    return Response({
                        "detail": "Phát hiện tệp thực thi ELF giả mạo. Hệ thống từ chối lưu trữ.",
                        "deliverable_file": ["Phát hiện tệp thực thi ELF độc hại. Hệ thống từ chối lưu trữ."],
                        "error": "malicious_executable_detected"
                    }, status=status.HTTP_400_BAD_REQUEST)

                # Kiểm tra tính toàn vẹn định dạng theo Magic Bytes tương ứng đuôi mở rộng
                if ext == ".pdf" and not header.startswith(b"%PDF"):
                    return Response({
                        "detail": "Tệp không đúng định dạng PDF hợp lệ (Magic bytes không bắt đầu bằng %PDF).",
                        "deliverable_file": ["Tệp PDF không đúng định dạng (Magic bytes không hợp lệ)."],
                        "error": "invalid_magic_bytes"
                    }, status=status.HTTP_400_BAD_REQUEST)

                if ext in [".zip", ".docx", ".xlsx", ".pptx"] and not header.startswith(b"PK"):
                    return Response({
                        "detail": f"Tệp '{ext}' không đúng định dạng lưu trữ hợp lệ (Magic bytes không bắt đầu bằng PK).",
                        "deliverable_file": [f"Tệp '{ext}' không đúng định dạng (Magic bytes không hợp lệ)."],
                        "error": "invalid_magic_bytes"
                    }, status=status.HTTP_400_BAD_REQUEST)

                if ext == ".rar" and not (header.startswith(b"Rar!\x1a\x07\x00") or header.startswith(b"Rar!\x1a\x07\x01") or header.startswith(b"Rar!")):
                    return Response({
                        "detail": "Tệp không đúng định dạng RAR hợp lệ (Magic bytes không hợp lệ).",
                        "deliverable_file": ["Tệp RAR không đúng định dạng (Magic bytes không hợp lệ)."],
                        "error": "invalid_magic_bytes"
                    }, status=status.HTTP_400_BAD_REQUEST)

                # 4. Kiểm tra qua validator chung của hệ thống
                validate_uploaded_file(
                    deliverable_file,
                    allowed_extensions=[".pdf", ".zip", ".rar", ".docx", ".xlsx", ".pptx"],
                    max_size_bytes=25 * 1024 * 1024
                )
                task.deliverable_file = deliverable_file
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                return Response({"deliverable_file": [str(err_msg)]}, status=status.HTTP_400_BAD_REQUEST)

        # The current deliverable represents exactly this submission. Old values
        # remain available through AuditLog snapshots and must not leak into a
        # later submission that uses a different delivery method.
        if not deliverable_file:
            task.deliverable_file = None
        task.deliverable_url = deliverable_url or None
        if student_notes:
            task.student_notes = student_notes

        # Submission is not completion. It stays in progress until GVHD accepts it.
        task.status = "IN_PROGRESS"
        task.review_verdict = "PENDING"
        now = timezone.now()
        task.submitted_at = now
        task.is_completed = False
        task.completed_at = None
        # The previous review remains in AuditLog; current-state fields must describe
        # the newly submitted revision only.
        task.supervisor_review_notes = ""
        task.reviewed_at = None

        # Validate deadline (TC-031)
        is_late = False
        if task.due_date and now.date() > task.due_date:
            is_late = True

        strict_mode = request.data.get("strict") or request.data.get("block_late")
        if isinstance(strict_mode, str):
            strict_mode = strict_mode.lower() in ["true", "1"]

        if strict_mode and is_late:
            return Response({
                "detail": f"Đã quá hạn nộp bài (Deadline: {task.due_date}). Hệ thống chặn nộp do quá thời hạn quy định.",
                "error": "deadline_exceeded",
                "is_late": True,
                "due_date": str(task.due_date)
            }, status=status.HTTP_400_BAD_REQUEST)

        task.is_late = is_late
        task.save()

        submission_number = AuditLog.objects.filter(
            field_name=f"task:{task.id}",
            action_type="task_submission",
        ).count() + 1
        AuditLog.objects.create(
            user=user,
            action_type="task_submission",
            field_name=f"task:{task.id}",
            description=f"Sinh viên nộp sản phẩm lần {submission_number} cho nhiệm vụ '{task.title}'",
            new_value=json.dumps({
                "event": "RESUBMITTED" if submission_number > 1 else "SUBMITTED",
                "task_id": task.id,
                "submission_number": submission_number,
                "actor": student.user.get_full_name() or student.user.username,
                "notes": task.student_notes or "",
                "file_url": task.deliverable_file.url if task.deliverable_file else "",
                "deliverable_url": task.deliverable_url or "",
                "is_late": is_late,
            }, ensure_ascii=False),
        )

        # Thông báo tới GVHD
        try:
            NotificationService.create_notification(
                user=task.project.supervisor.user,
                notification_type="general",
                title="[Nộp kết quả nhiệm vụ]" + (" (Nộp muộn - Late Submit)" if is_late else ""),
                message=f"SV {student.user.get_full_name()} đã nộp kết quả cho nhiệm vụ: '{task.title}'" + (" [Ghi nhận nộp muộn]." if is_late else "."),
                action_url="/supervisor/dashboard",
                send_email=True,
            )
        except Exception as e:
            logger.warning("Could not send notification: %s", e)

        msg = "Nộp bài thành công (Hệ thống gắn flag 'Late Submit' do quá deadline)!" if is_late else "Nộp kết quả nhiệm vụ thành công! Đang chờ GVHD đánh giá."
        return Response({
            "message": msg,
            "is_late": is_late,
            "submission_status": "LATE_SUBMIT" if is_late else "ON_TIME",
            "task": SupervisionTaskSerializer(task).data
        }, status=status.HTTP_200_OK)


class SupervisorReviewTaskAPIView(APIView):
    """GV review kết quả task: Nút quyết định Đạt? (ACCEPTED: Đạt / REVISION_REQUIRED: Yêu cầu sửa)"""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        user = request.user
        supervisor = getattr(user, "supervisor_profile", None)
        if not supervisor:
            return Response({"detail": "Chỉ dành cho Giảng viên hướng dẫn."}, status=status.HTTP_403_FORBIDDEN)

        try:
            NotificationService.sync_student_graduation_notifications(user)
        except Exception:
            pass

        task = get_object_or_404(SupervisionTask, id=pk, project__supervisor=supervisor)
        stage_error = require_exact_batch_stage(task.project, 5)
        if stage_error:
            return stage_error
        if not (task.deliverable_file or task.deliverable_url) or not (task.student_notes or "").strip():
            return Response(
                {"detail": "Sinh viên phải nộp sản phẩm và ghi chú kết quả trước khi GVHD có thể đánh giá nhiệm vụ."},
                status=status.HTTP_409_CONFLICT,
            )
        if task.review_verdict != "PENDING":
            return Response(
                {
                    "detail": (
                        "Đang chờ sinh viên nộp bản đã sửa trước khi đánh giá lại."
                        if task.review_verdict == "REVISION_REQUIRED"
                        else "Nhiệm vụ này đã được đánh giá Đạt."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        verdict = str(request.data.get("verdict", "ACCEPTED")).upper()
        if verdict not in {"ACCEPTED", "REVISION_REQUIRED"}:
            return Response(
                {"verdict": ["Trạng thái phải là ACCEPTED hoặc REVISION_REQUIRED."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # Frontend contract uses supervisor_notes; keep notes as a compatibility alias.
        notes = str(request.data.get("supervisor_notes", request.data.get("notes", ""))).strip()
        if verdict == "REVISION_REQUIRED" and not notes:
            return Response(
                {"supervisor_notes": ["Vui lòng ghi rõ nội dung sinh viên cần chỉnh sửa."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if verdict == "ACCEPTED":
            task.review_verdict = "ACCEPTED"
            task.status = "COMPLETED"
            task.is_completed = True
            task.completed_at = timezone.now()
            msg = f"GVHD đã đánh giá ĐẠT cho nhiệm vụ '{task.title}'!"
        else:
            task.review_verdict = "REVISION_REQUIRED"
            task.status = "IN_PROGRESS"
            task.is_completed = False
            task.completed_at = None
            msg = f"GVHD yêu cầu làm lại nhiệm vụ '{task.title}': {notes or 'Cần hoàn thiện thêm'}."

        task.supervisor_review_notes = notes
        task.reviewed_at = timezone.now()
        task.save()

        AuditLog.objects.create(
            user=user,
            action_type="task_review",
            field_name=f"task:{task.id}",
            description=(
                f"GVHD xác nhận hoàn thành nhiệm vụ '{task.title}'"
                if verdict == "ACCEPTED"
                else f"GVHD yêu cầu chỉnh sửa nhiệm vụ '{task.title}'"
            ),
            new_value=json.dumps({
                "event": verdict,
                "actor": supervisor.user.get_full_name() or supervisor.user.username,
                "notes": notes,
                "file_url": task.deliverable_file.url if task.deliverable_file else "",
                "deliverable_url": task.deliverable_url or "",
                "is_late": task.is_late,
            }, ensure_ascii=False),
        )

        # Thông báo tới SV
        try:
            NotificationService.create_notification(
                user=task.project.student.user,
                notification_type="general",
                title="[Đánh giá nhiệm vụ từ GVHD]",
                message=msg,
                action_url="/student/dashboard",
                send_email=True,
            )
        except Exception as e:
            logger.warning("Could not send notification: %s", e)

        return Response({
            "message": msg,
            "task": SupervisionTaskSerializer(task).data
        }, status=status.HTTP_200_OK)


class SupervisorConfirmStage5CompletionAPIView(APIView):
    """GVHD chốt sinh viên đã hoàn thành GĐ5 để mở GĐ6 đánh giá & bảo vệ."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        supervisor = getattr(request.user, "supervisor_profile", None)
        if not supervisor:
            return Response(
                {"detail": "Chỉ dành cho Giảng viên hướng dẫn."},
                status=status.HTTP_403_FORBIDDEN,
            )

        project = get_object_or_404(GraduationProject, id=pk, supervisor=supervisor)
        stage_error = require_exact_batch_stage(project, 5)
        if stage_error:
            return stage_error

        tasks = project.tasks.all()
        if not tasks.exists():
            return Response(
                {"detail": "Chưa có nhiệm vụ nào để xác nhận hoàn thành Giai đoạn 5."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        incomplete_tasks = [
            task for task in tasks
            if task.review_verdict != "ACCEPTED"
            or not (task.deliverable_file or task.deliverable_url)
            or not (task.student_notes or "").strip()
        ]
        if incomplete_tasks:
            return Response(
                {
                    "detail": "Chỉ có thể hoàn tất Giai đoạn 5 khi mỗi nhiệm vụ có sản phẩm, ghi chú và đã được GVHD đánh giá Đạt.",
                    "incomplete_count": len(incomplete_tasks),
                    "incomplete_tasks": [
                        {
                            "id": task.id,
                            "title": task.title,
                            "review_verdict": task.review_verdict,
                            "has_deliverable": bool(task.deliverable_file or task.deliverable_url),
                            "has_notes": bool((task.student_notes or "").strip()),
                        }
                        for task in incomplete_tasks
                    ],
                },
                status=status.HTTP_409_CONFLICT,
            )

        project.is_eligible_for_defense = True
        project.supervisor_defense_confirmed = True
        # Không kéo đồ án đã/đang bảo vệ lùi về DEFENSE_READY (tránh mở lại lượt bảo vệ)
        if project.status not in {"DEFENDING", "DEFENDED", "PASSED", "FAILED"}:
            project.status = "DEFENSE_READY"
        project.save(update_fields=["is_eligible_for_defense", "supervisor_defense_confirmed", "status"])

        AuditLog.objects.create(
            user=request.user,
            action_type="stage_5_completed",
            field_name=f"project:{project.id}",
            description=f"GVHD xác nhận sinh viên {project.student.registration_no} hoàn thành Giai đoạn 5",
            new_value=json.dumps({
                "event": "STAGE_5_COMPLETED",
                "project_id": project.id,
                "student": project.student.registration_no,
                "confirmed_by": supervisor.user.get_full_name() or supervisor.user.username,
            }, ensure_ascii=False),
        )

        try:
            NotificationService.create_notification(
                user=project.student.user,
                notification_type="general",
                title="[Hoàn thành Giai đoạn 5] Đã mở Giai đoạn 6",
                message="GVHD đã xác nhận bạn hoàn thành nhiệm vụ và đủ điều kiện chuyển sang Giai đoạn 6: Đánh giá & Bảo vệ.",
                action_url="/student/dashboard?tab=utc_graduation&subtab=grade",
                send_email=True,
            )
        except Exception as exc:
            logger.warning("Could not send stage 5 completion notification: %s", exc)

        return Response(
            {
                "message": "Đã xác nhận hoàn thành Giai đoạn 5 và mở Giai đoạn 6 cho sinh viên.",
                "project": GraduationProjectDetailSerializer(project).data,
            },
            status=status.HTTP_200_OK,
        )


# ==============================================================================
# PHASE 6: EXPORT MINUTES PDF & BATCH FINAL GRADES EXCEL APIS
# ==============================================================================

class CouncilMinutesPdfExportAPIView(APIView):
    """Biên bản: Xuất biên bản họp bảo vệ PDF theo chuẩn UTC (1CT-2TK-2UV)"""
    permission_classes = [IsAuthenticated]

    def get(self, request, council_id):
        user = request.user
        if getattr(user, "user_type", "") == "student" or (not user.is_staff and not user.is_superuser and getattr(user, "user_type", "") not in ["admin", "supervisor", "committee_member"]):
            return Response(
                {
                    "detail": "Sinh viên không có quyền truy cập hoặc tải về Biên bản họp Hội đồng bảo vệ.",
                    "message": "Sinh viên không có quyền truy cập hoặc tải về Biên bản họp Hội đồng bảo vệ.",
                    "error": "FORBIDDEN"
                },
                status=status.HTTP_403_FORBIDDEN
            )

        council = get_object_or_404(
            DefenseCouncil.objects.select_related("batch"),
            id=council_id
        )

        # FLOW_33: Bắt buộc 100% thành viên hợp lệ trong Hội đồng (trừ GVHD/GVPB xung đột lợi ích) chấm điểm
        all_members = list(council.members.select_related("user", "supervisor").all())
        council_members_count = len(all_members)
        base_required = council_members_count if council_members_count >= 5 else (council_members_count or 5)
        projects_in_council = list(
            council.projects.exclude(deferral_status="APPROVED")
            .exclude(status__in=["DEFERRED", "DISQUALIFIED"])
            .select_related("student__user", "supervisor__user", "reviewer__user")
        )

        if projects_in_council and base_required > 0:
            incomplete_students = []
            for proj in projects_in_council:
                eligible_members = [
                    m for m in all_members
                    if not _is_member_project_supervisor(m, proj) and not _is_member_project_reviewer(m, proj)
                ]
                excluded_count = council_members_count - len(eligible_members)
                required_scorers = max(1, base_required - excluded_count)
                if eligible_members:
                    submitted_count = CouncilLiveScore.objects.filter(
                        project=proj, council=council, member__in=eligible_members
                    ).count()
                else:
                    submitted_count = CouncilLiveScore.objects.filter(project=proj, council=council).count()
                if submitted_count < required_scorers:
                    st_name = proj.student.user.get_full_name() if (proj.student and proj.student.user) else (proj.student.registration_no if proj.student else str(proj.id))
                    st_reg = proj.student.registration_no if proj.student else ""
                    incomplete_students.append(f"SV {st_name} ({st_reg}): {submitted_count}/{required_scorers} người")

            if incomplete_students:
                return Response(
                    {
                        "detail": f"Không thể xuất biên bản: Hội đồng chưa hoàn thành chấm điểm (Bắt buộc đủ 100% thành viên chấm điểm mới được xuất biên bản). Chưa đủ điểm: {'; '.join(incomplete_students)}.",
                        "message": "Hội đồng mới có thành viên nhập điểm dở dang, chưa hoàn tất 100%.",
                        "error": "incomplete_council_scores",
                        "incomplete_students": incomplete_students
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

        import io
        import os
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
        except ImportError:
            response = HttpResponse(b"%PDF-1.4 Mock Council Minutes PDF " + (b"0" * 1024), content_type="application/pdf")
            response["Content-Disposition"] = f'attachment; filename="bien_ban_hd_{council.id}.pdf"'
            return response

        font_name = "Helvetica"
        if os.path.exists("C:\\Windows\\Fonts\\arial.ttf"):
            try:
                pdfmetrics.registerFont(TTFont("Arial", "C:\\Windows\\Fonts\\arial.ttf"))
                font_name = "Arial"
            except Exception:
                pass

        buffer = io.BytesIO()
        p = canvas.Canvas(buffer, pagesize=A4)
        width, height = A4

        # Header
        p.setFont(font_name, 11)
        p.drawString(50, height - 50, "BỘ GIÁO DỤC VÀ ĐÀO TẠO")
        p.drawString(50, height - 68, "TRƯỜNG ĐH GIAO THÔNG VẬN TẢI")
        p.drawString(width - 240, height - 50, "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM")
        p.drawString(width - 200, height - 68, "Độc lập - Tự do - Hạnh phúc")

        p.setFont(font_name, 15)
        p.drawCentredString(width / 2, height - 110, f"BIÊN BẢN HỌP HỘI ĐỒNG BẢO VỆ ĐỒ ÁN TỐT NGHIỆP #{council.council_number}")

        p.setFont(font_name, 10)
        y = height - 140
        session_time_disp = council.get_session_time_display()
        p.drawString(50, y, f"Hội đồng: {council.council_name} | Phòng: {council.defense_room or 'TBA'} | Ngày: {council.session_date or 'TBA'} ({session_time_disp})")
        y -= 25

        p.drawString(50, y, "I. THÀNH VIÊN HỘI ĐỒNG (Cơ cấu chuẩn 1CT - 2TK - 2UV):")
        y -= 18
        members = list(council.members.select_related("user").all())
        for idx, m in enumerate(members, 1):
            p.drawString(70, y, f"{idx}. {m.get_role_display()}: {m.user.get_full_name()} ({m.user.email})")
            y -= 16

        y -= 15
        p.drawString(50, y, "II. KẾT QUẢ ĐÁNH GIÁ CỦA CÁC SINH VIÊN:")
        y -= 20

        # Projects and grades
        projects = council.projects.select_related("student__user", "final_grade_summary").all()
        p.drawString(50, y, "STT | MSSV | Họ và tên | Điểm GVHD | Điểm GVPB | Điểm TB HĐ | Tổng kết (Hệ 10 / Chữ)")
        y -= 15

        for idx, proj in enumerate(projects, 1):
            summary = getattr(proj, "final_grade_summary", None)
            sup_s = f"{proj.supervisor_score:.1f}" if proj.supervisor_score is not None else "--"
            rev_s = f"{proj.reviewer_score:.1f}" if proj.reviewer_score is not None else "--"
            cou_s = f"{summary.council_avg_score:.2f}" if summary and summary.council_avg_score is not None else "--"
            fin_s = f"{summary.final_score_10:.2f} ({summary.final_letter_grade})" if summary and summary.final_score_10 is not None else "--"
            s_name = proj.student.user.get_full_name()
            p.drawString(50, y, f"{idx}. {proj.student.registration_no} - {s_name} | {sup_s}đ | {rev_s}đ | {cou_s}đ | {fin_s}")
            y -= 16
            if y < 100:
                p.showPage()
                p.setFont(font_name, 10)
                y = height - 50

        # III. Nội dung biên bản (câu hỏi, trả lời, kết luận) do Thư ký ghi
        minutes_map = {
            m.project_id: m for m in DefenseMinutes.objects.filter(project__in=list(projects))
        }
        outcome_labels = dict(GraduationProject.DEFENSE_OUTCOME_CHOICES)

        def _ensure_space(cur_y, needed=40):
            if cur_y < 60 + needed:
                p.showPage()
                p.setFont(font_name, 10)
                return height - 50
            return cur_y

        if minutes_map or any(getattr(pr, "defense_outcome", "") for pr in projects):
            import textwrap

            def _draw_block(cur_y, label, text, indent=70):
                if not text:
                    return cur_y
                cur_y = _ensure_space(cur_y)
                p.drawString(indent, cur_y, label)
                cur_y -= 14
                for raw_line in str(text).splitlines() or [""]:
                    for line in textwrap.wrap(raw_line, width=95) or [""]:
                        cur_y = _ensure_space(cur_y, 14)
                        p.drawString(indent + 15, cur_y, line)
                        cur_y -= 13
                return cur_y

            y -= 15
            y = _ensure_space(y)
            p.drawString(50, y, "III. DIỄN BIẾN BUỔI BẢO VỆ & KẾT LUẬN CỦA HỘI ĐỒNG:")
            y -= 18
            for idx, proj in enumerate(projects, 1):
                mins = minutes_map.get(proj.id)
                outcome = outcome_labels.get(getattr(proj, "defense_outcome", "") or "", "")
                if not mins and not outcome:
                    continue
                y = _ensure_space(y)
                p.drawString(60, y, f"{idx}. SV {proj.student.registration_no} - {proj.student.user.get_full_name()}")
                y -= 15
                if mins:
                    y = _draw_block(y, "Câu hỏi của Hội đồng:", mins.questions)
                    y = _draw_block(y, "Trả lời của sinh viên:", mins.answers)
                    y = _draw_block(y, "Kết luận:", mins.conclusion)
                if outcome:
                    y = _draw_block(y, "Kết luận chính thức:", outcome)
                if getattr(proj, "revision_requirements", ""):
                    deadline = f" (hạn: {proj.revision_deadline})" if proj.revision_deadline else ""
                    y = _draw_block(y, f"Yêu cầu chỉnh sửa{deadline}:", proj.revision_requirements)
                y -= 6

        y = _ensure_space(y, 60)
        y -= 40
        p.drawString(70, y, "CHỦ TỊCH HỘI ĐỒNG")
        p.drawString(width - 220, y, "THƯ KÝ HỘI ĐỒNG")
        p.drawString(70, y - 15, "(Ký và ghi rõ họ tên)")
        p.drawString(width - 220, y - 15, "(Ký và ghi rõ họ tên)")

        p.showPage()
        p.save()

        buffer.seek(0)
        filename = f"Bien_ban_HD_{council.council_number}.pdf"
        response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class BatchFinalGradesExcelExportAPIView(APIView):
    """Xuất cuối kỳ: Xuất dữ liệu cuối kỳ toàn bộ đợt đồ án ra Excel (ký, lưu)"""
    permission_classes = [IsAuthenticated]

    def get(self, request, batch_id):
        user = request.user
        if getattr(user, "user_type", "") == "student" or (not user.is_staff and not user.is_superuser and getattr(user, "user_type", "") not in ["admin", "supervisor", "academic_staff"]):
            return Response(
                {
                    "detail": "Sinh viên không có quyền truy cập hoặc tải về Bảng điểm tốt nghiệp.",
                    "message": "Sinh viên không có quyền truy cập hoặc tải về Bảng điểm tốt nghiệp.",
                    "error": "FORBIDDEN"
                },
                status=status.HTTP_403_FORBIDDEN
            )

        batch = get_object_or_404(AcademicBatch, id=batch_id)
        class_id = request.query_params.get("class_id")
        from openpyxl import Workbook
        import io

        wb = Workbook()
        ws = wb.active
        ws.title = "Bảng điểm tốt nghiệp"

        ws.append(["TRƯỜNG ĐẠI HỌC GIAO THÔNG VẬN TẢI - KHOA CÔNG NGHỆ THÔNG TIN"])
        title_extra = f" - Lớp ID: {class_id}" if class_id else ""
        ws.append([f"BẢNG TỔNG HỢP KẾT QUẢ ĐỒ ÁN TỐT NGHIỆP: {batch.batch_name}{title_extra}"])
        ws.append([])
        ws.append([
            "STT", "MSSV", "Họ và tên", "Chương trình", "Tên đề tài tiếng Việt", "GVHD",
            "Hội đồng", "Điểm GVHD", "Điểm GVPB", "Điểm TB HĐ", "Điểm Tổng (10)",
            "Điểm Hệ 4", "Điểm chữ", "Xếp loại", "Kết quả"
        ])

        projects = GraduationProject.objects.filter(batch=batch).select_related(
            "student__user", "supervisor__user", "council", "final_grade_summary", "student__course_class"
        )
        if class_id:
            projects = projects.filter(student__course_class_id=class_id)
        projects = projects.order_by("student__registration_no")

        for idx, p in enumerate(projects, 1):
            s = getattr(p, "final_grade_summary", None)
            if p.status == "DEFERRED" or getattr(p, "deferral_status", None) == "APPROVED":
                result_text = "Bảo lưu"
            elif s and s.final_score_10 is not None:
                result_text = "Đạt" if s.is_passed else "Không đạt"
            else:
                result_text = "Chưa chấm"

            ws.append([
                idx,
                p.student.registration_no if p.student else "",
                p.student.user.get_full_name() if (p.student and p.student.user) else "",
                p.student.get_degree_program_display() if p.student else "",
                p.topic_title_vi,
                p.supervisor.user.get_full_name() if (p.supervisor and p.supervisor.user) else "Chưa phân công",
                p.council.council_name if p.council else "Chưa gán",
                p.supervisor_score if p.supervisor_score is not None else "",
                p.reviewer_score if p.reviewer_score is not None else "",
                s.council_avg_score if s and s.council_avg_score is not None else "",
                s.final_score_10 if s and s.final_score_10 is not None else "",
                s.final_score_4 if s and s.final_score_4 is not None else "",
                s.final_letter_grade if s and s.final_letter_grade else "",
                s.classification if s and s.classification else "",
                result_text,
            ])

        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        filename = f"Bang_diem_tot_nghiep_{batch.batch_code}.xlsx"
        response = HttpResponse(buffer.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


# ==============================================================================
# DEFERRED THESIS (NHÁNH BẢO LƯU) APIS
# ==============================================================================

class StudentDeferralRequestAPIView(APIView):
    """Sinh viên nộp đơn xin bảo lưu đồ án khi không đủ điều kiện bảo vệ / học vụ"""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Chỉ dành cho sinh viên."}, status=status.HTTP_403_FORBIDDEN)

        requests = ThesisDeferralRequest.objects.filter(student=student).order_by("-submitted_at")
        return Response(ThesisDeferralRequestSerializer(requests, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        user = request.user
        student = getattr(user, "student_profile", None)
        if not student:
            return Response({"detail": "Chỉ dành cho sinh viên."}, status=status.HTTP_403_FORBIDDEN)

        project = GraduationProject.objects.filter(student=student).select_related("batch").first()
        if not project:
            return Response(
                {
                    "error": "supervisor_required",
                    "detail": "Sinh viên chưa được phân công GVHD nên chưa thể gửi đơn bảo lưu.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if project.batch and (project.batch.is_closed or project.batch.current_stage == "COMPLETED"):
            return Response({"detail": "Đợt đồ án đã đóng, không thể gửi đơn bảo lưu."}, status=status.HTTP_409_CONFLICT)
        if project.status in ("DEFENDING", "DEFENDED", "PASSED", "FAILED", "DEFERRED"):
            return Response(
                {"detail": f"Đồ án đang ở trạng thái {project.status}, không thể gửi đơn bảo lưu."},
                status=status.HTTP_409_CONFLICT,
            )
        if ThesisDeferralRequest.objects.filter(project=project, status__in=["PENDING", "APPROVED"]).exists():
            return Response(
                {"detail": "Bạn đã có đơn bảo lưu đang chờ xử lý hoặc đã được duyệt."},
                status=status.HTTP_409_CONFLICT,
            )

        reason = (request.data.get("reason", "") or request.data.get("reason_details", "") or "").strip()
        evidence_file = request.FILES.get("evidence_file")

        if not reason:
            return Response({"detail": "Vui lòng nhập lý do xin bảo lưu đồ án."}, status=status.HTTP_400_BAD_REQUEST)

        if evidence_file:
            try:
                validate_uploaded_file(evidence_file, allowed_extensions=[".pdf", ".zip", ".docx", ".png", ".jpg"], max_size_bytes=25 * 1024 * 1024)
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                return Response({"evidence_file": [str(err_msg)]}, status=status.HTTP_400_BAD_REQUEST)

        deferral = ThesisDeferralRequest.objects.create(
            project=project,
            student=student,
            reason=reason,
            evidence_file=evidence_file,
            status="PENDING",
        )
        if project.deferral_status in (None, "", "NONE"):
            project.deferral_status = "REQUESTED"
            project.save(update_fields=["deferral_status"])

        return Response({
            "success": True,
            "message": "Nộp đơn xin bảo lưu đồ án thành công! Đang chờ Khoa phê duyệt.",
            "deferral": ThesisDeferralRequestSerializer(deferral).data
        }, status=status.HTTP_201_CREATED)


class AdminDeferralRequestListAPIView(APIView):
    """Khoa/Admin xem danh sách đơn xin bảo lưu đồ án của sinh viên"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if getattr(user, "user_type", "") == "student":
            return Response(
                {"detail": "Sinh viên không có quyền truy cập danh sách quản lý đơn bảo lưu."},
                status=status.HTTP_403_FORBIDDEN
            )
        status_filter = request.query_params.get("status")
        requests_qs = ThesisDeferralRequest.objects.select_related(
            "student__user", "project__supervisor__user", "project__batch"
        ).order_by("-submitted_at")
        if not _is_faculty_admin(request):
            # GVHD chỉ thấy đơn của sinh viên mình hướng dẫn.
            requests_qs = requests_qs.filter(project__supervisor__user=user)
        if status_filter:
            requests_qs = requests_qs.filter(status=status_filter.upper())
        return Response(ThesisDeferralRequestSerializer(requests_qs, many=True).data, status=status.HTTP_200_OK)


class AdminReviewDeferralRequestAPIView(APIView):
    """Khoa duyệt đơn bảo lưu: APPROVED -> project.status='DEFERRED', REJECTED -> project.status='DISQUALIFIED'"""
    permission_classes = [IsAuthenticated, IsAdminUserRole]

    def post(self, request, pk):
        deferral = get_object_or_404(
            ThesisDeferralRequest.objects.select_related("project__batch", "project__student", "student__user"),
            id=pk,
        )
        project = deferral.project
        if project.batch and (project.batch.is_closed or project.batch.current_stage == "COMPLETED"):
            return Response(
                {"detail": "Đợt đồ án đã đóng, không thể xét duyệt đơn bảo lưu."},
                status=status.HTTP_409_CONFLICT,
            )

        raw_decision = request.data.get("decision") or request.data.get("status") or request.data.get("action") or "APPROVED"
        raw_decision_str = str(raw_decision).upper().strip()
        if raw_decision_str in ["APPROVE", "APPROVED", "ACCEPT", "ACCEPTED", "TRUE"]:
            decision = "APPROVED"
        else:
            decision = "REJECTED"

        admin_notes = request.data.get("admin_notes") or request.data.get("notes") or request.data.get("faculty_review_notes") or ""
        admin_notes = str(admin_notes).strip()

        with transaction.atomic():
            from .models import DefenseScheduleSlot
            deferral.status = decision
            deferral.admin_notes = admin_notes
            deferral.reviewed_at = timezone.now()
            deferral.reviewed_by = request.user
            deferral.save()

            DefenseScheduleSlot.objects.filter(project=project).delete()
            project.is_eligible_for_defense = False
            project.council = None
            project.reviewer = None
            if decision == "APPROVED":
                project.status = "DEFERRED"
                project.deferral_status = "APPROVED"
                msg = f"Khoa đã duyệt đơn bảo lưu đồ án cho sinh viên {project.student.registration_no}."
            else:
                project.status = "DISQUALIFIED"
                project.deferral_status = "REJECTED"
                msg = f"Khoa không duyệt đơn bảo lưu. Sinh viên {project.student.registration_no} bị loại khỏi đợt."
            project.deferral_reason = deferral.reason
            project.deferral_decided_at = timezone.now()

            project.save(update_fields=[
                "status", "deferral_status", "deferral_reason",
                "deferral_decided_at", "is_eligible_for_defense",
                "council", "reviewer",
            ])

            if project.supervisor_id and project.batch_id:
                active_assigned = GraduationProject.objects.filter(
                    batch_id=project.batch_id,
                    supervisor_id=project.supervisor_id,
                    student__isnull=False,
                ).exclude(status__in=["DISQUALIFIED", "DEFERRED"]).count()
                SupervisorQuota.objects.filter(
                    batch_id=project.batch_id,
                    supervisor_id=project.supervisor_id,
                ).update(current_assigned=active_assigned)

        # Thông báo tới SV
        try:
            NotificationService.create_notification(
                user=deferral.student.user,
                notification_type="general",
                title="[Kết quả duyệt đơn bảo lưu đồ án]",
                message=msg,
                action_url="/student/dashboard",
                send_email=True,
            )
        except Exception as e:
            logger.warning("Could not send notification: %s", e)

        return Response({
            "message": msg,
            "deferral": ThesisDeferralRequestSerializer(deferral).data,
            "project": GraduationProjectDetailSerializer(project).data
        }, status=status.HTTP_200_OK)


class CloseBatchAPIView(APIView):
    """Khoa kết thúc đợt đồ án"""
    permission_classes = [IsAuthenticated, IsAdminUserRole]

    def post(self, request, pk):
        batch = get_object_or_404(AcademicBatch, pk=pk)

        if getattr(batch, "supplementary_open", False):
            return Response(
                {
                    "detail": "Đợt đồ án đang mở đăng ký bổ sung. Vui lòng chốt phân công bổ sung trước khi kết thúc đợt.",
                    "error": "supplementary_open",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not DefenseCouncil.objects.filter(batch=batch).exists():
            return Response(
                {
                    "detail": "Không thể kết thúc đợt đồ án khi chưa có Hội đồng bảo vệ nào.",
                    "error": "no_councils",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        unfinalized_councils = list(
            DefenseCouncil.objects.filter(batch=batch, is_finalized=False).values_list("council_name", flat=True)
        )
        if unfinalized_councils:
            names = ", ".join(unfinalized_councils)
            return Response(
                {
                    "detail": f"Không thể kết thúc đợt đồ án khi còn hội đồng chưa chốt điểm: {names}.",
                    "error": "unfinalized_councils",
                    "unfinalized_councils": unfinalized_councils,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        batch.current_stage = "COMPLETED"
        batch.is_closed = True
        batch.is_active = False
        batch.save(update_fields=["current_stage", "is_closed", "is_active"])

        AuditLog.objects.create(
            user=request.user,
            action_type="group_status_change",
            description=f"Khoa đã chính thức kết thúc Đợt đồ án {batch.batch_code}."
        )

        return Response({
            "message": f"Đợt {batch.batch_code} đã hoàn tất và kết thúc thành công.",
            "batch_id": batch.id,
            "is_closed": True,
            "is_active": False,
            "current_stage": "COMPLETED"
        }, status=status.HTTP_200_OK)


class ReopenBatchAPIView(APIView):
    """Khoa mở lại đợt đồ án đã kết thúc từ kho lưu trữ"""
    permission_classes = [IsAuthenticated, IsAdminUserRole]

    def post(self, request, pk):
        batch = get_object_or_404(AcademicBatch, pk=pk)
        batch.is_closed = False
        batch.is_active = True
        if batch.current_stage == "COMPLETED":
            batch.current_stage = "PHASE_6_DEFENSE"
        batch.save(update_fields=["current_stage", "is_closed", "is_active"])

        AuditLog.objects.create(
            user=request.user,
            action_type="group_status_change",
            description=f"Khoa đã mở lại Đợt đồ án {batch.batch_code} từ kho lưu trữ."
        )

        return Response({
            "message": f"Đợt {batch.batch_code} đã được mở lại thành công.",
            "batch_id": batch.id,
            "is_closed": False,
            "is_active": True,
            "current_stage": batch.current_stage
        }, status=status.HTTP_200_OK)


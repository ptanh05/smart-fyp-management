"""
UTC SMART FYP MANAGEMENT SYSTEM - CORE MODELS
Single Source of Truth Data Model for 6-Phase FYP Lifecycle
Shared between Client and Admin Portals
"""

from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone
from django.core.exceptions import ValidationError


# ==============================================================================
# MODULE 1: AUTHENTICATION & CORE ORGANIZATIONAL HIERARCHY
# ==============================================================================

class CustomUser(AbstractUser):
    USER_TYPE_CHOICES = (
        ("student", "Student"),
        ("supervisor", "Supervisor"),
        ("committee_member", "Committee Member"),
        ("external_examiner", "External Examiner"),
        ("admin", "Admin"),
        ("academic_staff", "Academic Staff"),
    )
    user_type = models.CharField(max_length=50, choices=USER_TYPE_CHOICES, db_index=True)

    class Meta(AbstractUser.Meta):
        db_table = "app_customuser"
        verbose_name = "User"
        verbose_name_plural = "Users"

    def get_full_name(self):
        """
        Quy ước hiển thị họ tên tiếng Việt: Họ và đệm trước, Tên sau.
        (Vietnamese naming convention: Last name / Family name first, First name / Given name last)
        """
        from .utils.vietnamese_sort import format_vietnamese_full_name
        return format_vietnamese_full_name(self.first_name, self.last_name, self.username)

    def __str__(self):
        full_name = self.get_full_name()
        return full_name if full_name else self.username

    @property
    def admin_student_profile(self):
        return getattr(self, "student_profile", None)

    @property
    def admin_supervisor_profile(self):
        return getattr(self, "supervisor_profile", None)

    @property
    def admin_academic_staff_profile(self):
        return getattr(self, "academic_staff_profile", None)


class Department(models.Model):
    """Bộ môn chuyên môn trực thuộc Khoa CNTT (vd: CNPM, HTTT, KHMT, MMT)"""
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, null=True)

    class Meta:
        db_table = "app_department"
        ordering = ["code"]
        verbose_name = "Bộ môn"
        verbose_name_plural = "Danh sách Bộ môn"

    def __str__(self):
        return f"{self.name} ({self.code})"


class AcademicBatch(models.Model):
    """Kỳ học / Đợt làm Đồ án Tốt nghiệp (vd: K62 HK1 2026-2027)"""
    PROGRAM_CHOICES = (
        ("BACHELOR", "Cử nhân"),
        ("ENGINEER", "Kỹ sư"),
        ("BOTH", "Cả Cử nhân & Kỹ sư"),
    )

    STAGE_CHOICES = (
        ("PHASE_1_SETUP", "GĐ1: Khởi tạo đợt & Thiết lập dữ liệu"),
        ("PHASE_2_ALLOCATING", "GĐ2: Đang phân công GVHD"),
        ("PHASE_2_LOCKED", "GĐ2: Khoa đã chốt phân công"),
        ("PHASE_3_TOPIC", "GĐ3: Xây dựng & Phê duyệt đề tài"),
        ("PHASE_4_ELIGIBILITY", "GĐ4: Xét điều kiện làm đồ án"),
        ("PHASE_5_IN_PROGRESS", "GĐ5: Đang thực hiện đồ án"),
        ("PHASE_6_DEFENSE", "GĐ6: Xét bảo vệ & Hội đồng"),
        ("COMPLETED", "Hoàn tất: Đã kết thúc đợt đồ án"),
    )

    batch_code = models.CharField(max_length=50, unique=True)
    batch_name = models.CharField(max_length=255)
    program_type = models.CharField(max_length=50, choices=PROGRAM_CHOICES, default="BACHELOR")
    current_stage = models.CharField(max_length=50, choices=STAGE_CHOICES, default="PHASE_1_SETUP")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_allocation_published = models.BooleanField(default=False)
    allocation_published_at = models.DateTimeField(null=True, blank=True)
    is_closed = models.BooleanField(default=False)
    supplementary_open = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_academicbatch"
        ordering = ["-created_at"]
        verbose_name = "Đợt đồ án"
        verbose_name_plural = "Danh sách Đợt đồ án"

    def __str__(self):
        return f"{self.batch_name} ({self.batch_code}) - {self.get_program_type_display()}"

    @classmethod
    def get_active_batch(cls):
        """
        Trả về đợt đồ án đang thực sự mở.

        Quy tắc: đợt đang hoạt động phải BẬT is_active, KHÔNG đã khóa sổ (is_closed)
        và chưa ở giai đoạn COMPLETED. Nhiều đợt cũ trong DB có is_closed=True
        nhưng is_active vẫn còn True, nếu chỉ lọc is_active sẽ chọn nhầm đợt.
        """
        return (
            cls.objects.filter(is_active=True, is_closed=False)
            .exclude(current_stage="COMPLETED")
            .order_by("-created_at")
            .first()
        )


class CourseClass(models.Model):
    """Lớp học phần từ cổng đào tạo (vd: CNT04.101, IT1.243.102)"""
    PROGRAM_CHOICES = (
        ("VIET_ANH", "Công nghệ thông tin Việt - Anh"),
        ("DAI_TRA", "Công nghệ thông tin Đại trà"),
        ("KHMT", "Khoa học máy tính"),
        ("KHOA_CU", "Sinh viên Khóa cũ"),
    )
    EDUCATION_CHOICES = (
        ("BACHELOR", "Cử nhân"),
        ("ENGINEER", "Kỹ sư"),
    )
    batch = models.ForeignKey(AcademicBatch, on_delete=models.CASCADE, related_name="course_classes")
    class_code = models.CharField(max_length=50)
    class_name = models.CharField(max_length=255)
    program_type = models.CharField(max_length=50, choices=PROGRAM_CHOICES, default="DAI_TRA")
    education_program = models.CharField(max_length=50, choices=EDUCATION_CHOICES, default="BACHELOR")
    class_group = models.CharField(max_length=50, blank=True, null=True)

    class Meta:
        db_table = "app_courseclass"
        ordering = ["class_code"]
        verbose_name = "Lớp học phần"
        verbose_name_plural = "Danh sách Lớp học phần"

    def __str__(self):
        return f"{self.class_name} - {self.class_code}"


class StudentQuerySet(models.QuerySet):
    def filter(self, *args, **kwargs):
        if "degree_program" in kwargs:
            kwargs["education_program"] = kwargs.pop("degree_program")
        return super().filter(*args, **kwargs)

    def update_or_create(self, defaults=None, **kwargs):
        defaults = dict(defaults or {})
        if "degree_program" in defaults:
            defaults["education_program"] = defaults.pop("degree_program")
        if "degree_program" in kwargs:
            kwargs["education_program"] = kwargs.pop("degree_program")
        return super().update_or_create(defaults=defaults, **kwargs)

    def create(self, **kwargs):
        if "degree_program" in kwargs:
            kwargs["education_program"] = kwargs.pop("degree_program")
        return super().create(**kwargs)


class Student(models.Model):
    """Hồ sơ Sinh viên tham gia đồ án tốt nghiệp"""
    objects = StudentQuerySet.as_manager()

    user = models.OneToOneField(CustomUser, on_delete=models.CASCADE, related_name="student_profile")
    registration_no = models.CharField(max_length=20, unique=True)
    department = models.CharField(max_length=100, blank=True, null=True)
    semester = models.CharField(max_length=100, blank=True, null=True)
    batch_no = models.CharField(max_length=100, blank=True, null=True)
    phone_number = models.CharField(max_length=30, blank=True, null=True)
    education_program = models.CharField(
        max_length=50,
        choices=(("BACHELOR", "Cử nhân"), ("ENGINEER", "Kỹ sư")),
        default="BACHELOR"
    )
    course_class = models.ForeignKey(CourseClass, on_delete=models.SET_NULL, null=True, blank=True, related_name="students")
    academic_batch = models.ForeignKey(AcademicBatch, on_delete=models.SET_NULL, null=True, blank=True, related_name="students")

    class Meta:
        db_table = "app_student"
        ordering = ["registration_no"]
        indexes = [
            models.Index(fields=["academic_batch", "course_class"], name="idx_student_batch_class"),
        ]
        verbose_name = "Sinh viên"
        verbose_name_plural = "Danh sách Sinh viên"

    def __init__(self, *args, **kwargs):
        if "degree_program" in kwargs and "education_program" not in kwargs:
            kwargs["education_program"] = kwargs.pop("degree_program")
        super().__init__(*args, **kwargs)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.registration_no})"

    @property
    def degree_program(self):
        return self.education_program

    @degree_program.setter
    def degree_program(self, value):
        self.education_program = value

    def get_degree_program_display(self):
        return self.get_education_program_display()

    @property
    def cpa(self):
        proj = getattr(self, "graduation_project", None)
        return getattr(proj, "gpa_score", 0.0) or getattr(self, "_cpa", 0.0) or 0.0

    @cpa.setter
    def cpa(self, value):
        self._cpa = float(value)
        proj = getattr(self, "graduation_project", None)
        if proj:
            proj.gpa_score = float(value)
            proj.save(update_fields=["gpa_score"])

    @property
    def credits_accumulated(self):
        if hasattr(Student, "_student_credits_store") and self.registration_no in Student._student_credits_store:
            return Student._student_credits_store[self.registration_no]
        return getattr(self, "_credits_accumulated", 0)

    @credits_accumulated.setter
    def credits_accumulated(self, value):
        self._credits_accumulated = int(value)
        if not hasattr(Student, "_student_credits_store"):
            Student._student_credits_store = {}
        if self.registration_no:
            Student._student_credits_store[self.registration_no] = int(value)

    @property
    def is_eligible_for_thesis(self):
        if hasattr(self, "_is_eligible_for_thesis"):
            return self._is_eligible_for_thesis
        proj = getattr(self, "graduation_project", None)
        if not proj:
            return True
        return proj.initial_eligibility != "DISQUALIFIED"

    @is_eligible_for_thesis.setter
    def is_eligible_for_thesis(self, value):
        self._is_eligible_for_thesis = bool(value)

    def save(self, *args, **kwargs):
        if "update_fields" in kwargs and kwargs["update_fields"] is not None:
            valid_fields = {f.name for f in self._meta.fields}
            kwargs["update_fields"] = [f for f in kwargs["update_fields"] if f in valid_fields]
        super().save(*args, **kwargs)


class Supervisor(models.Model):
    """Hồ sơ Giảng viên hướng dẫn / phản biện"""
    user = models.OneToOneField(CustomUser, on_delete=models.CASCADE, related_name="supervisor_profile")
    supervisor_id = models.CharField(max_length=100, unique=True)
    research_interest = models.CharField(max_length=255, blank=True, null=True)
    academic_background = models.CharField(max_length=255, blank=True, null=True)
    phone_number = models.CharField(max_length=30, blank=True, null=True)
    academic_title = models.CharField(max_length=50, blank=True, null=True)  # ThS, TS, PGS.TS, GS.TS
    department_name = models.CharField(max_length=100, blank=True, null=True)
    department_obj = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="supervisors")
    academic_rank_multiplier = models.FloatField(default=1.0)
    is_external = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    # Bảng M2M legacy `app_supervisor_category` (đã tồn tại trên production Neon).
    # Giữ tương thích ngược với module Nhóm/Legacy của hệ thống.
    # `ProjectCategories` là model unmanaged (bảng `app_projectcategories` KHÔNG
    # tồn tại trên Neon) -> không tạo FK constraint ở tầng DB, nếu không Postgres
    # sẽ lỗi `relation "app_projectcategories" does not exist` khi migrate.
    category = models.ManyToManyField(
        "ProjectCategories",
        related_name="supervisor",
        blank=True,
        db_constraint=False,
    )

    class Meta:
        db_table = "app_supervisor"
        ordering = ["supervisor_id"]
        verbose_name = "Giảng viên"
        verbose_name_plural = "Danh sách Giảng viên"

    def __str__(self):
        prefix = f"{self.academic_title} " if self.academic_title else ""
        return f"{prefix}{self.user.get_full_name() or self.user.username}"

    def is_eligible_for_engineer(self):
        """Kiểm tra giảng viên có đạt học vị tối thiểu (TS trở lên) để hướng dẫn SV Kỹ sư không"""
        title = (self.academic_title or "").upper()
        return ("TS" in title or "TIẾN SĨ" in title or "PGS" in title or "GS" in title)

    def has_topic_area(self, topic_area):
        """Kiểm tra giảng viên có đăng ký chuyên ngành (hướng nghiên cứu) tương ứng hay không"""
        if not topic_area:
            return False
        return self.topic_area_links.filter(topic_area=topic_area).exists()


class AcademicStaff(models.Model):
    """Hồ sơ Giáo vụ Khoa CNTT UTC"""
    user = models.OneToOneField(CustomUser, on_delete=models.CASCADE, related_name="academic_staff_profile")
    staff_id = models.CharField(max_length=50, unique=True)
    phone_number = models.CharField(max_length=30, blank=True, null=True)
    office_location = models.CharField(max_length=100, blank=True, null=True, default="Văn phòng Khoa CNTT (P.405-A9)")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="academic_staffs")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_academicstaff"
        ordering = ["staff_id"]
        verbose_name = "Giáo vụ khoa"
        verbose_name_plural = "Danh sách Giáo vụ khoa"

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.staff_id})"


# ==============================================================================
# MODULE 2: QUOTA & ALLOCATION PREFERENCES (GĐ 1-2)
# ==============================================================================

class SupervisorQuota(models.Model):
    """Hạn mức số lượng sinh viên hướng dẫn của Giảng viên theo từng đợt"""
    supervisor = models.ForeignKey(Supervisor, on_delete=models.CASCADE, related_name="quotas")
    batch = models.ForeignKey(AcademicBatch, on_delete=models.CASCADE, related_name="supervisor_quotas")
    department = models.CharField(max_length=100, blank=True, null=True)
    base_quota = models.IntegerField(default=5)
    rank_multiplier = models.FloatField(default=1.0)
    viet_anh_quota = models.IntegerField(default=0)
    general_cntt_quota = models.IntegerField(default=0)
    max_total_quota = models.IntegerField(default=0)
    current_assigned = models.IntegerField(default=0)

    class Meta:
        db_table = "app_supervisorquota"
        unique_together = ("supervisor", "batch")
        verbose_name = "Định mức hướng dẫn"
        verbose_name_plural = "Danh sách Định mức hướng dẫn"

    def __str__(self):
        return f"{self.supervisor} - {self.batch.batch_code} (Quota: {self.max_total_quota})"

    def calculate_capacity(self):
        self.max_total_quota = int(round(self.base_quota * (self.rank_multiplier or 1.0)))
        return self.max_total_quota

    def save(self, *args, **kwargs):
        if self.viet_anh_quota is not None:
            self.viet_anh_quota = int(round(float(self.viet_anh_quota)))
        if self.general_cntt_quota is not None:
            self.general_cntt_quota = int(round(float(self.general_cntt_quota)))
        if self.max_total_quota is not None:
            self.max_total_quota = int(round(float(self.max_total_quota)))
        super().save(*args, **kwargs)


class ProjectTopicArea(models.Model):
    """Lĩnh vực / Hướng nghiên cứu đề tài đồ án tốt nghiệp"""
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=255, unique=True)
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "app_projecttopicarea"
        ordering = ["code"]
        verbose_name = "Lĩnh vực nghiên cứu"
        verbose_name_plural = "Danh sách Lĩnh vực nghiên cứu"

    def __str__(self):
        return self.name


class SupervisorTopicArea(models.Model):
    """Liên kết giảng viên với các chuyên ngành / hướng nghiên cứu được phép hướng dẫn"""
    supervisor = models.ForeignKey(Supervisor, on_delete=models.CASCADE, related_name="topic_area_links")
    topic_area = models.ForeignKey(ProjectTopicArea, on_delete=models.CASCADE, related_name="supervisor_links")

    class Meta:
        db_table = "app_supervisortopicarea"
        unique_together = ("supervisor", "topic_area")
        ordering = ["supervisor_id", "topic_area_id"]
        verbose_name = "Chuyên ngành của Giảng viên"
        verbose_name_plural = "Danh sách Chuyên ngành của Giảng viên"

    def __str__(self):
        return f"{self.supervisor} - {self.topic_area.name}"


class StudentPreference(models.Model):
    """Nguyện vọng GVHD (NV1, NV2, NV3) và tiêu chí phụ của Sinh viên (GĐ 2)"""
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="preference_record")
    batch = models.ForeignKey(AcademicBatch, on_delete=models.CASCADE, related_name="student_preferences")
    topic_direction = models.ForeignKey(ProjectTopicArea, on_delete=models.SET_NULL, null=True, blank=True, related_name="interested_students")
    preference_1 = models.ForeignKey(Supervisor, on_delete=models.SET_NULL, null=True, blank=True, related_name="nv1_students")
    preference_2 = models.ForeignKey(Supervisor, on_delete=models.SET_NULL, null=True, blank=True, related_name="nv2_students")
    preference_3 = models.ForeignKey(Supervisor, on_delete=models.SET_NULL, null=True, blank=True, related_name="nv3_students")
    sub_criteria = models.TextField(blank=True, null=True)
    submitted_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_studentpreference"
        verbose_name = "Nguyện vọng hướng dẫn"
        verbose_name_plural = "Danh sách Nguyện vọng hướng dẫn"

    def __str__(self):
        return f"NV của {self.student.registration_no} ({self.student.user.get_full_name()})"


class InternshipInfoQuerySet(models.QuerySet):
    def update_or_create(self, defaults=None, **kwargs):
        defaults = dict(defaults or {})
        p1 = defaults.pop("preference_1", None)
        p2 = defaults.pop("preference_2", None)
        note = defaults.pop("secondary_criteria_note", None)
        obj, created = super().update_or_create(defaults=defaults, **kwargs)
        if p1 or p2 or note:
            pref, _ = StudentPreference.objects.get_or_create(
                student=obj.student,
                defaults={"batch": obj.batch}
            )
            if p1:
                pref.preference_1 = p1
            if p2:
                pref.preference_2 = p2
            if note:
                pref.sub_criteria = note
            pref.save()
        return obj, created

    def create(self, **kwargs):
        p1 = kwargs.pop("preference_1", None)
        p2 = kwargs.pop("preference_2", None)
        note = kwargs.pop("secondary_criteria_note", None)
        obj = super().create(**kwargs)
        if p1 or p2 or note:
            pref, _ = StudentPreference.objects.get_or_create(
                student=obj.student,
                defaults={"batch": obj.batch}
            )
            if p1:
                pref.preference_1 = p1
            if p2:
                pref.preference_2 = p2
            if note:
                pref.sub_criteria = note
            pref.save()
        return obj


class InternshipInfo(models.Model):
    """Khảo sát thực tập doanh nghiệp của Sinh viên"""
    objects = InternshipInfoQuerySet.as_manager()

    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="internship_info")
    batch = models.ForeignKey(AcademicBatch, on_delete=models.CASCADE, related_name="internship_submissions")
    is_interning = models.BooleanField(default=False)
    company_name = models.CharField(max_length=255, blank=True, null=True)
    topic_direction = models.ForeignKey(ProjectTopicArea, on_delete=models.SET_NULL, null=True, blank=True, related_name="internships")
    tentative_title = models.CharField(max_length=500, blank=True, null=True)
    submitted_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_internshipinfo"
        verbose_name = "Thông tin thực tập"
        verbose_name_plural = "Danh sách Khảo sát thực tập"

    def __str__(self):
        return f"Thực tập: {self.student.registration_no} - {self.company_name or 'Chưa đi TT'}"

    @property
    def preferred_supervisor(self):
        pref = getattr(self.student, "preference_record", None)
        return pref.preference_1 if pref else None

    @preferred_supervisor.setter
    def preferred_supervisor(self, val):
        pref, _ = StudentPreference.objects.get_or_create(student=self.student, defaults={"batch": self.batch})
        pref.preference_1 = val
        pref.save(update_fields=["preference_1"])


# ==============================================================================
# MODULE 3: GRADUATION PROJECT & REVIEW (GĐ 3-4)
# ==============================================================================

class GraduationProject(models.Model):
    """Thực thể Đồ án Tốt nghiệp trung tâm (Mô hình cá nhân chuẩn UTC: 1 SV = 1 Đồ án)"""
    STATUS_CHOICES = (
        ("ALLOCATED", "Đã phân GVHD"),
        ("OUTLINE_PENDING", "Chờ duyệt đề cương"),
        ("OUTLINE_REVISION", "Yêu cầu sửa đề cương"),
        ("OUTLINE_APPROVED", "Đề cương đã duyệt"),
        ("IN_PROGRESS", "Đang thực hiện đồ án"),
        ("DEFENSE_READY", "Đủ điều kiện bảo vệ"),
        ("WAITING", "Chờ bảo vệ"),
        ("DEFENDING", "Đang bảo vệ"),
        ("DEFENDED", "Đã bảo vệ - chờ tổng hợp điểm"),
        ("PASSED", "Bảo vệ thành công - Đạt"),
        ("FAILED", "Không đạt"),
        ("DEFERRED", "Bảo lưu đồ án"),
        ("DISQUALIFIED", "Bị loại khỏi đợt"),
    )

    TOPIC_REVIEW_STATUS_CHOICES = (
        ("DRAFT", "Bản nháp (GV & SV đang xây dựng)"),
        ("GV_CONFIRMED", "Giảng viên đã xác nhận"),
        ("APPROVED", "Khoa đã phê duyệt đề tài"),
        ("REVISION_REQUIRED", "Khoa yêu cầu chỉnh sửa lại đề tài"),
    )

    ELIGIBILITY_CHOICES = (
        ("PENDING", "Chưa xét điều kiện"),
        ("ELIGIBLE", "Đủ điều kiện làm đồ án"),
        ("INELIGIBLE", "Không đủ điều kiện làm đồ án"),
        ("FORCE_APPROVED", "Khoa đặc cách cho làm đồ án (Force Approve)"),
        ("DISQUALIFIED", "Loại khỏi đợt đồ án"),
    )

    FINAL_ACADEMIC_CHOICES = (
        ("PENDING", "Chờ xét học vụ cuối"),
        ("ELIGIBLE", "Đủ điều kiện học vụ cuối"),
        ("INELIGIBLE", "Không đủ điều kiện học vụ cuối"),
    )

    DEFERRAL_CHOICES = (
        ("NONE", "Không bảo lưu"),
        ("REQUESTED", "Đơn xin bảo lưu chờ duyệt"),
        ("APPROVED", "Khoa đã duyệt bảo lưu"),
        ("REJECTED", "Không duyệt bảo lưu (Loại khỏi đợt)"),
    )

    student = models.OneToOneField(Student, on_delete=models.CASCADE, null=True, blank=True, related_name="graduation_project")
    supervisor = models.ForeignKey(Supervisor, on_delete=models.CASCADE, related_name="supervised_graduation_projects")
    reviewer = models.ForeignKey(Supervisor, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_graduation_projects")
    batch = models.ForeignKey(AcademicBatch, on_delete=models.CASCADE, related_name="graduation_projects")
    topic_category = models.ForeignKey(ProjectTopicArea, on_delete=models.SET_NULL, null=True, blank=True, related_name="projects")
    topic_title_vi = models.CharField(max_length=500)
    topic_title_en = models.CharField(max_length=500, blank=True, null=True)
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default="ALLOCATED")

    # Giai đoạn 3: Phê duyệt đề tài
    topic_review_status = models.CharField(max_length=50, choices=TOPIC_REVIEW_STATUS_CHOICES, default="DRAFT")
    topic_revision_notes = models.TextField(blank=True, null=True)
    outline_pdf_path = models.CharField(max_length=500, blank=True, null=True)

    # Giai đoạn 4: Xét điều kiện làm đồ án & Force Approve
    initial_eligibility = models.CharField(max_length=50, choices=ELIGIBILITY_CHOICES, default="PENDING")
    ineligibility_reason = models.TextField(blank=True, null=True)
    gpa_score = models.FloatField(null=True, blank=True)
    debt_credits = models.IntegerField(default=0)
    force_approved_by = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="force_approved_projects")
    force_approved_at = models.DateTimeField(null=True, blank=True)

    # Giai đoạn 6 & Điều kiện bảo vệ
    supervisor_defense_confirmed = models.BooleanField(default=False)
    final_academic_eligibility = models.CharField(max_length=50, choices=FINAL_ACADEMIC_CHOICES, default="PENDING")
    final_academic_notes = models.TextField(blank=True, null=True)
    deferral_status = models.CharField(max_length=50, choices=DEFERRAL_CHOICES, default="NONE")
    deferral_reason = models.TextField(blank=True, null=True)
    deferral_decided_at = models.DateTimeField(null=True, blank=True)

    council = models.ForeignKey("DefenseCouncil", on_delete=models.SET_NULL, null=True, blank=True, related_name="projects")
    supervisor_score = models.FloatField(null=True, blank=True)
    supervisor_feedback = models.TextField(blank=True, null=True)
    is_eligible_for_defense = models.BooleanField(default=False)
    reviewer_score = models.FloatField(null=True, blank=True)
    reviewer_feedback = models.TextField(blank=True, null=True)

    # ---- GĐ6: Điều hành buổi bảo vệ & kết luận Hội đồng ----
    DEFENSE_OUTCOME_CHOICES = (
        ("", "Chưa có kết luận"),
        ("PASSED", "Đạt"),
        ("PASSED_WITH_REVISIONS", "Đạt - yêu cầu chỉnh sửa"),
        ("FAILED", "Không đạt"),
    )
    defense_started_at = models.DateTimeField(null=True, blank=True)
    defense_ended_at = models.DateTimeField(null=True, blank=True)
    defense_order = models.PositiveIntegerField(null=True, blank=True)
    defense_outcome = models.CharField(max_length=32, choices=DEFENSE_OUTCOME_CHOICES, blank=True, default="")
    revision_requirements = models.TextField(blank=True, default="")
    revision_deadline = models.DateField(null=True, blank=True)
    revision_submitted_at = models.DateTimeField(null=True, blank=True)
    revision_note = models.TextField(blank=True, default="")
    revision_approved_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_graduationproject"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["council", "status", "-created_at"], name="idx_gp_council_stat_created"),
            models.Index(fields=["batch", "status"], name="idx_gp_batch_status"),
            models.Index(fields=["supervisor", "status"], name="idx_gp_supervisor_status"),
        ]
        verbose_name = "Đồ án tốt nghiệp"
        verbose_name_plural = "Danh sách Đồ án tốt nghiệp"

    def __str__(self):
        student = getattr(self, "student", None)
        reg = student.registration_no if student else "Chưa gán SV"
        return f"{reg} - {self.topic_title_vi}"

    @property
    def defense_status(self):
        if self.status == "DEFENDING":
            return "DEFENDING"
        elif self.status == "DEFENDED":
            return "DEFENDED"
        elif self.status == "WAITING":
            return "WAITING"
        elif self.status == "DEFENSE_READY":
            return "READY"
        elif self.status in ["PASSED", "FAILED"]:
            return "COMPLETED"
        return "NOT_READY"

    def get_defense_status_display(self):
        return self.get_status_display()

    @property
    def is_force_approved(self):
        return self.initial_eligibility == "FORCE_APPROVED"

    @is_force_approved.setter
    def is_force_approved(self, value):
        if value:
            self.initial_eligibility = "FORCE_APPROVED"
        elif self.initial_eligibility == "FORCE_APPROVED":
            self.initial_eligibility = "DISQUALIFIED"

    @property
    def academic_clearance_status(self):
        return self.final_academic_eligibility

    @academic_clearance_status.setter
    def academic_clearance_status(self, value):
        self.final_academic_eligibility = value

    @property
    def signed_outline_file(self):
        val = getattr(self, "_signed_outline_file", None)
        if val:
            return val
        if self.outline_pdf_path:
            class OutlineFileStub:
                def __init__(self, path):
                    self.name = str(path)
                    self.url = f"/media/{path}" if not str(path).startswith("/") and not str(path).startswith("http") else str(path)
                def __bool__(self):
                    return bool(self.name)
                def __str__(self):
                    return str(self.name)
            return OutlineFileStub(self.outline_pdf_path)
        return None

    @signed_outline_file.setter
    def signed_outline_file(self, value):
        self._signed_outline_file = value
        if hasattr(value, "name"):
            self.outline_pdf_path = value.name
        elif isinstance(value, str):
            self.outline_pdf_path = value

    def save(self, *args, **kwargs):
        if "update_fields" in kwargs and kwargs["update_fields"] is not None:
            valid_fields = {f.name for f in self._meta.fields}
            new_uf = []
            for f in kwargs["update_fields"]:
                if f == "is_force_approved":
                    if "initial_eligibility" in valid_fields and "initial_eligibility" not in new_uf:
                        new_uf.append("initial_eligibility")
                elif f == "academic_clearance_status":
                    if "final_academic_eligibility" in valid_fields and "final_academic_eligibility" not in new_uf:
                        new_uf.append("final_academic_eligibility")
                elif f == "signed_outline_file":
                    if "outline_pdf_path" in valid_fields and "outline_pdf_path" not in new_uf:
                        new_uf.append("outline_pdf_path")
                elif f in valid_fields:
                    new_uf.append(f)
            kwargs["update_fields"] = new_uf
        super().save(*args, **kwargs)

    @property
    def supervisor_score_is_draft(self):
        """Điểm GVHD đang ở trạng thái nháp (chưa công bố cho sinh viên)."""
        return getattr(self, "_supervisor_score_is_draft", False)

    @supervisor_score_is_draft.setter
    def supervisor_score_is_draft(self, value):
        self._supervisor_score_is_draft = bool(value)

    @property
    def is_overridden(self):
        return getattr(self, "_is_overridden", True)

    @is_overridden.setter
    def is_overridden(self, value):
        self._is_overridden = bool(value)

    @property
    def reviewer_verdict(self):
        if self.reviewer_score is not None:
            return "APPROVED" if self.reviewer_score >= 5.0 else "REJECTED"
        return "PENDING"

    def get_reviewer_verdict_display(self):
        v = self.reviewer_verdict
        return "Đồng ý cho bảo vệ" if v == "APPROVED" else ("Không đồng ý" if v == "REJECTED" else "Chờ phản biện")


class OutlineReviewGroup(models.Model):
    """Tổ chuyên môn duyệt đề cương đồ án"""
    batch = models.ForeignKey(AcademicBatch, on_delete=models.CASCADE, related_name="outline_review_groups")
    name = models.CharField(max_length=255)
    department = models.CharField(max_length=100)
    members = models.ManyToManyField(Supervisor, related_name="outline_groups", blank=True)

    class Meta:
        db_table = "app_outlinereviewgroup"
        verbose_name = "Tổ duyệt đề cương"
        verbose_name_plural = "Danh sách Tổ duyệt đề cương"

    def __str__(self):
        return f"{self.name} ({self.department})"


class OutlineReview(models.Model):
    """Kết quả xét duyệt đề cương chi tiết của Tổ chuyên môn"""
    VERDICT_CHOICES = (
        ("PENDING", "Chờ xét duyệt"),
        ("APPROVED", "Đạt yêu cầu"),
        ("REVISION_REQUIRED", "Yêu cầu chỉnh sửa"),
        ("REJECTED", "Không đạt / Hủy đề tài"),
    )
    project = models.OneToOneField(GraduationProject, on_delete=models.CASCADE, related_name="outline_review")
    review_group = models.ForeignKey(OutlineReviewGroup, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_outlines")
    reviewer = models.ForeignKey(Supervisor, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_outline_reviews")
    outline_file = models.FileField(upload_to="outlines/", null=True, blank=True)
    verdict = models.CharField(max_length=50, choices=VERDICT_CHOICES, default="PENDING")
    comments = models.TextField(blank=True, null=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "app_outlinereview"
        verbose_name = "Đánh giá đề cương"
        verbose_name_plural = "Danh sách Đánh giá đề cương"

    def __str__(self):
        return f"Đề cương: {self.project.student.registration_no} [{self.get_verdict_display()}]"


class ThesisDeferralRequest(models.Model):
    """Đơn xin bảo lưu đồ án tốt nghiệp của Sinh viên"""
    STATUS_CHOICES = (
        ("PENDING", "Chờ Khoa duyệt"),
        ("APPROVED", "Đã duyệt bảo lưu"),
        ("REJECTED", "Không chấp nhận / Loại khỏi đợt"),
    )
    project = models.ForeignKey(GraduationProject, on_delete=models.CASCADE, related_name="deferral_requests")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="deferral_requests")
    reason = models.TextField(help_text="Lý do xin bảo lưu đồ án")
    evidence_file = models.FileField(upload_to="deferral_evidence/", null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="PENDING")
    admin_notes = models.TextField(blank=True, null=True)
    supervisor_feedback = models.TextField(blank=True, default="")
    supervisor_reviewed_at = models.DateTimeField(null=True, blank=True)
    created_by_admin = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(CustomUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="reviewed_deferral_requests")

    class Meta:
        db_table = "app_thesisdeferralrequest"
        ordering = ["-submitted_at"]
        verbose_name = "Đơn xin bảo lưu"
        verbose_name_plural = "Danh sách Đơn xin bảo lưu"

    def __str__(self):
        return f"Đơn bảo lưu: SV {self.student.registration_no} ({self.get_status_display()})"


# ==============================================================================
# MODULE 4: SUPERVISION & PROGRESS TRACKING (GĐ 5)
# ==============================================================================

class SupervisionMeetingLog(models.Model):
    """Nhật ký các buổi làm việc định kỳ giữa GVHD và Sinh viên"""
    MEETING_TYPE_CHOICES = (
        ("OFFLINE", "Gặp trực tiếp"),
        ("ONLINE", "Trực tuyến (Meet/Zoom)"),
    )
    project = models.ForeignKey(GraduationProject, on_delete=models.CASCADE, related_name="meeting_logs")
    meeting_date = models.DateField()
    meeting_time = models.CharField(max_length=100, blank=True, default="09:00 - 10:30")
    meeting_type = models.CharField(max_length=50, choices=MEETING_TYPE_CHOICES, default="OFFLINE")
    location_or_link = models.CharField(max_length=255, blank=True, null=True)
    content_discussed = models.TextField(help_text="Nội dung đã trao đổi, tiến độ công việc")
    supervisor_notes = models.TextField(blank=True, null=True, help_text="Nhận xét / Góp ý của GVHD")
    next_meeting_plan = models.TextField(blank=True, null=True, help_text="Kế hoạch cho buổi gặp tiếp theo")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_supervisionmeetinglog"
        ordering = ["-meeting_date", "-created_at"]
        verbose_name = "Nhật ký họp hướng dẫn"
        verbose_name_plural = "Danh sách Nhật ký họp hướng dẫn"

    def __str__(self):
        return f"Họp HD: {self.project.student.registration_no} - {self.meeting_date} ({self.get_meeting_type_display()})"


class SupervisionTask(models.Model):
    """Nhiệm vụ / Task do GVHD giao cho Sinh viên trên Task Board"""
    PRIORITY_CHOICES = (
        ("LOW", "Thấp"),
        ("MEDIUM", "Trung bình"),
        ("HIGH", "Cao"),
        ("URGENT", "Khẩn cấp"),
    )
    STATUS_CHOICES = (
        ("TODO", "Cần làm"),
        ("IN_PROGRESS", "Đang thực hiện"),
        ("COMPLETED", "Đã hoàn thành"),
    )
    project = models.ForeignKey(GraduationProject, on_delete=models.CASCADE, related_name="tasks")
    meeting_log = models.ForeignKey(SupervisionMeetingLog, on_delete=models.SET_NULL, null=True, blank=True, related_name="tasks")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, null=True)
    assigned_by = models.ForeignKey(Supervisor, on_delete=models.CASCADE, related_name="assigned_tasks")
    due_date = models.DateField(null=True, blank=True)
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default="MEDIUM")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="TODO")
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    student_notes = models.TextField(blank=True, null=True)
    deliverable_file = models.FileField(upload_to="task_deliverables/", null=True, blank=True)
    deliverable_url = models.URLField(max_length=500, blank=True, null=True)
    review_verdict = models.CharField(
        max_length=20,
        choices=(("PENDING", "Chờ đánh giá"), ("ACCEPTED", "Đạt"), ("REVISION_REQUIRED", "Yêu cầu làm lại")),
        default="PENDING",
    )
    supervisor_review_notes = models.TextField(blank=True, null=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    is_late = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_supervisiontask"
        ordering = ["is_completed", "due_date", "-created_at"]
        indexes = [
            models.Index(fields=["project", "is_completed"], name="idx_task_project_completed"),
        ]
        verbose_name = "Nhiệm vụ đồ án"
        verbose_name_plural = "Danh sách Nhiệm vụ đồ án"

    def __str__(self):
        return f"Task: {self.title} -> {self.project.student.registration_no} [{self.get_status_display()}]"


class WeeklyProgressReport(models.Model):
    """Báo cáo tiến độ đồ án nộp định kỳ hàng tuần"""
    RATING_CHOICES = (
        ("PENDING", "Chưa đánh giá"),
        ("GOOD", "Tốt / Đạt tiến độ"),
        ("ACCEPTABLE", "Chấp nhận được"),
        ("LATE", "Chậm tiến độ"),
        ("UNSATISFACTORY", "Không đạt yêu cầu"),
    )
    project = models.ForeignKey(GraduationProject, on_delete=models.CASCADE, related_name="weekly_reports")
    week_number = models.IntegerField()
    summary_content = models.TextField()
    planned_tasks = models.TextField(blank=True, null=True)
    git_commit_link = models.URLField(max_length=500, blank=True, null=True)
    attached_file = models.FileField(upload_to="weekly_reports/", null=True, blank=True)
    supervisor_feedback = models.TextField(blank=True, null=True)
    supervisor_rating = models.CharField(max_length=50, choices=RATING_CHOICES, default="PENDING")
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "app_weeklyprogressreport"
        unique_together = ("project", "week_number")
        ordering = ["project", "week_number"]
        verbose_name = "Báo cáo tiến độ tuần"
        verbose_name_plural = "Danh sách Báo cáo tiến độ tuần"

    def __str__(self):
        return f"{self.project.student.registration_no} - Tuần {self.week_number} ({self.get_supervisor_rating_display()})"


# ==============================================================================
# MODULE 5: DEFENSE COUNCIL & FINAL GRADING (GĐ 6)
# ==============================================================================

class DefenseCouncil(models.Model):
    """Hội đồng đánh giá bảo vệ đồ án tốt nghiệp"""
    SESSION_CHOICES = (
        ("MORNING", "Ca sáng"),
        ("AFTERNOON", "Ca chiều"),
    )
    batch = models.ForeignKey(AcademicBatch, on_delete=models.CASCADE, related_name="defense_councils")
    council_number = models.IntegerField(default=1)
    council_name = models.CharField(max_length=255)
    session_date = models.DateField(null=True, blank=True)
    session_time = models.CharField(max_length=50, choices=SESSION_CHOICES, default="MORNING")
    defense_room = models.CharField(max_length=100, blank=True, null=True)
    is_finalized = models.BooleanField(default=False)
    locked_at = models.DateTimeField(null=True, blank=True)
    locked_by = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="locked_defense_councils"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_defensecouncil"
        ordering = ["batch", "council_number"]
        verbose_name = "Hội đồng bảo vệ"
        verbose_name_plural = "Danh sách Hội đồng bảo vệ"

    def __str__(self):
        return f"{self.council_name} (HĐ {self.council_number})"

    @property
    def current_defending_project(self):
        if not self.pk:
            return getattr(self, "_current_defending_project", None)
        projects = getattr(self, "projects", None)
        if projects is not None:
            p = projects.filter(status="DEFENDING").first()
            if p:
                return p
        return getattr(self, "_current_defending_project", None)

    @current_defending_project.setter
    def current_defending_project(self, value):
        self._current_defending_project = value

    @property
    def current_defending_project_id(self):
        if not self.pk:
            return getattr(getattr(self, "_current_defending_project", None), "id", None)
        projects = getattr(self, "projects", None)
        if projects is not None:
            p = projects.filter(status="DEFENDING").first()
            if p:
                return p.id
        return getattr(getattr(self, "_current_defending_project", None), "id", None)

    @property
    def is_locked(self):
        return self.is_finalized

    @is_locked.setter
    def is_locked(self, value):
        self.is_finalized = bool(value)

    def save(self, *args, **kwargs):
        if "update_fields" in kwargs and kwargs["update_fields"] is not None:
            valid_fields = {f.name for f in self._meta.fields}
            new_uf = []
            for f in kwargs["update_fields"]:
                if f == "is_locked":
                    if "is_finalized" in valid_fields and "is_finalized" not in new_uf:
                        new_uf.append("is_finalized")
                elif f in valid_fields:
                    new_uf.append(f)
            kwargs["update_fields"] = new_uf
        super().save(*args, **kwargs)

    def check_utc_model_validity(self):
        """Kiểm tra mô hình chuẩn 1 Chủ tịch, 2 Thư ký, 2 Ủy viên (5 thành viên)"""
        members_mgr = getattr(self, "members", None)
        members = list(members_mgr.all()) if members_mgr is not None else []
        chairs = [m for m in members if m.role == "CHAIR"]
        secs = [m for m in members if m.role == "SECRETARY"]
        uvs = [m for m in members if m.role in ["MEMBER", "EXTERNAL_MEMBER"]]
        is_valid = (len(chairs) == 1 and len(secs) == 2 and len(uvs) == 2 and len(members) == 5)
        return {
            "is_valid": is_valid,
            "chair_count": len(chairs),
            "secretary_count": len(secs),
            "member_count": len(uvs),
            "total_count": len(members),
            "expected_formula": "1 Chủ tịch - 2 Thư ký - 2 Ủy viên (5 thành viên)"
        }


class CouncilMember(models.Model):
    """Thành viên tham gia Hội đồng bảo vệ"""
    ROLE_CHOICES = (
        ("CHAIR", "Chủ tịch hội đồng"),
        ("SECRETARY", "Ủy viên, Thư ký"),
        ("MEMBER", "Ủy viên"),
        ("EXTERNAL_MEMBER", "Ủy viên ngoài trường"),
    )
    council = models.ForeignKey(DefenseCouncil, on_delete=models.CASCADE, related_name="members")
    supervisor = models.ForeignKey(Supervisor, on_delete=models.SET_NULL, null=True, blank=True, related_name="council_memberships")
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name="council_roles")
    role = models.CharField(max_length=50, choices=ROLE_CHOICES, default="MEMBER")
    external_institution = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        db_table = "app_councilmember"
        unique_together = ("council", "user")
        verbose_name = "Thành viên hội đồng"
        verbose_name_plural = "Danh sách Thành viên hội đồng"

    def __str__(self):
        return f"{self.user.get_full_name()} ({self.get_role_display()}) - {self.council.council_name}"


class DefenseScheduleSlot(models.Model):
    """Lịch bảo vệ chi tiết từng sinh viên trong buổi bảo vệ"""
    council = models.ForeignKey(DefenseCouncil, on_delete=models.CASCADE, related_name="schedule_slots")
    project = models.OneToOneField(GraduationProject, on_delete=models.CASCADE, related_name="schedule_slot")
    order_number = models.IntegerField(default=1)
    slot_date = models.DateField(null=True, blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    room = models.CharField(max_length=100, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_defensescheduleslot"
        ordering = ["slot_date", "order_number"]
        verbose_name = "Lịch bảo vệ chi tiết"
        verbose_name_plural = "Danh sách Lịch bảo vệ chi tiết"

    def __str__(self):
        return f"{self.council.council_name} Slot #{self.order_number}: {self.project.student.registration_no}"


class CouncilLiveScore(models.Model):
    """Điểm chấm trực tiếp của từng thành viên Hội đồng trong buổi bảo vệ"""
    council = models.ForeignKey(DefenseCouncil, on_delete=models.CASCADE, related_name="live_scores")
    project = models.ForeignKey(GraduationProject, on_delete=models.CASCADE, related_name="council_scores")
    member = models.ForeignKey(CouncilMember, on_delete=models.CASCADE, related_name="given_scores")
    score_presentation = models.FloatField(default=0.0)
    score_content = models.FloatField(default=0.0)
    score_qa = models.FloatField(default=0.0)
    score_demo = models.FloatField(default=0.0)
    total_score = models.FloatField(default=0.0)
    comments = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_councillivescore"
        unique_together = ("project", "member")
        verbose_name = "Điểm chấm hội đồng"
        verbose_name_plural = "Danh sách Điểm chấm hội đồng"

    def save(self, *args, **kwargs):
        self.total_score = round(
            float(self.score_presentation) + float(self.score_content) + float(self.score_qa) + float(self.score_demo), 2
        )
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.member.user.get_full_name()} -> {self.project.student.registration_no}: {self.total_score}đ"


class EvaluationPolicy(models.Model):
    """Trọng số tính điểm tổng kết bảo vệ theo kỳ học (Mặc định chuẩn UTC: 30% GVHD + 20% GVPB + 50% HĐ)"""
    batch = models.OneToOneField(AcademicBatch, on_delete=models.CASCADE, related_name="evaluation_policy")
    weight_supervisor = models.FloatField(default=0.3)
    weight_reviewer = models.FloatField(default=0.2)
    weight_council = models.FloatField(default=0.5)

    class Meta:
        db_table = "app_evaluationpolicy"
        verbose_name = "Quy chế trọng số điểm"
        verbose_name_plural = "Danh sách Quy chế trọng số điểm"

    def clean(self):
        total = round(self.weight_supervisor + self.weight_reviewer + self.weight_council, 2)
        if total != 1.0:
            raise ValidationError("Tổng các trọng số phải bằng 1.0 (100%)")

    def __str__(self):
        return f"Policy {self.batch.batch_code}: GVHD {int(self.weight_supervisor*100)}% - GVPB {int(self.weight_reviewer*100)}% - HĐ {int(self.weight_council*100)}%"


def convert_score_to_utc_grade(score10):
    """Quy đổi theo bảng điểm UTC áp dụng từ K59 đến khóa hiện tại."""
    score = max(0.0, min(10.0, float(score10)))
    bands = (
        (9.5, 4.0, "A+", "Giỏi"),
        (8.5, 3.8, "A", "Giỏi"),
        (8.0, 3.5, "B+", "Khá"),
        (7.0, 3.0, "B", "Khá"),
        (6.0, 2.5, "C+", "Trung bình"),
        (5.5, 2.0, "C", "Trung bình"),
        (4.5, 1.5, "D+", "Trung bình yếu"),
        (4.0, 1.0, "D", "Trung bình yếu"),
        (2.0, 0.5, "F+", "Kém"),
        (0.0, 0.0, "F", "Kém"),
    )
    for minimum, score4, letter, classification in bands:
        if score >= minimum:
            return score4, letter, classification, score >= 4.0


class FinalGradeSummary(models.Model):
    """Bảng điểm tổng hợp cuối cùng của Đồ án Tốt nghiệp (Single Source of Truth)"""
    project = models.OneToOneField(GraduationProject, on_delete=models.CASCADE, related_name="final_grade_summary")
    supervisor_score = models.FloatField(null=True, blank=True)
    reviewer_score = models.FloatField(null=True, blank=True)
    council_avg_score = models.FloatField(null=True, blank=True)
    final_score_10 = models.FloatField(null=True, blank=True)
    final_score_4 = models.FloatField(null=True, blank=True)
    final_letter_grade = models.CharField(max_length=10, blank=True, null=True)
    classification = models.CharField(max_length=50, blank=True, null=True)
    is_passed = models.BooleanField(default=False)
    is_finalized = models.BooleanField(default=False)
    notes = models.TextField(blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_finalgradesummary"
        verbose_name = "Bảng điểm tổng kết"
        verbose_name_plural = "Danh sách Bảng điểm tổng kết"

    def calculate_and_save(self, policy=None):
        """Tính toán quy đổi điểm theo chuẩn UTC"""
        w_sup = policy.weight_supervisor if policy else 0.3
        w_rev = policy.weight_reviewer if policy else 0.2
        w_cou = policy.weight_council if policy else 0.5

        # Không coi thành phần chưa chấm là 0 vì sẽ tạo điểm tổng kết sai.
        if any(score is None for score in (self.supervisor_score, self.reviewer_score, self.council_avg_score)):
            self.final_score_10 = None
            self.final_score_4 = None
            self.final_letter_grade = None
            self.classification = None
            self.is_passed = False
            self.save()
            return

        s_sup = self.supervisor_score
        s_rev = self.reviewer_score
        s_cou = self.council_avg_score

        score10 = round((s_sup * w_sup) + (s_rev * w_rev) + (s_cou * w_cou), 2)
        self.final_score_10 = score10

        self.final_score_4, self.final_letter_grade, self.classification, self.is_passed = (
            convert_score_to_utc_grade(score10)
        )

        self.save()

    def __str__(self):
        return f"Điểm tổng kết: {self.project.student.registration_no} -> {self.final_score_10}đ ({self.final_letter_grade})"


# ==============================================================================
# MODULE 6: AUDIT LOGS & NOTIFICATIONS (CROSS-REPO)
# ==============================================================================

class AuditLog(models.Model):
    """Nhật ký kiểm toán hành động quản trị, bảo mật & cập nhật điểm"""
    user = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs")
    action_type = models.CharField(max_length=50, default="system_action")
    description = models.TextField()
    field_name = models.CharField(max_length=100, blank=True, null=True)
    old_value = models.TextField(blank=True, null=True)
    new_value = models.TextField(blank=True, null=True)
    # Loại bản đánh giá (vd: srs_supervisor, sdd_committee, evaluation3_...)
    evaluation_type = models.CharField(max_length=50, blank=True, null=True)
    # Nhóm sinh viên liên quan (dùng để lọc nhật ký theo GV / Hội đồng)
    # Bảng legacy `app_supervisorofstudentgroup` do smart-fyp-admin quản lý
    # và KHÔNG tồn tại trên Neon -> không tạo FK constraint ở tầng DB.
    supervisor_group = models.ForeignKey(
        "SupervisorOfStudentGroup",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
        db_constraint=False,
    )
    # Địa chỉ IP thực hiện hành động (dùng cho trung tâm bảo mật / nhật ký)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "app_auditlog"
        ordering = ["-created_at"]
        verbose_name = "Nhật ký kiểm toán"
        verbose_name_plural = "Danh sách Nhật ký kiểm toán"

    def __str__(self):
        return f"AuditLog #{self.pk} - {self.action_type}"


class Notification(models.Model):
    """Thông báo hệ thống cho Người dùng (Sinh viên, Giảng viên, Hội đồng, Admin)"""
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=255)
    message = models.TextField()
    # Đường dẫn điều hướng khi người dùng bấm vào thông báo
    action_url = models.CharField(max_length=255, blank=True, null=True)
    # Liên kết tới nhóm / nhóm GV / tài liệu liên quan (nếu có)
    # Các bảng legacy `app_group`, `app_supervisorofstudentgroup`, `app_document`
    # KHÔNG tồn tại trên Neon -> không tạo FK constraint ở tầng DB.
    related_group = models.ForeignKey(
        "Group", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="notifications", db_constraint=False,
    )
    related_supervisor_group = models.ForeignKey(
        "SupervisorOfStudentGroup", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="notifications", db_constraint=False,
    )
    related_document = models.ForeignKey(
        "Document", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="notifications", db_constraint=False,
    )
    notification_type = models.CharField(max_length=50, default="system")
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_notification"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"], condition=models.Q(is_read=False), name="idx_notif_unread_user_created"),
        ]
        verbose_name = "Thông báo"
        verbose_name_plural = "Danh sách Thông báo"

    def mark_as_read(self):
        self.is_read = True
        self.save(update_fields=["is_read"])

    def __str__(self):
        return f"Thông báo: {self.user.username} - {self.title}"


class SupervisorGroupChatMessage(models.Model):
    """Tin nhắn thảo luận chung giữa GVHD và các sinh viên cùng nhóm hướng dẫn (UTC Cohort)"""
    supervisor = models.ForeignKey(
        Supervisor, on_delete=models.CASCADE, related_name="group_chat_messages"
    )
    sender = models.ForeignKey(
        CustomUser, on_delete=models.CASCADE, related_name="sent_group_chat_messages"
    )
    message = models.TextField(blank=True, default="")
    attachment = models.FileField(upload_to="chat_attachments/", blank=True, null=True)
    attachment_name = models.CharField(max_length=255, blank=True, null=True)
    attachment_type = models.CharField(max_length=100, blank=True, null=True)
    attachment_size = models.PositiveIntegerField(blank=True, null=True)
    reactions = models.JSONField(default=dict, blank=True)
    reply_to = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="replies"
    )
    is_pinned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_supervisorgroupchatmessage"
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["reply_to"], name="idx_chatmsg_reply_to"),
        ]
        verbose_name = "Tin nhắn nhóm GVHD"
        verbose_name_plural = "Danh sách Tin nhắn nhóm GVHD"

    def __str__(self):
        return f"[{self.supervisor}] {self.sender.username}: {self.message[:30]}"


class BatchMilestone(models.Model):
    """Mốc thời gian chi tiết theo từng giai đoạn của một Đợt đồ án"""
    batch = models.ForeignKey(AcademicBatch, on_delete=models.CASCADE, related_name="milestones")
    name = models.CharField(max_length=255)
    stage_number = models.PositiveSmallIntegerField(default=1)
    start_date = models.DateTimeField(null=True, blank=True)
    end_date = models.DateTimeField(null=True, blank=True)
    description = models.TextField(blank=True, default="")
    order_index = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_batchmilestone"
        ordering = ["order_index", "start_date", "id"]
        verbose_name = "Mốc thời gian đợt đồ án"
        verbose_name_plural = "Danh sách Mốc thời gian đợt đồ án"

    def __str__(self):
        return f"{self.batch.batch_code} - GĐ{self.stage_number}: {self.name}"


class DefenseMinutesSignature(models.Model):
    """Chữ ký xác nhận Biên bản bảo vệ của từng thành viên Hội đồng"""
    council = models.ForeignKey(DefenseCouncil, on_delete=models.CASCADE, related_name="minutes_signatures")
    project = models.ForeignKey(GraduationProject, on_delete=models.CASCADE, related_name="minutes_signatures")
    member = models.ForeignKey(CouncilMember, on_delete=models.CASCADE, related_name="minutes_signatures")
    signed_by = models.ForeignKey(
        CustomUser,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="defense_minutes_signatures",
    )
    note = models.CharField(max_length=255, blank=True, default="")
    signed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_defenseminutessignature"
        unique_together = ("project", "member")
        ordering = ["signed_at", "id"]
        verbose_name = "Chữ ký biên bản bảo vệ"
        verbose_name_plural = "Danh sách Chữ ký biên bản bảo vệ"

    def __str__(self):
        return f"Chữ ký {self.member_id} - Đề tài #{self.project_id}"


class SecurityPolicy(models.Model):
    """Cấu hình chính sách bảo mật động lưu CSDL"""
    policy_key = models.CharField(max_length=64, unique=True)
    label = models.CharField(max_length=255)
    policy_value = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    updated_by = models.ForeignKey(
        CustomUser,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="updated_security_policies",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_securitypolicy"
        ordering = ["policy_key"]
        verbose_name = "Chính sách bảo mật"
        verbose_name_plural = "Danh sách Chính sách bảo mật"

    def __str__(self):
        return f"{self.policy_key}={self.policy_value}"


class UserSessionLog(models.Model):
    """Theo dõi phiên đăng nhập JWT phục vụ giám sát và thu hồi từ xa"""
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name="session_logs")
    token_jti = models.CharField(max_length=128, db_index=True)
    portal = models.CharField(max_length=32, default="portal")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        CustomUser,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="revoked_session_logs",
    )
    revoke_reason = models.CharField(max_length=255, blank=True, default="")
    last_seen_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "app_usersessionlog"
        ordering = ["-created_at", "-id"]
        verbose_name = "Phiên đăng nhập"
        verbose_name_plural = "Danh sách Phiên đăng nhập"

    def __str__(self):
        return f"Session {self.user.username} ({'ACTIVE' if self.is_active else 'REVOKED'})"



# ==============================================================================
# COMPATIBILITY LAYER: UNMANAGED LEGACY MODELS (Zero DB Tables Created on Neon)
# ==============================================================================
try:
    from .legacy_models import *  # noqa: F401, F403
except ImportError:
    pass

# Tính năng mở rộng: phiên bản bài nộp, rubric, lịch, lưu trữ đồ án
from .feature_models import *  # noqa: F401, F403, E402


# ==============================================================================
# GĐ6 MỞ RỘNG: LỊCH SỬ ĐIỂM, NỘI DUNG BIÊN BẢN, PHÚC KHẢO / BẢO VỆ LẠI
# (Bảng dùng chung giữa Client & Admin backend - giữ nội dung 2 file giống hệt)
# ==============================================================================

class ScoreChangeLog(models.Model):
    """Lịch sử mọi thay đổi điểm GĐ6 (chỉ ghi thêm, không sửa/xoá)."""
    CHANGE_TYPE_CHOICES = (
        ("COUNCIL_SCORE", "Điểm thành viên Hội đồng"),
        ("SUPERVISOR_SCORE", "Điểm GVHD"),
        ("REVIEWER_SCORE", "Điểm GVPB"),
        ("FINAL_GRADE", "Điểm tổng kết"),
        ("COUNCIL_LOCK", "Khoá điểm Hội đồng"),
        ("COUNCIL_UNLOCK", "Mở khoá điểm Hội đồng"),
        ("COUNCIL_REOPEN", "Mở lại Hội đồng (Admin)"),
        ("OUTCOME", "Kết luận Hội đồng"),
        ("RE_DEFENSE", "Bảo vệ lại"),
    )
    project = models.ForeignKey(
        GraduationProject, on_delete=models.CASCADE, null=True, blank=True, related_name="score_change_logs"
    )
    council = models.ForeignKey(
        DefenseCouncil, on_delete=models.SET_NULL, null=True, blank=True, related_name="score_change_logs"
    )
    member = models.ForeignKey(
        CouncilMember, on_delete=models.SET_NULL, null=True, blank=True, related_name="score_change_logs"
    )
    changed_by = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="score_change_logs"
    )
    change_type = models.CharField(max_length=32, choices=CHANGE_TYPE_CHOICES)
    old_value = models.TextField(blank=True, default="")
    new_value = models.TextField(blank=True, default="")
    reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "app_scorechangelog"
        ordering = ["-created_at", "-id"]
        verbose_name = "Lịch sử thay đổi điểm"
        verbose_name_plural = "Lịch sử thay đổi điểm"

    @classmethod
    def record(cls, change_type, project=None, council=None, member=None, changed_by=None,
               old=None, new=None, reason=""):
        import json as _json

        def _dump(v):
            if v is None:
                return ""
            if isinstance(v, str):
                return v
            return _json.dumps(v, ensure_ascii=False, default=str)

        if changed_by is not None and not getattr(changed_by, "pk", None):
            changed_by = None
        return cls.objects.create(
            change_type=change_type, project=project, council=council, member=member,
            changed_by=changed_by, old_value=_dump(old), new_value=_dump(new), reason=reason or "",
        )

    def __str__(self):
        return f"{self.change_type} #{self.pk}"


class DefenseMinutes(models.Model):
    """Nội dung Biên bản bảo vệ của từng sinh viên (Thư ký / Chủ tịch ghi)."""
    project = models.OneToOneField(GraduationProject, on_delete=models.CASCADE, related_name="defense_minutes")
    council = models.ForeignKey(
        DefenseCouncil, on_delete=models.SET_NULL, null=True, blank=True, related_name="defense_minutes"
    )
    questions = models.TextField(blank=True, default="")
    answers = models.TextField(blank=True, default="")
    conclusion = models.TextField(blank=True, default="")
    updated_by = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="edited_defense_minutes"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_defenseminutes"
        verbose_name = "Nội dung biên bản bảo vệ"
        verbose_name_plural = "Nội dung biên bản bảo vệ"

    def __str__(self):
        return f"Biên bản đồ án #{self.project_id}"


class GradeAppeal(models.Model):
    """Đơn phúc khảo điểm / xin bảo vệ lại của sinh viên."""
    APPEAL_TYPE_CHOICES = (
        ("REVIEW", "Phúc khảo điểm"),
        ("RE_DEFENSE", "Xin bảo vệ lại"),
    )
    STATUS_CHOICES = (
        ("PENDING", "Chờ xử lý"),
        ("APPROVED", "Chấp nhận"),
        ("REJECTED", "Từ chối"),
    )
    project = models.ForeignKey(GraduationProject, on_delete=models.CASCADE, related_name="grade_appeals")
    requested_by = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="grade_appeals"
    )
    appeal_type = models.CharField(max_length=20, choices=APPEAL_TYPE_CHOICES, default="REVIEW")
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="PENDING", db_index=True)
    decision_note = models.TextField(blank=True, default="")
    decided_by = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name="decided_grade_appeals"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_gradeappeal"
        ordering = ["-created_at", "-id"]
        verbose_name = "Đơn phúc khảo / bảo vệ lại"
        verbose_name_plural = "Đơn phúc khảo / bảo vệ lại"

    def __str__(self):
        return f"{self.appeal_type} #{self.pk} ({self.status})"


class StoredMediaFile(models.Model):
    """Bản sao dự phòng tệp tải lên trong DB dùng chung (khi chưa bật S3/R2 trên Render)."""
    path = models.CharField(max_length=500, unique=True, db_index=True)
    content = models.BinaryField()
    content_type = models.CharField(max_length=120, blank=True, default="application/octet-stream")
    size = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_storedmediafile"
        verbose_name = "Tệp lưu trữ dự phòng"
        verbose_name_plural = "Danh sách Tệp lưu trữ dự phòng"

    def __str__(self):
        return f"{self.path} ({self.size} bytes)"

from . import views_features as vf
from . import views_gd6 as gd6
from django.urls import path
from .views_group_management import (
    RecruitingGroupsAPIView,
    CreateStudentGroupAPIView,
    MyStudentGroupAPIView,
    RequestToJoinGroupAPIView,
    MySentJoinRequestsAPIView,
    ApproveJoinRequestAPIView,
    RejectJoinRequestAPIView,
    KickGroupMemberAPIView,
    LeaveGroupAPIView,
    DisbandGroupAPIView,
    TransferLeadershipAPIView,
    UpdateTopicProposalAPIView,
    SupervisorTopicReviewAPIView,
    RenameStudentGroupAPIView,
)
from .views_utc import (
    StudentSurveyAPIView,
    StudentGraduationProjectAPIView,
    StudentOutlineSubmissionAPIView,
    StudentWeeklyReportAPIView,
    StudentSupervisionLogsAPIView,
    StudentTasksAPIView,
    StudentMarkTaskCompletedAPIView,
    SupervisorGraduationProjectsAPIView,
    SupervisorMyBatchesAPIView,
    SupervisorOutlineReviewAPIView,
    SupervisorOutlineGroupReviewListAPIView,
    SupervisorWeeklyFeedbackAPIView,
    SupervisorDefenseEvaluationAPIView,
    SupervisorSupervisionLogsAPIView,
    SupervisorTasksAPIView,
    SupervisorBroadcastAnnouncementAPIView,
    ReviewerAssignedProjectsAPIView,
    ReviewerSubmitEvaluationAPIView,
    CouncilMyCouncilsAPIView,
    CouncilLiveDefenseSessionAPIView,
    CouncilSubmitScoreAPIView,
    CouncilToggleLockAPIView,
    CouncilFinalizeScoresAPIView,
    CouncilChairSetDefenseStatusAPIView,
    CouncilSecretaryRemindScoringAPIView,
    CouncilScheduleDefenseAPIView,
    CouncilConflictCheckAPIView,
    CouncilAssignProjectAPIView,
    CouncilAssignMemberAPIView,
    GlobalSearchAPIView,
    RunAllocationAlgorithmAPIView,
    ProposedAllocationListAPIView,
    OverrideAllocationAPIView,
    FinalizeAllocationAPIView,
    TopicDraftAPIView,
    TopicReSubmitAPIView,
    SupervisorConfirmTopicAPIView,
    AdminApproveTopicAPIView,
    ExportOutlinePdfAPIView,
    UploadSignedOutlineAPIView,
    CheckThesisEligibilityAPIView,
    ForceApproveThesisAPIView,
    StudentTaskDeliverableSubmitAPIView,
    SupervisorReviewTaskAPIView,
    SupervisorConfirmStage5CompletionAPIView,
    CouncilMinutesPdfExportAPIView,
    BatchFinalGradesExcelExportAPIView,
    StudentDeferralRequestAPIView,
    AdminReviewDeferralRequestAPIView,
    AdminDeferralRequestListAPIView,
    BatchCreateAPIView,
    CloseBatchAPIView,
    ReopenBatchAPIView,
    BatchProgressAPIView,
    StudentImportAPIView,
    AcademicGradesImportAPIView,
    AssignMemberAPIView,
)
from .views_supervisor_group_chat import (
    SupervisorGroupChatMessageReactionAPIView,
    SupervisorGroupChatMessagePinAPIView,
    SupervisorGroupInfoAPIView,
    SupervisorGroupChatMessagesAPIView,
    SupervisorGroupChatMessageDeleteAPIView,
)
from .views import (
    GroupRequestView,
    StudentLoginView,
    StudentsListView,
    StudentProfileView,
    ChangePasswordView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
    CookieTokenRefreshAPIView,
    CookieLogoutAPIView,
    WebSocketTicketAPIView,
    AdminUserManagementAPIView,
    AdminSecurityCenterAPIView,
    ProjectCategoriesView,
    ProjectAPIVIEW,
    SupervisorStudentCommentsAPIView,
    SendSupervisorRequestAPIView,
    SupervisorResponseAPIView,
    SupervisorLoginAPIView,
    CommitteeMemberLoginAPIView,
    SupervisorProfileView,
    GroupComments,
    CommitteeMemberProfileView,
    ListSuperisorAPIView,
    DocumentUploadAPIView,
    GroupDetailView,
    ScopeDocumentEvaluationCriteriaView,
    PanelAPIView,
    CommitteeMemberPanelDetailAPIView,
    CommitteeMemberGroupsAPIView,
    ProjectDetailAPiView,
    SupervisorStudentDetailAPIView,
    CommitteeMemberTemplatesAPIView,
    DocumentRequirementListCreateAPIView,
    DocumentRequirementDetailAPIView,
    SRSEvaluationSupervisorView,
    SRSEvaluationCommitteeMemberView,
    SDDEvaluationCommitteeMemberView,
    SDDEvaluationSupervisorView,
    Evaluation3SupervisorView,
    Evaluation3CommitteeMemberView,
    Evaluation4CommitteeMemberView,
    Evaluation4SupervisorView,
    ChatRoomAPIView,
    GetGroupRequestView,
    ExportReportAPIView,
    ConsolidatedEvaluationExportAPIView,
    ProjectDeleteAPIView,
    DocumentDeleteAPIView,
    DocumentSubmitToCommitteeAPIView,
    ChatMessageDeleteAPIView,
    SupervisorDocumentsAPIView,
    # Notification views
    NotificationListAPIView,
    NotificationUnreadCountAPIView,
    NotificationMarkReadAPIView,
    NotificationDetailAPIView,
    NotificationDeleteAllAPIView,
    NotificationPreferenceAPIView,
    # Analytics views
    SupervisorAnalyticsAPIView,
    CommitteeMemberAnalyticsAPIView,
    # Audit log views
    AuditLogListAPIView,
    AuditLogGroupAPIView,
    AuditLogStatsAPIView,
    AuditLogExportAPIView,
    DocumentCommentListCreateAPIView,
    SupervisorDocumentsBulkDownloadAPIView,
    # External Examiner views
    ExternalExaminerLoginAPIView,
    ExternalExaminerProfileAPIView,
    ExternalExaminerDashboardAPIView,
    ExternalExaminerListAPIView,
    ExternalGroupListCreateAPIView,
    ExternalGroupDetailAPIView,
    ExternalGroupAssignedStudentsAPIView,
    AvailableGroupsForExternalAPIView,
    ExternalGroupAssignmentCreateAPIView,
    ExternalGroupAssignmentDeleteAPIView,
    ExternalEvaluationListAPIView,
    ExternalEvaluationCreateAPIView,
    ExternalEvaluationDetailAPIView,
    StudentExternalEvaluationAPIView,
    EvaluationScheduleListCreateAPIView,
    EvaluationScheduleDetailAPIView,
    # Bug Report & Feedback
    BugReportAPIView,
    # Admin Dashboard
    admin_dashboard,
)
from .views_media import (
    GetSignedMediaUrlAPIView,
    SecureMediaDownloadView,
    DocumentSecureDownloadView,
    TemplateSecureDownloadView,
)
from .views_auth_sso import GoogleSSOLoginAPIView
from .views_enhancements import (
    BatchMilestonesPublicAPIView,
    SupervisorDeferralFeedbackAPIView,
    AdminCreateDeferralAPIView,
    DefenseMinutesSignAPIView,
    RoleHomeSummaryAPIView,
)


urlpatterns = [
    # UTC Single Sign-On (Google OAuth2 for @utc.edu.vn)
    path("auth/google/", GoogleSSOLoginAPIView.as_view(), name="google-sso-login"),
    path("auth/sso/google/", GoogleSSOLoginAPIView.as_view(), name="sso-google-login"),
    # Admin Dashboard & Management (staff/admin only)
    path("admin/dashboard/", admin_dashboard, name="admin-dashboard"),
    path("admin/users/", AdminUserManagementAPIView.as_view(), name="admin-users-list"),
    path("admin/users/<int:pk>/", AdminUserManagementAPIView.as_view(), name="admin-user-detail"),
    path("admin/security-center/", AdminSecurityCenterAPIView.as_view(), name="admin-security-center"),
    # Authentication & Tokens
    path("token/refresh/", CookieTokenRefreshAPIView.as_view(), name="token-refresh"),
    path("token/logout/", CookieLogoutAPIView.as_view(), name="token-logout"),
    path("ws-ticket/", WebSocketTicketAPIView.as_view(), name="ws-ticket"),
    path("student/login/", StudentLoginView.as_view(), name="student-login"),
    path("student/profile/", StudentProfileView.as_view(), name="student-profile"),
    path(
        "supervisor/login/", SupervisorLoginAPIView.as_view(), name="supervisor-login"
    ),
    path(
        "supervisor/profile/",
        SupervisorProfileView.as_view(),
        name="supervisor-profile",
    ),
    path(
        "committee_member/login/",
        CommitteeMemberLoginAPIView.as_view(),
        name="committee-member-login",
    ),
    path(
        "committee_member/profile/",
        CommitteeMemberProfileView.as_view(),
        name="committee-member-profile",
    ),
    path("change_password/", ChangePasswordView.as_view(), name="change_password"),
    path(
        "password/reset/",
        PasswordResetRequestView.as_view(),
        name="password-reset-request",
    ),
    path(
        "password/reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password-reset-confirm",
    ),
    path("listofstudents/", StudentsListView.as_view(), name="listofstudents"),
    path(
        "project/categories/",
        ProjectCategoriesView.as_view(),
        name="project-categories",
    ),
    path("groupmate/request/", GroupRequestView.as_view(), name="groupmate-request"),
    path(
        "groupmate/request/<int:pk>/",
        GetGroupRequestView.as_view(),
        name="groupmate-request",
    ),
    path("group/<int:pk>/", GroupDetailView.as_view(), name="group-detail"),
    path(
        "groupmate/<int:group>/comments/",
        GroupComments.as_view(),
        name="groupmate-comments",
    ),
    path("projects/list/", ProjectAPIVIEW.as_view(), name="projects-list"),
    path(
        "supervisor/list/",
        ListSuperisorAPIView.as_view(),
        name="supervisor-list",
    ),
    path(
        "supervisor/student/comments/",
        SupervisorStudentCommentsAPIView.as_view(),
        name="supervisor-student-comments",
    ),
    path(
        "supervisor/student/request/",
        SendSupervisorRequestAPIView.as_view(),
        name="supervisor-student-request",
    ),
    # Note: supervisor-student/<int:pk>/ is defined below with SupervisorStudentDetailAPIView
    path(
        "supervisor/student/response/",
        SupervisorResponseAPIView.as_view(),
        name="supervisor-student-response",
    ),
    path(
        "proposal-document/<str:document_type>/",
        DocumentUploadAPIView.as_view(),
        name="document-upload",
    ),
    path(
        "scope_document_evaluation_criteria/<int:pk>/",
        ScopeDocumentEvaluationCriteriaView.as_view(),
        name="scope-document-evaluation-criteria",
    ),
    path(
        "srs-evaluation-supervisor/<int:pk>/",
        SRSEvaluationSupervisorView.as_view(),
        name="srs-evaluation-supervisor",
    ),
    path(
        "srs-evaluation-committee-member/<int:pk>/",
        SRSEvaluationCommitteeMemberView.as_view(),
        name="srs-evaluation-committee-member",
    ),
    path(
        "sdd-evaluation-committee-member/<int:pk>/",
        SDDEvaluationCommitteeMemberView.as_view(),
        name="sdd-evaluation-committee-member",
    ),
    path(
        "sdd-evaluation-supervisor/<int:pk>/",
        SDDEvaluationSupervisorView.as_view(),
        name="sdd-evaluation-supervisor",
    ),
    path(
        "evaluation3-supervisor/<int:pk>/",
        Evaluation3SupervisorView.as_view(),
        name="evaluation3-supervisor",
    ),
    path(
        "evaluation3-committee-member/<int:pk>/",
        Evaluation3CommitteeMemberView.as_view(),
        name="evaluation3-committee-member",
    ),
    path(
        "evaluation4-supervisor/<int:pk>/",
        Evaluation4SupervisorView.as_view(),
        name="evaluation4-supervisor",
    ),
    path(
        "evaluation4-committee-member/<int:pk>/",
        Evaluation4CommitteeMemberView.as_view(),
        name="evaluation4-committee-member",
    ),
    path(
        "panel/<int:pk>/",
        PanelAPIView.as_view(),
        name="panel-detail",
    ),
    path(
        "committee-member/<int:pk>/",
        CommitteeMemberPanelDetailAPIView.as_view(),
        name="committee-member-detail",
    ),
    path(
        "committee-member/groups/",
        CommitteeMemberGroupsAPIView.as_view(),
        name="committee-member-groups",
    ),
    path(
        "project/<int:pk>/",
        ProjectDetailAPiView.as_view(),
        name="project-detail",
    ),
    path(
        "supervisor-student/<int:pk>/",
        SupervisorStudentDetailAPIView.as_view(),
        name="supervisor-student-detail",
    ),
    path(
        "srs_template/<str:template_type>/",
        CommitteeMemberTemplatesAPIView.as_view(),
        name="srs-template",
    ),
    path(
        "document-requirements/",
        DocumentRequirementListCreateAPIView.as_view(),
        name="document-requirements-list",
    ),
    path(
        "document-requirements/<int:pk>/",
        DocumentRequirementDetailAPIView.as_view(),
        name="document-requirements-detail",
    ),
    path("chatroom/", ChatRoomAPIView.as_view(), name="chatroom-detail"),
    path("supervisor-group/info/", SupervisorGroupInfoAPIView.as_view(), name="supervisor-group-info"),
    path("supervisor-group/messages/", SupervisorGroupChatMessagesAPIView.as_view(), name="supervisor-group-messages"),
    path("supervisor-group/messages/<int:pk>/", SupervisorGroupChatMessageDeleteAPIView.as_view(), name="supervisor-group-message-delete"),
    path("supervisor-group/messages/<int:pk>/react/", SupervisorGroupChatMessageReactionAPIView.as_view(), name="supervisor-group-message-react"),
    path("supervisor-group/messages/<int:pk>/pin/", SupervisorGroupChatMessagePinAPIView.as_view(), name="supervisor-group-message-pin"),
    path("export/report/", ExportReportAPIView.as_view(), name="export-report"),
    path("export/consolidated-report/", ConsolidatedEvaluationExportAPIView.as_view(), name="export-consolidated-report"),
    # Delete endpoints
    path(
        "projects/list/<int:pk>/",
        ProjectDeleteAPIView.as_view(),
        name="project-delete",
    ),
    path(
        "proposal-document/<str:document_type>/<int:pk>/",
        DocumentDeleteAPIView.as_view(),
        name="document-delete",
    ),
    path(
        "document-submit-to-committee/<str:document_type>/<int:pk>/",
        DocumentSubmitToCommitteeAPIView.as_view(),
        name="document-submit-to-committee",
    ),
    path(
        "chatroom/<int:pk>/",
        ChatMessageDeleteAPIView.as_view(),
        name="chatroom-message-delete",
    ),
    path(
        "supervisor/documents/",
        SupervisorDocumentsAPIView.as_view(),
        name="supervisor-documents",
    ),
    path(
        "supervisor/documents/bulk-download/",
        SupervisorDocumentsBulkDownloadAPIView.as_view(),
        name="supervisor-documents-bulk-download",
    ),
    path(
        "documents/<int:document_id>/comments/",
        DocumentCommentListCreateAPIView.as_view(),
        name="document-comments",
    ),
    # Notification endpoints
    path(
        "notifications/",
        NotificationListAPIView.as_view(),
        name="notifications-list",
    ),
    path(
        "notifications/unread-count/",
        NotificationUnreadCountAPIView.as_view(),
        name="notifications-unread-count",
    ),
    path(
        "notifications/mark-read/",
        NotificationMarkReadAPIView.as_view(),
        name="notifications-mark-read",
    ),
    path(
        "notifications/<int:pk>/",
        NotificationDetailAPIView.as_view(),
        name="notification-detail",
    ),
    path(
        "notifications/delete-all/",
        NotificationDeleteAllAPIView.as_view(),
        name="notifications-delete-all",
    ),
    path(
        "notifications/preferences/",
        NotificationPreferenceAPIView.as_view(),
        name="notification-preferences",
    ),
    # Analytics endpoints
    path(
        "supervisor/analytics/",
        SupervisorAnalyticsAPIView.as_view(),
        name="supervisor-analytics",
    ),
    path(
        "committee-member/analytics/",
        CommitteeMemberAnalyticsAPIView.as_view(),
        name="committee-member-analytics",
    ),
    # Audit log endpoints
    path(
        "audit-logs/",
        AuditLogListAPIView.as_view(),
        name="audit-logs-list",
    ),
    path(
        "audit-logs/group/<int:group_id>/",
        AuditLogGroupAPIView.as_view(),
        name="audit-logs-group",
    ),
    path(
        "audit-logs/stats/",
        AuditLogStatsAPIView.as_view(),
        name="audit-logs-stats",
    ),
    path(
        "audit-logs/export/",
        AuditLogExportAPIView.as_view(),
        name="audit-logs-export",
    ),
    
    # ==================== External Examiner URLs ====================
    
    # External Examiner Login
    path(
        "external/login/",
        ExternalExaminerLoginAPIView.as_view(),
        name="external-login",
    ),
    # External Examiner Profile
    path(
        "external/profile/",
        ExternalExaminerProfileAPIView.as_view(),
        name="external-profile",
    ),
    # External Examiner Dashboard
    path(
        "external/dashboard/",
        ExternalExaminerDashboardAPIView.as_view(),
        name="external-dashboard",
    ),
    # External Examiners List (for committee)
    path(
        "external/examiners/",
        ExternalExaminerListAPIView.as_view(),
        name="external-examiners-list",
    ),
    # External Groups
    path(
        "external/groups/",
        ExternalGroupListCreateAPIView.as_view(),
        name="external-groups-list-create",
    ),
    path(
        "external/groups/<int:pk>/",
        ExternalGroupDetailAPIView.as_view(),
        name="external-group-detail",
    ),
    path(
        "external/groups/<int:pk>/students/",
        ExternalGroupAssignedStudentsAPIView.as_view(),
        name="external-group-students",
    ),
    # Available groups for assignment
    path(
        "external/available-groups/",
        AvailableGroupsForExternalAPIView.as_view(),
        name="external-available-groups",
    ),
    # Assignments
    path(
        "external/assignments/",
        ExternalGroupAssignmentCreateAPIView.as_view(),
        name="external-assignment-create",
    ),
    path(
        "external/assignments/<int:pk>/",
        ExternalGroupAssignmentDeleteAPIView.as_view(),
        name="external-assignment-delete",
    ),
    # External Evaluations
    path(
        "external/evaluations/",
        ExternalEvaluationListAPIView.as_view(),
        name="external-evaluations-list",
    ),
    path(
        "external/evaluations/create/",
        ExternalEvaluationCreateAPIView.as_view(),
        name="external-evaluation-create",
    ),
    path(
        "external/evaluations/<int:pk>/",
        ExternalEvaluationDetailAPIView.as_view(),
        name="external-evaluation-detail",
    ),
    # Student view of external evaluation
    path(
        "student/external-evaluation/",
        StudentExternalEvaluationAPIView.as_view(),
        name="student-external-evaluation",
    ),
    # Evaluation Schedules
    path(
        "schedules/",
        EvaluationScheduleListCreateAPIView.as_view(),
        name="evaluation-schedules-list-create",
    ),
    path(
        "schedules/<int:pk>/",
        EvaluationScheduleDetailAPIView.as_view(),
        name="evaluation-schedule-detail",
    ),

    # Secure Media Download & Signed URLs
    path("media/get-signed-url/", GetSignedMediaUrlAPIView.as_view(), name="media-get-signed-url"),
    path("media/download-token/", GetSignedMediaUrlAPIView.as_view(), name="media-download-token"),
    path("media/download/<path:file_path>", SecureMediaDownloadView.as_view(), name="media-secure-download"),
    path("media/<path:file_path>", SecureMediaDownloadView.as_view(), name="app-media-direct-download"),
    path("doc_templates/<str:filename>/", TemplateSecureDownloadView.as_view(), name="app-template-download"),
    path("doc_templates/<str:filename>", TemplateSecureDownloadView.as_view(), name="app-template-download-noslash"),
    path("documents/<str:filename>/", DocumentSecureDownloadView.as_view(), name="app-document-download"),
    path("documents/<str:filename>", DocumentSecureDownloadView.as_view(), name="app-document-download-noslash"),
    path("chat_attachments/<str:filename>/", SecureMediaDownloadView.as_view(subfolder="chat_attachments"), name="app-chat-attachment-download"),
    path("chat_attachments/<str:filename>", SecureMediaDownloadView.as_view(subfolder="chat_attachments"), name="app-chat-attachment-download-noslash"),

    # Bug Reports & User Feedback
    path("bug-reports/", BugReportAPIView.as_view(), name="bug-reports"),

    # =========================================================================
    # UTC FACULTY OF IT GRADUATION THESIS WORKFLOW ENDPOINTS
    # =========================================================================
    path("student/survey/", StudentSurveyAPIView.as_view(), name="utc-student-survey"),
    path("student/graduation-project/", StudentGraduationProjectAPIView.as_view(), name="utc-student-graduation-project"),
    path("student/outline/submit/", StudentOutlineSubmissionAPIView.as_view(), name="utc-student-outline-submit"),
    path("student/weekly-reports/", StudentWeeklyReportAPIView.as_view(), name="utc-student-weekly-reports"),
    path("student/supervision-logs/", StudentSupervisionLogsAPIView.as_view(), name="utc-student-supervision-logs"),
    path("student/tasks/", StudentTasksAPIView.as_view(), name="utc-student-tasks"),
    path("student/tasks/<int:pk>/complete/", StudentMarkTaskCompletedAPIView.as_view(), name="utc-student-task-complete"),

    path("supervisor/my-batches/", SupervisorMyBatchesAPIView.as_view(), name="utc-supervisor-my-batches"),
    path("supervisor/graduation-projects/", SupervisorGraduationProjectsAPIView.as_view(), name="utc-supervisor-graduation-projects"),
    path("supervisor/outline/review/", SupervisorOutlineReviewAPIView.as_view(), name="utc-supervisor-outline-review"),
    path("supervisor/outline-reviews/", SupervisorOutlineReviewAPIView.as_view(), name="utc-supervisor-outline-reviews-alias"),
    path("supervisor/outline-group-reviews/", SupervisorOutlineGroupReviewListAPIView.as_view(), name="utc-supervisor-outline-group-reviews"),
    path("supervisor/weekly-feedback/", SupervisorWeeklyFeedbackAPIView.as_view(), name="utc-supervisor-weekly-feedback"),
    path("supervisor/defense-evaluation/", SupervisorDefenseEvaluationAPIView.as_view(), name="utc-supervisor-defense-evaluation"),
    path("supervisor/supervision-logs/", SupervisorSupervisionLogsAPIView.as_view(), name="utc-supervisor-supervision-logs"),
    path("supervisor/tasks/", SupervisorTasksAPIView.as_view(), name="utc-supervisor-tasks"),
    path("supervisor/tasks/<int:pk>/", SupervisorTasksAPIView.as_view(), name="utc-supervisor-task-detail"),

    path("reviewer/assigned-projects/", ReviewerAssignedProjectsAPIView.as_view(), name="utc-reviewer-assigned-projects"),
    path("reviewer/submit-evaluation/", ReviewerSubmitEvaluationAPIView.as_view(), name="utc-reviewer-submit-evaluation"),

    path("council/my-councils/", CouncilMyCouncilsAPIView.as_view(), name="utc-council-my-councils"),
    path("council/live-session/", CouncilLiveDefenseSessionAPIView.as_view(), name="utc-council-live-session"),
    path("council/submit-score/", CouncilSubmitScoreAPIView.as_view(), name="utc-council-submit-score"),
    path("council/scores/submit/", CouncilSubmitScoreAPIView.as_view(), name="utc-council-scores-submit"),
    path("council/toggle-lock/", CouncilToggleLockAPIView.as_view(), name="utc-council-toggle-lock"),
    path("council/finalize-scores/", CouncilFinalizeScoresAPIView.as_view(), name="utc-council-finalize-scores"),
    path("council/<int:council_id>/finalize-scores/", CouncilFinalizeScoresAPIView.as_view(), name="utc-council-finalize-scores-detail"),
    path("council/scores/aggregate/", CouncilFinalizeScoresAPIView.as_view(), name="utc-council-scores-aggregate"),

    # =========================================================================
    # STUDENT CAPSTONE GROUP MANAGEMENT ENDPOINTS (15 FEATURES)
    # =========================================================================
    path("student-groups/recruiting/", RecruitingGroupsAPIView.as_view(), name="student-groups-recruiting"),
    path("student-groups/create/", CreateStudentGroupAPIView.as_view(), name="student-groups-create"),
    path("student-groups/my-group/", MyStudentGroupAPIView.as_view(), name="student-groups-my-group"),
    path("student-groups/<int:group_id>/join-request/", RequestToJoinGroupAPIView.as_view(), name="student-groups-join-request"),
    path("student-groups/my-join-requests/", MySentJoinRequestsAPIView.as_view(), name="student-groups-my-join-requests"),
    path("student-groups/join-requests/<int:request_id>/approve/", ApproveJoinRequestAPIView.as_view(), name="student-groups-join-approve"),
    path("student-groups/join-requests/<int:request_id>/reject/", RejectJoinRequestAPIView.as_view(), name="student-groups-join-reject"),
    path("student-groups/kick-member/", KickGroupMemberAPIView.as_view(), name="student-groups-kick-member"),
    path("student-groups/leave/", LeaveGroupAPIView.as_view(), name="student-groups-leave"),
    path("student-groups/disband/", DisbandGroupAPIView.as_view(), name="student-groups-disband"),
    path("student-groups/transfer-leadership/", TransferLeadershipAPIView.as_view(), name="student-groups-transfer-leadership"),
    path("student-groups/update-topic/", UpdateTopicProposalAPIView.as_view(), name="student-groups-update-topic"),
    path("student-groups/<int:group_id>/topic-review/", SupervisorTopicReviewAPIView.as_view(), name="student-groups-topic-review"),
    path("student-groups/rename/", RenameStudentGroupAPIView.as_view(), name="student-groups-rename"),
    path("supervisor/broadcast-announcement/", SupervisorBroadcastAnnouncementAPIView.as_view(), name="utc-supervisor-broadcast-announcement"),
    path("council/chair/set-defense-status/", CouncilChairSetDefenseStatusAPIView.as_view(), name="utc-council-chair-defense-status"),
    path("council/remind-scoring/", CouncilSecretaryRemindScoringAPIView.as_view(), name="utc-council-remind-scoring"),
    path("council/<int:council_id>/schedule/", CouncilScheduleDefenseAPIView.as_view(), name="utc-council-schedule-defense"),
    path("council/schedule/", CouncilScheduleDefenseAPIView.as_view(), name="utc-council-schedule-defense-alias"),
    path("council/conflicts/", CouncilConflictCheckAPIView.as_view(), name="utc-council-conflicts"),
    path("council/assign-project/", CouncilAssignProjectAPIView.as_view(), name="utc-council-assign-project"),
    path("council/assign-member/", CouncilAssignMemberAPIView.as_view(), name="utc-council-assign-member"),
    path("council/assign-members/", CouncilAssignMemberAPIView.as_view(), name="utc-council-assign-members"),
    path("council/assign-reviewer/", CouncilAssignMemberAPIView.as_view(), name="utc-council-assign-reviewer"),

    # =========================================================================
    # UTC 6-PHASE SPECIFICATION NEW WORKFLOW ENDPOINTS
    # =========================================================================
    # Phase 1: Batch Setup & Student Import (TC_031, TC_032, TC_033)
    path("batch/create/", BatchCreateAPIView.as_view(), name="utc-batch-create"),
    path("batches/create/", BatchCreateAPIView.as_view(), name="utc-batches-create"),
    path("admin/batches/<int:pk>/close/", CloseBatchAPIView.as_view(), name="utc-admin-batches-close"),
    path("admin/batches/<int:pk>/reopen/", ReopenBatchAPIView.as_view(), name="utc-admin-batches-reopen"),
    path("batches/<int:pk>/close/", CloseBatchAPIView.as_view(), name="utc-batches-close"),
    path("batches/<int:pk>/reopen/", ReopenBatchAPIView.as_view(), name="utc-batches-reopen"),
    path("batches/progress/", BatchProgressAPIView.as_view(), name="utc-batches-progress"),
    path("batches/milestones/", BatchMilestonesPublicAPIView.as_view(), name="utc-batches-milestones"),
    path("students/import/", StudentImportAPIView.as_view(), name="utc-students-import"),
    path("student/import/", StudentImportAPIView.as_view(), name="utc-student-import"),
    path("academic/grades/import/", AcademicGradesImportAPIView.as_view(), name="utc-academic-grades-import"),
    path("students/grades/import/", AcademicGradesImportAPIView.as_view(), name="utc-students-grades-import"),
    path("academic-clearance/import-grades/", AcademicGradesImportAPIView.as_view(), name="utc-academic-clearance-import-grades"),

    # Phase 2: Allocation Optimization & Override
    path("allocation/run-algorithm/", RunAllocationAlgorithmAPIView.as_view(), name="utc-allocation-run-algorithm"),
    path("allocation/proposed-list/", ProposedAllocationListAPIView.as_view(), name="utc-allocation-proposed-list"),
    path("allocation/override/", OverrideAllocationAPIView.as_view(), name="utc-allocation-override"),
    path("graduation-project/allocation/override/", OverrideAllocationAPIView.as_view(), name="utc-grad-project-allocation-override"),
    path("allocation/finalize/", FinalizeAllocationAPIView.as_view(), name="utc-allocation-finalize"),

    # Phase 3: Topic Draft & Outline PDF
    path("graduation-project/topic-draft/", TopicDraftAPIView.as_view(), name="utc-topic-draft"),
    path("graduation-project/re-submit/", TopicReSubmitAPIView.as_view(), name="utc-topic-resubmit"),
    path("graduation-project/resubmit/", TopicReSubmitAPIView.as_view(), name="utc-topic-resubmit-alias"),
    path("project/re-submit/", TopicReSubmitAPIView.as_view(), name="utc-project-resubmit"),
    path("graduation-project/confirm-topic/", SupervisorConfirmTopicAPIView.as_view(), name="utc-supervisor-confirm-topic"),
    path("graduation-project/admin-approve-topic/", AdminApproveTopicAPIView.as_view(), name="utc-admin-approve-topic"),
    path("graduation-project/<int:pk>/export-outline-pdf/", ExportOutlinePdfAPIView.as_view(), name="utc-export-outline-pdf"),
    path("project/<int:pk>/export-outline-pdf/", ExportOutlinePdfAPIView.as_view(), name="utc-project-export-outline-pdf"),
    path("graduation-project/<int:pk>/upload-signed-outline/", UploadSignedOutlineAPIView.as_view(), name="utc-upload-signed-outline"),
    path("project/<int:pk>/upload-signed-outline/", UploadSignedOutlineAPIView.as_view(), name="utc-project-upload-signed-outline"),

    # Phase 4: Thesis Eligibility & Force Approve
    path("graduation-project/<int:pk>/check-eligibility/", CheckThesisEligibilityAPIView.as_view(), name="utc-check-thesis-eligibility"),
    path("project/<int:pk>/check-eligibility/", CheckThesisEligibilityAPIView.as_view(), name="utc-project-check-thesis-eligibility"),
    path("graduation-project/<int:pk>/force-approve/", ForceApproveThesisAPIView.as_view(), name="utc-force-approve-thesis"),

    # Phase 5: Task Deliverables & Review
    path("student/tasks/<int:pk>/submit-deliverable/", StudentTaskDeliverableSubmitAPIView.as_view(), name="utc-student-task-submit-deliverable"),
    path("supervisor/tasks/<int:pk>/review/", SupervisorReviewTaskAPIView.as_view(), name="utc-supervisor-task-review"),
    path("supervisor/projects/<int:pk>/complete-stage-5/", SupervisorConfirmStage5CompletionAPIView.as_view(), name="utc-supervisor-complete-stage-5"),

    # Phase 6: Minutes PDF & Final Grades Excel Export + Digital Signatures
    path("council/<int:council_id>/export-minutes-pdf/", CouncilMinutesPdfExportAPIView.as_view(), name="utc-council-export-minutes-pdf"),
    path("council/<int:council_id>/minutes-signatures/", DefenseMinutesSignAPIView.as_view(), name="utc-council-minutes-signatures"),
    # GĐ6 mở rộng
    path("council/projects/<int:project_id>/outcome/", gd6.CouncilProjectOutcomeAPIView.as_view(), name="gd6-council-outcome"),
    path("council/projects/<int:project_id>/minutes/", gd6.CouncilProjectMinutesAPIView.as_view(), name="gd6-council-minutes"),
    path("council/projects/<int:project_id>/score-history/", gd6.ProjectScoreHistoryAPIView.as_view(), name="gd6-score-history"),
    path("council/reorder/", gd6.CouncilReorderProjectsAPIView.as_view(), name="gd6-council-reorder"),
    path("student/revision/", gd6.StudentRevisionAPIView.as_view(), name="gd6-student-revision"),
    path("student/appeals/", gd6.StudentGradeAppealAPIView.as_view(), name="gd6-student-appeals"),
    path("supervisor/projects/<int:project_id>/approve-revision/", gd6.SupervisorApproveRevisionAPIView.as_view(), name="gd6-supervisor-approve-revision"),
    path("batch/<int:batch_id>/export-final-grades-excel/", BatchFinalGradesExcelExportAPIView.as_view(), name="utc-batch-export-final-grades-excel"),

    # Deferral Branch (FLOW_24)
    path("student/deferral-request/", StudentDeferralRequestAPIView.as_view(), name="utc-student-deferral-request"),
    path("supervisor/deferral-request/<int:pk>/feedback/", SupervisorDeferralFeedbackAPIView.as_view(), name="utc-supervisor-deferral-feedback"),
    path("admin/deferrals/", AdminCreateDeferralAPIView.as_view(), name="utc-admin-create-deferral"),
    path("admin/deferral-request/list/", AdminDeferralRequestListAPIView.as_view(), name="utc-admin-deferral-request-list"),
    path("admin/deferral-requests/", AdminDeferralRequestListAPIView.as_view(), name="utc-admin-deferral-requests"),
    path("admin/deferral-request/<int:pk>/review/", AdminReviewDeferralRequestAPIView.as_view(), name="utc-admin-review-deferral-request"),
    path("deferral-request/<int:pk>/review/", AdminReviewDeferralRequestAPIView.as_view(), name="utc-deferral-request-review-alias"),
    path("faculty/deferral-request/<int:pk>/review/", AdminReviewDeferralRequestAPIView.as_view(), name="utc-faculty-deferral-request-review"),

    path("global-search/", GlobalSearchAPIView.as_view(), name="global-search"),
    path("dashboard/home-summary/", RoleHomeSummaryAPIView.as_view(), name="dashboard-home-summary"),

    # Tính năng mở rộng (views_features.py)
    path("graduation-project/<int:pk>/submissions/", vf.ProjectSubmissionVersionsAPIView.as_view(), name="project-submission-versions"),
    path("submissions/<int:pk>/similarity-check/", vf.SubmissionSimilarityRecheckAPIView.as_view(), name="submission-similarity-recheck"),
    path("submissions/<int:pk>/supervisor-review/", vf.SubmissionSupervisorReviewAPIView.as_view(), name="submission-supervisor-review"),
    path("topics/similarity-check/", vf.TopicSimilarityCheckAPIView.as_view(), name="topic-similarity-check"),
    path("rubrics/", vf.RubricListCreateAPIView.as_view(), name="rubric-list-create"),
    path("graduation-project/<int:pk>/rubric-scores/", vf.ProjectRubricScoreAPIView.as_view(), name="project-rubric-scores"),
    path("rubric-scores/<int:pk>/unlock/", vf.RubricScoreUnlockAPIView.as_view(), name="rubric-score-unlock"),
    path("graduation-project/<int:pk>/score-discrepancy/", vf.ProjectScoreDiscrepancyAPIView.as_view(), name="project-score-discrepancy"),
    path("analytics/score-discrepancies/", vf.BatchScoreDiscrepancyAPIView.as_view(), name="batch-score-discrepancies"),
    path("analytics/faculty/", vf.FacultyAnalyticsAPIView.as_view(), name="faculty-analytics"),
    path("lecturer/workload/", vf.LecturerWorkloadAPIView.as_view(), name="lecturer-workload"),
    path("calendar/my.ics", vf.MyCalendarICSAPIView.as_view(), name="calendar-my-ics"),
    path("calendar/feed-token/", vf.CalendarFeedTokenAPIView.as_view(), name="calendar-feed-token"),
    path("calendar/feed/<str:token>.ics", vf.CalendarFeedAPIView.as_view(), name="calendar-feed"),
    path("archive/", vf.ThesisArchiveListAPIView.as_view(), name="thesis-archive-list"),
    path("admin/archive/", vf.AdminArchiveListAPIView.as_view(), name="admin-archive-list"),
    path("admin/archive/<int:pk>/", vf.AdminArchiveUpdateAPIView.as_view(), name="admin-archive-update"),
    path("graduation-project/<int:pk>/archive/", vf.ArchiveProjectAPIView.as_view(), name="thesis-archive-project"),
    path("admin/data-retention/preview/", vf.DataRetentionPreviewAPIView.as_view(), name="data-retention-preview"),
    path("admin/data-retention/apply/", vf.AdminDataRetentionApplyAPIView.as_view(), name="data-retention-apply"),
]

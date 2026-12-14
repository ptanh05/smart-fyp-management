import { notify, notifyError, confirmDialog, promptDialog } from '../utils/notify';
import React, { useState, useEffect, useMemo } from 'react';
import { approveRevision } from '../services/gd6Api';
import { TablePagination } from './TablePagination';
import { getRelativeTime, formatDateVN, getTodayDateStr } from '../utils/dateUtils';
import { useModalGuard } from '../utils/modalHooks';
import { apiService, apiClient } from '../services/api';
import { safeExternalUrl } from '../utils/safeUrl';
import {
  calculateStageCounts,
  getHighestStudentStage,
  getProjectStageNumber,
  resolveBatchWorkflowStageNumber,
} from '../utils/graduationStages';
import { SupervisorOfferedTopics } from './SupervisorOfferedTopics';
import { UTCCouncilLiveDefenseView } from './UTCCouncilLiveDefenseView';
import { SubmissionVersionsPanel } from './FeatureExtensions';
import { useBatchProgress } from '../contexts/BatchProgressContext';
import DocumentViewerModal from './DocumentViewerModal';
import './UTCSupervisorGraduationView.css';

import { API_BASE_URL as API_BASE } from '../services/api';

export type SupervisorGradTab = 'students' | 'survey' | 'outlines' | 'weekly' | 'supervision' | 'eval' | 'council_defense' | 'reviewer_schedule' | 'reviewer' | 'deferrals';

type WeeklyRatingValue = 'GOOD' | 'ACCEPTABLE' | 'LATE' | 'UNSATISFACTORY';

const VALID_WEEKLY_RATINGS: ReadonlySet<string> = new Set([
  'GOOD',
  'ACCEPTABLE',
  'LATE',
  'UNSATISFACTORY',
]);

const extractAttachmentFileName = (fileUrl?: string | null): string => {
  if (!fileUrl) return 'Tệp đính kèm';
  const raw = fileUrl.split('/').pop()?.split('?')[0] || 'Tệp đính kèm';
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
};

const formatDateTimeVN = (iso?: string | null): string => {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return formatDateVN(iso);
  const time = date.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
  return `${formatDateVN(date)} ${time}`;
};

const getWeeklyRatingBadgeClass = (rating?: string): string => {
  switch (rating) {
    case 'GOOD':
      return 'bg-emerald-50 text-emerald-800 border-emerald-300';
    case 'ACCEPTABLE':
      return 'bg-blue-50 text-blue-800 border-blue-300';
    case 'LATE':
      return 'bg-amber-50 text-amber-800 border-amber-300';
    case 'UNSATISFACTORY':
      return 'bg-rose-50 text-rose-800 border-rose-300';
    default:
      return 'bg-white text-slate-700 border-slate-200';
  }
};

const SUPERVISOR_TAB_STAGES: Partial<Record<SupervisorGradTab, number>> = {
  students: 1,
  survey: 2,
  outlines: 3,
  weekly: 4,
  supervision: 5,
  eval: 6,
};

export interface UTCSupervisorGraduationViewProps {
  initialTab?: SupervisorGradTab;
  onSubtabChange?: (tab: SupervisorGradTab) => void;
  onProjectsLoaded?: (projects: any[]) => void;
  batches?: any[];
  selectedBatchId?: number | null;
  onBatchChange?: (batchId: number) => void;
}

export const UTCSupervisorGraduationView: React.FC<UTCSupervisorGraduationViewProps> = ({
  initialTab,
  onSubtabChange,
  onProjectsLoaded,
  batches: controlledBatches,
  selectedBatchId: controlledBatchId,
  onBatchChange,
}) => {
  const { progress: batchProgress } = useBatchProgress();
  const [activeTab, setActiveTab] = useState<SupervisorGradTab>(initialTab || 'students');
  const [projects, setProjects] = useState<any[]>([]);
  const [reviewerProjects, setReviewerProjects] = useState<any[]>([]);
  const [myCouncils, setMyCouncils] = useState<any[]>([]);
  const [selectedCouncilId, setSelectedCouncilId] = useState<number | null>(null);
  const [outlineReviews, setOutlineReviews] = useState<any[]>([]);

  // Document Viewer Modal State
  const [viewerOpen, setViewerOpen] = useState(false);
  const [viewerUrl, setViewerUrl] = useState('');
  const [viewerTitle, setViewerTitle] = useState('');
  const [viewerType, setViewerType] = useState('Đề cương ĐATN');

  const handleOpenViewer = (url: string, title?: string, type?: string) => {
    if (!url) {
      notify.warning('Không tìm thấy tệp tài liệu.');
      return;
    }
    setViewerUrl(url);
    setViewerTitle(title || 'Xem tệp Đề cương ĐATN');
    setViewerType(type || 'Đề cương ĐATN');
    setViewerOpen(true);
  };
  const [deferralRequests, setDeferralRequests] = useState<any[]>([]);
  const [reviewingDeferral, setReviewingDeferral] = useState(false);
  const [adminTopicModal, setAdminTopicModal] = useState<any>(null);
  const [adminTopicNotes, setAdminTopicNotes] = useState('');
  const [adminTopicSubmitting, setAdminTopicSubmitting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [batches, setBatches] = useState<any[]>([]);
  const [selectedBatchId, setSelectedBatchId] = useState<number | 'all'>('all');
  const [loadingBatches, setLoadingBatches] = useState(true);
  const effectiveBatches = controlledBatches ?? batches;
  const effectiveBatchId = controlledBatchId ?? (selectedBatchId === 'all' ? null : selectedBatchId);
  const selectedBatch = effectiveBatches.find((batch: any) => batch.id === effectiveBatchId);
  const myBatchCouncils = useMemo(() => {
    if (!effectiveBatchId) return myCouncils;
    return myCouncils.filter((c) => Number(c.batch_id) === Number(effectiveBatchId));
  }, [myCouncils, effectiveBatchId]);

  useEffect(() => {
    apiService
      .getMyCouncils()
      .then((list) => {
        setMyCouncils(Array.isArray(list) ? list : []);
      })
      .catch(() => {
        setMyCouncils([]);
      });
  }, []);

  useEffect(() => {
    if (myBatchCouncils.length > 0) {
      setSelectedCouncilId((prev) =>
        prev && myBatchCouncils.some((c) => c.council_id === prev) ? prev : myBatchCouncils[0].council_id
      );
    } else {
      setSelectedCouncilId(null);
    }
  }, [myBatchCouncils]);

  const progressMatchesSelectedBatch = Number(batchProgress?.batch?.id) === Number(effectiveBatchId);
  const officialBatchStage = resolveBatchWorkflowStageNumber(
    selectedBatch?.current_stage || (progressMatchesSelectedBatch ? batchProgress?.batch?.current_stage : null),
    null
  );
  const rawBatchStage = progressMatchesSelectedBatch
    ? resolveBatchWorkflowStageNumber(
        selectedBatch?.current_stage || batchProgress?.batch?.current_stage,
        batchProgress?.current_stage_number
      )
    : officialBatchStage;
  const currentBatchStage = myBatchCouncils.length > 0 ? Math.max(rawBatchStage, 6) : rawBatchStage;
  const activeStageNumber = SUPERVISOR_TAB_STAGES[activeTab];

  const stageCounts = useMemo(() => {
    const batchProjects = effectiveBatchId
      ? projects.filter((p) => {
          const bId = typeof p.batch === 'object' ? p.batch?.id : p.batch;
          return !bId || Number(bId) === Number(effectiveBatchId);
        })
      : projects;
    return calculateStageCounts(batchProjects);
  }, [projects, effectiveBatchId]);

  const highestStudentStage = useMemo(() => getHighestStudentStage(stageCounts), [stageCounts]);
  const effectiveUnlockedStage = Math.min(6, Math.max(currentBatchStage, highestStudentStage));
  const displaySupervisorStage = Math.min(6, Math.max(rawBatchStage, highestStudentStage));

  const isBatchEnded = Boolean(selectedBatch?.is_closed || selectedBatch?.current_stage === 'COMPLETED');
  const stageStudentCount = activeStageNumber ? (stageCounts?.[activeStageNumber] ?? 0) : 0;
  // Giai đoạn chỉ bị coi là kết thúc đối với Giảng viên khi:
  // 1) Toàn bộ đợt đồ án đã chính thức kết thúc/khóa (COMPLETED hoặc is_closed), HOẶC
  // 2) Đối với GĐ 1-3: Đợt đã chuyển sang giai đoạn sau VÀ không còn sinh viên nào cần xử lý ở giai đoạn này.
  // 3) GĐ4 quản lý bản nháp; GĐ5 gồm báo cáo tuần, Task board và nhật ký thực hiện,
  //    chỉ kết thúc khi đợt/sinh viên đã chính thức chuyển sang GĐ 6 (Bảo vệ) hoặc đợt đã đóng.
  const isViewingPastStage = Boolean(
    isBatchEnded ||
    (activeStageNumber && (
      (activeStageNumber <= 3 && activeStageNumber < currentBatchStage && stageStudentCount === 0) ||
      (activeStageNumber >= 4 && activeStageNumber <= 5 && currentBatchStage >= 6 && (stageCounts[4] || 0) === 0 && (stageCounts[5] || 0) === 0)
    ))
  );

  useEffect(() => {
    const activeStage = SUPERVISOR_TAB_STAGES[activeTab];
    const isStageAllowed = activeStage ? activeStage <= effectiveUnlockedStage : true;
    if (activeStage && !isStageAllowed) {
      const fallbackTabs: Record<number, SupervisorGradTab> = {
        1: 'students', 2: 'survey', 3: 'outlines', 4: 'weekly', 5: 'supervision', 6: 'eval',
      };
      const fallbackTab = fallbackTabs[effectiveUnlockedStage] || 'students';
      setActiveTab(fallbackTab);
      onSubtabChange?.(fallbackTab);
    }
  }, [activeTab, effectiveUnlockedStage, onSubtabChange]);

  // Sync with initialTab prop if changed from outside
  useEffect(() => {
    if (initialTab) {
      setActiveTab(initialTab);
    }
  }, [initialTab]);

  const handleSelectTab = (tab: SupervisorGradTab) => {
    setActiveTab(tab);
    setStudentPage(1);
    if (onSubtabChange) {
      onSubtabChange(tab);
    }
  };

  // A completed stage remains visible as history. Projects that have advanced
  // still appear in their earlier-stage screens, whose controls are read-only.
  const projectsAtOrPastStage = (stage: number) =>
    projects.filter((project) => {
      if (effectiveBatchId) {
        const bId = typeof project.batch === 'object' ? project.batch?.id : project.batch;
        if (bId && Number(bId) !== Number(effectiveBatchId)) {
          return false;
        }
      }
      // workflow backend đã gộp giai đoạn đợt + đồ án (kể cả hoãn/đình chỉ),
      // nên GVHD thấy đúng số GĐ như Sinh viên và Admin.
      return getProjectStageNumber(project) >= stage;
    });
  const stage1Projects = projectsAtOrPastStage(1);
  const stage2Projects = projectsAtOrPastStage(2);
  const stage4Projects = projectsAtOrPastStage(4);
  // Giai đoạn 5 (Task board & Nhật ký): Cho phép GVHD quản lý và giao việc cho tất cả sinh viên
  // đã hoàn tất duyệt đề cương (từ GĐ 4 trở lên)
  const stage5Projects = projects.filter((project) => {
    if (effectiveBatchId) {
      const bId = typeof project.batch === 'object' ? project.batch?.id : project.batch;
      if (bId && Number(bId) !== Number(effectiveBatchId)) {
        return false;
      }
    }
    const st = getProjectStageNumber(project);
    return Math.max(st, currentBatchStage) >= 4;
  });
  const stage6Projects = projectsAtOrPastStage(6);

  // Outline reviews for MY OWN students must follow the same stage rule: only show
  // students currently in GĐ 3. Reviews assigned for students of other supervisors
  // cannot have their stage resolved from my project list, so keep the active ones.
  const stage3ProjectIds = useMemo(
    () => new Set(projectsAtOrPastStage(3).map((p) => Number(p.id))),
    [projects]
  );
  const ownProjectIds = useMemo(
    () => new Set(projects.map((p) => Number(p.id))),
    [projects]
  );
  const stage3OutlineReviews = useMemo(
    () =>
      outlineReviews.filter((r) => {
        const pid = Number(r.project);
        if (ownProjectIds.has(pid)) return stage3ProjectIds.has(pid);
        return !r.verdict || r.verdict === 'PENDING';
      }),
    [outlineReviews, stage3ProjectIds, ownProjectIds]
  );

  // Sorting & Pagination for Students Table
  const [sortField, setSortField] = useState<'student_name' | 'created_at' | 'supervisor_score' | null>(null);
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('asc');
  const [studentPage, setStudentPage] = useState(1);
  const [studentPageSize, setStudentPageSize] = useState(10);

  // Outline Review Modal
  const [selectedProject, setSelectedProject] = useState<any>(null);
  const [verdict, setVerdict] = useState<'APPROVED' | 'REVISION_REQUIRED' | 'REJECTED'>('APPROVED');
  const [outlineComments, setOutlineComments] = useState('');
  const [showOutlineModal, setShowOutlineModal] = useState(false);

  // Weekly Feedback Modal
  const [selectedReport, setSelectedReport] = useState<any>(null);
  const [selectedReportProject, setSelectedReportProject] = useState<any>(null);
  const [weeklyRating, setWeeklyRating] = useState<WeeklyRatingValue>('GOOD');
  const [weeklyFeedback, setWeeklyFeedback] = useState('');
  const [showWeeklyModal, setShowWeeklyModal] = useState(false);

  const openWeeklyReviewModal = (report: any, project: any) => {
    setSelectedReport(report);
    setSelectedReportProject(project);
    const initialRating: WeeklyRatingValue = VALID_WEEKLY_RATINGS.has(report?.supervisor_rating)
      ? (report.supervisor_rating as WeeklyRatingValue)
      : 'GOOD';
    setWeeklyRating(initialRating);
    setWeeklyFeedback(report?.supervisor_feedback || '');
    setShowWeeklyModal(true);
  };

  const handleDownloadWeeklyFile = async (fileUrl: string, fileName: string) => {
    try {
      await apiService.downloadFile(fileUrl, fileName);
    } catch (err: any) {
      notifyError('Lỗi tải tệp đính kèm', err);
    }
  };

  // Supervisor Defense Evaluation Modal
  const [showEvalModal, setShowEvalModal] = useState(false);
  const [evalScore, setEvalScore] = useState('');
  const [evalFeedback, setEvalFeedback] = useState('');
  const [isEligible, setIsEligible] = useState(true);

  // Reviewer Score Modal
  const [showReviewerModal, setShowReviewerModal] = useState(false);
  const [revScore, setRevScore] = useState('');
  const [revFeedback, setRevFeedback] = useState('');
  const [revVerdict, setRevVerdict] = useState<'APPROVED' | 'CONDITIONAL' | 'REJECTED'>('APPROVED');

  // Supervision Meeting Logs & Tasks Modal State
  const [approvingRevisionId, setApprovingRevisionId] = useState<number | null>(null);

  const handleApproveRevision = async (projectId: number, approved: boolean) => {
    const note = approved
      ? (prompt('Ghi chú duyệt chỉnh sửa (tùy chọn):') ?? '')
      : (prompt('Lý do từ chối chỉnh sửa:') ?? '');
    if (!approved && !note.trim()) {
      notify.warning('Vui lòng nhập lý do từ chối.');
      return;
    }
    try {
      setApprovingRevisionId(projectId);
      const res = await approveRevision(projectId, { approved, note: note.trim() });
      notify.success(res.message || (approved ? 'Đã duyệt chỉnh sửa!' : 'Đã từ chối chỉnh sửa.'));
      await fetchData();
    } catch (err: any) {
      notifyError('Lỗi duyệt chỉnh sửa', err);
    } finally {
      setApprovingRevisionId(null);
    }
  };

  const [showSupervisionModal, setShowSupervisionModal] = useState(false);
  const [supervisionProject, setSupervisionProject] = useState<any>(null);
  const [supervisionLogs, setSupervisionLogs] = useState<any[]>([]);
  const [supervisionTasks, setSupervisionTasks] = useState<any[]>([]);
  const [supervisionSubTab, setSupervisionSubTab] = useState<'logs' | 'tasks'>('tasks');
  const [loadingSupervision, setLoadingSupervision] = useState(false);

  // New Log Form State
  const [meetingDate, setMeetingDate] = useState(new Date().toISOString().split('T')[0]);
  const [meetingTime, setMeetingTime] = useState('09:00 - 10:30');
  const [meetingType, setMeetingType] = useState<'OFFLINE' | 'ONLINE'>('OFFLINE');
  const [locationOrLink, setLocationOrLink] = useState('');
  const [contentDiscussed, setContentDiscussed] = useState('');
  const [supervisorNotes, setSupervisorNotes] = useState('');
  const [nextMeetingPlan, setNextMeetingPlan] = useState('');
  const [savingLog, setSavingLog] = useState(false);
  const [showAddLogForm, setShowAddLogForm] = useState(false);

  // Next week task assignment in meeting log form (Feature 5)
  const [logAssignTask, setLogAssignTask] = useState(false);
  const [logTaskTitle, setLogTaskTitle] = useState('');
  const [logTaskDesc, setLogTaskDesc] = useState('');
  const [logTaskDueDate, setLogTaskDueDate] = useState('');
  const [logTaskPriority, setLogTaskPriority] = useState<'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT'>('MEDIUM');

  // New Task Form State
  const [taskTitle, setTaskTitle] = useState('');
  const [taskDesc, setTaskDesc] = useState('');
  const [taskDueDate, setTaskDueDate] = useState('');
  const [taskPriority, setTaskPriority] = useState<'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT'>('MEDIUM');
  const [savingTask, setSavingTask] = useState(false);
  const [showAddTaskForm, setShowAddTaskForm] = useState(false);

  // Topic Confirmation Modal State (Phase 3)
  const [selectedTopicProject, setSelectedTopicProject] = useState<any>(null);
  const [topicConfirmVi, setTopicConfirmVi] = useState('');
  const [topicConfirmEn, setTopicConfirmEn] = useState('');
  const [confirmingTopic, setConfirmingTopic] = useState(false);
  const [showTopicConfirmModal, setShowTopicConfirmModal] = useState(false);

  // Task Review Modal State (Phase 5)
  const [selectedTaskForReview, setSelectedTaskForReview] = useState<any>(null);
  const [taskReviewVerdict, setTaskReviewVerdict] = useState<'ACCEPTED' | 'REVISION_REQUIRED'>('ACCEPTED');
  const [taskReviewNotes, setTaskReviewNotes] = useState('');
  const [reviewingTask, setReviewingTask] = useState(false);
  const [showTaskReviewModal, setShowTaskReviewModal] = useState(false);
  const [confirmingStage5ProjectId, setConfirmingStage5ProjectId] = useState<number | null>(null);

  // Deferral Feedback Modal State (GVHD góp ý đơn bảo lưu)
  const [deferralFeedbackReq, setDeferralFeedbackReq] = useState<any>(null);
  const [deferralFeedbackText, setDeferralFeedbackText] = useState('');
  const [savingDeferralFeedback, setSavingDeferralFeedback] = useState(false);


  // Modal Guards with ESC & dirty form protection
  const outlineGuard = useModalGuard({
    isOpen: showOutlineModal,
    onClose: () => setShowOutlineModal(false),
    isDirty: Boolean(outlineComments.trim()),
  });

  const initialWeeklyRating: WeeklyRatingValue = VALID_WEEKLY_RATINGS.has(selectedReport?.supervisor_rating)
    ? (selectedReport.supervisor_rating as WeeklyRatingValue)
    : 'GOOD';

  const weeklyGuard = useModalGuard({
    isOpen: showWeeklyModal && !viewerOpen,
    onClose: () => setShowWeeklyModal(false),
    isDirty: Boolean(
      selectedReport &&
        (weeklyFeedback.trim() !== (selectedReport.supervisor_feedback || '').trim() ||
          weeklyRating !== initialWeeklyRating)
    ),
  });

  const evalGuard = useModalGuard({
    isOpen: showEvalModal,
    onClose: () => setShowEvalModal(false),
    isDirty: Boolean(evalScore !== '' || evalFeedback.trim()),
  });

  const reviewerGuard = useModalGuard({
    isOpen: showReviewerModal,
    onClose: () => setShowReviewerModal(false),
    isDirty: Boolean(revScore !== '' || revFeedback.trim()),
  });

  const supervisionGuard = useModalGuard({
    isOpen: showSupervisionModal,
    onClose: () => setShowSupervisionModal(false),
    isDirty: Boolean(contentDiscussed.trim() || supervisorNotes.trim() || taskTitle.trim() || taskDesc.trim()),
  });

  // Sorting & Pagination Helpers
  const handleSort = (field: 'student_name' | 'created_at' | 'supervisor_score') => {
    if (sortField === field) {
      setSortDirection((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortField(field);
      setSortDirection('asc');
    }
    setStudentPage(1);
  };

  const renderSortIcon = (field: 'student_name' | 'created_at' | 'supervisor_score') => {
    if (sortField !== field) {
      return <span style={{ color: '#64748b', marginLeft: '4px', fontSize: '11px' }}>⇅</span>;
    }
    return sortDirection === 'asc' ? (
      <span style={{ color: '#38bdf8', marginLeft: '4px', fontWeight: 'bold', fontSize: '11px' }}>▲</span>
    ) : (
      <span style={{ color: '#38bdf8', marginLeft: '4px', fontWeight: 'bold', fontSize: '11px' }}>▼</span>
    );
  };

  const sortedProjects = useMemo(() => {
    if (!sortField) return stage1Projects;
    return [...stage1Projects].sort((a, b) => {
      let valA = a[sortField];
      let valB = b[sortField];

      if (sortField === 'student_name') {
        const strA = (valA || a.student_name || '').toString();
        const strB = (valB || b.student_name || '').toString();
        const cmp = strA.localeCompare(strB, 'vi', { sensitivity: 'base' });
        return sortDirection === 'asc' ? cmp : -cmp;
      }

      if (sortField === 'created_at') {
        const timeA = valA ? new Date(valA).getTime() : 0;
        const timeB = valB ? new Date(valB).getTime() : 0;
        return sortDirection === 'asc' ? timeA - timeB : timeB - timeA;
      }

      if (sortField === 'supervisor_score') {
        const numA = valA !== null && valA !== undefined ? Number(valA) : -1;
        const numB = valB !== null && valB !== undefined ? Number(valB) : -1;
        return sortDirection === 'asc' ? numA - numB : numB - numA;
      }

      return 0;
    });
  }, [stage1Projects, sortField, sortDirection]);

  const paginatedProjects = useMemo(() => {
    const start = (studentPage - 1) * studentPageSize;
    return sortedProjects.slice(start, start + studentPageSize);
  }, [sortedProjects, studentPage, studentPageSize]);

  const getHeaders = () => {
    const token = localStorage.getItem('access_token');
    return token ? { Authorization: `Bearer ${token}` } : {};
  };

  const fetchBatches = async () => {
    try {
      setLoadingBatches(true);
      const res = await apiClient.get(`${API_BASE}/supervisor/my-batches/`, { headers: getHeaders() }).catch(() => null);
      if (res?.data) {
        setBatches(res.data);
        // Auto-select batch đang mở gần nhất (nếu có)
        const activeBatch = res.data.find((b: any) => b.is_active && !b.is_closed);
        if (activeBatch) {
          setSelectedBatchId(activeBatch.id);
          localStorage.setItem('supervisor_selected_batch_id', String(activeBatch.id));
        }
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoadingBatches(false);
    }
  };

  const fetchData = async () => {
    try {
      setLoading(true);
      if (!effectiveBatchId) {
        setProjects([]);
        setReviewerProjects([]);
        setOutlineReviews([]);
        onProjectsLoaded?.([]);
        return;
      }
      const batchParam = `?batch_id=${effectiveBatchId}`;
      const [projRes, revRes, outRes, defRes] = await Promise.all([
        apiClient.get(`${API_BASE}/supervisor/graduation-projects/${batchParam}`, { headers: getHeaders() }).catch(() => null),
        apiClient.get(`${API_BASE}/reviewer/assigned-projects/${batchParam}`, { headers: getHeaders() }).catch(() => null),
        apiClient.get(`${API_BASE}/supervisor/outline-group-reviews/${batchParam}`, { headers: getHeaders() }).catch(() => null),
        apiService.getAdminDeferralRequests().catch(() => []),
      ]);
      if (projRes?.data) {
        setProjects(projRes.data);
        if (onProjectsLoaded) {
          onProjectsLoaded(projRes.data);
        }
      }
      if (revRes?.data) setReviewerProjects(revRes.data);
      if (outRes?.data) setOutlineReviews(outRes.data);
      if (defRes) setDeferralRequests(Array.isArray(defRes) ? defRes : []);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (controlledBatches === undefined) fetchBatches();
    else setLoadingBatches(false);
  }, [controlledBatches]);

  useEffect(() => {
    fetchData();
  }, [effectiveBatchId]);

  const handleOpenSupervision = async (project: any) => {
    setSupervisionProject(project);
    setShowSupervisionModal(true);
    setLoadingSupervision(true);
    setShowAddLogForm(false);
    setShowAddTaskForm(false);
    try {
      const [logsRes, tasksRes] = await Promise.all([
        apiClient.get(`${API_BASE}/supervisor/supervision-logs/?project_id=${project.id}`, { headers: getHeaders() }).catch(() => null),
        apiClient.get(`${API_BASE}/supervisor/tasks/?project_id=${project.id}`, { headers: getHeaders() }).catch(() => null),
      ]);
      if (logsRes?.data) setSupervisionLogs(logsRes.data);
      if (tasksRes?.data) setSupervisionTasks(tasksRes.data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoadingSupervision(false);
    }
  };

  const handleCreateMeetingLog = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supervisionProject || !contentDiscussed) return;

    if (meetingType === 'ONLINE' && !locationOrLink.trim()) {
      notify.warning('Vui lòng nhập link cuộc họp trực tuyến Google Meet hoặc Zoom.');
      return;
    }

    if (logAssignTask && !logTaskTitle.trim()) {
      notify.warning('Vui lòng nhập tên công việc tuần tới nếu đã chọn giao việc.');
      return;
    }

    if (logAssignTask && logTaskDueDate) {
      const today = getTodayDateStr();
      if (logTaskDueDate < today) {
        notify.warning('Hạn nộp công việc tuần tới không thể là ngày trong quá khứ!');
        return;
      }
    }

    try {
      setSavingLog(true);
      const payload: any = {
        project_id: supervisionProject.id,
        meeting_date: meetingDate,
        meeting_time: meetingTime,
        meeting_type: meetingType,
        location_or_link: locationOrLink.trim(),
        content_discussed: contentDiscussed.trim(),
        supervisor_notes: supervisorNotes.trim(),
        next_meeting_plan: nextMeetingPlan.trim(),
      };

      if (logAssignTask && logTaskTitle.trim()) {
        payload.task_title = logTaskTitle.trim();
        payload.task_description = logTaskDesc.trim();
        payload.task_due_date = logTaskDueDate || null;
        payload.task_priority = logTaskPriority;
      }

      const res = await apiClient.post(
        `${API_BASE}/supervisor/supervision-logs/`,
        payload,
        { headers: getHeaders() }
      );
      notify.success(res.data?.message || 'Đã lưu nhật ký hướng dẫn và căn cứ đánh giá điểm quá trình thành công!');
      setContentDiscussed('');
      setSupervisorNotes('');
      setNextMeetingPlan('');
      setLocationOrLink('');
      setLogAssignTask(false);
      setLogTaskTitle('');
      setLogTaskDesc('');
      setLogTaskDueDate('');
      setShowAddLogForm(false);

      const [logsRes, tasksRes] = await Promise.all([
        apiClient.get(`${API_BASE}/supervisor/supervision-logs/?project_id=${supervisionProject.id}`, { headers: getHeaders() }),
        apiClient.get(`${API_BASE}/supervisor/tasks/?project_id=${supervisionProject.id}`, { headers: getHeaders() }),
      ]);
      if (logsRes?.data) setSupervisionLogs(logsRes.data);
      if (tasksRes?.data) setSupervisionTasks(tasksRes.data);
    } catch (err: any) {
      notifyError('Lỗi lưu nhật ký', err);
    } finally {
      setSavingLog(false);
    }
  };


  const handleCreateTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supervisionProject || !taskTitle) return;
    if (taskDueDate) {
      const today = getTodayDateStr();
      if (taskDueDate < today) {
        notify.warning('Hạn nộp (Deadline) không thể là ngày trong quá khứ!');
        return;
      }
    }
    try {
      setSavingTask(true);
      const res = await apiClient.post(
        `${API_BASE}/supervisor/tasks/`,
        {
          project_id: supervisionProject.id,
          title: taskTitle,
          description: taskDesc,
          due_date: taskDueDate || null,
          priority: taskPriority,
        },
        { headers: getHeaders() }
      );
      notify.success(res.data?.message || 'Đã giao nhiệm vụ cho sinh viên!');
      setTaskTitle('');
      setTaskDesc('');
      setTaskDueDate('');
      setShowAddTaskForm(false);
      const tasksRes = await apiClient.get(`${API_BASE}/supervisor/tasks/?project_id=${supervisionProject.id}`, { headers: getHeaders() });
      if (tasksRes?.data) setSupervisionTasks(tasksRes.data);
    } catch (err: any) {
      notifyError('Lỗi giao việc', err);
    } finally {
      setSavingTask(false);
    }
  };

  const handleDeleteTask = async (taskId: number) => {
    if (!(await confirmDialog('Bạn có chắc chắn muốn xóa nhiệm vụ này?', { danger: true, confirmText: 'Xóa' }))) return;
    try {
      await apiClient.delete(`${API_BASE}/supervisor/tasks/${taskId}/`, { headers: getHeaders() });
      setSupervisionTasks(supervisionTasks.filter((t) => t.id !== taskId));
    } catch (err: any) {
      notifyError('Lỗi xóa nhiệm vụ', err);
    }
  };

  const handleOpenTopicConfirm = (project: any) => {
    setSelectedTopicProject(project);
    setTopicConfirmVi(project.topic_title_vi || '');
    setTopicConfirmEn(project.topic_title_en || '');
    setShowTopicConfirmModal(true);
  };

  const handleConfirmTopic = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTopicProject || !topicConfirmVi.trim()) return;
    try {
      setConfirmingTopic(true);
      await apiService.confirmTopicBySupervisor({
        project_id: selectedTopicProject.id,
        topic_title_vi: topicConfirmVi.trim(),
        topic_title_en: topicConfirmEn.trim(),
      });
      notify.success('Đã xác nhận đề tài thành công! Chuyển trạng thái sang TOPIC_CONFIRMED.');
      setShowTopicConfirmModal(false);
      fetchData();
    } catch (err: any) {
      notifyError('Lỗi xác nhận đề tài', err);
    } finally {
      setConfirmingTopic(false);
    }
  };

  // FLOW_24: Khoa duyệt đơn xin bảo lưu đồ án
  const handleReviewDeferral = async (reqId: number, decision: 'APPROVED' | 'REJECTED') => {
    let notes = '';
    if (decision === 'REJECTED') {
      const promptNotes = await promptDialog('Vui lòng nhập lý do từ chối bảo lưu:', { title: 'Từ chối bảo lưu', placeholder: 'Lý do từ chối...', required: true, danger: true, confirmText: 'Từ chối' });
      if (promptNotes === null) return;
      notes = promptNotes.trim();
    }
    try {
      setReviewingDeferral(true);
      const res = await apiService.adminReviewDeferralRequest(reqId, {
        decision,
        admin_notes: notes || (decision === 'APPROVED' ? 'Khoa chấp thuận bảo lưu đồ án tốt nghiệp' : 'Không chấp thuận bảo lưu')
      });
      notify.success(res.message || 'Cập nhật trạng thái bảo lưu thành công! (Trạng thái đồ án: ' + (res.project?.status || 'DEFERRED') + ')');
      fetchData();
    } catch (err: any) {
      notifyError('Lỗi duyệt bảo lưu', err);
    } finally {
      setReviewingDeferral(false);
    }
  };

  const handleOpenDeferralFeedback = (req: any) => {
    setDeferralFeedbackReq(req);
    setDeferralFeedbackText(req.supervisor_feedback || '');
  };

  const handleSubmitDeferralFeedback = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!deferralFeedbackReq || savingDeferralFeedback) return;
    if (!deferralFeedbackText.trim()) {
      notify.error('Vui lòng nhập nội dung góp ý của GVHD.');
      return;
    }
    try {
      setSavingDeferralFeedback(true);
      const res = await apiService.submitSupervisorDeferralFeedback(
        deferralFeedbackReq.id,
        deferralFeedbackText.trim()
      );
      notify.success(res?.message || 'Đã lưu góp ý GVHD cho đơn bảo lưu.');
      setDeferralFeedbackReq(null);
      setDeferralFeedbackText('');
      fetchData();
    } catch (err: any) {
      notifyError('Lỗi gửi góp ý GVHD', err);
    } finally {
      setSavingDeferralFeedback(false);
    }
  };

  // FLOW_14 & TC_034: Khoa duyệt đề tài chính thức
  const handleAdminApproveTopic = async (project: any, decision: 'APPROVED' | 'REJECTED') => {
    if (decision === 'REJECTED') {
      setAdminTopicModal(project);
      setAdminTopicNotes('');
      return;
    }
    if (!(await confirmDialog(`Xác nhận Khoa phê duyệt chính thức đề tài cho sinh viên ${project.student_name}?`, { confirmText: 'Phê duyệt' }))) return;
    try {
      setAdminTopicSubmitting(true);
      const res = await apiService.adminApproveTopic({
        project_id: project.id,
        decision: 'APPROVED'
      });
      notify.success(res.message || 'Khoa đã phê duyệt đề tài chính thức thành công!');
      fetchData();
    } catch (err: any) {
      notifyError('Lỗi phê duyệt đề tài', err);
    } finally {
      setAdminTopicSubmitting(false);
    }
  };

  const handleSubmitAdminTopicReject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!adminTopicModal) return;
    // FLOW_14: Frontend validation - bắt buộc có lý do từ chối
    if (!adminTopicNotes.trim()) {
      notify.warning('Vui lòng nhập lý do từ chối hoặc yêu cầu chỉnh sửa đề tài! Không được để trống lý do.');
      return;
    }
    try {
      setAdminTopicSubmitting(true);
      const res = await apiService.adminApproveTopic({
        project_id: adminTopicModal.id,
        decision: 'REJECTED',
        notes: adminTopicNotes.trim()
      });
      notify.success(res.message || 'Khoa đã gửi yêu cầu chỉnh sửa đề tài thành công!');
      setAdminTopicModal(null);
      setAdminTopicNotes('');
      fetchData();
    } catch (err: any) {
      notifyError('Lỗi từ chối đề tài', err);
    } finally {
      setAdminTopicSubmitting(false);
    }
  };

  const handleOpenTaskReview = (task: any) => {
    setSelectedTaskForReview(task);
    setTaskReviewVerdict(task.review_verdict === 'REVISION_REQUIRED' ? 'REVISION_REQUIRED' : 'ACCEPTED');
    setTaskReviewNotes(task.supervisor_review_notes || '');
    setShowTaskReviewModal(true);
  };

  const handleSubmitTaskReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTaskForReview) return;
    try {
      setReviewingTask(true);
      await apiService.supervisorReviewTask(selectedTaskForReview.id, {
        verdict: taskReviewVerdict,
        supervisor_notes: taskReviewNotes.trim(),
      });
      notify.success('Đã lưu kết quả đánh giá nhiệm vụ thành công!');
      setShowTaskReviewModal(false);
      if (supervisionProject) {
        const tasksRes = await apiClient.get(`${API_BASE}/supervisor/tasks/?project_id=${supervisionProject.id}`, { headers: getHeaders() });
        if (tasksRes?.data) setSupervisionTasks(tasksRes.data);
      }
    } catch (err: any) {
      notifyError('Lỗi đánh giá nhiệm vụ', err);
    } finally {
      setReviewingTask(false);
    }
  };

  const handleConfirmStage5Completion = async (project: any) => {
    const confirmed = await confirmDialog(
      `Xác nhận sinh viên ${project.student_name} đã hoàn thành toàn bộ nhiệm vụ GĐ5 và chuyển sang GĐ6: Đánh giá & Bảo vệ?`,
      { confirmText: 'Xác nhận chuyển GĐ6' }
    );
    if (!confirmed) return;

    try {
      setConfirmingStage5ProjectId(project.id);
      const result = await apiService.confirmStage5Completion(project.id);
      notify.success(result.message || 'Đã xác nhận hoàn thành Giai đoạn 5 và mở Giai đoạn 6.');
      setShowSupervisionModal(false);
      await fetchData();
    } catch (err: any) {
      notifyError('Không thể hoàn tất Giai đoạn 5', err);
    } finally {
      setConfirmingStage5ProjectId(null);
    }
  };

  const handleReviewOutline = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProject) return;
    const isAlreadyApproved = selectedProject.verdict === 'APPROVED' || selectedProject.project_status === 'OUTLINE_APPROVED';
    const finalVerdict = isAlreadyApproved ? 'APPROVED' : verdict;
    try {
      await apiClient.post(
        `${API_BASE}/supervisor/outline/review/`,
        {
          project_id: selectedProject.id,
          verdict: finalVerdict,
          comments: outlineComments,
        },
        { headers: getHeaders()}
      );
      notify.success(
        isAlreadyApproved
          ? 'Đã cập nhật ý kiến & nhận xét cho Hội đồng Khoa!'
          : finalVerdict === 'APPROVED'
          ? 'GVHD đã chấp nhận đề cương. Hồ sơ đang chờ Khoa/Admin duyệt cuối.'
          : 'Đã cập nhật kết quả duyệt đề cương!'
      );
      setShowOutlineModal(false);
      fetchData();
    } catch (err: any) {
      notifyError('Lỗi', err);
    }
  };

  const handleFeedbackWeekly = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedReport) return;
    try {
      await apiClient.post(
        `${API_BASE}/supervisor/weekly-feedback/`,
        {
          report_id: selectedReport.id,
          rating: weeklyRating,
          feedback: weeklyFeedback,
        },
        { headers: getHeaders()}
      );
      notify.success('Đã lưu nhận xét và đánh giá tiến độ tuần!');
      setShowWeeklyModal(false);
      fetchData();
    } catch (err: any) {
      notifyError('Lỗi', err);
    }
  };

  const handleSupervisorEvaluation = async (isDraft: boolean = false) => {
    if (!selectedProject) return;
    if (evalScore === '' || isNaN(Number(evalScore))) {
      notify.warning('Vui lòng nhập điểm hướng dẫn hợp lệ (0 - 10).');
      return;
    }
    try {
      await apiClient.post(
        `${API_BASE}/supervisor/defense-evaluation/`,
        {
          project_id: selectedProject.id,
          supervisor_score: Number(evalScore),
          supervisor_feedback: evalFeedback,
          is_eligible_for_defense: isEligible,
          is_draft: isDraft,
        },
        { headers: getHeaders()}
      );
      if (isDraft) {
        notify.success('Đã lưu nháp phiếu đánh giá GVHD thành công! Điểm chưa được công bố cho sinh viên.');
      } else {
        notify.success('Đã lưu phiếu đánh giá GVHD chính thức thành công!');
      }
      setShowEvalModal(false);
      fetchData();
    } catch (err: any) {
      notifyError('Lỗi', err);
    }
  };

  const handleReviewerEvaluation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProject) return;
    try {
      await apiClient.post(
        `${API_BASE}/reviewer/submit-evaluation/`,
        {
          project_id: selectedProject.id,
          reviewer_score: Number(revScore),
          reviewer_feedback: revFeedback,
          reviewer_verdict: revVerdict,
        },
        { headers: getHeaders()}
      );
      notify.success('Đã lưu phiếu phản biện và kết luận thành công!');
      setShowReviewerModal(false);
      fetchData();
    } catch (err: any) {
      notifyError('Lỗi', err);
    }
  };

  if (loading) {
    return <div className="p-8 text-center text-slate-400">Đang tải danh sách sinh viên hướng dẫn...</div>;
  }

  const stage5TasksMissingProduct = supervisionTasks.filter(
    (task: any) => !(task.deliverable_file || task.deliverable_url)
  ).length;
  const stage5TasksMissingNotes = supervisionTasks.filter(
    (task: any) => !task.student_notes?.trim?.()
  ).length;
  const stage5TasksNotAccepted = supervisionTasks.filter(
    (task: any) => task.review_verdict !== 'ACCEPTED'
  ).length;
  const stage5InvalidTasks = supervisionTasks.filter(
    (task: any) =>
      task.review_verdict !== 'ACCEPTED' ||
      !(task.deliverable_file || task.deliverable_url) ||
      !task.student_notes?.trim?.()
  ).length;
  const stage5CompletionHint = supervisionTasks.length === 0
    ? 'Cần giao nhiệm vụ trước khi hoàn tất GĐ5'
    : stage5InvalidTasks > 0
    ? `Còn ${stage5InvalidTasks} nhiệm vụ chưa đủ điều kiện (${stage5TasksNotAccepted} chưa đánh giá Đạt, ${stage5TasksMissingProduct} thiếu sản phẩm, ${stage5TasksMissingNotes} thiếu ghi chú)`
    : 'Xác nhận sinh viên này hoàn thành GĐ5 và mở GĐ6';

  return (
    <div className="utc-supervisor-view space-y-6 animate-fadeIn">
      {/* Batch Selector - Responsive + Animation */}
      <div className="utc-batch-selector-box animate-slideDown">
        <div className="flex items-center gap-3">
          <div className="utc-batch-selector-icon">
            <span>📅</span>
          </div>
          <div>
            <h4 className="utc-batch-selector-title">Đợt Đồ Án</h4>
            <p className="utc-batch-selector-desc">Chọn đợt để xem sinh viên</p>
          </div>
        </div>
        <div className="utc-batch-selector-input-wrap">
          <select
            value={effectiveBatchId ?? ''}
            onChange={(e) => {
              const val = Number(e.target.value);
              setSelectedBatchId(val);
              onBatchChange?.(val);
              localStorage.setItem('supervisor_selected_batch_id', String(val));
            }}
            disabled={loadingBatches}
            className="utc-batch-selector-select"
          >
            {effectiveBatches.length === 0 && <option value="">Chưa có đợt được phân công</option>}
            {effectiveBatches.map((batch) => (
              <option key={batch.id} value={batch.id}>
                {batch.is_active && !batch.is_closed ? '🟢' : '⚫'} {batch.batch_code} - {batch.batch_name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Navigation Tabs (Aligned with 6 UTC Stages + Auxiliary Tabs) */}
      <div className="utc-supervisor-nav-card animate-fadeInUp">
        {/* Main 6 Stages Section */}
        <div className="utc-supervisor-nav-section">
          <div className="utc-supervisor-nav-header">
            <div className="utc-supervisor-nav-title-group">
              <span className="utc-supervisor-nav-title-icon">📌</span>
              <span className="utc-supervisor-nav-title">Tiến trình 6 Giai đoạn ĐATN</span>
            </div>
            <div
              className="utc-supervisor-stage-indicator"
              title={
                highestStudentStage > officialBatchStage
                  ? `Đợt chung đang ở GĐ ${officialBatchStage}/6, sinh viên hướng dẫn đã mở tới GĐ ${displaySupervisorStage}/6`
                  : `Đợt đang ở GĐ ${officialBatchStage}/6`
              }
            >
              <span className="utc-stage-indicator-dot" />
              <span>{highestStudentStage > officialBatchStage ? `Đợt GĐ ${officialBatchStage}/6 · Mở tới:` : 'Tiến độ đợt:'}</span>
              <strong className="utc-stage-indicator-badge">GĐ {displaySupervisorStage}/6</strong>
            </div>
          </div>
          <div className="utc-supervisor-tabs">
            {[
              { key: 'students' as SupervisorGradTab, number: 1, title: 'GĐ 1: Đề tài & Phân công', count: stageCounts[1] || 0, icon: '🎓' },
              { key: 'survey' as SupervisorGradTab, number: 2, title: 'GĐ 2: Khảo sát & Đề tài gợi ý', count: stageCounts[2] || 0, icon: '📝' },
              { key: 'outlines' as SupervisorGradTab, number: 3, title: 'GĐ 3: Duyệt Đề cương & Ký số', count: stageCounts[3] || 0, icon: '📄' },
              { key: 'weekly' as SupervisorGradTab, number: 4, title: 'GĐ 4: Bản nháp đồ án', count: stageCounts[4] || 0, icon: '📄' },
              { key: 'supervision' as SupervisorGradTab, number: 5, title: 'GĐ 5: Thực hiện & Báo cáo', count: stageCounts[5] || 0, icon: '📋' },
              { key: 'eval' as SupervisorGradTab, number: 6, title: 'GĐ 6: Đánh giá & Bảo vệ', count: stageCounts[6] || 0, icon: '🏆' },
            ].map((tab) => {
              const isLocked = Boolean(tab.number && tab.number > effectiveUnlockedStage);
              const isActive = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => {
                    if (isLocked) {
                      notify.warning(`Hiện mới mở tới GĐ ${displaySupervisorStage}. Giai đoạn ${tab.number} chưa có sinh viên mở khóa.`);
                      return;
                    }
                    handleSelectTab(tab.key);
                  }}
                  className={`utc-supervisor-tab-btn ${isActive ? 'active' : ''} ${isLocked ? 'locked' : ''}`}
                  disabled={isLocked}
                  title={isLocked ? `Chưa mở: Hiện mới mở tới GĐ ${displaySupervisorStage}` : `${tab.title} (${tab.count} SV)`}
                >
                  <span className="utc-tab-icon">{isLocked ? '🔒' : tab.icon}</span>
                  <span className="utc-tab-title">{tab.title}</span>
                  <span className={`utc-tab-badge ${tab.count > 0 ? 'has-count' : 'is-zero'} ${isLocked ? 'is-locked-badge' : ''}`}>
                    {tab.count} SV
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Auxiliary Tabs Section (Reviewer & Deferrals) */}
        <div className="utc-supervisor-nav-section utc-auxiliary-section">
          <div className="utc-supervisor-nav-header">
            <div className="utc-supervisor-nav-title-group">
              <span className="utc-supervisor-nav-title-icon">⚡</span>
              <span className="utc-supervisor-nav-title">Nghiệp vụ bổ sung</span>
            </div>
          </div>
          <div className="utc-supervisor-tabs">
            {[
              { key: 'council_defense' as SupervisorGradTab, title: 'Hội đồng Bảo vệ & Chấm thi', count: myBatchCouncils.length, icon: '🏛️' },
              { key: 'reviewer_schedule' as SupervisorGradTab, title: 'Lịch Phản biện', count: reviewerProjects.filter((p) => p.defense_schedule).length, icon: '🗓️' },
              { key: 'reviewer' as SupervisorGradTab, title: 'Đồ án Phản biện', count: reviewerProjects.length, icon: '🔍' },
              { key: 'deferrals' as SupervisorGradTab, title: 'Đơn Bảo lưu', count: deferralRequests.length, icon: '📋' },
            ].map((tab) => {
              const isActive = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => handleSelectTab(tab.key)}
                  className={`utc-supervisor-tab-btn utc-aux-tab-btn ${isActive ? 'active' : ''}`}
                  title={`${tab.title} (${tab.count})`}
                >
                  <span className="utc-tab-icon">{tab.icon}</span>
                  <span className="utc-tab-title">{tab.title}</span>
                  <span className={`utc-tab-badge ${tab.count > 0 ? 'has-count' : 'is-zero'}`}>
                    {tab.count}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {isViewingPastStage && activeStageNumber && (
        <div className="utc-past-stage-banner rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm font-semibold text-amber-900">
          🔒 Giai đoạn {activeStageNumber} đã kết thúc. Thầy/Cô có thể xem lại dữ liệu nhưng các thao tác cập nhật, duyệt và gửi mới đã bị khóa.
        </div>
      )}

      <div
        className="utc-supervisor-stage-content"
        aria-label={isViewingPastStage && activeStageNumber ? `Giai đoạn ${activeStageNumber} ở chế độ chỉ xem` : undefined}
        style={{ border: 0, margin: 0, padding: 0, minWidth: 0, width: '100%' }}
      >

      {/* Tab 1: Students List */}
      {activeTab === 'students' && (
        <div className="utc-supervisor-card space-y-4 animate-fadeInUp">
          <div className="utc-supervisor-card-header">
            <h3 className="utc-supervisor-card-title">
              <span>📋</span> Danh sách Sinh viên Giai đoạn 1 - Đề tài & Phân công ({stage1Projects.length})
            </h3>
            <span className="text-xs text-slate-500">
              💡 Bấm vào tiêu đề cột <b>"Tên"</b>, <b>"Ngày tạo"</b>, <b>"Điểm số"</b> để sắp xếp Tăng dần / Giảm dần.
            </span>
          </div>

          {stage1Projects.length === 0 ? (
            <div className="utc-supervisor-empty-box">
              <h4>Chưa có sinh viên nào ở Giai đoạn 1</h4>
              <p>Danh sách sinh viên phân công sẽ xuất hiện tại đây khi bắt đầu đợt đồ án.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="m-stagger utc-supervisor-table">
                <thead>
                  <tr>
                    <th className="p-3">MSSV</th>
                    <th
                      className="p-3 cursor-pointer select-none hover:text-[#2D469E] transition"
                      onClick={() => handleSort('student_name')}
                      title="Bấm để sắp xếp theo Tên sinh viên"
                    >
                      Tên {renderSortIcon('student_name')}
                    </th>
                    <th
                      className="p-3 cursor-pointer select-none hover:text-[#2D469E] transition"
                      onClick={() => handleSort('created_at')}
                      title="Bấm để sắp xếp theo Ngày tạo"
                    >
                      Ngày tạo {renderSortIcon('created_at')}
                    </th>
                    <th
                      className="p-3 cursor-pointer select-none hover:text-blue-400 transition"
                      onClick={() => handleSort('supervisor_score')}
                      title="Bấm để sắp xếp theo Điểm số"
                    >
                      Điểm số {renderSortIcon('supervisor_score')}
                    </th>
                    <th className="p-3">Lớp / Ngành</th>
                    <th className="p-3">Tên đề tài đồ án</th>
                    <th className="p-3">Điện thoại / Email</th>
                    <th className="p-3">Trạng thái</th>
                    <th className="p-3 text-right">Hướng dẫn & Nhiệm vụ</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-slate-700">
                  {paginatedProjects.map((p) => (
                    <tr key={p.id} className="hover:bg-slate-50/80 transition">
                      <td className="p-3 font-mono font-bold text-[#2D469E]">{p.student_reg_no}</td>
                      <td className="p-3 font-bold text-slate-900">{p.student_name}</td>
                      <td
                        className="p-3 text-slate-500 whitespace-nowrap"
                        title={p.created_at ? new Date(p.created_at).toLocaleString('vi-VN') : ''}
                      >
                        {p.created_at ? getRelativeTime(p.created_at) : 'Mới tạo'}
                      </td>
                      <td className="p-3 font-bold text-emerald-700">
                        {p.supervisor_score !== null && p.supervisor_score !== undefined ? (
                          `${p.supervisor_score} / 10đ`
                        ) : (
                          <span className="text-slate-400 font-normal">Chưa chấm</span>
                        )}
                      </td>
                      <td className="p-3 text-slate-600">{p.student_class}</td>
                      <td className="p-3 font-semibold text-slate-800 max-w-xs">{p.topic_title_vi}</td>
                      <td className="p-3 text-slate-600">
                        <div>{p.student_phone || 'N/A'}</div>
                        <div className="text-slate-400 text-[11px]">{p.student_email}</div>
                      </td>
                      <td className="p-3">
                        <div className="space-y-1">
                          <span className={`px-2 py-0.5 rounded text-xs block w-fit border ${
                            p.status === 'TOPIC_APPROVED' ? 'bg-emerald-50 text-emerald-800 border-emerald-300 font-bold' :
                            p.status === 'TOPIC_CONFIRMED' ? 'bg-blue-50 text-blue-800 border-blue-300 font-bold' :
                            p.status === 'TOPIC_REVISION' ? 'bg-rose-50 text-rose-800 border-rose-300 font-bold' :
                            p.status === 'TOPIC_DRAFT' ? 'bg-amber-50 text-amber-800 border-amber-300 font-bold' :
                            'bg-slate-100 text-slate-700 border-slate-300 font-medium'
                          }`}>
                            {p.status_display || p.status}
                          </span>
                          {(p.status === 'TOPIC_DRAFT' || p.status === 'TOPIC_REVISION') && (
                            <button
                              onClick={() => handleOpenTopicConfirm(p)}
                              className="px-2 py-0.5 rounded bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-300 text-[11px] font-bold transition flex items-center gap-1 shadow-sm"
                              title="GV xác nhận đề tài sau khi thảo luận với sinh viên"
                            >
                              <span>✏️</span> Tạo / Xác nhận đề tài
                            </button>
                          )}
                          {(p.status === 'TOPIC_CONFIRMED' || p.status === 'PENDING_REVIEW') && (
                            <div className="flex items-center gap-1.5 pt-0.5">
                              <button
                                onClick={() => handleAdminApproveTopic(p, 'APPROVED')}
                                disabled={adminTopicSubmitting}
                                className="px-2 py-0.5 rounded bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-300 text-[11px] font-bold transition flex items-center gap-1 shadow-sm"
                                title="Khoa phê duyệt chính thức đề tài"
                              >
                                <span>✓</span> Khoa Duyệt
                              </button>
                              <button
                                onClick={() => handleAdminApproveTopic(p, 'REJECTED')}
                                disabled={adminTopicSubmitting}
                                className="px-2 py-0.5 rounded bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-300 text-[11px] font-bold transition flex items-center gap-1 shadow-sm"
                                title="Khoa yêu cầu sửa / từ chối đề tài"
                              >
                                <span>✕</span> Từ chối
                              </button>
                            </div>
                          )}
                          {/* GD6: Approve/reject student revision submission */}
                          {p.revision_submitted_at && !p.revision_approved_at && (
                            <div className="flex items-center gap-1.5 pt-1">
                              <span className="inline-flex px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-300 text-[11px] font-semibold">
                                📄 Sinh viên đã nộp chỉnh sửa
                              </span>
                              <button
                                onClick={() => handleApproveRevision(p.id, true)}
                                disabled={approvingRevisionId === p.id}
                                className="px-2 py-0.5 rounded bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-300 text-[11px] font-bold transition flex items-center gap-1 shadow-sm"
                                title="Duyệt chỉnh sửa đồ án của sinh viên"
                              >
                                <span>✓</span> Duyệt chỉnh sửa
                              </button>
                              <button
                                onClick={() => handleApproveRevision(p.id, false)}
                                disabled={approvingRevisionId === p.id}
                                className="px-2 py-0.5 rounded bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-300 text-[11px] font-bold transition flex items-center gap-1 shadow-sm"
                                title="Yêu cầu sinh viên chỉnh sửa thêm"
                              >
                                <span>✕</span> Chưa đạt
                              </button>
                            </div>
                          )}
                        </div>
                      </td>
                      <td className="p-3 text-right">
                        <button
                          onClick={() => handleOpenSupervision(p)}
                          className="px-3 py-1.5 rounded-lg bg-[#EEF3FB] hover:bg-[#2D469E] text-[#2D469E] hover:text-white border border-[#B9D1F8] text-xs font-bold transition inline-flex items-center gap-1.5 shadow-sm"
                        >
                          <span>📋</span>
                          <span>Nhật ký & Giao việc</span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <TablePagination
                currentPage={studentPage}
                pageSize={studentPageSize}
                totalItems={sortedProjects.length}
                onPageChange={setStudentPage}
                onPageSizeChange={(newSize) => {
                  setStudentPageSize(newSize);
                  setStudentPage(1);
                }}
                pageSizeOptions={[10, 25, 50]}
              />
            </div>
          )}
        </div>
      )}

      {/* Tab 2: Survey & Offered Topics */}
      {activeTab === 'survey' && (
        <div className="space-y-6">
          {/* Card 1: Danh sách sinh viên khảo sát nguyện vọng chọn GVHD */}
          <div className="utc-supervisor-card space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
              <div>
                <h3 className="font-bold text-base text-slate-900 flex items-center gap-2">
                  <span>📝</span>
                  <span>Giai Đoạn 2: Khảo Sát Nguyện Vọng & Đề Tài Gợi Ý Của Giảng Viên</span>
                </h3>
                <p className="text-xs text-slate-500 mt-1">
                  Danh sách sinh viên đăng ký nguyện vọng hướng dẫn và phiếu khảo sát thực tập giai đoạn 2.
                </p>
              </div>
              <span className="text-xs px-3 py-1 rounded bg-blue-500/10 text-blue-400 border border-blue-500/20 font-semibold">
                Hiện có {stageCounts[2] || 0} sinh viên ở giai đoạn này
              </span>
            </div>

            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="font-semibold text-sm text-slate-900 flex items-center gap-2">
                  <span>👥</span>
                  <span>Sinh viên đăng ký nguyện vọng chọn Thầy/Cô ({stage2Projects.length})</span>
                </h4>
                <span className="text-xs text-slate-500">
                  {stage2Projects.length > 0 ? 'Sinh viên đã hoàn tất phiếu khảo sát nguyện vọng & đề tài' : 'Chưa có sinh viên đăng ký'}
                </span>
              </div>

              {stage2Projects.length === 0 ? (
                <div className="utc-supervisor-empty-box">
                  <h4>Chưa có sinh viên đăng ký</h4>
                  <p className="text-sm">Chưa có sinh viên nào đăng ký nguyện vọng chọn Thầy/Cô trong đợt khảo sát này.</p>
                </div>
              ) : (
                <div className="overflow-x-auto rounded-xl border border-slate-200">
                  <table className="m-stagger utc-supervisor-table">
                    <thead>
                      <tr>
                        <th className="p-3">MSSV</th>
                        <th className="p-3">Họ và tên sinh viên</th>
                        <th className="p-3">Lớp / Chuyên ngành</th>
                        <th className="p-3">Nguyện vọng</th>
                        <th className="p-3">Hướng đề tài & Tên dự kiến</th>
                        <th className="p-3">Thực tập doanh nghiệp</th>
                        <th className="p-3">Thông tin liên hệ</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {stage2Projects.map((p) => (
                        <tr key={p.id}>
                          <td className="p-3 utc-sup-mssv whitespace-nowrap">{p.student_reg_no}</td>
                          <td className="p-3 font-bold text-slate-900 whitespace-nowrap">{p.student_name}</td>
                          <td className="p-3 text-slate-600 whitespace-nowrap">{p.student_class || 'Chưa cập nhật'}</td>
                          <td className="p-3 whitespace-nowrap">
                            {p.preference_rank === 1 ? (
                              <span className="px-2.5 py-1 rounded text-xs bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-semibold inline-flex items-center gap-1">
                                <span>⭐</span> Nguyện vọng 1 (P1)
                              </span>
                            ) : p.preference_rank === 2 ? (
                              <span className="px-2.5 py-1 rounded text-xs bg-amber-500/10 text-amber-400 border border-amber-500/20 font-semibold inline-flex items-center gap-1">
                                <span>📌</span> Nguyện vọng 2 (P2)
                              </span>
                            ) : p.preference_rank === 3 ? (
                              <span className="px-2.5 py-1 rounded text-xs bg-slate-500/10 text-slate-400 border border-slate-500/20 font-semibold inline-flex items-center gap-1">
                                <span>📌</span> Nguyện vọng 3 (P3)
                              </span>
                            ) : (
                              <span className="px-2.5 py-1 rounded text-xs bg-slate-100 text-slate-600 border border-slate-200 font-semibold inline-flex items-center gap-1">
                                <span>🎯</span> Được phân công
                              </span>
                            )}
                          </td>
                          <td className="p-3 max-w-xs">
                            <div className="font-medium text-slate-200 line-clamp-2">
                              {p.topic_title_vi || 'Khảo sát nguyện vọng ĐATN'}
                            </div>
                            {p.topic_direction_name && (
                              <div className="text-[11px] text-blue-400/90 mt-0.5 font-medium">
                                Hướng: {p.topic_direction_name}
                              </div>
                            )}
                          </td>
                          <td className="p-3 whitespace-nowrap">
                            {p.is_interning ? (
                              <div className="space-y-0.5">
                                <span className="px-2 py-0.5 rounded text-xs bg-cyan-500/10 text-cyan-400 border border-cyan-500/20 font-medium inline-block">
                                  🏢 Đang thực tập
                                </span>
                                {p.company_name && (
                                  <div className="text-slate-400 text-[11px] truncate max-w-[150px]" title={p.company_name}>
                                    {p.company_name}
                                  </div>
                                )}
                              </div>
                            ) : (
                              <span className="px-2 py-0.5 rounded text-xs bg-slate-100 text-slate-600 border border-slate-200 font-semibold">
                                Chưa đi thực tập
                              </span>
                            )}
                          </td>
                          <td className="p-3 text-slate-400 whitespace-nowrap">
                            <div className="text-slate-300 font-mono text-[11px]">{p.student_phone || 'Chưa có SĐT'}</div>
                            <div className="text-slate-500 text-[11px]">{p.student_email}</div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          {/* Card 2: Đề tài gợi ý của Giảng viên */}
          <div className="utc-supervisor-card">
            <SupervisorOfferedTopics onTopicChanged={fetchData} />
          </div>
        </div>
      )}

      {/* Tab 3: Outlines Review */}
      {activeTab === 'outlines' && (
        <div className="utc-supervisor-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
            <h3 className="font-bold text-base text-slate-900">
              Danh sách Đề cương Giai đoạn 3 được phân công thẩm định ({stage3OutlineReviews.length})
            </h3>
            <span className="text-xs px-3 py-1 rounded bg-[#EEF3FB] text-[#2D469E] border border-[#B9D1F8] font-bold">
              Hiện có {stageCounts[3] || 0} sinh viên ở giai đoạn này
            </span>
          </div>
          {stage3OutlineReviews.length === 0 ? (
            <div className="utc-supervisor-empty-box">
              <h4>Chưa có đề cương phân công</h4>
              <p className="text-sm">Chưa có đề cương nào của sinh viên Giai đoạn 3 được phân công cho Nhóm của Thầy/Cô.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {stage3OutlineReviews.map((r) => {
                const fileUrl = r.outline_file_url || r.outline_file || '';
                const hasTopic = Boolean(r.topic_title && r.topic_title.trim());
                const isSubmitted = Boolean(fileUrl || hasTopic);

                return (
                  <div key={r.id} className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm hover:border-[#2D469E] hover:shadow-md transition flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1.5 flex-1 min-w-[280px]">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-bold text-[#2D469E] bg-blue-50 px-2 py-0.5 rounded border border-blue-200">{r.student_reg_no}</span>
                        <span className="font-bold text-sm text-slate-900">{r.student_name}</span>
                        {!isSubmitted ? (
                          <span className="text-xs px-2.5 py-0.5 rounded font-bold border bg-amber-50 text-amber-800 border-amber-300">
                            ⚠️ Chưa nộp đề cương
                          </span>
                        ) : (
                          <span className={`text-xs px-2.5 py-0.5 rounded font-bold border ${
                            r.project_status === 'OUTLINE_APPROVED' ? 'bg-blue-50 text-blue-800 border-blue-300' :
                            r.verdict === 'APPROVED' ? 'bg-emerald-50 text-emerald-800 border-emerald-300' :
                            r.verdict === 'REVISION_REQUIRED' ? 'bg-amber-50 text-amber-800 border-amber-300' :
                            r.verdict === 'REJECTED' ? 'bg-rose-50 text-rose-800 border-rose-300' :
                            'bg-blue-50 text-blue-800 border-blue-300'
                          }`}>
                            {r.project_status === 'OUTLINE_APPROVED' ? '🎉 Khoa đã phê duyệt' : 
                             r.verdict === 'APPROVED' ? '🟢 GV đã chốt ➔ Chờ Khoa' : 
                             r.verdict === 'REVISION_REQUIRED' ? '⚠️ Yêu cầu sửa' : 
                             r.verdict === 'REJECTED' ? '❌ Không đạt' : '⏳ Chờ GVHD xem xét & duyệt'}
                          </span>
                        )}
                      </div>

                      {hasTopic ? (
                        <p className="text-xs text-slate-800"><b>Đề tài:</b> {r.topic_title}</p>
                      ) : (
                        <p className="text-xs text-slate-400 italic"><b>Đề tài:</b> Chưa cập nhật</p>
                      )}

                      {r.group_name && (
                        <p className="text-xs text-slate-500"><b>Nhóm thẩm định:</b> {r.group_name} {r.reviewer_name ? `(Người duyệt: ${r.reviewer_name})` : ''}</p>
                      )}

                      {!isSubmitted && (
                        <div className="text-[11px] text-amber-700 bg-amber-50/90 px-2.5 py-1 rounded-md border border-amber-200 inline-flex items-center gap-1.5 mt-1">
                          <span>ℹ️</span>
                          <span>Sinh viên chưa nộp đề cương chi tiết — Thầy/Cô chưa thể tiến hành thẩm định.</span>
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      {fileUrl && (
                        <button
                          type="button"
                          onClick={() => handleOpenViewer(fileUrl, `${r.student_name} - ${r.topic_title || 'Đề cương ĐATN'}`)}
                          className="px-3 py-2 bg-white border border-[#2D469E] text-[#2D469E] hover:bg-blue-50 rounded-lg text-xs font-bold transition flex items-center gap-1.5 shadow-sm"
                          title="Xem trực tiếp tệp đề cương PDF của sinh viên"
                        >
                          <span>👁</span>
                          <span>Xem đề cương</span>
                        </button>
                      )}
                      {fileUrl && (
                        <button
                          type="button"
                          onClick={() => apiService.downloadFile(fileUrl, `De_cuong_${r.student_reg_no || 'DATN'}.pdf`)}
                          className="px-2.5 py-2 bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-200 rounded-lg text-xs font-semibold transition"
                          title="Tải tệp đề cương PDF về máy"
                        >
                          <span>⬇ Tải về</span>
                        </button>
                      )}

                      {!isSubmitted ? (
                        <button
                          disabled
                          className="px-3.5 py-2 bg-slate-100 text-slate-400 border border-slate-200 rounded-lg text-xs font-semibold cursor-not-allowed"
                          title="Sinh viên chưa nộp đề cương"
                        >
                          Chưa nộp đề cương
                        </button>
                      ) : (
                        <button
                          onClick={() => {
                            setSelectedProject({
                              id: r.project,
                              student_name: r.student_name,
                              topic_title_vi: r.topic_title,
                              outline_file: fileUrl,
                              verdict: r.verdict,
                              project_status: r.project_status,
                            });
                            setOutlineComments(r.comments || '');
                            setVerdict(r.verdict && r.verdict !== 'PENDING' ? r.verdict : 'APPROVED');
                            setShowOutlineModal(true);
                          }}
                          className="px-4 py-2 bg-[#2D469E] hover:bg-[#1D327B] text-white rounded-lg text-xs font-bold transition shadow-sm"
                        >
                          {r.project_status === 'OUTLINE_APPROVED'
                            ? 'Xem Đề cương'
                            : r.verdict === 'APPROVED'
                            ? 'Đã duyệt · Chỉnh sửa'
                            : 'Duyệt & Chuyển Lên Khoa ➔'}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* GĐ4: xem các phiên bản bản nháp sinh viên đã nộp */}
      {activeTab === 'weekly' && (
        <div className="utc-supervisor-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
            <div>
              <h3 className="font-bold text-base text-slate-900">Bản nháp Báo cáo / Quyển đồ án – Giai đoạn 4</h3>
              <p className="text-xs text-slate-500 mt-1">Theo dõi lịch sử các phiên bản bản nháp sinh viên nộp trước khi bước vào giai đoạn thực hiện.</p>
            </div>
            <span className="text-xs px-3 py-1 rounded bg-[#EEF3FB] text-[#2D469E] border border-[#B9D1F8] font-bold">
              Hiện có {stageCounts[4] || 0} sinh viên ở giai đoạn này
            </span>
          </div>
          {stage4Projects.length === 0 ? (
            <div className="utc-supervisor-empty-box">
              <h4>Chưa có sinh viên giai đoạn 4</h4>
              <p className="text-sm">Chưa có sinh viên nào được mở bước nộp bản nháp.</p>
            </div>
          ) : (
            <div className="space-y-4">
              {stage4Projects.map((p) => (
                <div key={p.id} className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm space-y-3">
                  <div className="font-bold text-sm text-slate-900">
                    {p.student_name} <span className="text-xs text-slate-500">({p.student_reg_no})</span>
                  </div>
                  <SubmissionVersionsPanel
                    projectId={p.id}
                    canUpload={false}
                    allowedKinds={['REPORT']}
                    defaultKind="REPORT"
                    title="Các phiên bản bản nháp"
                    subtitle="Lịch sử bản nháp báo cáo/quyển đồ án sinh viên đã nộp."
                    canReview
                  />
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* GĐ5: đánh giá báo cáo tuần trong quá trình thực hiện */}
      {activeTab === 'supervision' && (
        <div className="utc-supervisor-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
            <h3 className="font-bold text-base text-slate-900">Đánh giá Báo cáo tiến độ tuần - Giai đoạn 5 ({stage5Projects.length} SV)</h3>
            <span className="text-xs px-3 py-1 rounded bg-[#EEF3FB] text-[#2D469E] border border-[#B9D1F8] font-bold">
              Hiện có {stageCounts[5] || 0} sinh viên ở giai đoạn này
            </span>
          </div>
          {stage5Projects.length === 0 ? (
            <div className="utc-supervisor-empty-box">
              <h4>Chưa có sinh viên giai đoạn 5</h4>
              <p className="text-sm">Chưa có sinh viên nào được mở bước thực hiện và báo cáo tiến độ.</p>
            </div>
          ) : (
          <div className="space-y-4">
            {stage5Projects.map((p) => (
              <div key={p.id} className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm hover:border-[#2D469E] hover:shadow-md transition space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-2.5">
                  <div className="space-y-1 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-sm text-slate-900">{p.student_name}</span>
                      <span className="font-mono text-xs text-slate-500">({p.student_reg_no})</span>
                      {p.student_class && (
                        <span className="text-[11px] px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200 font-semibold">
                          {p.student_class}
                        </span>
                      )}
                      {p.topic_category_name && (
                        <span className="text-[11px] px-2 py-0.5 rounded bg-[#EEF3FB] text-[#2D469E] border border-[#B9D1F8] font-semibold">
                          {p.topic_category_name}
                        </span>
                      )}
                    </div>
                    {p.topic_title_vi && (
                      <p className="text-xs text-slate-700">
                        <b className="text-slate-800">Đề tài:</b> {p.topic_title_vi}
                      </p>
                    )}
                    {p.topic_title_en && p.topic_title_en !== p.topic_title_vi && (
                      <p className="text-[11px] text-slate-500 italic">{p.topic_title_en}</p>
                    )}
                  </div>
                  <span className="text-xs font-semibold text-slate-500 whitespace-nowrap">
                    Đã nộp: <b className="text-[#2D469E]">{p.weekly_reports?.length || 0}</b> / 15 tuần
                  </span>
                </div>

                {p.weekly_reports?.length === 0 ? (
                  <p className="text-xs text-slate-400 italic">Sinh viên chưa nộp báo cáo tuần nào.</p>
                ) : (
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                    {p.weekly_reports?.map((r: any) => {
                      const gitUrl = r.git_commit_link ? safeExternalUrl(r.git_commit_link) : '';
                      const attachedFileName = r.attached_file ? extractAttachmentFileName(r.attached_file) : '';
                      return (
                        <div
                          key={r.id}
                          className="utc-weekly-card p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-2.5 hover:border-[#2D469E] transition flex flex-col justify-between"
                        >
                          <div className="space-y-2.5">
                            <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-200/80">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-bold text-sm text-[#2D469E]">Tuần {r.week_number}</span>
                                {r.submitted_at && (
                                  <span className="text-[11px] text-slate-500">
                                    • Nộp lúc {formatDateTimeVN(r.submitted_at)}
                                  </span>
                                )}
                              </div>
                              <span
                                className={`px-2 py-0.5 rounded border font-bold text-[11px] ${getWeeklyRatingBadgeClass(
                                  r.supervisor_rating
                                )}`}
                              >
                                {r.supervisor_rating_display || r.supervisor_rating}
                              </span>
                            </div>

                            <div className="utc-weekly-field">
                              <span className="utc-weekly-field__label">📝 Tóm tắt công việc đã làm</span>
                              <p className="text-slate-700 whitespace-pre-wrap break-words leading-relaxed">
                                {r.summary_content || '—'}
                              </p>
                            </div>

                            <div className="utc-weekly-field">
                              <span className="utc-weekly-field__label">📅 Kế hoạch tuần tiếp theo</span>
                              {r.planned_tasks?.trim() ? (
                                <p className="text-slate-700 whitespace-pre-wrap break-words leading-relaxed">
                                  {r.planned_tasks}
                                </p>
                              ) : (
                                <p className="text-slate-400 italic">Chưa cập nhật</p>
                              )}
                            </div>

                            <div className="utc-weekly-field">
                              <span className="utc-weekly-field__label">🔗 Link GitHub / GitLab commit</span>
                              {gitUrl ? (
                                <a
                                  href={gitUrl}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-[#2D469E] underline font-semibold hover:text-blue-700 break-all inline-flex items-center gap-1"
                                >
                                  <span>{r.git_commit_link}</span>
                                  <span aria-hidden="true">↗</span>
                                </a>
                              ) : (
                                <p className="text-slate-400 italic">Chưa đính kèm</p>
                              )}
                            </div>

                            <div className="utc-weekly-field">
                              <span className="utc-weekly-field__label">📎 File bản nháp dự án</span>
                              {r.attached_file ? (
                                <div className="flex flex-wrap items-center gap-2 pt-0.5">
                                  <span
                                    className="text-slate-700 font-medium break-all"
                                    title={attachedFileName}
                                  >
                                    📄 {attachedFileName}
                                  </span>
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <button
                                      type="button"
                                      onClick={() =>
                                        handleOpenViewer(
                                          r.attached_file,
                                          attachedFileName,
                                          `Báo cáo Tuần ${r.week_number}`
                                        )
                                      }
                                      className="text-[#2D469E] font-bold hover:text-blue-700 flex items-center gap-1 cursor-pointer bg-blue-50 px-2 py-0.5 rounded border border-blue-200 transition"
                                    >
                                      <span>👁 Xem file</span>
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => handleDownloadWeeklyFile(r.attached_file, attachedFileName)}
                                      className="text-slate-700 hover:text-slate-900 font-semibold flex items-center gap-1 cursor-pointer bg-white px-2 py-0.5 rounded border border-slate-200 transition"
                                      title="Tải file về máy"
                                    >
                                      <span>⬇ Tải về</span>
                                    </button>
                                  </div>
                                </div>
                              ) : (
                                <p className="text-slate-400 italic">Không có file đính kèm</p>
                              )}
                            </div>

                            {r.supervisor_feedback && (
                              <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 space-y-0.5">
                                <div className="flex flex-wrap items-center justify-between gap-1">
                                  <span className="font-bold">💬 Nhận xét của GVHD</span>
                                  {r.reviewed_at && (
                                    <span className="text-[10px] opacity-80">
                                      {formatDateTimeVN(r.reviewed_at)}
                                    </span>
                                  )}
                                </div>
                                <p className="whitespace-pre-wrap break-words">{r.supervisor_feedback}</p>
                              </div>
                            )}
                          </div>

                          <div className="pt-1">
                            <button
                              type="button"
                              onClick={() => openWeeklyReviewModal(r, p)}
                              className="utc-weekly-review-btn"
                            >
                              <span className="utc-weekly-review-btn__icon" aria-hidden="true">✎</span>
                              <span>Đánh giá / Sửa nhận xét</span>
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            ))}
          </div>
          )}
        </div>
      )}

      {/* Tab 5: Supervision Tasks & Meeting Logs */}
      {activeTab === 'supervision' && (
        <div className="utc-supervisor-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
            <div>
              <h3 className="font-bold text-base text-slate-900 flex items-center gap-2">
                <span>📋</span>
                <span>Giai Đoạn 5: Quản Lý Nhiệm Vụ (Task Board) & Nhật Ký Hướng Dẫn</span>
              </h3>
              <p className="text-xs text-slate-500 mt-1">
                Theo dõi tiến độ hoàn thành nhiệm vụ, sản phẩm sinh viên nộp và biên bản họp hướng dẫn định kỳ.
              </p>
            </div>
            <span className="text-xs px-3 py-1 rounded bg-[#EEF3FB] text-[#2D469E] border border-[#B9D1F8] font-bold">
              Hiện có {stageCounts[5] || 0} sinh viên ở giai đoạn này
            </span>
          </div>

          {stage5Projects.length === 0 ? (
            <div className="utc-supervisor-empty-box">
              <h4>Chưa có sinh viên giai đoạn 5</h4>
              <p className="text-sm">Chưa có sinh viên nào ở Giai đoạn 5.</p>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {stage5Projects.map((p) => {
                const totalTasks = p.tasks?.length || 0;
                const completedTasks = p.tasks?.filter((t: any) => t.is_completed).length || 0;
                const percent = totalTasks > 0 ? Math.round((completedTasks / totalTasks) * 100) : 0;
                const meetingsCount = p.meeting_logs?.length || 0;
                const pendingDeliverables = p.tasks?.filter((t: any) => (t.deliverable_file || t.deliverable_url) && (!t.review_verdict || t.review_verdict === 'NOT_SUBMITTED' || t.review_verdict === 'PENDING')).length || 0;

                return (
                  <div key={p.id} className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm hover:border-[#2D469E] hover:shadow-md transition space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-bold text-[#2D469E]">{p.student_reg_no}</span>
                          <span className="font-bold text-sm text-slate-900">{p.student_name}</span>
                        </div>
                        <p className="text-xs text-slate-700 mt-1 line-clamp-1"><b>Đề tài:</b> {p.topic_title_vi}</p>
                      </div>
                      <span className="text-[11px] px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200 font-semibold whitespace-nowrap">
                        {p.student_class}
                      </span>
                    </div>

                    {/* Progress Bar */}
                    <div className="space-y-1">
                      <div className="flex justify-between text-[11px] text-slate-600">
                        <span>Tiến độ nhiệm vụ: <b className="text-slate-900">{completedTasks}/{totalTasks}</b> đã xong</span>
                        <span className="font-bold text-[#2D469E]">{percent}%</span>
                      </div>
                      <div className="w-full bg-slate-100 border border-slate-200 h-2.5 rounded-full overflow-hidden">
                        <div
                          className="bg-gradient-to-r from-[#2D469E] to-emerald-500 h-full rounded-full transition-all duration-300"
                          style={{ width: `${percent}%` }}
                        />
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 text-xs text-slate-600">
                      <div className="flex items-center gap-3">
                        <span>🗓️ <b className="text-slate-900">{meetingsCount}</b> buổi họp</span>
                        {pendingDeliverables > 0 && (
                          <span className="text-amber-800 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded font-bold animate-pulse">
                            📦 {pendingDeliverables} sản phẩm chờ duyệt
                          </span>
                        )}
                      </div>

                      <button
                        onClick={() => handleOpenSupervision(p)}
                        className="px-3.5 py-1.5 rounded-lg bg-[#2D469E] hover:bg-[#1D327B] text-white text-xs font-bold shadow-sm transition flex items-center gap-1.5"
                      >
                        <span>📋</span>
                        <span>Quản lý nhiệm vụ & Nhật ký ➔</span>
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Tab 6: Final Supervisor Evaluation */}
      {activeTab === 'eval' && (
        <div className="utc-supervisor-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
            <h3 className="font-bold text-base text-slate-900">Đánh giá Sơ khảo & Chấm điểm GVHD (30%) - Giai đoạn 6 ({stage6Projects.length} SV)</h3>
            <span className="text-xs px-3 py-1 rounded bg-[#EEF3FB] text-[#2D469E] border border-[#B9D1F8] font-bold">
              Hiện có {stageCounts[6] || 0} sinh viên ở giai đoạn này
            </span>
          </div>
          {stage6Projects.length === 0 ? (
            <div className="utc-supervisor-empty-box">
              <h4>Chưa có sinh viên giai đoạn 6</h4>
              <p className="text-sm">Chưa có sinh viên nào do Thầy/Cô hướng dẫn ở Giai đoạn 6.</p>
            </div>
          ) : (
          <div className="space-y-3">
            {stage6Projects.map((p) => (
              <div key={p.id} className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm hover:border-[#2D469E] hover:shadow-md transition flex items-center justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-bold text-[#2D469E]">({p.student_reg_no})</span>
                    <span className="font-bold text-sm text-slate-900">{p.student_name}</span>
                    {p.is_eligible_for_defense && (
                      <span className="text-xs px-2.5 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-300 font-bold">
                        ĐỦ ĐIỀU KIỆN BẢO VỆ
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-700"><b>Đề tài:</b> {p.topic_title_vi}</p>
                  <div className="flex items-center gap-2 pt-0.5">
                    <span className="text-xs text-emerald-700 font-bold">
                      Điểm GVHD: {p.supervisor_score !== null ? `${p.supervisor_score} / 10đ` : 'Chưa chấm'}
                    </span>
                    {p.supervisor_score !== null && (
                      p.supervisor_score_is_draft ? (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-300">
                          BẢN NHÁP
                        </span>
                      ) : (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-300">
                          CHÍNH THỨC
                        </span>
                      )
                    )}
                  </div>
                </div>

                <button
                  onClick={() => {
                    setSelectedProject(p);
                    setEvalScore(p.supervisor_score !== null ? p.supervisor_score.toString() : '');
                    setEvalFeedback(p.supervisor_feedback || '');
                    setIsEligible(p.is_eligible_for_defense);
                    setShowEvalModal(true);
                  }}
                  className="px-4 py-2 bg-[#2D469E] hover:bg-[#1D327B] text-white rounded-lg text-xs font-bold transition shadow-sm"
                >
                  {p.supervisor_score !== null ? 'Sửa điểm GVHD' : 'Chấm điểm GVHD'}
                </button>
              </div>
            ))}
          </div>
          )}

          {/* Nếu Giảng viên đồng thời là Thành viên Hội đồng Bảo vệ trong đợt này -> Hiển thị luôn bảng chấm điểm Hội đồng ngay tại GĐ 6 */}
          {myBatchCouncils.length > 0 && (
            <div className="pt-4 border-t border-slate-200 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h4 className="font-bold text-sm text-slate-900">
                  🏛️ Hội đồng Bảo vệ & Chấm điểm ĐATN của Thầy/Cô trong đợt này
                </h4>
                {myBatchCouncils.length > 1 && (
                  <select
                    value={selectedCouncilId ?? ''}
                    onChange={(e) => setSelectedCouncilId(e.target.value ? Number(e.target.value) : null)}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-semibold"
                  >
                    {myBatchCouncils.map((c) => (
                      <option key={c.council_id} value={c.council_id}>
                        {c.council_name} ({c.role_display} • {c.student_count} SV)
                      </option>
                    ))}
                  </select>
                )}
              </div>
              <UTCCouncilLiveDefenseView
                councilId={selectedCouncilId}
                batchId={effectiveBatchId}
              />
            </div>
          )}
        </div>
      )}

      {/* Tab: Council Live Defense & Grading directly inside Supervisor Portal (Item 11 & 26b) */}
      {activeTab === 'council_defense' && (
        <div className="utc-supervisor-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
            <div>
              <h3 className="font-bold text-base text-slate-900">
                🏛️ Hội đồng Đánh giá & Chấm thi Bảo vệ Đồ án Tốt nghiệp (50%)
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Chấm điểm trực tiếp cho các sinh viên thuộc Hội đồng mà Thầy/Cô là thành viên (Chủ tịch / Thư ký / Ủy viên)
              </p>
            </div>
            {myBatchCouncils.length > 1 && (
              <div className="flex items-center gap-2">
                <label htmlFor="sup-council-select" className="text-xs font-bold text-slate-700">
                  Chọn Hội đồng:
                </label>
                <select
                  id="sup-council-select"
                  value={selectedCouncilId ?? ''}
                  onChange={(e) => setSelectedCouncilId(e.target.value ? Number(e.target.value) : null)}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-semibold"
                >
                  {myBatchCouncils.map((c) => (
                    <option key={c.council_id} value={c.council_id}>
                      {c.council_name} ({c.role_display} • {c.student_count} SV)
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
          <UTCCouncilLiveDefenseView
            councilId={selectedCouncilId}
            batchId={effectiveBatchId}
          />
        </div>
      )}

      {/* Trang lịch phản biện riêng của giảng viên */}
      {activeTab === 'reviewer_schedule' && (
        <div className="utc-supervisor-card space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-3">
            <div>
              <h3 className="font-bold text-base text-slate-900">🗓️ Lịch Phản biện Đồ án Tốt nghiệp</h3>
              <p className="mt-1 text-xs text-slate-500">
                Lịch chi tiết các đồ án Thầy/Cô được phân công làm Giảng viên phản biện.
              </p>
            </div>
            <div className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-bold text-blue-800">
              {reviewerProjects.filter((p) => p.defense_schedule).length} lịch đã xếp
            </div>
          </div>

          {reviewerProjects.length === 0 ? (
            <div className="utc-supervisor-empty-box">
              <h4>Chưa có lịch phản biện</h4>
              <p className="text-sm">Thầy/Cô chưa được phân công phản biện đồ án nào trong đợt đã chọn.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {[...reviewerProjects]
                .sort((a, b) => {
                  const aKey = `${a.defense_schedule?.date || '9999-99-99'} ${a.defense_schedule?.start_time || '99:99'}`;
                  const bKey = `${b.defense_schedule?.date || '9999-99-99'} ${b.defense_schedule?.start_time || '99:99'}`;
                  return aKey.localeCompare(bKey);
                })
                .map((project) => {
                  const schedule = project.defense_schedule;
                  return (
                    <article key={project.id} className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
                      <div className={`grid gap-3 p-4 ${schedule ? 'md:grid-cols-[170px_1fr_auto]' : 'md:grid-cols-[1fr_auto]'}`}>
                        {schedule && (
                          <div className="rounded-xl border border-blue-200 bg-blue-50 p-3">
                            <p className="text-xs font-bold uppercase text-blue-700">
                              {schedule.date ? formatDateVN(schedule.date) : 'Chưa có ngày'}
                            </p>
                            <p className="mt-1 text-lg font-extrabold text-slate-900">
                              {schedule.start_time || '—'}{schedule.end_time ? ` – ${schedule.end_time}` : ''}
                            </p>
                            <p className="mt-1 text-xs font-semibold text-slate-600">📍 {schedule.room || 'Chưa có phòng'}</p>
                          </div>
                        )}

                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs font-bold text-[#2D469E]">
                              {project.student_reg_no}
                            </span>
                            <strong className="text-sm text-slate-900">{project.student_name}</strong>
                            {schedule?.order_number && <span className="text-xs text-slate-500">Thứ tự #{schedule.order_number}</span>}
                          </div>
                          <p className="text-sm font-semibold text-slate-800">{project.topic_title_vi}</p>
                          <p className="text-xs text-slate-500">GVHD: {project.supervisor?.full_name || 'Đang cập nhật'}</p>
                          <p className="text-xs text-slate-500">
                            Hội đồng: {schedule?.council_name || project.council_name || 'Khoa chưa xếp lịch chi tiết'}
                          </p>
                          {!schedule && (
                            <span className="inline-flex rounded-full border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] font-bold text-amber-800">
                              ⏳ Chờ Khoa xếp ngày, giờ và phòng phản biện
                            </span>
                          )}
                        </div>

                        <div className="flex flex-col items-end justify-center gap-2">
                          <span className={`rounded-full border px-2.5 py-1 text-[11px] font-bold ${
                            project.reviewer_score !== null
                              ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                              : 'border-amber-300 bg-amber-50 text-amber-800'
                          }`}>
                            {project.reviewer_score !== null ? `✓ Đã chấm ${project.reviewer_score}/10` : 'Chưa chấm phản biện'}
                          </span>
                          <button
                            type="button"
                            onClick={() => handleSelectTab('reviewer')}
                            className="rounded-lg bg-[#2D469E] px-3 py-2 text-xs font-bold text-white hover:bg-[#1D327B]"
                          >
                            Mở trang chấm phản biện
                          </button>
                        </div>
                      </div>
                    </article>
                  );
                })}
            </div>
          )}
        </div>
      )}

      {/* Tab 5: Reviewer Evaluation */}
      {activeTab === 'reviewer' && (
        <div className="utc-supervisor-card space-y-4">
          <div className="border-b border-slate-200 pb-3">
            <h3 className="font-bold text-base text-slate-900">Đồ án được phân công Phản biện độc lập (20%)</h3>
          </div>
          {reviewerProjects.length === 0 ? (
            <div className="utc-supervisor-empty-box">
              <h4>Chưa có đồ án phản biện</h4>
              <p className="text-sm">Chưa có đồ án nào được phân công cho Thầy/Cô phản biện.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {reviewerProjects.some((p) => p.batch_stage_number && p.batch_stage_number !== 6) && (
                <div className="p-3 rounded-xl bg-amber-50 border border-amber-300 text-amber-900 text-xs flex items-center gap-2">
                  <span>⏳</span>
                  <span>
                    Đợt đồ án hiện chưa ở <b>Giai đoạn 6 (Bảo vệ & Chấm phản biện)</b>. Thầy/Cô có thể xem trước đề tài và tài liệu của sinh viên; chức năng chấm điểm phản biện sẽ tự động mở khi Khoa chuyển sang Giai đoạn 6.
                  </span>
                </div>
              )}
              {reviewerProjects.map((p) => {
                const isStage6 = !p.batch_stage_number || p.batch_stage_number === 6;
                return (
                <div key={p.id} className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm hover:border-[#2D469E] hover:shadow-md transition flex flex-wrap items-center justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-mono text-xs font-bold text-[#2D469E]">({p.student_reg_no})</span>
                      <span className="font-bold text-sm text-slate-900">{p.student_name}</span>
                      <span className="text-xs text-slate-500">GVHD: {p.supervisor?.full_name}</span>
                    </div>
                    <p className="text-xs text-slate-700"><b>Đề tài:</b> {p.topic_title_vi}</p>
                    <div className="flex items-center gap-3 pt-0.5 flex-wrap">
                      <span className="text-xs text-[#2D469E] font-bold">
                        Điểm GVPB: {p.reviewer_score !== null ? `${p.reviewer_score} / 10đ` : 'Chưa chấm phản biện'}
                      </span>
                      {p.reviewer_verdict && (
                        <span
                          className={`text-[10px] font-bold px-2 py-0.5 rounded border ${
                            p.reviewer_verdict === 'APPROVED'
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-300'
                              : p.reviewer_verdict === 'CONDITIONAL'
                              ? 'bg-amber-50 text-amber-800 border-amber-300'
                              : 'bg-rose-50 text-rose-800 border-rose-300'
                          }`}
                        >
                          {p.reviewer_verdict_display ||
                            (p.reviewer_verdict === 'APPROVED'
                              ? 'Cho phép bảo vệ'
                              : p.reviewer_verdict === 'CONDITIONAL'
                              ? 'Bảo vệ có điều kiện'
                              : 'Không cho phép bảo vệ')}
                        </span>
                      )}
                      {p.thesis_file_url && (
                        <a
                          href={p.thesis_file_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-xs font-semibold text-indigo-700 hover:underline flex items-center gap-1"
                        >
                          📄 Xem quyển đồ án
                        </a>
                      )}
                      {p.outline_file_url && (
                        <a
                          href={p.outline_file_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-xs font-semibold text-sky-700 hover:underline flex items-center gap-1"
                        >
                          📑 Xem đề cương
                        </a>
                      )}
                    </div>
                  </div>

                  <button
                    disabled={!isStage6}
                    title={!isStage6 ? `Đợt đang ở giai đoạn ${p.batch_stage_number}, chỉ được chấm phản biện ở Giai đoạn 6` : undefined}
                    onClick={() => {
                      setSelectedProject(p);
                      setRevScore(p.reviewer_score !== null ? p.reviewer_score.toString() : '');
                      setRevFeedback(p.reviewer_feedback || '');
                      setRevVerdict(p.reviewer_verdict || 'APPROVED');
                      setShowReviewerModal(true);
                    }}
                    className={`px-4 py-2 rounded-lg text-xs font-bold transition shadow-sm ${
                      isStage6
                        ? 'bg-[#2D469E] hover:bg-[#1D327B] text-white'
                        : 'bg-slate-200 text-slate-500 cursor-not-allowed'
                    }`}
                  >
                    {!isStage6
                      ? `Chờ Giai đoạn 6 (hiện GĐ ${p.batch_stage_number})`
                      : p.reviewer_score !== null
                      ? 'Sửa điểm Phản biện'
                      : 'Chấm Phản biện'}
                  </button>
                </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      </div>

      {/* Modal Outline Review */}
      {showOutlineModal && (
        <div
          className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn"
          onClick={outlineGuard.handleOverlayClick}
        >
          <div className="bg-white border border-slate-200 border-t-4 border-t-[#2D469E] p-6 rounded-2xl max-w-md w-full shadow-2xl space-y-4">
            <div className="border-b border-slate-200 pb-3">
              <h3 className="text-base font-bold text-slate-900">Xét duyệt Đề cương ĐATN</h3>
              <p className="text-xs text-slate-500 mt-1">{selectedProject?.student_name} - {selectedProject?.topic_title_vi}</p>
            </div>

            {selectedProject?.outline_file && (
              <div className="p-3 rounded-xl bg-blue-50/80 border border-blue-200 flex items-center justify-between gap-3 text-xs">
                <div className="flex items-center gap-2 overflow-hidden">
                  <span className="text-xl">📄</span>
                  <div className="truncate">
                    <p className="font-bold text-blue-950 truncate">Tệp đề cương chi tiết (PDF)</p>
                    <p className="text-[11px] text-blue-700 truncate">Sinh viên đã tải lên để thẩm định</p>
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => handleOpenViewer(selectedProject.outline_file, `${selectedProject.student_name} - ${selectedProject.topic_title_vi}`)}
                    className="px-3 py-1.5 bg-[#2D469E] text-white rounded-lg text-xs font-bold hover:bg-[#1D327B] transition flex items-center gap-1 shadow-sm"
                  >
                    <span>👁</span>
                    <span>Xem file</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => apiService.downloadFile(selectedProject.outline_file, `De_cuong_${selectedProject.student_name}.pdf`)}
                    className="px-2.5 py-1.5 bg-white border border-slate-300 text-slate-700 rounded-lg text-xs font-semibold hover:bg-slate-50 transition"
                    title="Tải file PDF"
                  >
                    ⬇
                  </button>
                </div>
              </div>
            )}

            <form onSubmit={handleReviewOutline} className="space-y-3.5">
              {(() => {
                const isAlreadyApproved = selectedProject?.verdict === 'APPROVED' || selectedProject?.project_status === 'OUTLINE_APPROVED';
                return (
                  <>
                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1">Kết luận xét duyệt của GVHD</label>
                      <select
                        value={isAlreadyApproved ? 'APPROVED' : verdict}
                        onChange={(e) => setVerdict(e.target.value as any)}
                        disabled={isAlreadyApproved}
                        className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E] disabled:bg-slate-100 disabled:text-slate-600 disabled:cursor-not-allowed"
                      >
                        <option value="APPROVED">ĐỒNG Ý DUYỆT & CHUYỂN LÊN KHOA PHÊ DUYỆT</option>
                        {!isAlreadyApproved && (
                          <>
                            <option value="REVISION_REQUIRED">YÊU CẦU SINH VIÊN CHỈNH SỬA LẠI</option>
                            <option value="REJECTED">KHÔNG ĐẠT / TỪ CHỐI ĐỀ TÀI</option>
                          </>
                        )}
                      </select>
                    </div>

                    {isAlreadyApproved ? (
                      <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-900 leading-relaxed">
                        ✅ <b>Đề cương đã được đồng ý duyệt & chuyển lên Khoa:</b> Không thể chuyển lại thành yêu cầu sửa hoặc không đạt. Thầy/Cô chỉ có thể cập nhật thêm Ý kiến & Nhận xét cho Hội đồng Khoa nếu cần.
                      </div>
                    ) : (
                      <div className="p-2.5 rounded-lg bg-blue-50 border border-blue-200 text-xs text-blue-900 leading-relaxed">
                        ℹ️ <b>Quy trình 2 cấp:</b> Khi Thầy/Cô chọn <b>ĐỒNG Ý DUYỆT</b>, đề cương sẽ được chốt và tự động chuyển sang danh sách chờ duyệt của Khoa. Khi Khoa phê duyệt chính thức, hệ thống sẽ mở khóa Giai đoạn 4 cho sinh viên.
                      </div>
                    )}
                  </>
                );
              })()}

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Ý kiến & Nhận xét</label>
                <textarea
                  rows={3}
                  value={outlineComments}
                  onChange={(e) => setOutlineComments(e.target.value)}
                  placeholder="Ghi chú chi tiết cho sinh viên hoặc gửi Khoa..."
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={outlineGuard.requestClose}
                  className="px-4 py-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-[#2D469E] hover:bg-[#1D327B] text-white text-xs font-bold shadow-sm transition"
                >
                  {(selectedProject?.verdict === 'APPROVED' || selectedProject?.project_status === 'OUTLINE_APPROVED')
                    ? 'Lưu cập nhật ý kiến & nhận xét'
                    : verdict === 'APPROVED'
                    ? 'Chốt duyệt & Chuyển lên Khoa ➔'
                    : 'Lưu kết quả thẩm định'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal Weekly Feedback */}
      {showWeeklyModal && selectedReport && (
        <div
          className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn"
          onClick={weeklyGuard.handleOverlayClick}
        >
          <div
            className="bg-white border border-slate-200 border-t-4 border-t-[#2D469E] p-6 rounded-2xl max-w-2xl w-full max-h-[90vh] overflow-y-auto shadow-2xl space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-slate-200 pb-3">
              <div className="space-y-1 min-w-0">
                <h3 className="text-base font-bold text-slate-900">
                  Đánh giá Báo cáo Tuần {selectedReport.week_number}
                </h3>
                {selectedReportProject && (
                  <div className="space-y-0.5">
                    <p className="text-xs text-slate-600">
                      <b className="text-slate-800">{selectedReportProject.student_name}</b>
                      <span className="font-mono ml-1.5">({selectedReportProject.student_reg_no})</span>
                      {selectedReportProject.student_class && (
                        <span className="ml-1.5 text-slate-500">• {selectedReportProject.student_class}</span>
                      )}
                    </p>
                    {selectedReportProject.topic_title_vi && (
                      <p className="text-xs text-slate-600">
                        <b className="text-slate-800">Đề tài:</b> {selectedReportProject.topic_title_vi}
                      </p>
                    )}
                  </div>
                )}
              </div>
              <button
                type="button"
                onClick={weeklyGuard.requestClose}
                className="text-slate-400 hover:text-slate-700 text-lg leading-none px-1.5 py-1 rounded"
                title="Đóng"
                aria-label="Đóng"
              >
                ✕
              </button>
            </div>

            {/* Chi tiết toàn bộ nội dung sinh viên đã nộp */}
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-200/80">
                <span className="font-bold text-[#2D469E] uppercase tracking-wide text-[11px]">
                  📋 Thông tin báo cáo sinh viên đã nộp
                </span>
                {selectedReport.submitted_at && (
                  <span className="text-[11px] text-slate-500">
                    Nộp lúc: <b>{formatDateTimeVN(selectedReport.submitted_at)}</b>
                  </span>
                )}
              </div>

              <div className="utc-weekly-field">
                <span className="utc-weekly-field__label">📝 Tóm tắt công việc đã làm</span>
                <p className="text-slate-800 whitespace-pre-wrap break-words leading-relaxed">
                  {selectedReport.summary_content || '—'}
                </p>
              </div>

              <div className="utc-weekly-field">
                <span className="utc-weekly-field__label">📅 Kế hoạch tuần tiếp theo</span>
                {selectedReport.planned_tasks?.trim() ? (
                  <p className="text-slate-800 whitespace-pre-wrap break-words leading-relaxed">
                    {selectedReport.planned_tasks}
                  </p>
                ) : (
                  <p className="text-slate-400 italic">Sinh viên chưa nhập kế hoạch tuần tiếp theo</p>
                )}
              </div>

              <div className="utc-weekly-field">
                <span className="utc-weekly-field__label">🔗 Link GitHub / GitLab commit</span>
                {selectedReport.git_commit_link && safeExternalUrl(selectedReport.git_commit_link) ? (
                  <a
                    href={safeExternalUrl(selectedReport.git_commit_link)}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[#2D469E] underline font-semibold hover:text-blue-700 break-all inline-flex items-center gap-1"
                  >
                    <span>{selectedReport.git_commit_link}</span>
                    <span aria-hidden="true">↗</span>
                  </a>
                ) : (
                  <p className="text-slate-400 italic">Sinh viên chưa đính kèm link GitHub / GitLab</p>
                )}
              </div>

              <div className="utc-weekly-field">
                <span className="utc-weekly-field__label">📎 File bản nháp của dự án</span>
                {selectedReport.attached_file ? (
                  (() => {
                    const modalFileName = extractAttachmentFileName(selectedReport.attached_file);
                    return (
                      <div className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg bg-white border border-slate-200">
                        <span className="text-slate-800 font-semibold break-all" title={modalFileName}>
                          📄 {modalFileName}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() =>
                              handleOpenViewer(
                                selectedReport.attached_file,
                                modalFileName,
                                `Báo cáo Tuần ${selectedReport.week_number}`
                              )
                            }
                            className="text-[#2D469E] font-bold hover:text-blue-700 flex items-center gap-1 cursor-pointer bg-blue-50 px-2.5 py-1 rounded border border-blue-200 transition"
                          >
                            <span>👁 Xem file</span>
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              handleDownloadWeeklyFile(selectedReport.attached_file, modalFileName)
                            }
                            className="text-slate-700 hover:text-slate-900 font-semibold flex items-center gap-1 cursor-pointer bg-slate-100 px-2.5 py-1 rounded border border-slate-200 transition"
                          >
                            <span>⬇ Tải về</span>
                          </button>
                        </div>
                      </div>
                    );
                  })()
                ) : (
                  <p className="text-slate-400 italic">Không có file đính kèm</p>
                )}
              </div>
            </div>

            <form onSubmit={handleFeedbackWeekly} className="space-y-3.5">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Xếp loại tuần</label>
                <select
                  value={weeklyRating}
                  onChange={(e) => setWeeklyRating(e.target.value as WeeklyRatingValue)}
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                >
                  <option value="GOOD">Tốt / Đạt tiến độ</option>
                  <option value="ACCEPTABLE">Chấp nhận được</option>
                  <option value="LATE">Chậm tiến độ</option>
                  <option value="UNSATISFACTORY">Không đạt yêu cầu</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Nhận xét của GVHD</label>
                <textarea
                  rows={3}
                  value={weeklyFeedback}
                  onChange={(e) => setWeeklyFeedback(e.target.value)}
                  placeholder="Ghi chú góp ý cho sinh viên..."
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={weeklyGuard.requestClose}
                  className="px-4 py-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-[#2D469E] hover:bg-[#1D327B] text-white text-xs font-bold shadow-sm transition"
                >
                  Lưu nhận xét
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal Supervisor Eval */}
      {showEvalModal && (
        <div
          className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn"
          onClick={evalGuard.handleOverlayClick}
        >
          <div className="bg-white border border-slate-200 border-t-4 border-t-[#2D469E] p-6 rounded-2xl max-w-md w-full shadow-2xl space-y-4">
            <div className="border-b border-slate-200 pb-3">
              <h3 className="text-base font-bold text-slate-900">Phiếu Đánh giá của Giảng viên hướng dẫn</h3>
              <p className="text-xs text-slate-500 mt-1">{selectedProject?.student_name} - {selectedProject?.topic_title_vi}</p>
            </div>
            <form onSubmit={(e) => { e.preventDefault(); handleSupervisorEvaluation(false); }} className="space-y-3.5">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Điểm hướng dẫn (Thang 10, tối đa 10.0đ)</label>
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="10"
                  required
                  placeholder="VD: 8.5"
                  value={evalScore}
                  onChange={(e) => setEvalScore(e.target.value)}
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                />
              </div>

              <div>
                <label className="flex items-center gap-2 cursor-pointer py-1">
                  <input
                    type="checkbox"
                    checked={isEligible}
                    onChange={(e) => setIsEligible(e.target.checked)}
                    className="w-4 h-4 rounded text-[#2D469E] bg-white border-slate-300 focus:ring-[#2D469E]"
                  />
                  <span className="text-xs font-bold text-emerald-800 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-300">
                    Đồng ý cho sinh viên bảo vệ trước Hội đồng
                  </span>
                </label>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Nhận xét chi tiết về thái độ & kết quả ĐATN</label>
                <textarea
                  rows={3}
                  value={evalFeedback}
                  onChange={(e) => setEvalFeedback(e.target.value)}
                  placeholder="Sinh viên hoàn thành đầy đủ khối lượng công việc, ứng dụng demo chạy tốt..."
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={evalGuard.requestClose}
                  className="px-4 py-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                >
                  Hủy
                </button>
                <button
                  type="button"
                  onClick={() => handleSupervisorEvaluation(true)}
                  className="px-3 py-2 rounded-lg bg-amber-500 hover:bg-amber-600 text-white text-xs font-bold transition shadow-sm"
                >
                  💾 Lưu nháp (Draft)
                </button>
                <button
                  type="button"
                  onClick={() => handleSupervisorEvaluation(false)}
                  className="px-3 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition shadow-sm"
                >
                  ✓ Lưu chính thức
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal Reviewer Eval */}
      {showReviewerModal && (
        <div
          className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn"
          onClick={reviewerGuard.handleOverlayClick}
        >
          <div className="bg-white border border-slate-200 border-t-4 border-t-[#2D469E] p-6 rounded-2xl max-w-md w-full shadow-2xl space-y-4">
            <div className="border-b border-slate-200 pb-3">
              <h3 className="text-base font-bold text-slate-900">Phiếu Chấm Giảng viên Phản biện (20%)</h3>
              <p className="text-xs text-slate-500 mt-1">{selectedProject?.student_name} - {selectedProject?.topic_title_vi}</p>
            </div>
            <form onSubmit={handleReviewerEvaluation} className="space-y-3.5">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Điểm phản biện (Thang 10, tối đa 10.0đ)</label>
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="10"
                  required
                  placeholder="VD: 8.0"
                  value={revScore}
                  onChange={(e) => setRevScore(e.target.value)}
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Kết luận phản biện <span className="text-rose-500">*</span>
                </label>
                <select
                  value={revVerdict}
                  onChange={(e) => setRevVerdict(e.target.value as any)}
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                >
                  <option value="APPROVED">Cho phép bảo vệ</option>
                  <option value="CONDITIONAL">Bảo vệ có điều kiện</option>
                  <option value="REJECTED">Không cho phép bảo vệ</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Nhận xét & Câu hỏi phản biện</label>
                <textarea
                  rows={3}
                  value={revFeedback}
                  onChange={(e) => setRevFeedback(e.target.value)}
                  placeholder="Đề tài có tính ứng dụng cao, câu hỏi phản biện: Phương pháp bảo mật xác thực được thực hiện ra sao?..."
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={reviewerGuard.requestClose}
                  className="px-4 py-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-[#2D469E] hover:bg-[#1D327B] text-white text-xs font-bold shadow-sm transition"
                >
                  Lưu điểm & Kết luận
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal Quản lý Nhật ký & Giao việc cho SV */}
      {showSupervisionModal && (
        <div
          className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn"
          onClick={supervisionGuard.handleOverlayClick}
        >
          <div className="bg-white border border-slate-200 border-t-4 border-t-[#2D469E] p-6 rounded-2xl max-w-3xl w-full max-h-[90vh] overflow-y-auto shadow-2xl space-y-5 text-slate-900">
            {/* Modal Header */}
            <div className="flex items-start justify-between border-b border-slate-200 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-bold text-[#2D469E]">
                    {supervisionProject?.student_reg_no}
                  </span>
                  <span className="text-base font-bold text-slate-900">
                    {supervisionProject?.student_name}
                  </span>
                  <span className="text-xs text-slate-500 font-semibold">({supervisionProject?.student_class})</span>
                </div>
                <h4 className="text-xs font-medium text-slate-700 mt-1">
                  <b>Đề tài:</b> {supervisionProject?.topic_title_vi}
                </h4>
              </div>

              <button
                onClick={supervisionGuard.requestClose}
                className="w-8 h-8 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-600 flex items-center justify-center text-sm font-bold transition"
              >
                ✕
              </button>
            </div>

            {/* Sub Tabs */}
            <div className="flex gap-2 border-b border-slate-200 pb-2">
              <button
                onClick={() => setSupervisionSubTab('tasks')}
                className={`px-4 py-2 rounded-lg text-xs font-bold transition flex items-center gap-2 ${
                  supervisionSubTab === 'tasks'
                    ? 'bg-[#2D469E] text-white shadow-sm'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                }`}
              >
                <span>📌</span>
                <span>Nhiệm vụ & Giao việc ({supervisionTasks.length})</span>
              </button>
              <button
                onClick={() => setSupervisionSubTab('logs')}
                className={`px-4 py-2 rounded-lg text-xs font-bold transition flex items-center gap-2 ${
                  supervisionSubTab === 'logs'
                    ? 'bg-[#2D469E] text-white shadow-sm'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                }`}
              >
                <span>🗓️</span>
                <span>Nhật ký họp định kỳ ({supervisionLogs.length})</span>
              </button>
            </div>

            {/* Content: Tasks Sub-Tab */}
            {supervisionSubTab === 'tasks' && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h5 className="text-sm font-bold text-slate-900">Danh sách công việc giao cho sinh viên</h5>
                    <p className="text-xs text-slate-500">
                      Sinh viên sẽ nhận được thông báo và theo dõi hạn nộp trên Task Board cá nhân.
                    </p>
                  </div>
                  <div className="flex flex-wrap justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => supervisionProject && handleConfirmStage5Completion(supervisionProject)}
                      disabled={
                        supervisionTasks.length === 0 ||
                        stage5InvalidTasks > 0 ||
                        confirmingStage5ProjectId === supervisionProject?.id
                      }
                      className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-sm transition flex items-center gap-1.5 disabled:opacity-45 disabled:cursor-not-allowed"
                      title={stage5CompletionHint}
                    >
                      <span>✓</span>
                      <span>{confirmingStage5ProjectId === supervisionProject?.id ? 'Đang chuyển...' : 'Hoàn tất GĐ5 → GĐ6'}</span>
                    </button>
                    <button
                      onClick={() => setShowAddTaskForm(!showAddTaskForm)}
                      className="px-3.5 py-1.5 rounded-lg bg-[#2D469E] hover:bg-[#1D327B] text-white text-xs font-bold shadow-sm transition flex items-center gap-1.5"
                    >
                      <span>{showAddTaskForm ? '✕ Đóng form' : '+ Giao việc mới'}</span>
                    </button>
                  </div>
                </div>

                {/* Add Task Form */}
                {showAddTaskForm && (
                  <form onSubmit={handleCreateTask} className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-3">
                    <h6 className="text-xs font-bold text-[#2D469E] uppercase">Thêm nhiệm vụ mới</h6>
                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1">Tên nhiệm vụ / công việc *</label>
                      <input
                        type="text"
                        required
                        placeholder="Ví dụ: Hoàn thành thiết kế giao diện Figma cho phân hệ sinh viên"
                        value={taskTitle}
                        onChange={(e) => setTaskTitle(e.target.value)}
                        className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                      />
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-bold text-slate-700 mb-1">Mức độ ưu tiên</label>
                        <select
                          value={taskPriority}
                          onChange={(e) => setTaskPriority(e.target.value as any)}
                          className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                        >
                          <option value="LOW">Thấp</option>
                          <option value="MEDIUM">Trung bình</option>
                          <option value="HIGH">Cao</option>
                          <option value="URGENT">Khẩn cấp</option>
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-bold text-slate-700 mb-1">Hạn nộp (Deadline)</label>
                        <input
                          type="date"
                          min={getTodayDateStr()}
                          value={taskDueDate}
                          onChange={(e) => setTaskDueDate(e.target.value)}
                          className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1">Mô tả chi tiết / Hướng dẫn</label>
                      <textarea
                        rows={2}
                        placeholder="Ghi chú cụ thể các tiêu chuẩn, link tài liệu tham khảo..."
                        value={taskDesc}
                        onChange={(e) => setTaskDesc(e.target.value)}
                        className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                      />
                    </div>

                    <div className="flex justify-end gap-2 pt-1 border-t border-slate-200">
                      <button
                        type="button"
                        onClick={() => setShowAddTaskForm(false)}
                        className="px-3.5 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                      >
                        Hủy
                      </button>
                      <button
                        type="submit"
                        disabled={savingTask}
                        className="px-4 py-1.5 rounded-lg bg-[#2D469E] hover:bg-[#1D327B] text-white text-xs font-bold shadow-sm disabled:opacity-50"
                      >
                        {savingTask ? <><span className="m-spinner" aria-hidden="true" /> Đang lưu...</> : 'Giao việc ngay'}
                      </button>
                    </div>
                  </form>
                )}

                {/* Tasks List */}
                {loadingSupervision ? (
                  <div className="py-8 text-center text-slate-500 text-xs">Đang tải danh sách nhiệm vụ...</div>
                ) : supervisionTasks.length === 0 ? (
                  <div className="p-6 text-center bg-slate-50 rounded-xl border border-dashed border-slate-300 text-slate-500 text-xs">
                    Chưa có nhiệm vụ nào được giao cho sinh viên này. Bấm nút <b>"+ Giao việc mới"</b> ở trên để giao bài.
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {supervisionTasks.map((t) => {
                      const isReviewed = Boolean(t.reviewed_at) || ['ACCEPTED', 'REVISION_REQUIRED'].includes(t.review_verdict);
                      const canReview = t.review_verdict === 'PENDING' &&
                        Boolean(t.deliverable_file || t.deliverable_url) &&
                        Boolean(t.student_notes?.trim?.());
                      return (
                      <div
                        key={t.id}
                        className="p-3.5 rounded-xl bg-white border border-slate-200 shadow-sm flex items-start justify-between gap-3 hover:border-[#2D469E] transition"
                      >
                        <div className="space-y-1 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className={`text-xs font-bold ${t.is_completed ? 'line-through text-slate-400' : 'text-slate-900'}`}>
                              {t.title}
                            </span>
                            <span className={`text-[10px] font-bold px-2 py-0.5 rounded uppercase border ${
                              t.priority === 'URGENT' ? 'bg-rose-50 text-rose-800 border-rose-300' :
                              t.priority === 'HIGH' ? 'bg-amber-50 text-amber-800 border-amber-300' :
                              'bg-[#EEF3FB] text-[#2D469E] border-[#B9D1F8]'
                            }`}>
                              {t.priority_display || t.priority}
                            </span>
                            {t.is_completed ? (
                              <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-300">
                                ✅ Đã hoàn thành
                              </span>
                            ) : (
                              <span className="text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200 font-semibold">
                                ⏳ Chưa xong
                              </span>
                            )}

                            {/* Phase 5 Verdict Badge */}
                            {t.review_verdict && t.review_verdict !== 'NOT_SUBMITTED' && (
                              <span className={`text-[10px] font-bold px-2 py-0.5 rounded border ${
                                t.review_verdict === 'ACCEPTED' ? 'bg-emerald-50 text-emerald-800 border-emerald-300' :
                                t.review_verdict === 'REVISION_REQUIRED' ? 'bg-rose-50 text-rose-800 border-rose-300' :
                                'bg-amber-50 text-amber-800 border-amber-300'
                              }`}>
                                {t.review_verdict === 'ACCEPTED' ? '🎯 Đạt' :
                                 t.review_verdict === 'REVISION_REQUIRED' ? '⚠️ Cần sửa' :
                                 '⏳ Chờ đánh giá'}
                              </span>
                            )}
                          </div>
                          {t.description && <p className="text-xs text-slate-600">{t.description}</p>}
                          <div className="text-[11px] text-slate-500 flex items-center gap-3 pt-0.5">
                            {t.due_date && <span>Hạn: <b className="text-slate-700">{formatDateVN(t.due_date)}</b></span>}
                            {t.completed_at && (
                              <span className="text-emerald-700 font-semibold">
                                Hoàn thành lúc: {new Date(t.completed_at).toLocaleDateString('vi-VN')}
                              </span>
                            )}
                          </div>

                          {/* Phase 5: Student Deliverable */}
                          {(t.deliverable_file || t.deliverable_url) && (
                            <div className="mt-1.5 p-2 rounded bg-slate-50 border border-slate-200 text-[11px] space-y-1">
                              <span className="font-bold text-emerald-800">📦 Sản phẩm SV nộp:</span>
                              <div className="flex flex-wrap items-center gap-2">
                                {t.deliverable_file && (
                                  <div className="flex items-center gap-1.5">
                                    <button
                                      type="button"
                                      onClick={() => handleOpenViewer(t.deliverable_file, `Sản phẩm: ${t.title}`, 'Sản phẩm nhiệm vụ')}
                                      className="text-[#2D469E] underline font-bold hover:text-blue-700 flex items-center gap-1 cursor-pointer bg-blue-50 px-2 py-0.5 rounded border border-blue-200"
                                    >
                                      <span>👁 Xem file đính kèm</span>
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => apiService.downloadFile(t.deliverable_file)}
                                      className="text-slate-600 hover:text-slate-900 text-xs flex items-center gap-0.5 cursor-pointer bg-slate-100 px-1.5 py-0.5 rounded border border-slate-200"
                                      title="Tải về máy"
                                    >
                                      <span>⬇ Tải file</span>
                                    </button>
                                  </div>
                                )}
                                {t.deliverable_url && (
                                  <a href={safeExternalUrl(t.deliverable_url)} target="_blank" rel="noreferrer" className="text-[#2D469E] underline font-bold hover:text-blue-700">
                                    Link sản phẩm (Git/Drive) ↗
                                  </a>
                                )}
                              </div>
                            </div>
                          )}

                          {t.student_notes && (
                            <div className="mt-1 p-2 rounded bg-blue-50 border border-blue-200 text-[11px] text-blue-900">
                              <span className="font-bold text-[#2D469E]">📝 Ghi chú từ SV:</span> {t.student_notes}
                            </div>
                          )}

                          {t.supervisor_review_notes && (
                            <div className={`mt-1 p-2 rounded text-[11px] border ${
                              t.review_verdict === 'REVISION_REQUIRED'
                                ? 'bg-rose-50 border-rose-300 text-rose-900'
                                : 'bg-emerald-50 border-emerald-300 text-emerald-900'
                            }`}>
                              <span className="font-bold">
                                {t.review_verdict === 'REVISION_REQUIRED' ? '⚠️ Yêu cầu sửa của GV:' : '💬 Nhận xét của GV:'}
                              </span>{' '}
                              {t.supervisor_review_notes}
                            </div>
                          )}
                        </div>

                        <div className="flex flex-col items-end gap-1.5">
                          <button
                            onClick={() => handleOpenTaskReview(t)}
                            disabled={!canReview}
                            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition flex items-center gap-1 shadow-sm border ${
                              isReviewed
                                ? 'bg-blue-50 hover:bg-blue-100 text-blue-800 border-blue-300'
                                : 'bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border-emerald-300'
                            } disabled:opacity-45 disabled:cursor-not-allowed`}
                            title={
                              !canReview
                                ? t.review_verdict === 'REVISION_REQUIRED'
                                  ? 'Đang chờ sinh viên nộp bản đã sửa'
                                  : t.review_verdict === 'ACCEPTED'
                                  ? 'Nhiệm vụ đã được đánh giá Đạt'
                                  : 'Sinh viên phải nộp sản phẩm và ghi chú trước khi GVHD đánh giá'
                                : isReviewed
                                ? 'Nhiệm vụ đã được đánh giá - bấm để xem hoặc cập nhật'
                                : 'Đánh giá sản phẩm nhiệm vụ của SV'
                            }
                          >
                            <span>{isReviewed ? '✓' : '⚖️'}</span>
                            <span>{isReviewed ? 'Đã đánh giá' : 'Đánh giá'}</span>
                          </button>
                          <button
                            onClick={() => handleDeleteTask(t.id)}
                            className="px-2 py-0.5 rounded bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 text-[11px] font-semibold transition"
                            title="Xóa nhiệm vụ"
                          >
                            Xóa
                          </button>
                        </div>
                      </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {/* Content: Meeting Logs Sub-Tab */}
            {supervisionSubTab === 'logs' && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h5 className="text-sm font-bold text-slate-900">Biên bản / Nhật ký các buổi làm việc</h5>
                    <p className="text-xs text-slate-500">
                      Ghi nhận định kỳ nội dung trao đổi, tiến độ và nhận xét của GVHD.
                    </p>
                  </div>
                  <button
                    onClick={() => setShowAddLogForm(!showAddLogForm)}
                    className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-sm transition flex items-center gap-1.5"
                  >
                    <span>{showAddLogForm ? '✕ Đóng form' : '+ Thêm nhật ký'}</span>
                  </button>
                </div>

                {/* Add Meeting Log Form */}
                {showAddLogForm && (
                  <form onSubmit={handleCreateMeetingLog} className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-3">
                    <h6 className="text-xs font-bold text-emerald-800 uppercase">Ghi nhận buổi làm việc mới</h6>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                      <div>
                        <label className="block text-xs font-bold text-slate-700 mb-1">Ngày làm việc *</label>
                        <input
                          type="date"
                          required
                          value={meetingDate}
                          onChange={(e) => setMeetingDate(e.target.value)}
                          className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-bold text-slate-700 mb-1">Thời gian</label>
                        <input
                          type="text"
                          value={meetingTime}
                          onChange={(e) => setMeetingTime(e.target.value)}
                          placeholder="VD: 09:00 - 10:30"
                          className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-bold text-slate-700 mb-1">Hình thức</label>
                        <select
                          value={meetingType}
                          onChange={(e) => setMeetingType(e.target.value as any)}
                          className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                        >
                          <option value="OFFLINE">Gặp trực tiếp</option>
                          <option value="ONLINE">Trực tuyến (Meet/Zoom)</option>
                        </select>
                      </div>
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1">
                        {meetingType === 'ONLINE' ? 'Link phòng họp trực tuyến (Google Meet / Zoom) *' : 'Địa điểm họp trực tiếp'}
                      </label>
                      <input
                        type="text"
                        required={meetingType === 'ONLINE'}
                        placeholder={meetingType === 'ONLINE' ? 'VD: https://meet.google.com/abc-defg-hij hoặc https://zoom.us/j/...' : 'VD: Văn phòng bộ môn P405 hoặc phòng LAB...'}
                        value={locationOrLink}
                        onChange={(e) => setLocationOrLink(e.target.value)}
                        className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1">Nội dung đã trao đổi / Tiến độ *</label>
                      <textarea
                        rows={3}
                        required
                        placeholder="Tóm tắt nội dung sinh viên báo cáo, vấn đề thảo luận..."
                        value={contentDiscussed}
                        onChange={(e) => setContentDiscussed(e.target.value)}
                        className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1">Góp ý & Nhận xét của GVHD</label>
                      <textarea
                        rows={2}
                        placeholder="Đánh giá kết quả tuần qua, yêu cầu cần bổ sung chỉnh sửa..."
                        value={supervisorNotes}
                        onChange={(e) => setSupervisorNotes(e.target.value)}
                        className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                      />
                    </div>

                    {/* Feature 5: Giao việc tuần tới làm căn cứ đánh giá điểm quá trình */}
                    <div className="p-3 bg-white rounded-lg border border-slate-200 space-y-3">
                      <div className="flex items-center justify-between">
                        <label className="flex items-center gap-2 cursor-pointer text-xs font-bold text-amber-800">
                          <input
                            type="checkbox"
                            checked={logAssignTask}
                            onChange={(e) => setLogAssignTask(e.target.checked)}
                            className="rounded border-slate-300 text-[#2D469E] focus:ring-0"
                          />
                          <span>📌 Giao nhiệm vụ cho tuần tới (Lưu làm căn cứ chấm điểm quá trình)</span>
                        </label>
                        <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-300 font-bold">
                          ⭐ Căn cứ điểm quá trình
                        </span>
                      </div>

                      {logAssignTask && (
                        <div className="space-y-2.5 pt-2 border-t border-slate-200">
                          <div>
                            <label className="block text-[11px] font-bold text-slate-700 mb-1">Tên công việc / nhiệm vụ *</label>
                            <input
                              type="text"
                              required={logAssignTask}
                              placeholder="VD: Thiết kế cơ sở dữ liệu và dựng API phân hệ xác thực"
                              value={logTaskTitle}
                              onChange={(e) => setLogTaskTitle(e.target.value)}
                              className="w-full px-3 py-1.5 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                            />
                          </div>

                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                            <div>
                              <label className="block text-[11px] font-bold text-slate-700 mb-1">Mức độ ưu tiên</label>
                              <select
                                value={logTaskPriority}
                                onChange={(e) => setLogTaskPriority(e.target.value as any)}
                                className="w-full px-3 py-1.5 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                              >
                                <option value="LOW">Thấp</option>
                                <option value="MEDIUM">Trung bình</option>
                                <option value="HIGH">Cao</option>
                                <option value="URGENT">Khẩn cấp</option>
                              </select>
                            </div>
                            <div>
                              <label className="block text-[11px] font-bold text-slate-700 mb-1">Hạn nộp (Deadline)</label>
                              <input
                                type="date"
                                min={getTodayDateStr()}
                                value={logTaskDueDate}
                                onChange={(e) => setLogTaskDueDate(e.target.value)}
                                className="w-full px-3 py-1.5 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                              />
                            </div>
                          </div>

                          <div>
                            <label className="block text-[11px] font-bold text-slate-700 mb-1">Chi tiết yêu cầu & Hướng dẫn</label>
                            <textarea
                              rows={2}
                              placeholder="Ghi chú chi tiết kết quả cần đạt, tài liệu đính kèm..."
                              value={logTaskDesc}
                              onChange={(e) => setLogTaskDesc(e.target.value)}
                              className="w-full px-3 py-1.5 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                            />
                          </div>
                        </div>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-slate-700 mb-1">Kế hoạch kỳ họp tiếp theo</label>
                      <input
                        type="text"
                        placeholder="VD: Báo cáo kết quả kiểm thử và hoàn thiện báo cáo bản nháp"
                        value={nextMeetingPlan}
                        onChange={(e) => setNextMeetingPlan(e.target.value)}
                        className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                      />
                    </div>

                    <div className="flex justify-end gap-2 pt-1 border-t border-slate-200">
                      <button
                        type="button"
                        onClick={() => setShowAddLogForm(false)}
                        className="px-3.5 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                      >
                        Hủy
                      </button>
                      <button
                        type="submit"
                        disabled={savingLog}
                        className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-sm disabled:opacity-50"
                      >
                        {savingLog ? <><span className="m-spinner" aria-hidden="true" /> Đang lưu...</> : 'Lưu nhật ký & Căn cứ đánh giá'}
                      </button>
                    </div>
                  </form>
                )}

                {/* Logs List */}
                {loadingSupervision ? (
                  <div className="py-8 text-center text-slate-500 text-xs">Đang tải nhật ký...</div>
                ) : supervisionLogs.length === 0 ? (
                  <div className="p-6 text-center bg-slate-50 rounded-xl border border-dashed border-slate-300 text-slate-500 text-xs">
                    Chưa có nhật ký buổi họp nào được lưu. Bấm <b>"+ Thêm nhật ký"</b> để tạo buổi đầu tiên.
                  </div>
                ) : (
                  <div className="space-y-3">
                    {supervisionLogs.map((log, idx) => (
                      <div key={log.id} className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm space-y-2.5">
                        <div className="flex flex-wrap justify-between items-center gap-2 text-xs">
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-slate-900">
                              #{supervisionLogs.length - idx} - Ngày {formatDateVN(log.meeting_date)} ({log.meeting_time})
                            </span>
                            <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-300 font-bold">
                              ⭐ Căn cứ điểm quá trình
                            </span>
                          </div>

                          <div className="flex items-center gap-2">
                            <span className={`text-[10px] px-2 py-0.5 rounded font-bold border ${
                              log.meeting_type === 'ONLINE'
                                ? 'bg-purple-50 text-purple-800 border-purple-300'
                                : 'bg-blue-50 text-blue-800 border-blue-300'
                            }`}>
                              {log.meeting_type_display || (log.meeting_type === 'ONLINE' ? 'Trực tuyến (Meet/Zoom)' : 'Gặp trực tiếp')}
                            </span>
                            {log.location_or_link && (log.meeting_type === 'ONLINE' || log.location_or_link.startsWith('http')) && (
                              <a
                                href={safeExternalUrl(log.location_or_link)}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded bg-[#EEF3FB] hover:bg-blue-100 text-[#2D469E] border border-[#B9D1F8] text-[10px] font-bold transition"
                              >
                                <span>📹 Tham gia cuộc họp ↗</span>
                              </a>
                            )}
                          </div>
                        </div>

                        {log.location_or_link && !(log.meeting_type === 'ONLINE' || log.location_or_link.startsWith('http')) && (
                          <div className="text-[11px] text-slate-500">
                            📍 Địa điểm: <span className="text-slate-800 font-semibold">{log.location_or_link}</span>
                          </div>
                        )}

                        <div className="text-xs text-slate-700 bg-slate-50 p-2.5 rounded-lg border border-slate-200">
                          <span className="font-bold text-slate-900">Nội dung trao đổi:</span> {log.content_discussed}
                        </div>

                        {log.supervisor_notes && (
                          <div className="text-xs text-emerald-800 bg-emerald-50 p-2.5 rounded-lg border border-emerald-200">
                            <span className="font-bold">Nhận xét GVHD:</span> {log.supervisor_notes}
                          </div>
                        )}

                        {log.tasks && log.tasks.length > 0 && (
                          <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 space-y-1.5 text-xs">
                            <span className="font-bold text-amber-800">📌 Nhiệm vụ giao tuần tới (Căn cứ đánh giá):</span>
                            {log.tasks.map((t: any) => (
                              <div key={t.id} className="flex items-center justify-between text-slate-700 pl-2">
                                <span>• <b>{t.title}</b> {t.due_date && <span className="text-slate-500">(Hạn: {formatDateVN(t.due_date)})</span>}</span>
                                <span className={`text-[10px] px-1.5 py-0.2 rounded uppercase font-bold border ${
                                  t.priority === 'URGENT' ? 'bg-rose-50 text-rose-800 border-rose-300' : 'bg-slate-100 text-slate-700 border-slate-300'
                                }`}>
                                  {t.priority_display || t.priority}
                                </span>
                              </div>
                            ))}
                          </div>
                        )}

                        {log.next_meeting_plan && (
                          <div className="text-[11px] text-slate-500">
                            <b>Kế hoạch kỳ tới:</b> {log.next_meeting_plan}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Modal Phase 3: Xác nhận đề tài của Giảng viên hướng dẫn */}
      {showTopicConfirmModal && (
        <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn">
          <div className="bg-white border border-slate-200 border-t-4 border-t-[#2D469E] p-6 rounded-2xl max-w-lg w-full shadow-2xl space-y-4 text-slate-900">
            <div className="border-b border-slate-200 pb-3">
              <span className="text-xs text-amber-800 font-bold uppercase tracking-wider bg-amber-50 px-2.5 py-0.5 rounded border border-amber-300">
                Giai đoạn 3: GV Xác nhận đề tài
              </span>
              <h3 className="text-base font-bold text-slate-900 mt-2">
                {selectedTopicProject?.student_name} ({selectedTopicProject?.student_reg_no})
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                GVHD và SV cùng thống nhất tên đề tài trước khi trình Khoa phê duyệt chính thức.
              </p>
            </div>

            <form onSubmit={handleConfirmTopic} className="space-y-4 text-xs">
              <div>
                <label className="block text-slate-700 font-bold mb-1">Tên đề tài tiếng Việt (*)</label>
                <textarea
                  rows={3}
                  required
                  value={topicConfirmVi}
                  onChange={(e) => setTopicConfirmVi(e.target.value)}
                  placeholder="Nhập tên đề tài tiếng Việt chính xác..."
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                />
              </div>

              <div>
                <label className="block text-slate-700 font-bold mb-1">Tên đề tài tiếng Anh</label>
                <textarea
                  rows={2}
                  value={topicConfirmEn}
                  onChange={(e) => setTopicConfirmEn(e.target.value)}
                  placeholder="Nhập tên đề tài tiếng Anh (nếu có)..."
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                />
              </div>

              <div className="p-3 rounded-lg bg-blue-50 border border-blue-200 text-[#2D469E] text-[11px] font-medium">
                ℹ️ Sau khi GV bấm xác nhận, đề tài sẽ chuyển trạng thái <b>TOPIC_CONFIRMED</b> và sẵn sàng trình Ban Chủ nhiệm Khoa duyệt.
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowTopicConfirmModal(false)}
                  className="px-4 py-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={confirmingTopic}
                  className="px-5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-sm transition disabled:opacity-50"
                >
                  {confirmingTopic ? <><span className="m-spinner" aria-hidden="true" /> Đang xác nhận...</> : '✓ Xác nhận đề tài'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal Phase 5: GV Đánh giá kết quả nhiệm vụ của sinh viên */}
      {showTaskReviewModal && selectedTaskForReview && (
        <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn">
          <div className="bg-white border border-slate-200 border-t-4 border-t-[#2D469E] p-6 rounded-2xl max-w-lg w-full shadow-2xl space-y-4 text-slate-900">
            <div className="border-b border-slate-200 pb-3">
              <span className="text-xs text-emerald-800 font-bold uppercase tracking-wider bg-emerald-50 px-2.5 py-0.5 rounded border border-emerald-300">
                Giai đoạn 5: Đánh giá nhiệm vụ
              </span>
              <h3 className="text-base font-bold text-slate-900 mt-2">{selectedTaskForReview.title}</h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Xem sản phẩm sinh viên nộp và đưa ra kết luận Đạt hoặc Yêu cầu sửa đổi.
              </p>
            </div>

            {/* Deliverable details */}
            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-2">
              <h5 className="font-bold text-slate-900">Kết quả sinh viên đã nộp:</h5>
              {selectedTaskForReview.deliverable_file || selectedTaskForReview.deliverable_url ? (
                <div className="flex flex-wrap items-center gap-3">
                  {selectedTaskForReview.deliverable_file && (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleOpenViewer(selectedTaskForReview.deliverable_file, `Sản phẩm: ${selectedTaskForReview.title}`, 'Sản phẩm nhiệm vụ')}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#2D469E] text-white font-bold hover:bg-[#1D327B] cursor-pointer"
                      >
                        <span>👁 Xem file đính kèm</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => apiService.downloadFile(selectedTaskForReview.deliverable_file)}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-200 text-slate-700 font-semibold hover:bg-slate-300 cursor-pointer"
                        title="Tải về máy"
                      >
                        <span>📥 Tải file</span>
                      </button>
                    </div>
                  )}
                  {selectedTaskForReview.deliverable_url && (
                    <a
                      href={safeExternalUrl(selectedTaskForReview.deliverable_url)}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-purple-50 text-purple-800 border border-purple-200 font-bold hover:bg-purple-100"
                    >
                      <span>🔗</span> Link kho lưu trữ / Demo ↗
                    </a>
                  )}
                </div>
              ) : (
                <p className="text-slate-400 italic">Sinh viên chưa đính kèm file hoặc link trực tuyến.</p>
              )}

              {selectedTaskForReview.student_notes && (
                <div className="pt-1 text-slate-700">
                  <span className="text-slate-900 font-bold">Ghi chú từ sinh viên:</span> {selectedTaskForReview.student_notes}
                </div>
              )}
            </div>

            <form onSubmit={handleSubmitTaskReview} className="space-y-4 text-xs">
              <div>
                <label className="block text-slate-700 font-bold mb-1">Kết luận đánh giá (*)</label>
                <select
                  value={taskReviewVerdict}
                  onChange={(e) => setTaskReviewVerdict(e.target.value as any)}
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                >
                  <option value="ACCEPTED">🎯 ĐẠT YÊU CẦU (Hoàn thành nhiệm vụ)</option>
                  <option value="REVISION_REQUIRED">⚠️ CHƯA ĐẠT / YÊU CẦU SỬA LẠI</option>
                </select>
              </div>

              <div>
                <label className="block text-slate-700 font-bold mb-1">
                  Nhận xét & Hướng dẫn sửa đổi (nếu có):
                </label>
                <textarea
                  rows={3}
                  value={taskReviewNotes}
                  onChange={(e) => setTaskReviewNotes(e.target.value)}
                  placeholder="Ghi nhận xét đánh giá, chỉ ra điểm cần khắc phục hoặc sửa lại..."
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-[#2D469E]"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowTaskReviewModal(false)}
                  className="px-4 py-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                >
                  Đóng
                </button>
                <button
                  type="submit"
                  disabled={reviewingTask}
                  className="px-5 py-2 rounded-lg bg-[#2D469E] hover:bg-[#1D327B] text-white text-xs font-bold shadow-sm transition disabled:opacity-50"
                >
                  {reviewingTask ? <><span className="m-spinner" aria-hidden="true" /> Đang lưu...</> : 'Lưu kết quả đánh giá'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
      {/* Tab 6: Deferrals Management for Khoa / Ban Chu Nhiem (FLOW_24) */}
      {activeTab === 'deferrals' && (
        <div className="utc-supervisor-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
            <div>
              <h3 className="font-bold text-base text-slate-900 flex items-center gap-2">
                <span>📋</span> Quản lý Đơn Xin Bảo Lưu Đồ Án Tốt Nghiệp ({deferralRequests.length})
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Khoa phê duyệt chuyển trạng thái sang <b>DEFERRED (Bảo lưu)</b> hoặc từ chối loại khỏi đợt (DISQUALIFIED).
              </p>
            </div>
            <button
              onClick={() => fetchData()}
              className="utc-btn-refresh-deferral"
            >
              🔄 Tải lại danh sách
            </button>
          </div>

          {deferralRequests.length === 0 ? (
            <div className="utc-supervisor-empty-box">
              <h4>Chưa có đơn bảo lưu</h4>
              <p className="text-sm">Hiện tại không có đơn xin bảo lưu đồ án nào cần xử lý.</p>
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200">
              <table className="m-stagger utc-supervisor-table">
                <thead>
                  <tr>
                    <th className="p-3">MSSV</th>
                    <th className="p-3">Sinh viên</th>
                    <th className="p-3">Phân loại lý do</th>
                    <th className="p-3">Chi tiết lý do & Nguyện vọng</th>
                    <th className="p-3">Minh chứng</th>
                    <th className="p-3">Thời gian nộp</th>
                    <th className="p-3">Trạng thái</th>
                    <th className="p-3 text-right">Khoa duyệt bảo lưu</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {deferralRequests.map((req) => (
                    <tr key={req.id}>
                      <td className="p-3 utc-sup-mssv">
                        {req.student?.registration_no || req.student_registration_no || 'N/A'}
                      </td>
                      <td className="p-3 font-bold text-slate-900">
                        {req.student?.full_name || req.student_name || 'Sinh viên'}
                      </td>
                      <td className="p-3">
                        <span className="utc-badge-deferral-reason">
                          {req.reason_category_display || req.reason_category || 'Bảo lưu'}
                        </span>
                      </td>
                      <td className="p-3 max-w-xs whitespace-pre-line">
                        <div>{req.reason || req.reason_details}</div>
                        {req.created_by_admin && (
                          <div className="mt-1 inline-block text-[10px] font-bold px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-200">
                            🏛️ Khoa lập hộ
                          </div>
                        )}
                        {req.supervisor_feedback && (
                          <div className="mt-1.5 p-2 rounded-lg bg-sky-50 border border-sky-200 text-sky-900 text-xs">
                            <span className="font-bold">💬 Ý kiến GVHD:</span> {req.supervisor_feedback}
                          </div>
                        )}
                      </td>
                      <td className="p-3">
                        {req.evidence_file ? (
                          <a
                            href={req.evidence_file}
                            target="_blank"
                            rel="noreferrer"
                            className="utc-sup-link"
                          >
                            <span>📎</span> Xem file ↗
                          </a>
                        ) : (
                          <span className="text-slate-400 italic">Không có</span>
                        )}
                      </td>
                      <td className="p-3 text-slate-500 whitespace-nowrap">
                        {req.submitted_at || req.created_at ? new Date(req.submitted_at || req.created_at).toLocaleString('vi-VN') : 'N/A'}
                      </td>
                      <td className="p-3">
                        <span className={`utc-badge-deferral-status ${
                          req.status === 'APPROVED' ? 'approved' :
                          req.status === 'REJECTED' ? 'rejected' :
                          'pending'
                        }`}>
                          {req.status === 'APPROVED' ? 'Đã duyệt bảo lưu' :
                           req.status === 'REJECTED' ? 'Bị từ chối' : 'Chờ Khoa duyệt'}
                        </span>
                      </td>
                      <td className="p-3 text-right">
                        <div className="inline-flex items-center gap-1.5 flex-wrap justify-end">
                          <button
                            onClick={() => handleOpenDeferralFeedback(req)}
                            disabled={savingDeferralFeedback}
                            className="px-2.5 py-1 rounded bg-sky-600 hover:bg-sky-700 text-white font-bold text-xs transition shadow-sm flex items-center gap-1 disabled:opacity-50"
                            title="GVHD góp ý / xác nhận tình trạng đồ án"
                          >
                            <span>💬</span> Góp ý GVHD
                          </button>
                          <button
                            onClick={() => handleReviewDeferral(req.id, 'APPROVED')}
                            disabled={reviewingDeferral}
                            className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs transition shadow-sm flex items-center gap-1 disabled:opacity-50"
                            title="Khoa chấp thuận bảo lưu đồ án (Chuyển sang DEFERRED)"
                          >
                            <span>✓</span> Duyệt Bảo lưu
                          </button>
                          <button
                            onClick={() => handleReviewDeferral(req.id, 'REJECTED')}
                            disabled={reviewingDeferral}
                            className="utc-btn-reject-deferral disabled:opacity-50"
                            title="Không duyệt bảo lưu (Sinh viên bị loại khỏi đợt)"
                          >
                            <span>✕</span> Từ chối
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Modal FLOW_14: Khoa từ chối đề tài bắt buộc nhập lý do */}
      {adminTopicModal && (
        <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn">
          <div className="bg-white border border-slate-200 border-t-4 border-t-rose-600 p-6 rounded-2xl max-w-lg w-full shadow-2xl space-y-4 text-slate-900">
            <div className="border-b border-slate-200 pb-3">
              <span className="text-xs text-rose-800 font-bold uppercase tracking-wider bg-rose-50 px-2.5 py-0.5 rounded border border-rose-300">
                Khoa từ chối / Yêu cầu sửa đề tài
              </span>
              <h3 className="text-base font-bold text-slate-900 mt-2">
                {adminTopicModal.student_name} ({adminTopicModal.student_reg_no})
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Đề tài: <b>{adminTopicModal.topic_title_vi}</b>
              </p>
            </div>

            <form onSubmit={handleSubmitAdminTopicReject} className="space-y-4 text-xs">
              <div>
                <label className="block text-slate-700 font-bold mb-1">
                  Lý do từ chối / Yêu cầu chỉnh sửa (*) <span className="text-rose-600 font-bold">(Bắt buộc)</span>
                </label>
                <textarea
                  rows={4}
                  required
                  value={adminTopicNotes}
                  onChange={(e) => setAdminTopicNotes(e.target.value)}
                  placeholder="Ghi rõ lý do Khoa từ chối hoặc các điểm cần chỉnh sửa lại để SV và GVHD hoàn thiện..."
                  className="w-full px-3 py-2 bg-white border border-rose-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-rose-600"
                />
              </div>

              <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-900 text-[11px] font-medium">
                ⚠️ Chú ý: Hệ thống không cho phép để trống ô lý do khi từ chối đề tài.
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setAdminTopicModal(null)}
                  className="px-4 py-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={adminTopicSubmitting}
                  className="px-5 py-2 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold shadow-sm transition disabled:opacity-50"
                >
                  {adminTopicSubmitting ? <><span className="m-spinner" aria-hidden="true" /> Đang gửi...</> : 'Gửi yêu cầu sửa đổi'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
      {/* Modal GVHD góp ý đơn xin bảo lưu */}
      {deferralFeedbackReq && (
        <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn">
          <div className="bg-white border border-slate-200 border-t-4 border-t-sky-600 p-6 rounded-2xl max-w-lg w-full shadow-2xl space-y-4 text-slate-900">
            <div className="border-b border-slate-200 pb-3">
              <span className="text-xs text-sky-800 font-bold uppercase tracking-wider bg-sky-50 px-2.5 py-0.5 rounded border border-sky-200">
                💬 GVHD góp ý đơn xin bảo lưu
              </span>
              <h3 className="text-base font-bold text-slate-900 mt-2">
                {deferralFeedbackReq.student?.full_name || deferralFeedbackReq.student_name || 'Sinh viên'} (
                {deferralFeedbackReq.student?.registration_no || deferralFeedbackReq.student_registration_no || 'N/A'})
              </h3>
            </div>
            <form onSubmit={handleSubmitDeferralFeedback} className="space-y-4 text-xs">
              <div>
                <label className="block text-slate-700 font-bold mb-1">
                  Nhận xét / Xác nhận của GVHD (*)
                </label>
                <textarea
                  rows={4}
                  required
                  value={deferralFeedbackText}
                  onChange={(e) => setDeferralFeedbackText(e.target.value)}
                  placeholder="Nhận xét quá trình hướng dẫn, tiến độ SV và kiến nghị Khoa xem xét bảo lưu..."
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-900 text-xs focus:outline-none focus:border-sky-600"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setDeferralFeedbackReq(null)}
                  className="px-4 py-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={savingDeferralFeedback}
                  className="px-5 py-2 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-xs font-bold shadow-sm transition disabled:opacity-50"
                >
                  {savingDeferralFeedback ? <><span className="m-spinner" aria-hidden="true" /> Đang lưu...</> : '💾 Lưu góp ý GVHD'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal xem trước file Đề cương / Tài liệu cho Giảng viên */}
      <DocumentViewerModal
        isOpen={viewerOpen}
        onClose={() => setViewerOpen(false)}
        title={viewerTitle}
        documentUrl={viewerUrl}
        documentType={viewerType}
      />
    </div>
  );
};

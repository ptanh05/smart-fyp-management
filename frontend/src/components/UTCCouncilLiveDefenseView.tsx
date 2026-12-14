import { notify, notifyError, confirmDialog } from '../utils/notify';
import React, { useState, useEffect, useRef, useCallback } from 'react';
import { useModalGuard } from '../utils/modalHooks';
import { apiService, apiClient } from '../services/api';
import UTCEvaluationSheetModal from './UTCEvaluationSheetModal';
import { reorderProjects } from '../services/gd6Api';
import { OutcomeForm } from './gd6/OutcomeForm';
import { MinutesEditor } from './gd6/MinutesEditor';
import { ScoreHistoryModal } from './gd6/ScoreHistoryModal';
import type {
  Gd6CouncilData,
  Gd6Project,
  Gd6Policy,
  Gd6PolicyCriterion,
} from '../types/gd6';
import {
  DEFAULT_CRITERIA,
  DEFAULT_WEIGHTS,
  validateCouncilScores,
} from '../types/gd6';

import { API_BASE_URL as API_BASE } from '../services/api';

interface UTCCouncilLiveDefenseViewProps {
  councilId?: number | null;
  batchId?: number | null;
}

/** Compute server–client offset (ms) from ISO server_time string. */
function computeServerOffset(serverTimeIso: string): number {
  try {
    return new Date(serverTimeIso).getTime() - Date.now();
  } catch {
    return 0;
  }
}

/** Elapsed seconds since defense_started_at, adjusted by server offset. */
function elapsedFromStarted(startedAt: string, serverOffset: number): number {
  const startMs = new Date(startedAt).getTime();
  const nowMs = Date.now() + serverOffset;
  return Math.max(0, Math.floor((nowMs - startMs) / 1000));
}

export const UTCCouncilLiveDefenseView: React.FC<UTCCouncilLiveDefenseViewProps> = ({
  councilId,
  batchId,
}) => {
  const [councilData, setCouncilData] = useState<Gd6CouncilData | null>(null);
  const [projects, setProjects] = useState<Gd6Project[]>([]);
  const [policy, setPolicy] = useState<Gd6Policy | null>(null);
  const [loading, setLoading] = useState(true);
  const [councilUnavailable, setCouncilUnavailable] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [autoSync, setAutoSync] = useState(true);
  const [exportingMinutes, setExportingMinutes] = useState(false);

  /** Offset = server_time_ms - Date.now() at fetch time (ms). */
  const serverOffsetRef = useRef<number>(0);

  // Server-based elapsed timer for the currently defending project
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  // Action status
  const [operatingProjectId, setOperatingProjectId] = useState<number | null>(null);
  const [remindingProjectId, setRemindingProjectId] = useState<number | null>(null);
  const [expandedMatrixId, setExpandedMatrixId] = useState<number | null>(null);
  const [reorderingId, setReorderingId] = useState<number | null>(null);

  // Scoring Form
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null);
  const selectedProject = projects.find((p) => p.id === selectedProjectId) ?? null;

  // Scoring criteria from policy (fallback to hardcoded)
  const criteria: Gd6PolicyCriterion[] = policy?.criteria ?? DEFAULT_CRITERIA;
  // Build initial score state keyed by criterion key
  const [scoreValues, setScoreValues] = useState<Record<string, number | string>>({});
  const [scoreComments, setScoreComments] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [showScoreModal, setShowScoreModal] = useState(false);
  const [locking, setLocking] = useState(false);
  const [scoreError, setScoreError] = useState<string | null>(null);

  const initialScoreRef = useRef<{ values: Record<string, number | string>; comments: string }>({
    values: {},
    comments: '',
  });

  const isScoreDirty =
    showScoreModal &&
    !councilData?.is_locked &&
    (scoreComments !== initialScoreRef.current.comments ||
      criteria.some(
        (c) => Number(scoreValues[c.key]) !== Number(initialScoreRef.current.values[c.key])
      ));

  const { requestClose: requestCloseScoreModal, handleOverlayClick: handleScoreOverlayClick } = useModalGuard({
    isOpen: showScoreModal,
    onClose: () => setShowScoreModal(false),
    isDirty: isScoreDirty,
    confirmMessage: 'Bạn có điểm số hoặc ý kiến nhận xét chưa lưu. Bạn có chắc muốn đóng không?',
  });

  // Minutes Signature Modal
  const [signModalProject, setSignModalProject] = useState<Gd6Project | null>(null);
  const [signNote, setSignNote] = useState('');
  const [signingMinutes, setSigningMinutes] = useState(false);

  // Score Sheet Preview Modal
  const [evalSheetProject, setEvalSheetProject] = useState<Gd6Project | null>(null);

  // Outcome Form
  const [outcomeProject, setOutcomeProject] = useState<Gd6Project | null>(null);

  // Minutes Editor
  const [minutesProject, setMinutesProject] = useState<Gd6Project | null>(null);

  // Score History Modal
  const [scoreHistoryProject, setScoreHistoryProject] = useState<Gd6Project | null>(null);

  const getHeaders = () => {
    const token = localStorage.getItem('access_token');
    return token ? { Authorization: `Bearer ${token}` } : {};
  };

  const fetchData = useCallback(async (silent = false) => {
    try {
      if (!silent) setLoading(true);
      const params: Record<string, any> = {};
      if (councilId) params.council_id = councilId;
      if (batchId) params.batch_id = batchId;
      const res = await apiClient.get(`${API_BASE}/council/live-session/`, {
        headers: getHeaders(),
        params,
      });
      const data = res.data;
      // Capture server time offset
      if (data.server_time) {
        serverOffsetRef.current = computeServerOffset(data.server_time);
      }
      if (data.policy) setPolicy(data.policy);
      setCouncilData(data.council);
      setProjects(data.projects || []);
      setCouncilUnavailable(false);
      setLoadError(null);
    } catch (err: any) {
      if (err?.response?.status === 404) {
        setCouncilUnavailable(true);
        setLoadError(null);
        if (!silent) {
          setCouncilData(null);
          setProjects([]);
        }
      } else {
        console.error(err);
        if (!silent) {
          setLoadError(
            err?.response?.data?.detail ||
            err?.response?.data?.error ||
            'Không thể tải dữ liệu phiên bảo vệ (lỗi máy chủ). Vui lòng thử lại.'
          );
          setCouncilData(null);
          setProjects([]);
        }
      }
    } finally {
      if (!silent) setLoading(false);
    }
  }, [councilId, batchId]);

  useEffect(() => {
    setCouncilUnavailable(false);
    fetchData();
  }, [fetchData]);

  // Polling: pause when document is hidden, resume + immediate refresh when visible
  useEffect(() => {
    if (!autoSync || councilUnavailable) return;
    let interval: ReturnType<typeof setInterval> | null = null;

    const startInterval = () => {
      if (interval) clearInterval(interval);
      interval = setInterval(() => {
        if (!document.hidden) fetchData(true);
      }, 5000);
    };

    const handleVisibilityChange = () => {
      if (!document.hidden) {
        fetchData(true); // immediate refresh when tab becomes visible
        startInterval();
      } else if (interval) {
        clearInterval(interval);
        interval = null;
      }
    };

    document.addEventListener('visibilitychange', handleVisibilityChange);
    if (!document.hidden) startInterval();

    return () => {
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      if (interval) clearInterval(interval);
    };
  }, [autoSync, councilUnavailable, fetchData]);

  // Server-based elapsed timer for the currently defending project
  useEffect(() => {
    const defending = projects.find(
      (p) => p.defense_status === 'DEFENDING' && !['DEFENDED', 'PASSED', 'FAILED'].includes(p.status)
    );
    if (!defending?.defense_started_at) {
      setElapsedSeconds(0);
      return;
    }
    const startedAt = defending.defense_started_at;
    const offset = serverOffsetRef.current;
    // Set immediately
    setElapsedSeconds(elapsedFromStarted(startedAt, offset));
    const tid = setInterval(() => {
      setElapsedSeconds(elapsedFromStarted(startedAt, offset));
    }, 1000);
    return () => clearInterval(tid);
  }, [
    // Re-run when defense_started_at of the defending project changes
    projects.find((p) => p.defense_status === 'DEFENDING')?.defense_started_at,
    projects.find((p) => p.defense_status === 'DEFENDING')?.id,
  ]);

  const formatElapsed = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = secs % 60;
    return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  };

  const weightSupervisor = policy?.weight_supervisor ?? DEFAULT_WEIGHTS.weight_supervisor;
  const weightReviewer = policy?.weight_reviewer ?? DEFAULT_WEIGHTS.weight_reviewer;
  const weightCouncil = policy?.weight_council ?? DEFAULT_WEIGHTS.weight_council;
  const weightLabels = `${Math.round(weightSupervisor * 100)}% GVHD + ${Math.round(weightReviewer * 100)}% GVPB + ${Math.round(weightCouncil * 100)}% Hội đồng`;

  const isChair = councilData?.my_role_code === 'CHAIR';
  const isSecretary = councilData?.my_role_code === 'SECRETARY';
  const canOperateSession = isChair || isSecretary;
  const canManage = councilData?.can_manage ?? false;

  const currentDefendingProject = projects.find(
    (p) =>
      p.defense_status === 'DEFENDING' &&
      !['DEFENDED', 'PASSED', 'FAILED'].includes(p.status)
  );

  // Set defense status (Chair / Secretary)
  const handleSetDefenseStatus = async (projectId: number, defenseStatus: string) => {
    // Confirm before starting a turn
    if (defenseStatus === 'DEFENDING') {
      const project = projects.find((p) => p.id === projectId);
      const confirmed = await confirmDialog(
        `Bắt đầu lượt bảo vệ cho sinh viên ${project?.student_name || ''}?\n\nMã SV: ${project?.student_reg_no || ''}`,
        { confirmText: '▶️ Bắt đầu' }
      );
      if (!confirmed) return;
    }

    // Confirm before ending a turn – warn if incomplete
    if (defenseStatus === 'DEFENDED') {
      const project = projects.find((p) => p.id === projectId);
      const summary = project?.scoring_summary;
      const submitted = summary?.submitted_count ?? 0;
      const total = summary?.total_eligible_members ?? 0;
      const incomplete = !summary?.is_fully_graded;
      const warningLine = incomplete
        ? `\n⚠️ Có thành viên chưa nộp điểm. Bạn vẫn có thể kết thúc và nhắc nộp điểm sau.`
        : '';
      const confirmed = await confirmDialog(
        `Kết thúc lượt bảo vệ cho ${project?.student_name}?\n\nTiến độ chấm điểm Hội đồng: ${submitted} / ${total} thành viên đã nộp điểm.${warningLine}`,
        { danger: true, confirmText: '⏹ Kết thúc lượt bảo vệ' }
      );
      if (!confirmed) return;
    }

    try {
      setOperatingProjectId(projectId);
      const res = await apiClient.post(
        `${API_BASE}/council/chair/set-defense-status/`,
        {
          council_id: councilData?.id,
          project_id: projectId,
          defense_status: defenseStatus,
        },
        { headers: getHeaders() }
      );
      notify.success(res.data.message || 'Đã cập nhật trạng thái bảo vệ!');
      await fetchData(true);
    } catch (err: any) {
      notifyError('Lỗi điều hành bảo vệ', err);
    } finally {
      setOperatingProjectId(null);
    }
  };

  // Remind scoring (Secretary / Chair)
  const handleRemindScoring = async (projectId: number) => {
    try {
      setRemindingProjectId(projectId);
      const res = await apiClient.post(
        `${API_BASE}/council/remind-scoring/`,
        { council_id: councilData?.id, project_id: projectId },
        { headers: getHeaders() }
      );
      const notifiedList = (res.data.notified_members || []).join(', ');
      notify.success(
        (res.data.message || 'Đã gửi thông báo nhắc nhở nộp điểm!') +
          (notifiedList ? `\n\nĐã nhắc: ${notifiedList}` : '')
      );
      await fetchData(true);
    } catch (err: any) {
      notifyError('Lỗi gửi nhắc nhở', err);
    } finally {
      setRemindingProjectId(null);
    }
  };

  const handleOpenScoreModal = (project: Gd6Project) => {
    setScoreError(null);
    setSelectedProjectId(project.id);
    const myScore = project.my_score;
    const initValues: Record<string, number | string> = {};
    criteria.forEach((c) => {
      const defaults: Record<string, number> = {
        score_presentation: 2.5,
        score_content: 2.5,
        score_qa: 1.5,
        score_demo: 1.5,
      };
      let val: number;
      if (myScore) {
        val = (myScore as any)[c.key] ?? defaults[c.key] ?? c.max / 2;
      } else {
        // Default to half of max, or hardcoded defaults
        val = defaults[c.key] ?? Math.round(c.max / 2 * 10) / 10;
      }
      initValues[c.key] = val;
    });
    const initComments = myScore?.comments || '';
    setScoreValues(initValues);
    setScoreComments(initComments);
    initialScoreRef.current = { values: { ...initValues }, comments: initComments };
    setShowScoreModal(true);
  };

  const handleScoreSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProject) return;
    setScoreError(null);

    // Client-side validation using policy criteria
    const numericValues: Record<string, number> = {};
    for (const c of criteria) {
      numericValues[c.key] = Number(scoreValues[c.key]);
    }
    const validationError = validateCouncilScores(numericValues, criteria);
    if (validationError) {
      setScoreError(validationError);
      return;
    }

    try {
      setSubmitting(true);
      const payload: Record<string, any> = {
        council_id: councilData?.id,
        project_id: selectedProject.id,
        comments: scoreComments,
      };
      // Map criteria keys to API field names
      criteria.forEach((c) => {
        payload[c.key] = Number(scoreValues[c.key]);
      });
      const res = await apiClient.post(
        `${API_BASE}/council/submit-score/`,
        payload,
        { headers: getHeaders() }
      );
      notify.success(res.data.message || 'Đã chấm điểm thành công!');
      setShowScoreModal(false);
      fetchData(true);
    } catch (err: any) {
      const msg = err?.response?.data?.detail || err?.response?.data?.error || err?.message || 'Lỗi chấm điểm';
      setScoreError(msg);
      notifyError('Lỗi chấm điểm', err);
    } finally {
      setSubmitting(false);
    }
  };

  const handleOpenSignModal = (project: Gd6Project) => {
    setSignModalProject(project);
    const mySig = project.minutes_signatures?.members?.find(
      (m) => Number(m.user_id) === Number(councilData?.my_user_id) && m.signed
    );
    setSignNote(mySig?.note || '');
  };

  const handleConfirmSignMinutes = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!signModalProject || !councilData?.id || signingMinutes) return;
    try {
      setSigningMinutes(true);
      const res = await apiService.signCouncilMinutes(councilData.id, signModalProject.id, signNote.trim());
      notify.success(res?.message || 'Đã ký xác nhận biên bản bảo vệ!');
      setSignModalProject(null);
      setSignNote('');
      await fetchData(true);
    } catch (err: any) {
      notifyError('Lỗi ký xác nhận biên bản', err);
    } finally {
      setSigningMinutes(false);
    }
  };

  const handleToggleLock = async () => {
    if (!councilData) return;
    const willLock = !councilData.is_locked;
    const confirmPrompt = await confirmDialog(
      willLock
        ? 'Bạn có chắc chắn muốn KHÓA ĐIỂM Hội đồng? Tất cả điểm số sẽ chuyển sang trạng thái Chỉ xem và không thể chỉnh sửa thêm.'
        : 'Bạn có chắc chắn muốn MỞ KHÓA điểm Hội đồng? Thành viên sẽ có thể tiếp tục chấm/sửa điểm.',
      { danger: willLock, confirmText: willLock ? 'Khóa điểm' : 'Mở khóa' }
    );
    if (!confirmPrompt) return;

    try {
      setLocking(true);
      const res = await apiClient.post(
        `${API_BASE}/council/toggle-lock/`,
        {
          council_id: councilData.id,
          lock: willLock,
        },
        { headers: getHeaders() }
      );
      notify.success(res.data.message || (willLock ? 'Đã khóa điểm hội đồng thành công!' : 'Đã mở khóa điểm thành công!'));
      fetchData();
    } catch (err: any) {
      console.error('Toggle lock error:', err);
      notifyError('Lỗi', err);
    } finally {
      setLocking(false);
    }
  };

  const handleExportCouncilMinutes = async () => {
    if (!councilData?.id) return;

    // Warn if any project is not fully graded
    const ungradedProjects = projects.filter(
      (p) => !p.scoring_summary?.is_fully_graded && ['DEFENDING', 'DEFENDED', 'PASSED', 'FAILED'].includes(p.status)
    );
    if (ungradedProjects.length > 0) {
      const projectList = ungradedProjects
        .map((p) => `• ${p.student_name} – ${p.scoring_summary?.submitted_count ?? 0}/${p.scoring_summary?.total_eligible_members ?? 0} đã nộp`)
        .join('\n');
      const confirmed = await confirmDialog(
        `Cảnh báo: ${ungradedProjects.length} đề tài chưa được chấm điểm đầy đủ:\n\n${projectList}\n\nBạn có muốn tiếp tục xuất biên bản không?`,
        { confirmText: 'Xuất biên bản' }
      );
      if (!confirmed) return;
    }

    try {
      setExportingMinutes(true);
      const blob = await apiService.exportCouncilMinutesPdf(councilData.id);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `Bien_ban_Hoi_dong_${councilData.council_number || councilData.id}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err: any) {
      notifyError('Lỗi xuất biên bản hội đồng', err);
    } finally {
      setExportingMinutes(false);
    }
  };

  // Reorder: move a project up or down within the list
  const handleReorder = async (projectId: number, direction: 'up' | 'down') => {
    if (!councilData?.id) return;
    const idx = projects.findIndex((p) => p.id === projectId);
    if (idx < 0) return;
    if (direction === 'up' && idx === 0) return;
    if (direction === 'down' && idx === projects.length - 1) return;

    // Optimistic update
    const newProjects = [...projects];
    const swapIdx = direction === 'up' ? idx - 1 : idx + 1;
    [newProjects[idx], newProjects[swapIdx]] = [newProjects[swapIdx], newProjects[idx]];
    setProjects(newProjects);

    try {
      setReorderingId(projectId);
      await reorderProjects(councilData.id, newProjects.map((p) => p.id));
      // Fetch to sync defense_order from server
      await fetchData(true);
    } catch (err: any) {
      // Revert on error
      setProjects(projects);
      notifyError('Lỗi thay đổi thứ tự bảo vệ', err);
    } finally {
      setReorderingId(null);
    }
  };

  const totalPreview = criteria.reduce((sum, c) => sum + (Number(scoreValues[c.key]) || 0), 0);

  const formatConflictType = (conflictType?: string) => {
    const code = (conflictType || '').toUpperCase();
    if (code === 'SUPERVISOR' || code.includes('SUPERVISOR')) return 'GVHD';
    if (code === 'REVIEWER' || code.includes('REVIEWER')) return 'GVPB';
    return conflictType || 'Xung đột';
  };

  const getMyProjectConflict = (project: Gd6Project) => {
    if (!project || !councilData?.my_user_id) return null;
    const me = project.scoring_summary?.members_breakdown?.find(
      (m) => Number(m.user_id) === Number(councilData.my_user_id)
    );
    if (!me) return null;
    // Chỉ GVHD bị cấm chấm điểm Hội đồng; GVPB nằm trong Hội đồng 5 người vẫn chấm bình thường
    if (me.is_supervisor) return 'GVHD';
    return null;
  };

  const isMyProjectReviewer = (project: Gd6Project | null) => {
    if (!project || !councilData?.my_user_id) return false;
    const me = project.scoring_summary?.members_breakdown?.find(
      (m) => Number(m.user_id) === Number(councilData.my_user_id)
    );
    return Boolean(me?.is_reviewer && !me?.is_supervisor);
  };

  const getOutcomeBadge = (outcome: string) => {
    if (outcome === 'PASSED') return <span className="px-2 py-0.5 rounded text-[11px] font-bold bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-500/30">✅ Đạt</span>;
    if (outcome === 'PASSED_WITH_REVISIONS') return <span className="px-2 py-0.5 rounded text-[11px] font-bold bg-amber-500/10 text-amber-700 dark:text-amber-400 border border-amber-500/30">⚠️ Đạt CĐ</span>;
    if (outcome === 'FAILED') return <span className="px-2 py-0.5 rounded text-[11px] font-bold bg-red-500/10 text-red-700 dark:text-red-400 border border-red-500/30">❌ Không đạt</span>;
    return null;
  };

  if (loading) {
    return <div className="p-8 text-center utc-live-muted">Đang tải phiên bảo vệ trực tiếp của Hội đồng...</div>;
  }

  if (loadError && !councilData) {
    return (
      <div className="p-8 text-center utc-live-surface rounded-xl space-y-3 border border-red-500/30">
        <h4 className="text-base font-bold text-red-600 dark:text-red-400">Lỗi tải phiên bảo vệ</h4>
        <p className="text-xs utc-live-muted">{loadError}</p>
        <button
          onClick={() => fetchData(false)}
          className="px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold"
        >
          Thử tải lại
        </button>
      </div>
    );
  }

  if (!councilData) {
    return (
      <div className="p-8 text-center utc-live-surface rounded-xl space-y-2">
        <h4 className="text-base font-bold utc-live-title">Không tìm thấy phiên bảo vệ</h4>
        <p className="text-xs utc-live-muted">Bạn hiện không được phân công vào Hội đồng bảo vệ nào trong đợt này.</p>
      </div>
    );
  }

  const currentDefendingConflict = currentDefendingProject
    ? getMyProjectConflict(currentDefendingProject)
    : null;

  return (
    <div className="space-y-6">
      {/* Council Info Header */}
      <div className="utc-live-surface rounded-xl p-5 shadow-md flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-xs font-bold px-2.5 py-0.5 rounded bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20">
              Hội đồng #{councilData.council_number}
            </span>
            <span className="text-xs px-2.5 py-0.5 rounded bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/25 font-semibold">
              Vai trò của bạn: {councilData.my_role}
            </span>
            {councilData.is_locked && (
              <span className="text-xs px-2.5 py-0.5 rounded bg-rose-500/15 text-rose-600 dark:text-rose-300 border border-rose-500/40 font-bold flex items-center gap-1">
                🔒 ĐÃ KHÓA ĐIỂM (CHỈ XEM)
              </span>
            )}
            {isChair && (
              <span className="text-xs px-2 py-0.5 rounded bg-purple-500/15 text-purple-600 dark:text-purple-300 border border-purple-500/30 font-bold">
                👑 Quyền Điều hành
              </span>
            )}
            {isSecretary && (
              <span className="text-xs px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-700 dark:text-cyan-300 border border-cyan-500/30 font-bold">
                📝 Quyền Thư ký
              </span>
            )}
          </div>
          <h2 className="text-xl font-bold utc-live-title mt-1">{councilData.council_name}</h2>
          <div className="text-xs utc-live-muted mt-1 flex items-center gap-4 flex-wrap">
            <span>🏛️ Phòng: <b>{councilData.defense_room || 'Chưa có'}</b></span>
            <span>📅 Ngày: <b>{councilData.session_date || 'Chưa có'}</b></span>
            <span>⏰ Ca: <b>{councilData.session_time}</b></span>
          </div>
        </div>

        <div className="flex items-center gap-4 flex-wrap">
          <div className="text-right">
            <span className="text-xs utc-live-muted">Tổng số đề tài bảo vệ</span>
            <p className="text-2xl font-bold text-emerald-600 dark:text-emerald-400">{projects.length} Sinh viên</p>
          </div>
          {councilData.can_lock && (
            <button
              onClick={handleToggleLock}
              disabled={locking}
              className={`px-3.5 py-2 rounded-lg text-xs font-bold transition flex items-center gap-1.5 shadow-md ${
                councilData.is_locked
                  ? 'bg-amber-600 hover:bg-amber-500 text-white shadow-amber-600/30'
                  : 'bg-rose-600 hover:bg-rose-500 text-white shadow-rose-600/30'
              }`}
            >
              {locking
                ? 'Đang xử lý...'
                : councilData.is_locked
                ? '🔓 Mở khóa điểm Hội đồng'
                : '🔒 Khóa điểm Hội đồng'}
            </button>
          )}

          {/* Export Council Minutes PDF */}
          <button
            onClick={handleExportCouncilMinutes}
            disabled={exportingMinutes}
            className="px-3.5 py-2 rounded-lg text-xs font-bold transition flex items-center gap-1.5 shadow-md bg-indigo-600 hover:bg-indigo-500 text-white shadow-indigo-600/30 disabled:opacity-50"
            title="Xuất biên bản tổng hợp điểm bảo vệ của Hội đồng chuẩn định dạng PDF"
          >
            <span>📄</span>
            <span>{exportingMinutes ? 'Đang xuất PDF...' : 'Xuất Biên Bản Hội Đồng (PDF)'}</span>
          </button>

          {/* Live Sync Toggle */}
          <button
            onClick={() => setAutoSync(!autoSync)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium border flex items-center gap-1.5 transition ${
              autoSync
                ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30'
                : 'utc-live-btn-neutral'
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${autoSync ? 'bg-emerald-500 animate-pulse' : 'bg-slate-400'}`} />
            {autoSync ? 'Đồng bộ trực tiếp (5s)' : 'Tạm dừng đồng bộ'}
          </button>
        </div>
      </div>

      {/* COUNCIL CONFLICT OF INTEREST ALERT BANNER */}
      {councilData?.has_conflict && (
        <div className="utc-live-conflict-banner rounded-xl p-4 shadow-md flex flex-col gap-2">
          <div className="flex items-center gap-2 text-red-600 dark:text-red-400 font-bold text-sm flex-wrap">
            <span className="text-base">⚠️</span>
            <span>CẢNH BÁO XUNG ĐỘT LỢI ÍCH</span>
            <span className="bg-red-500/15 text-red-700 dark:text-red-300 border border-red-500/30 text-xs px-2 py-0.5 rounded-full font-mono">
              {councilData.total_conflicts} xung đột
            </span>
          </div>
          <p className="text-xs leading-relaxed">
            Hội đồng này có thành viên đồng thời là Giảng viên hướng dẫn hoặc Phản biện của sinh viên trong hội đồng.
            Theo quy chế đào tạo UTC, thành viên có xung đột lợi ích <strong>không được phép chấm điểm Hội đồng</strong> cho đề tài đó.
          </p>
          <div className="mt-1 space-y-1.5">
            {councilData.conflicts?.map((c, i) => (
              <div key={i} className="utc-live-conflict-item text-xs rounded px-3 py-1.5 flex items-center justify-between gap-2">
                <span>• {c.message}</span>
                <span className="font-mono text-[10px] uppercase px-1.5 py-0.5 rounded bg-red-600/15 text-red-700 dark:text-red-300 border border-red-500/30 font-bold">
                  {formatConflictType(c.conflict_type)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* LIVE DEFENSE EXECUTIVE DASHBOARD BANNER */}
      {currentDefendingProject ? (
        <div className="utc-live-defending-banner rounded-2xl p-6 shadow-xl space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-red-500/20 pb-4">
            <div className="flex items-center gap-3">
              <span className="flex h-3 w-3 relative">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                <span className="relative inline-flex rounded-full h-3 w-3 bg-red-500"></span>
              </span>
              <span className="text-xs font-extrabold tracking-wider uppercase text-red-600 dark:text-red-400 bg-red-500/10 px-3 py-1 rounded-full border border-red-500/30">
                🔴 TRỰC TIẾP: Đang bảo vệ
              </span>
            </div>

            {/* Server-based Elapsed Timer */}
            <div className="flex items-center gap-3 utc-live-subsurface px-4 py-2 rounded-xl">
              <span className="text-xs utc-live-muted">Thời gian bảo vệ:</span>
              <span className={`font-mono text-xl font-black ${elapsedSeconds >= 15 * 60 ? 'text-red-500 animate-pulse' : 'text-emerald-600 dark:text-emerald-400'}`}>
                ⏱ {formatElapsed(elapsedSeconds)}
              </span>
              <span className="text-xs utc-live-muted">(từ máy chủ)</span>
            </div>
          </div>

          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-2 max-w-3xl">
              <div className="flex items-center gap-3 flex-wrap">
                <span className="font-mono text-sm font-bold text-blue-600 dark:text-blue-400 bg-blue-500/10 px-2.5 py-1 rounded border border-blue-500/20">
                  {currentDefendingProject.student_reg_no}
                </span>
                <h3 className="text-lg font-bold utc-live-title">{currentDefendingProject.student_name}</h3>
                {currentDefendingProject.student_class ? (
                  <span className="text-xs utc-live-muted">Lớp: {currentDefendingProject.student_class}</span>
                ) : null}
              </div>

              <h4 className="text-sm font-semibold utc-live-body">
                {currentDefendingProject.topic_title_vi}
              </h4>

              <div className="flex flex-wrap items-center gap-4 text-xs utc-live-muted pt-1">
                <span>GVHD: <b className="utc-live-title">{currentDefendingProject.supervisor?.full_name}</b> ({currentDefendingProject.supervisor_score !== null ? `${currentDefendingProject.supervisor_score}đ` : 'Chưa chấm'})</span>
                <span>GVPB: <b className="utc-live-title">{currentDefendingProject.reviewer?.full_name}</b> ({currentDefendingProject.reviewer_score !== null ? `${currentDefendingProject.reviewer_score}đ` : 'Chưa chấm'})</span>
              </div>
            </div>

            {/* Quick Actions for Current Defending Student */}
            <div className="space-y-3 min-w-[240px]">
              {/* Grading Progress */}
              <div className="p-3 utc-live-subsurface rounded-xl space-y-1.5">
                <div className="flex justify-between text-xs">
                  <span className="utc-live-muted">Tiến độ chấm điểm HĐ:</span>
                  <span className="font-bold text-emerald-600 dark:text-emerald-400">
                    {currentDefendingProject.scoring_summary?.submitted_count || 0} / {currentDefendingProject.scoring_summary?.total_eligible_members || 0}
                  </span>
                </div>
                <div className="w-full h-1.5 bg-slate-200 dark:bg-slate-800 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-emerald-500 transition-all duration-300"
                    style={{
                      width: `${
                        currentDefendingProject.scoring_summary?.total_eligible_members
                          ? ((currentDefendingProject.scoring_summary.submitted_count /
                              currentDefendingProject.scoring_summary.total_eligible_members) *
                              100)
                          : 0
                      }%`,
                    }}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {currentDefendingConflict ? (
                  <button
                    disabled
                    className="flex-1 px-4 py-2 bg-red-500/15 text-red-600 dark:text-red-400 border border-red-500/30 rounded-xl text-xs font-bold cursor-not-allowed text-center"
                    title={`Bạn là ${currentDefendingConflict} của SV này nên không được chấm điểm Hội đồng theo quy chế.`}
                  >
                    🚫 {currentDefendingConflict} (Không chấm HĐ)
                  </button>
                ) : (
                  <button
                    onClick={() => handleOpenScoreModal(currentDefendingProject)}
                    className="flex-1 px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white rounded-xl text-xs font-bold shadow-lg shadow-emerald-600/30 transition text-center"
                  >
                    {currentDefendingProject.my_score ? 'Sửa điểm của bạn' : '✍️ Chấm điểm SV này'}
                  </button>
                )}

                {canOperateSession && (
                  <button
                    disabled={operatingProjectId === currentDefendingProject.id}
                    onClick={() => handleSetDefenseStatus(currentDefendingProject.id, 'DEFENDED')}
                    className="px-4 py-2 bg-red-600/90 hover:bg-red-600 text-white rounded-xl text-xs font-bold shadow-lg transition"
                  >
                    {operatingProjectId === currentDefendingProject.id ? 'Đang cập nhật...' : '⏹ Kết thúc lượt bảo vệ'}
                  </button>
                )}

                {canOperateSession && (currentDefendingProject.scoring_summary?.pending_count || 0) > 0 && (
                  <button
                    disabled={remindingProjectId === currentDefendingProject.id}
                    onClick={() => handleRemindScoring(currentDefendingProject.id)}
                    className="w-full px-3 py-1.5 bg-amber-500/10 hover:bg-amber-500/20 text-amber-700 dark:text-amber-300 border border-amber-500/30 rounded-lg text-xs font-medium flex items-center justify-center gap-1.5 transition"
                  >
                    🔔 Nhắc nộp điểm ({currentDefendingProject.scoring_summary!.pending_count} thành viên chưa nộp)
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="utc-live-surface rounded-xl p-5 text-center space-y-2">
          <p className="text-sm font-semibold utc-live-body">
            Chưa có sinh viên nào đang trong lượt bảo vệ trực tiếp.
          </p>
          {canOperateSession ? (
            <p className="text-xs text-blue-600 dark:text-blue-400">
              💡 Chủ tịch / Thư ký hội đồng: Hãy nhấn nút <b>"▶️ Bắt đầu bảo vệ"</b> ở danh sách bên dưới để bắt đầu lượt bảo vệ cho sinh viên.
            </p>
          ) : (
            <p className="text-xs utc-live-muted">Đang chờ Chủ tịch hội đồng bắt đầu lượt bảo vệ tiếp theo...</p>
          )}
        </div>
      )}

      {/* Projects Defense List */}
      <div className="utc-live-surface rounded-xl p-5 shadow-md space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-bold text-base utc-live-title">Danh sách Sinh viên bảo vệ trong Hội đồng</h3>
          <span className="text-xs utc-live-muted">Trọng số tính điểm: {weightLabels}</span>
        </div>

        <div className="space-y-3">
          {projects.map((p, idx) => {
            const hasMyScore = !!p.my_score;
            const isCurrentlyDefending = p.defense_status === 'DEFENDING';
            const isDefenseCompleted =
              !isCurrentlyDefending &&
              (['DEFENDED', 'COMPLETED'].includes(p.defense_status) ||
                ['DEFENDED', 'PASSED', 'FAILED'].includes(p.status) ||
                Boolean(p.scoring_summary?.is_fully_graded));
            const isMatrixOpen = expandedMatrixId === p.id;
            const myConflictRole = getMyProjectConflict(p);
            const canReorder = canManage && !councilData.is_finalized && !isCurrentlyDefending;

            return (
              <div
                key={p.id}
                className={`rounded-xl border transition utc-live-subsurface ${
                  isCurrentlyDefending
                    ? 'border-red-500/60 shadow-lg shadow-red-500/10'
                    : ''
                }`}
              >
                <div className="p-4 flex flex-wrap items-center justify-between gap-4">
                  <div className="space-y-1.5 max-w-2xl">
                    <div className="flex flex-wrap items-center gap-2">
                      {/* Reorder buttons */}
                      {canReorder && (
                        <div className="flex flex-col gap-0.5">
                          <button
                            disabled={idx === 0 || reorderingId === p.id}
                            onClick={() => handleReorder(p.id, 'up')}
                            className="text-[10px] px-1 py-0.5 rounded utc-live-btn-neutral disabled:opacity-30 leading-none"
                            title="Di chuyển lên"
                          >
                            ▲
                          </button>
                          <button
                            disabled={idx === projects.length - 1 || reorderingId === p.id}
                            onClick={() => handleReorder(p.id, 'down')}
                            className="text-[10px] px-1 py-0.5 rounded utc-live-btn-neutral disabled:opacity-30 leading-none"
                            title="Di chuyển xuống"
                          >
                            ▼
                          </button>
                        </div>
                      )}

                      <span className="text-xs font-bold utc-live-muted">{idx + 1}.</span>
                      <span className="font-mono text-xs font-bold text-blue-600 dark:text-blue-400">{p.student_reg_no}</span>
                      <span className="font-bold text-sm utc-live-title">{p.student_name}</span>
                      {p.student_class ? (
                        <span className="text-xs utc-live-muted">({p.student_class})</span>
                      ) : null}

                      {/* Defense Status Badge */}
                      {isCurrentlyDefending && (
                        <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-red-500/15 text-red-600 dark:text-red-400 border border-red-500/40 animate-pulse flex items-center gap-1">
                          <span className="w-1.5 h-1.5 rounded-full bg-red-500"></span>
                          Đang bảo vệ
                        </span>
                      )}
                      {isDefenseCompleted && (
                        <span className="px-2 py-0.5 rounded text-xs font-semibold bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-500/30">
                          🏁 Đã bảo vệ
                        </span>
                      )}
                      {!isCurrentlyDefending && !isDefenseCompleted && (
                        <span className="px-2 py-0.5 rounded text-xs font-semibold utc-live-btn-neutral">
                          ⏳ Chờ bảo vệ
                        </span>
                      )}

                      {/* Defense outcome badge */}
                      {p.defense_outcome && getOutcomeBadge(p.defense_outcome)}

                      {p.has_conflict && (
                        <span
                          className="px-2 py-0.5 rounded text-xs font-bold bg-red-500/15 text-red-600 dark:text-red-400 border border-red-500/40 flex items-center gap-1"
                          title={p.conflicts?.map((c) => c.message).join('\n')}
                        >
                          ⚠️ Xung đột ({p.conflicts?.length})
                        </span>
                      )}
                    </div>

                    <p className="text-xs utc-live-body font-medium">{p.topic_title_vi}</p>

                    <div className="flex flex-wrap items-center gap-3 text-xs utc-live-muted pt-1">
                      <span>GVHD: <b className="utc-live-title">{p.supervisor?.full_name}</b> ({p.supervisor_score !== null ? `${p.supervisor_score}đ` : 'Chưa điểm'})</span>
                      <span>GVPB: <b className="utc-live-title">{p.reviewer?.full_name}</b> ({p.reviewer_score !== null ? `${p.reviewer_score}đ` : 'Chưa điểm'})</span>
                      {p.final_grade?.final_score_10 != null && (
                        <span className="text-amber-600 dark:text-amber-400 font-bold">
                          Điểm Tổng kết: {p.final_grade.final_score_10}đ ({p.final_grade.final_letter_grade})
                        </span>
                      )}
                    </div>

                    {p.has_conflict && p.conflicts && p.conflicts.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {p.conflicts.map((c, ci) => (
                          <span key={ci} className="text-[11px] bg-red-500/10 text-red-600 dark:text-red-300 border border-red-500/20 rounded px-2 py-0.5">
                            ⚠️ {c.message}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Actions & Status Breakdown */}
                  <div className="flex flex-wrap items-center gap-3">
                    {/* Scoring Progress Summary */}
                    {p.scoring_summary && (
                      <div className="text-right mr-1">
                        <span className="text-xs utc-live-muted">Tiến độ HĐ:</span>
                        <p className={`text-xs font-bold ${p.scoring_summary.is_fully_graded ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'}`}>
                          {p.scoring_summary.submitted_count} / {p.scoring_summary.total_eligible_members} đã nộp
                        </p>
                      </div>
                    )}

                    {/* Member's own score */}
                    {hasMyScore ? (
                      <div className="text-right mr-1">
                        <span className="text-xs utc-live-muted">Điểm của Thầy/Cô:</span>
                        <p className="text-base font-bold text-emerald-600 dark:text-emerald-400">{p.my_score!.total_score} / 10đ</p>
                      </div>
                    ) : myConflictRole ? (
                      <span className="text-xs utc-live-muted italic mr-1">Không chấm (xung đột)</span>
                    ) : (
                      <span className="text-xs text-amber-600 dark:text-amber-400 italic mr-1">Chưa chấm</span>
                    )}

                    {/* Score Matrix Toggle */}
                    <button
                      onClick={() => setExpandedMatrixId(isMatrixOpen ? null : p.id)}
                      className={`px-3 py-2 rounded-lg text-xs font-medium border transition ${
                        isMatrixOpen
                          ? 'bg-blue-600/15 text-blue-700 dark:text-blue-300 border-blue-500/40'
                          : 'utc-live-btn-neutral'
                      }`}
                      title="Xem chi tiết điểm của các thành viên trong Hội đồng"
                    >
                      👁️ Ma trận điểm
                    </button>

                    {/* Score History Button */}
                    <button
                      onClick={() => setScoreHistoryProject(p)}
                      className="px-3 py-2 rounded-lg text-xs font-medium border utc-live-btn-neutral transition"
                      title="Xem lịch sử thay đổi điểm"
                    >
                      📋 Lịch sử điểm
                    </button>

                    {/* Secretary / Chair Reminder Button */}
                    {canOperateSession && (p.scoring_summary?.pending_count || 0) > 0 && (
                      <button
                        disabled={remindingProjectId === p.id}
                        onClick={() => handleRemindScoring(p.id)}
                        className="px-3 py-2 bg-amber-500/10 hover:bg-amber-500/20 text-amber-700 dark:text-amber-400 border border-amber-500/30 rounded-lg text-xs font-semibold flex items-center gap-1 transition"
                        title="Gửi thông báo & email nhắc nhở thành viên chưa nộp điểm"
                      >
                        🔔 Nhắc nộp điểm ({p.scoring_summary!.pending_count})
                      </button>
                    )}

                    {/* Chair / Secretary Defense Session Transition Controls */}
                    {canOperateSession && (
                      <>
                        {isCurrentlyDefending ? (
                          <button
                            disabled={operatingProjectId === p.id}
                            onClick={() => handleSetDefenseStatus(p.id, 'DEFENDED')}
                            className="px-3.5 py-2 rounded-lg bg-red-600/90 hover:bg-red-600 text-white text-xs font-semibold transition shadow-md shadow-red-600/20"
                          >
                            ⏹ Kết thúc BV
                          </button>
                        ) : isDefenseCompleted ? (
                          <span
                            className="inline-flex items-center rounded-lg border border-emerald-300 bg-emerald-50 px-3.5 py-2 text-xs font-bold text-emerald-800"
                            title="Lượt bảo vệ đã kết thúc và không thể mở lại"
                          >
                            🔒 Đã kết thúc bảo vệ
                          </span>
                        ) : (
                          <button
                            disabled={operatingProjectId === p.id}
                            onClick={() => handleSetDefenseStatus(p.id, 'DEFENDING')}
                            className="px-3.5 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold transition shadow-md shadow-blue-600/20"
                          >
                            ▶️ Bắt đầu BV
                          </button>
                        )}
                      </>
                    )}

                    {/* Outcome Form button – managers only, for DEFENDED/PASSED/FAILED projects */}
                    {canManage && ['DEFENDED', 'PASSED', 'FAILED'].includes(p.status) && (
                      <button
                        onClick={() => setOutcomeProject(p)}
                        className="px-3.5 py-2 rounded-lg bg-purple-600/10 hover:bg-purple-600/20 text-purple-700 dark:text-purple-300 border border-purple-500/30 text-xs font-semibold transition"
                        title="Nhập kết quả bảo vệ chính thức"
                      >
                        📋 Kết quả BV
                      </button>
                    )}

                    {/* Minutes Editor button */}
                    <button
                      onClick={() => setMinutesProject(p)}
                      className="px-3.5 py-2 rounded-lg bg-teal-600/10 hover:bg-teal-600/20 text-teal-700 dark:text-teal-300 border border-teal-500/30 text-xs font-semibold transition"
                      title="Mở biên bản bảo vệ"
                    >
                      📝 Biên bản
                    </button>

                    {/* Grade Button - Accurate per-user conflict check */}
                    {myConflictRole ? (
                      <button
                        disabled
                        className="px-3.5 py-2 rounded-lg text-xs font-semibold bg-red-500/15 text-red-600 dark:text-red-400 border border-red-500/30 cursor-not-allowed opacity-85"
                        title={`Bạn là ${myConflictRole} của SV này nên không được chấm điểm Hội đồng theo quy chế.`}
                      >
                        🚫 {myConflictRole} (Không chấm HĐ)
                      </button>
                    ) : (
                      <button
                        onClick={() => handleOpenScoreModal(p)}
                        className={`px-4 py-2 rounded-lg text-xs font-semibold transition ${
                          councilData.is_locked
                            ? 'utc-live-btn-neutral'
                            : hasMyScore
                            ? 'utc-live-btn-neutral'
                            : 'bg-emerald-600 hover:bg-emerald-500 text-white shadow-lg shadow-emerald-600/30'
                        }`}
                      >
                        {councilData.is_locked ? '👁️ Xem điểm' : hasMyScore ? 'Sửa điểm' : '✍️ Chấm điểm bảo vệ'}
                      </button>
                    )}

                    {/* Minutes Signature Button */}
                    <button
                      type="button"
                      onClick={() => handleOpenSignModal(p)}
                      className={`px-3 py-2 rounded-lg text-xs font-semibold border transition flex items-center gap-1 ${
                        p.minutes_signatures?.signed_by_me
                          ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/40'
                          : 'bg-indigo-500/10 hover:bg-indigo-500/20 text-indigo-700 dark:text-indigo-300 border-indigo-500/30'
                      }`}
                      title="Ký xác nhận biên bản bảo vệ (chuẩn 5 thành viên)"
                    >
                      <span>{p.minutes_signatures?.signed_by_me ? '✅' : '🖋️'}</span>
                      <span>
                        Ký BB ({p.minutes_signatures?.signed_count || 0}/{p.minutes_signatures?.total_members || councilData.members?.length || 5})
                      </span>
                    </button>

                    <button
                      type="button"
                      onClick={() => setEvalSheetProject(p)}
                      className="px-3 py-2 rounded-lg text-xs font-semibold border transition utc-live-btn-neutral"
                      title="Xem và in Phiếu đánh giá kết quả bảo vệ ĐATN UTC"
                    >
                      🖨️ Phiếu điểm
                    </button>
                  </div>
                </div>

                {/* Collapsible Council Scoring Matrix */}
                {isMatrixOpen && (
                  <div className="p-4 utc-live-surface border-t space-y-3 rounded-b-xl">
                    <div className="flex items-center justify-between">
                      <h4 className="text-xs font-bold utc-live-body uppercase tracking-wider">
                        📊 Ma trận nộp điểm thành viên Hội đồng cho sinh viên này:
                      </h4>
                      <span className="text-xs utc-live-muted">
                        Đã nộp: <b className="text-emerald-600 dark:text-emerald-400">{p.scoring_summary?.submitted_count}</b> / {p.scoring_summary?.total_eligible_members}
                      </span>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2.5">
                      {p.scoring_summary?.members_breakdown?.map((m) => {
                        const isExempt = Boolean(m.is_supervisor);
                        const isReviewerMember = Boolean(m.is_reviewer && !m.is_supervisor);
                        return (
                          <div
                            key={m.member_id}
                            className={`p-3 rounded-lg border text-xs flex items-center justify-between ${
                              isExempt
                                ? 'utc-live-subsurface opacity-75'
                                : m.has_submitted
                                ? 'bg-emerald-500/10 border-emerald-500/25 utc-live-body'
                                : 'bg-amber-500/10 border-amber-500/25 utc-live-body'
                            }`}
                          >
                            <div>
                              <p className="font-semibold utc-live-title flex items-center gap-1.5 flex-wrap">
                                <span>{m.name}</span>
                                {isReviewerMember && (
                                  <span
                                    className="px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 text-[10px] font-bold"
                                    title="Điểm của GVPB được hệ thống tự động ghi nhận làm Điểm Phản biện (20%)"
                                  >
                                    GVPB ({Math.round(weightReviewer * 100)}%)
                                  </span>
                                )}
                              </p>
                              <p className="text-[11px] utc-live-muted">
                                {m.role} {isExempt && '• (GVHD - Không chấm)'}
                              </p>
                            </div>
                            <div>
                              {isExempt ? (
                                <span className="text-[10px] utc-live-muted italic">Miễn chấm</span>
                              ) : m.has_submitted ? (
                                <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-700 dark:text-emerald-400 font-bold text-xs border border-emerald-500/30">
                                  {m.total_score}đ
                                </span>
                              ) : (
                                <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-700 dark:text-amber-400 text-[10px] font-semibold border border-amber-500/30">
                                  Chưa nộp
                                </span>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {canOperateSession && (p.scoring_summary?.pending_count || 0) > 0 && (
                      <div className="pt-2 flex justify-end">
                        <button
                          disabled={remindingProjectId === p.id}
                          onClick={() => handleRemindScoring(p.id)}
                          className="px-3 py-1.5 bg-amber-500/15 hover:bg-amber-500/25 text-amber-700 dark:text-amber-300 border border-amber-500/40 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition"
                        >
                          🔔 Gửi nhắc nhở ngay tới {p.scoring_summary!.pending_count} thành viên chưa nộp điểm
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Modal Live Grading Form */}
      {showScoreModal && selectedProject && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4 z-50" onClick={handleScoreOverlayClick}>
          <div className="utc-live-surface p-6 rounded-xl max-w-lg w-full shadow-2xl space-y-4" onClick={(e) => e.stopPropagation()}>
            <div>
              <span className="text-xs font-mono text-blue-600 dark:text-blue-400">
                {selectedProject?.student_reg_no} - {selectedProject?.student_name}
              </span>
              <h3 className="text-base font-bold utc-live-title mt-1">{selectedProject?.topic_title_vi}</h3>
            </div>

            {isMyProjectReviewer(selectedProject) && (
              <div className="p-3 bg-indigo-500/10 border border-indigo-500/30 rounded-xl text-indigo-700 dark:text-indigo-300 text-xs flex items-start gap-2">
                <span>ℹ️</span>
                <span>
                  Bạn là <b>Giảng viên phản biện (GVPB)</b> của đồ án này trong Hội đồng. Điểm bạn chấm ở đây sẽ tự động được hệ thống ghi nhận làm <b>Điểm Phản biện ({Math.round(weightReviewer * 100)}%)</b>; Điểm TB Hội đồng ({Math.round(weightCouncil * 100)}%) được tính từ 4 thành viên còn lại.
                </span>
              </div>
            )}

            {councilData.is_locked && (
              <div className="p-3 bg-rose-500/15 border border-rose-500/40 rounded-xl text-rose-700 dark:text-rose-300 text-xs flex items-center gap-2">
                <span>🔒</span>
                <span>
                  Hội đồng đã khóa điểm sau buổi bảo vệ{councilData.locked_by ? ` (bởi ${councilData.locked_by})` : ''}. Tất cả điểm số chuyển sang chế độ Chỉ xem và không thể chỉnh sửa.
                </span>
              </div>
            )}

            <form onSubmit={handleScoreSubmit} className="space-y-4">
              <div className="space-y-3 p-4 utc-live-subsurface rounded-xl text-xs">
                {criteria.map((c, idx) => (
                  <div key={c.key}>
                    <div className="flex justify-between font-medium utc-live-body mb-1">
                      <span>{idx + 1}. {c.label}</span>
                      <span className="font-bold text-blue-600 dark:text-blue-400">{scoreValues[c.key]} / {c.max}đ</span>
                    </div>
                    <input
                      type="range"
                      step="0.1"
                      min="0"
                      max={c.max}
                      value={scoreValues[c.key] ?? 0}
                      disabled={councilData.is_locked}
                      onChange={(e) => setScoreValues((prev) => ({ ...prev, [c.key]: e.target.value }))}
                      className="w-full h-1.5 bg-slate-300 dark:bg-slate-800 rounded-lg appearance-none cursor-pointer disabled:opacity-50"
                    />
                  </div>
                ))}

                <div className="pt-2 border-t border-slate-200 dark:border-slate-800 flex justify-between items-center">
                  <span className="font-bold text-sm utc-live-title">
                    {isMyProjectReviewer(selectedProject)
                      ? 'Tổng điểm Phản biện (Thang 10):'
                      : 'Tổng điểm Hội đồng (Thang 10):'}
                  </span>
                  <span className="text-xl font-extrabold text-emerald-600 dark:text-emerald-400">{totalPreview.toFixed(1)} / 10.0</span>
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium utc-live-muted mb-1">
                  Ý kiến nhận xét & Câu hỏi cho sinh viên
                </label>
                <textarea
                  rows={3}
                  value={scoreComments}
                  disabled={councilData.is_locked}
                  onChange={(e) => setScoreComments(e.target.value)}
                  placeholder="Ghi nhận xét và câu hỏi của thành viên hội đồng..."
                  className="w-full px-3 py-2 utc-live-input rounded-lg text-xs focus:outline-none focus:border-blue-500 disabled:opacity-50"
                />
              </div>

              {scoreError && (
                <p className="text-xs text-red-500 p-2 bg-red-500/10 rounded-lg border border-red-500/20">{scoreError}</p>
              )}

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={requestCloseScoreModal}
                  className="px-4 py-2 rounded-lg utc-live-btn-neutral text-xs"
                >
                  {councilData.is_locked ? 'Đóng' : 'Hủy'}
                </button>
                {!councilData.is_locked && (
                  <button
                    type="submit"
                    disabled={submitting}
                    className="px-5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold shadow-md shadow-emerald-600/30 disabled:opacity-50"
                  >
                    {submitting ? 'Đang lưu...' : 'Xác nhận Điểm Chấm'}
                  </button>
                )}
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Minutes Signature Modal */}
      {signModalProject && (
        <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 z-50 animate-fadeIn">
          <div className="utc-live-surface border border-indigo-500/30 p-6 rounded-2xl max-w-lg w-full shadow-2xl space-y-4">
            <div className="flex items-start justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
              <div>
                <span className="text-[11px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border border-indigo-500/30">
                  🖋️ Ký Xác Nhận Biên Bản Bảo Vệ (1CT - 2TK - 2UV)
                </span>
                <h3 className="text-base font-bold utc-live-title mt-2">
                  {signModalProject.student_name} ({signModalProject.student_reg_no})
                </h3>
                <p className="text-xs utc-live-muted mt-0.5">{signModalProject.topic_title_vi}</p>
              </div>
              <button
                type="button"
                onClick={() => setSignModalProject(null)}
                className="text-slate-400 hover:text-slate-600 text-sm px-2 py-1"
              >
                ✕
              </button>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs font-bold utc-live-body">
                <span>Trạng thái chữ ký thành viên Hội đồng:</span>
                <span className="text-indigo-600 dark:text-indigo-400">
                  {signModalProject.minutes_signatures?.signed_count || 0} /{' '}
                  {signModalProject.minutes_signatures?.total_members || 5} đã ký
                </span>
              </div>
              <div className="space-y-1.5 max-h-56 overflow-y-auto">
                {(signModalProject.minutes_signatures?.members || []).map((m) => (
                  <div
                    key={m.member_id}
                    className={`flex items-center justify-between px-3 py-2 rounded-lg border text-xs ${
                      m.signed
                        ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300'
                        : 'utc-live-subsurface'
                    }`}
                  >
                    <div>
                      <span className="font-bold">{m.name}</span>
                      <span className="ml-2 text-[11px] opacity-80">({m.role})</span>
                      {m.note && <div className="text-[11px] opacity-80 mt-0.5">Ghi chú: {m.note}</div>}
                    </div>
                    <span className="font-bold whitespace-nowrap">
                      {m.signed ? '✅ Đã ký' : '⏳ Chưa ký'}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <form onSubmit={handleConfirmSignMinutes} className="space-y-3 pt-2 border-t border-slate-200 dark:border-slate-800">
              <div>
                <label className="block text-xs font-semibold utc-live-muted mb-1">
                  Ghi chú xác nhận biên bản (tùy chọn)
                </label>
                <input
                  type="text"
                  value={signNote}
                  onChange={(e) => setSignNote(e.target.value)}
                  placeholder="VD: Đồng ý với kết quả chấm điểm và nhận xét trong biên bản..."
                  className="w-full px-3 py-2 utc-live-input rounded-lg text-xs"
                />
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setSignModalProject(null)}
                  className="px-4 py-2 rounded-lg utc-live-btn-neutral text-xs"
                >
                  Đóng
                </button>
                <button
                  type="submit"
                  disabled={signingMinutes}
                  className="px-5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold shadow-md disabled:opacity-50"
                >
                  {signingMinutes
                    ? 'Đang ký...'
                    : signModalProject.minutes_signatures?.signed_by_me
                    ? '🔄 Cập nhật chữ ký'
                    : '🖋️ Xác Nhận Ký Biên Bản'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Eval Sheet Modal */}
      {evalSheetProject && (
        <UTCEvaluationSheetModal
          isOpen={Boolean(evalSheetProject)}
          onClose={() => setEvalSheetProject(null)}
          groupData={{
            groupId: evalSheetProject.id,
            projectTitle: evalSheetProject.topic_title_vi || 'Đồ án Tốt nghiệp UTC',
            facultyDepartment: 'Khoa Công nghệ Thông tin - UTC',
            student1Name: evalSheetProject.student_name || 'Sinh viên UTC',
            student1RegNo: evalSheetProject.student_reg_no || '',
            supervisorName: evalSheetProject.supervisor?.full_name || undefined,
            reviewerName: evalSheetProject.reviewer?.full_name || undefined,
            committeeName:
              evalSheetProject.scoring_summary?.members_breakdown?.find(
                (m) => m.role_code === 'CHAIR' || (m.role || '').toLowerCase().includes('chủ tịch')
              )?.name ||
              councilData?.members?.find((m) => m.role_code === 'CHAIR')?.name ||
              councilData?.council_name ||
              undefined,
            supervisorScore: evalSheetProject.supervisor_score ?? null,
            reviewerScore: evalSheetProject.reviewer_score ?? null,
            committeeScore: (() => {
              if (evalSheetProject.final_grade?.council_avg_score != null) {
                return Number(evalSheetProject.final_grade.council_avg_score);
              }
              const submitted = (evalSheetProject.scoring_summary?.members_breakdown || []).filter(
                (m) => !m.is_supervisor && !m.is_reviewer && m.has_submitted && m.total_score != null
              );
              if (submitted.length === 0) return null;
              const avg = submitted.reduce((acc, m) => acc + Number(m.total_score), 0) / submitted.length;
              return Math.round(avg * 100) / 100;
            })(),
            finalScore10: evalSheetProject.final_grade?.final_score_10 ?? null,
            letterGrade: evalSheetProject.final_grade?.final_letter_grade ?? null,
            isPass: evalSheetProject.final_grade?.is_passed ?? null,
          }}
        />
      )}

      {/* Outcome Form Modal */}
      {outcomeProject && (
        <OutcomeForm
          projectId={outcomeProject.id}
          projectTitle={outcomeProject.topic_title_vi}
          studentName={outcomeProject.student_name}
          currentOutcome={outcomeProject.defense_outcome}
          currentRequirements={outcomeProject.revision_requirements}
          currentDeadline={outcomeProject.revision_deadline}
          onClose={() => setOutcomeProject(null)}
          onSaved={() => fetchData(true)}
        />
      )}

      {/* Minutes Editor Modal */}
      {minutesProject && (
        <MinutesEditor
          projectId={minutesProject.id}
          projectTitle={minutesProject.topic_title_vi}
          studentName={minutesProject.student_name}
          canEdit={canManage && !councilData.is_locked}
          onClose={() => setMinutesProject(null)}
        />
      )}

      {/* Score History Modal */}
      {scoreHistoryProject && (
        <ScoreHistoryModal
          projectId={scoreHistoryProject.id}
          projectTitle={scoreHistoryProject.topic_title_vi}
          onClose={() => setScoreHistoryProject(null)}
        />
      )}
    </div>
  );
};

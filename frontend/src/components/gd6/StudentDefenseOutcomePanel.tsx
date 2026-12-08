import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  getStudentRevision,
  submitStudentRevision,
  getStudentAppeals,
  submitStudentAppeal,
} from '../../services/gd6Api';
import { apiService } from '../../services/api';
import type { Gd6RevisionStatus, Gd6Appeal } from '../../types/gd6';
import { notify, notifyError, getErrorMessage } from '../../utils/notify';

interface StudentDefenseOutcomePanelProps {
  /** Project ID (used when uploading optional revised report attachment) */
  projectId?: number | null;
  /** GraduationProject.status (e.g. 'PASSED', 'FAILED', 'DEFENDED', 'DEFENSE_READY') */
  projectStatus?: string | null;
  /** defense_outcome from student profile / graduation project */
  defenseOutcome: string;
  /** revision_requirements from graduation_project */
  revisionRequirements?: string;
  /** revision_deadline from graduation_project */
  revisionDeadline?: string | null;
  /** Optional callback to refresh parent project data after revision/appeal submit */
  onUpdated?: () => void;
}

const OUTCOME_BADGE: Record<string, { label: string; cls: string }> = {
  PASSED: { label: '✅ Đạt', cls: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30' },
  PASSED_WITH_REVISIONS: { label: '⚠️ Đạt có điều kiện – Cần chỉnh sửa', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30' },
  FAILED: { label: '❌ Không đạt', cls: 'bg-red-500/15 text-red-700 dark:text-red-300 border-red-500/30' },
};

const APPEAL_TYPE_LABEL: Record<string, string> = {
  REVIEW: 'Phúc khảo điểm',
  RE_DEFENSE: 'Bảo vệ lại',
};

const APPEAL_STATUS_BADGE: Record<string, string> = {
  PENDING: 'bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950/40 dark:text-amber-200 dark:border-amber-700/50',
  APPROVED: 'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950/40 dark:text-emerald-200 dark:border-emerald-700/50',
  REJECTED: 'bg-red-100 text-red-800 border-red-300 dark:bg-red-950/40 dark:text-red-200 dark:border-red-700/50',
};

/**
 * Panel shown in the student Grade tab (or wherever) after defense is complete.
 * Shows outcome badge, revision submission form (if PASSED_WITH_REVISIONS),
 * and appeal form + list (if PASSED or FAILED).
 */
export const StudentDefenseOutcomePanel: React.FC<StudentDefenseOutcomePanelProps> = ({
  projectId,
  projectStatus,
  defenseOutcome,
  revisionRequirements: initialRequirements,
  revisionDeadline: initialDeadline,
  onUpdated,
}) => {
  const [revision, setRevision] = useState<Gd6RevisionStatus | null>(null);
  const [appeals, setAppeals] = useState<Gd6Appeal[]>([]);
  const [revisionNote, setRevisionNote] = useState('');
  const [revisionFile, setRevisionFile] = useState<File | null>(null);
  const revisionFileInputRef = useRef<HTMLInputElement | null>(null);
  const [submittingRevision, setSubmittingRevision] = useState(false);
  const [appealReason, setAppealReason] = useState('');
  const [appealType, setAppealType] = useState<'REVIEW' | 'RE_DEFENSE'>('REVIEW');
  const [submittingAppeal, setSubmittingAppeal] = useState(false);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState<string | null>(null);

  const hasPendingAppeal = appeals.some((a) => a.status === 'PENDING');
  const isGradeFinalized =
    projectStatus === 'PASSED' ||
    projectStatus === 'FAILED' ||
    (!projectStatus && (defenseOutcome === 'PASSED' || defenseOutcome === 'FAILED'));
  const canAppeal = isGradeFinalized && !hasPendingAppeal;
  const needsRevision = defenseOutcome === 'PASSED_WITH_REVISIONS';
  const shouldFetchAppeals = Boolean(
    defenseOutcome ||
      projectStatus === 'PASSED' ||
      projectStatus === 'FAILED' ||
      projectStatus === 'DEFENSE_READY' ||
      projectStatus === 'DEFENDED'
  );

  const loadPanelData = useCallback(() => {
    if (!needsRevision && !shouldFetchAppeals) {
      setLoading(false);
      setFetchError(null);
      return;
    }
    setLoading(true);
    setFetchError(null);
    const errors: string[] = [];
    const tasks: Promise<unknown>[] = [
      needsRevision
        ? getStudentRevision()
            .then(setRevision)
            .catch((err) => {
              if (err?.response?.status !== 404) {
                errors.push(getErrorMessage(err, 'Không tải được yêu cầu chỉnh sửa.'));
              }
            })
        : Promise.resolve(),
      shouldFetchAppeals
        ? getStudentAppeals()
            .then((data) => setAppeals(data.items || []))
            .catch((err) => {
              if (err?.response?.status !== 404) {
                errors.push(getErrorMessage(err, 'Không tải được danh sách phúc khảo.'));
              }
            })
        : Promise.resolve(),
    ];
    void Promise.all(tasks).finally(() => {
      if (errors.length > 0) {
        setFetchError(errors[0]);
      }
      setLoading(false);
    });
  }, [needsRevision, shouldFetchAppeals]);

  useEffect(() => {
    loadPanelData();
  }, [loadPanelData]);

  const handleRevisionFileSelect = (file: File | null) => {
    if (!file) {
      setRevisionFile(null);
      return;
    }
    const ext = file.name.split('.').pop()?.toLowerCase() || '';
    if (!['pdf', 'doc', 'docx', 'zip'].includes(ext)) {
      notify.warning('Chỉ chấp nhận tệp định dạng .pdf, .doc, .docx hoặc .zip.');
      if (revisionFileInputRef.current) revisionFileInputRef.current.value = '';
      setRevisionFile(null);
      return;
    }
    if (file.size > 25 * 1024 * 1024) {
      notify.warning('Tệp chỉnh sửa không được vượt quá 25MB.');
      if (revisionFileInputRef.current) revisionFileInputRef.current.value = '';
      setRevisionFile(null);
      return;
    }
    setRevisionFile(file);
  };

  const handleSubmitRevision = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!revisionNote.trim()) {
      notify.warning('Vui lòng nhập ghi chú chỉnh sửa trước khi nộp.');
      return;
    }
    try {
      setSubmittingRevision(true);
      if (revisionFile && projectId) {
        await apiService.uploadSubmissionVersion(projectId, revisionFile, 'REPORT', revisionNote.trim());
      }
      const updated = await submitStudentRevision(revisionNote.trim());
      setRevision(updated);
      setRevisionNote('');
      setRevisionFile(null);
      if (revisionFileInputRef.current) revisionFileInputRef.current.value = '';
      notify.success('Đã nộp báo cáo chỉnh sửa thành công!');
      onUpdated?.();
    } catch (err: any) {
      notifyError('Lỗi nộp chỉnh sửa', err);
    } finally {
      setSubmittingRevision(false);
    }
  };

  const handleSubmitAppeal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (appealReason.trim().length < 10) {
      notify.warning('Lý do phúc khảo cần ít nhất 10 ký tự.');
      return;
    }
    try {
      setSubmittingAppeal(true);
      const newAppeal = await submitStudentAppeal({ appeal_type: appealType, reason: appealReason.trim() });
      setAppeals((prev) => [newAppeal, ...prev]);
      setAppealReason('');
      notify.success('Đã gửi đơn phúc khảo / khiếu nại thành công!');
      onUpdated?.();
    } catch (err: any) {
      notifyError('Lỗi gửi đơn phúc khảo', err);
    } finally {
      setSubmittingAppeal(false);
    }
  };

  if (!defenseOutcome && !isGradeFinalized && appeals.length === 0 && !fetchError && !loading) {
    return null;
  }

  const badge = defenseOutcome ? OUTCOME_BADGE[defenseOutcome] : undefined;

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 p-4 text-xs text-slate-500">
        Đang tải thông tin kết quả bảo vệ...
      </div>
    );
  }

  const req = revision?.revision_requirements || initialRequirements || '';
  const dl = revision?.revision_deadline || initialDeadline || null;

  return (
    <div className="space-y-5">
      <h4 className="text-sm font-bold text-slate-900">Kết quả & Phúc khảo Bảo vệ</h4>

      {fetchError && (
        <div className="rounded-xl border border-rose-300 dark:border-rose-700/50 bg-rose-50 dark:bg-rose-950/30 p-3 flex items-center justify-between gap-3 text-xs text-rose-800 dark:text-rose-200">
          <span>{fetchError}</span>
          <button
            type="button"
            onClick={loadPanelData}
            className="px-3 py-1 rounded-lg bg-rose-600 hover:bg-rose-500 text-white font-semibold shrink-0"
          >
            Thử lại
          </button>
        </div>
      )}

      {/* Outcome Badge */}
      {badge && (
        <div className={`flex items-center gap-3 px-4 py-3 rounded-xl border font-bold text-sm ${badge.cls}`}>
          {badge.label}
        </div>
      )}

      {/* Revision Section */}
      {needsRevision && (
        <section className="rounded-xl border border-amber-300 dark:border-amber-700/50 bg-amber-50 dark:bg-amber-950/30 p-4 space-y-3">
          <h4 className="font-bold text-amber-900 dark:text-amber-200 text-sm">Yêu cầu chỉnh sửa đồ án</h4>
          {req && (
            <div className="text-sm text-amber-800 dark:text-amber-100 bg-white/60 dark:bg-slate-900/60 rounded-lg p-3 border border-amber-200 dark:border-amber-800/40 leading-relaxed">
              {req}
            </div>
          )}
          {dl && (
            <p className="text-xs text-amber-700 dark:text-amber-300 font-semibold">
              Hạn nộp: <b>{new Date(dl).toLocaleDateString('vi-VN')}</b>
            </p>
          )}

          {revision?.revision_submitted_at ? (
            <div className={`rounded-xl border p-3 text-xs space-y-1 ${
              revision.revision_approved_at
                ? 'bg-emerald-50 border-emerald-300 text-emerald-800 dark:bg-emerald-950/40 dark:border-emerald-700/50 dark:text-emerald-200'
                : 'bg-blue-50 border-blue-300 text-blue-800 dark:bg-blue-950/40 dark:border-blue-700/50 dark:text-blue-200'
            }`}>
              <p className="font-bold">
                {revision.revision_approved_at ? '✅ Chỉnh sửa đã được GVHD duyệt' : '⏳ Đã nộp – Đang chờ GVHD xem xét'}
              </p>
              <p>Ngày nộp: {new Date(revision.revision_submitted_at).toLocaleString('vi-VN')}</p>
              {revision.revision_note && <p>Ghi chú: {revision.revision_note}</p>}
              {revision.revision_approved_at && (
                <p>Duyệt lúc: {new Date(revision.revision_approved_at).toLocaleString('vi-VN')}</p>
              )}
            </div>
          ) : (
            !revision?.revision_approved_at && (
              <form onSubmit={handleSubmitRevision} className="space-y-3 pt-2 border-t border-amber-200 dark:border-amber-800/40">
                <div>
                  <label className="block text-xs font-semibold text-amber-900 dark:text-amber-200 mb-1">
                    Ghi chú nộp bài chỉnh sửa
                  </label>
                  <textarea
                    rows={3}
                    value={revisionNote}
                    onChange={(e) => setRevisionNote(e.target.value)}
                    placeholder="Mô tả những điểm đã chỉnh sửa và bổ sung theo yêu cầu của Hội đồng..."
                    className="w-full px-3 py-2 rounded-lg border border-amber-300 dark:border-amber-700/60 bg-white dark:bg-slate-900 dark:text-slate-100 text-xs focus:outline-none focus:border-amber-500"
                  />
                </div>
                {projectId && (
                  <div>
                    <label className="block text-xs font-semibold text-amber-900 dark:text-amber-200 mb-1">
                      Tệp báo cáo đã chỉnh sửa (tuỳ chọn — PDF, DOCX, ZIP tối đa 25MB)
                    </label>
                    <input
                      ref={revisionFileInputRef}
                      type="file"
                      accept=".pdf,.doc,.docx,.zip"
                      onChange={(e) => handleRevisionFileSelect(e.target.files?.[0] || null)}
                      className="w-full text-xs text-slate-700 dark:text-slate-200 file:mr-2 file:py-1 file:px-3 file:rounded file:border-0 file:text-xs file:font-semibold file:bg-amber-100 file:text-amber-900"
                    />
                    {revisionFile && (
                      <p className="text-[11px] text-amber-800 dark:text-amber-200 mt-1">
                        Đã chọn: {revisionFile.name}
                      </p>
                    )}
                  </div>
                )}
                <button
                  type="submit"
                  disabled={submittingRevision}
                  className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold disabled:opacity-50"
                >
                  {submittingRevision ? 'Đang nộp...' : 'Nộp báo cáo chỉnh sửa'}
                </button>
              </form>
            )
          )}
        </section>
      )}

      {/* Appeals Section */}
      {(canAppeal || appeals.length > 0 || hasPendingAppeal) && (
        <section className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-4">
          <h4 className="font-bold text-slate-900 dark:text-slate-100 text-sm">Phúc khảo / Khiếu nại</h4>

          {/* Existing appeals */}
          {appeals.length > 0 && (
            <div className="space-y-2">
              {appeals.map((a) => (
                <div
                  key={a.id}
                  className={`rounded-lg border p-3 text-xs space-y-1 ${APPEAL_STATUS_BADGE[a.status] || ''}`}
                >
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span className="font-bold">{a.appeal_type_label || APPEAL_TYPE_LABEL[a.appeal_type]}</span>
                    <span className="font-semibold">{a.status_label || a.status}</span>
                  </div>
                  <p className="text-slate-700 dark:text-slate-200">{a.reason}</p>
                  {a.decision_note && <p className="italic">Phản hồi: {a.decision_note}</p>}
                  <p className="opacity-70">Ngày nộp: {new Date(a.created_at).toLocaleDateString('vi-VN')}</p>
                </div>
              ))}
            </div>
          )}

          {/* Submit appeal form */}
          {canAppeal && (
            <form onSubmit={handleSubmitAppeal} className="space-y-3 pt-2 border-t border-slate-200 dark:border-slate-700">
              <div className="space-y-2">
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">Loại phúc khảo</label>
                <div className="flex flex-wrap gap-3">
                  {(['REVIEW', 'RE_DEFENSE'] as const).map((t) => (
                    <label key={t} className="flex items-center gap-2 text-xs cursor-pointer dark:text-slate-200">
                      <input
                        type="radio"
                        name="appeal_type"
                        value={t}
                        checked={appealType === t}
                        onChange={() => setAppealType(t)}
                        className="accent-blue-600"
                      />
                      {APPEAL_TYPE_LABEL[t]}
                    </label>
                  ))}
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Lý do phúc khảo (tối thiểu 10 ký tự)
                </label>
                <textarea
                  rows={3}
                  value={appealReason}
                  onChange={(e) => setAppealReason(e.target.value)}
                  placeholder="Nêu rõ lý do bạn muốn phúc khảo / khiếu nại kết quả bảo vệ..."
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 dark:text-slate-100 text-xs focus:outline-none focus:border-blue-500"
                  minLength={10}
                />
                <p className={`text-[11px] mt-1 ${appealReason.trim().length >= 10 ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-500 dark:text-slate-400'}`}>
                  {appealReason.trim().length}/10 ký tự tối thiểu
                </p>
              </div>
              <button
                type="submit"
                disabled={submittingAppeal || appealReason.trim().length < 10}
                className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold disabled:opacity-50"
              >
                {submittingAppeal ? 'Đang gửi...' : 'Gửi đơn phúc khảo'}
              </button>
            </form>
          )}

          {hasPendingAppeal && (
            <p className="text-xs text-amber-700 italic">
              Bạn đang có đơn phúc khảo đang chờ xử lý. Không thể nộp thêm đơn mới cho đến khi đơn hiện tại được giải quyết.
            </p>
          )}
        </section>
      )}
    </div>
  );
};

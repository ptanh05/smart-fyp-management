import React, { useState, useEffect } from 'react';
import {
  getStudentRevision,
  submitStudentRevision,
  getStudentAppeals,
  submitStudentAppeal,
} from '../../services/gd6Api';
import type { Gd6RevisionStatus, Gd6Appeal } from '../../types/gd6';
import { notify, notifyError } from '../../utils/notify';

interface StudentDefenseOutcomePanelProps {
  /** defense_outcome from student profile / graduation project */
  defenseOutcome: string;
  /** revision_requirements from graduation_project */
  revisionRequirements?: string;
  /** revision_deadline from graduation_project */
  revisionDeadline?: string | null;
}

const OUTCOME_BADGE: Record<string, { label: string; cls: string }> = {
  PASSED: { label: '✅ Đạt', cls: 'bg-emerald-500/15 text-emerald-700 border-emerald-500/30' },
  PASSED_WITH_REVISIONS: { label: '⚠️ Đạt có điều kiện – Cần chỉnh sửa', cls: 'bg-amber-500/15 text-amber-700 border-amber-500/30' },
  FAILED: { label: '❌ Không đạt', cls: 'bg-red-500/15 text-red-700 border-red-500/30' },
};

const APPEAL_TYPE_LABEL: Record<string, string> = {
  REVIEW: 'Phúc khảo điểm',
  RE_DEFENSE: 'Bảo vệ lại',
};

const APPEAL_STATUS_BADGE: Record<string, string> = {
  PENDING: 'bg-amber-100 text-amber-800 border-amber-300',
  APPROVED: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  REJECTED: 'bg-red-100 text-red-800 border-red-300',
};

/**
 * Panel shown in the student Grade tab (or wherever) after defense is complete.
 * Shows outcome badge, revision submission form (if PASSED_WITH_REVISIONS),
 * and appeal form + list (if PASSED or FAILED).
 */
export const StudentDefenseOutcomePanel: React.FC<StudentDefenseOutcomePanelProps> = ({
  defenseOutcome,
  revisionRequirements: initialRequirements,
  revisionDeadline: initialDeadline,
}) => {
  const [revision, setRevision] = useState<Gd6RevisionStatus | null>(null);
  const [appeals, setAppeals] = useState<Gd6Appeal[]>([]);
  const [revisionNote, setRevisionNote] = useState('');
  const [submittingRevision, setSubmittingRevision] = useState(false);
  const [appealReason, setAppealReason] = useState('');
  const [appealType, setAppealType] = useState<'REVIEW' | 'RE_DEFENSE'>('REVIEW');
  const [submittingAppeal, setSubmittingAppeal] = useState(false);
  const [loading, setLoading] = useState(true);

  const hasPendingAppeal = appeals.some((a) => a.status === 'PENDING');
  const canAppeal = (defenseOutcome === 'PASSED' || defenseOutcome === 'FAILED') && !hasPendingAppeal;
  const needsRevision = defenseOutcome === 'PASSED_WITH_REVISIONS';

  useEffect(() => {
    if (!defenseOutcome) {
      setLoading(false);
      return;
    }
    const tasks = [
      needsRevision ? getStudentRevision().then(setRevision).catch(() => null) : Promise.resolve(),
      (defenseOutcome === 'PASSED' || defenseOutcome === 'FAILED' || needsRevision)
        ? getStudentAppeals().then((data) => setAppeals(data.items || [])).catch(() => null)
        : Promise.resolve(),
    ];
    Promise.all(tasks).finally(() => setLoading(false));
  }, [defenseOutcome]);

  const handleSubmitRevision = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!revisionNote.trim()) {
      notify.warning('Vui lòng nhập ghi chú chỉnh sửa trước khi nộp.');
      return;
    }
    try {
      setSubmittingRevision(true);
      const updated = await submitStudentRevision(revisionNote.trim());
      setRevision(updated);
      setRevisionNote('');
      notify.success('Đã nộp báo cáo chỉnh sửa thành công!');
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
    } catch (err: any) {
      notifyError('Lỗi gửi đơn phúc khảo', err);
    } finally {
      setSubmittingAppeal(false);
    }
  };

  if (!defenseOutcome) return null;

  const badge = OUTCOME_BADGE[defenseOutcome];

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
      {/* Outcome Badge */}
      {badge && (
        <div className={`flex items-center gap-3 px-4 py-3 rounded-xl border font-bold text-sm ${badge.cls}`}>
          {badge.label}
        </div>
      )}

      {/* Revision Section */}
      {needsRevision && (
        <section className="rounded-xl border border-amber-300 bg-amber-50 p-4 space-y-3">
          <h4 className="font-bold text-amber-900 text-sm">Yêu cầu chỉnh sửa đồ án</h4>
          {req && (
            <div className="text-sm text-amber-800 bg-white/60 rounded-lg p-3 border border-amber-200 leading-relaxed">
              {req}
            </div>
          )}
          {dl && (
            <p className="text-xs text-amber-700 font-semibold">
              Hạn nộp: <b>{new Date(dl).toLocaleDateString('vi-VN')}</b>
            </p>
          )}

          {revision?.revision_submitted_at ? (
            <div className={`rounded-xl border p-3 text-xs space-y-1 ${
              revision.revision_approved_at
                ? 'bg-emerald-50 border-emerald-300 text-emerald-800'
                : 'bg-blue-50 border-blue-300 text-blue-800'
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
              <form onSubmit={handleSubmitRevision} className="space-y-2 pt-2 border-t border-amber-200">
                <label className="block text-xs font-semibold text-amber-900 mb-1">
                  Ghi chú nộp bài chỉnh sửa
                </label>
                <textarea
                  rows={3}
                  value={revisionNote}
                  onChange={(e) => setRevisionNote(e.target.value)}
                  placeholder="Mô tả những điểm đã chỉnh sửa và bổ sung theo yêu cầu của Hội đồng..."
                  className="w-full px-3 py-2 rounded-lg border border-amber-300 bg-white text-xs focus:outline-none focus:border-amber-500"
                />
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
      {(defenseOutcome === 'PASSED' || defenseOutcome === 'FAILED' || needsRevision) && (
        <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
          <h4 className="font-bold text-slate-900 text-sm">Phúc khảo / Khiếu nại</h4>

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
                  <p className="text-slate-700">{a.reason}</p>
                  {a.decision_note && <p className="italic">Phản hồi: {a.decision_note}</p>}
                  <p className="opacity-70">Ngày nộp: {new Date(a.created_at).toLocaleDateString('vi-VN')}</p>
                </div>
              ))}
            </div>
          )}

          {/* Submit appeal form */}
          {canAppeal && (
            <form onSubmit={handleSubmitAppeal} className="space-y-3 pt-2 border-t border-slate-200">
              <div className="space-y-2">
                <label className="block text-xs font-semibold text-slate-700">Loại phúc khảo</label>
                <div className="flex gap-3">
                  {(['REVIEW', 'RE_DEFENSE'] as const).map((t) => (
                    <label key={t} className="flex items-center gap-2 text-xs cursor-pointer">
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
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Lý do phúc khảo (tối thiểu 10 ký tự)
                </label>
                <textarea
                  rows={3}
                  value={appealReason}
                  onChange={(e) => setAppealReason(e.target.value)}
                  placeholder="Nêu rõ lý do bạn muốn phúc khảo / khiếu nại kết quả bảo vệ..."
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-xs focus:outline-none focus:border-blue-500"
                  minLength={10}
                />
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

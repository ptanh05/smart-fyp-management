import React, { useState } from 'react';
import { setProjectOutcome } from '../../services/gd6Api';
import type { Gd6DefenseOutcome } from '../../types/gd6';
import { notify, notifyError } from '../../utils/notify';
import { useModalGuard } from '../../utils/modalHooks';

interface OutcomeFormProps {
  projectId: number;
  projectTitle: string;
  studentName: string;
  currentOutcome: Gd6DefenseOutcome;
  currentRequirements: string;
  currentDeadline: string | null;
  onClose: () => void;
  onSaved: () => void;
}

const OUTCOME_OPTIONS: Array<{ value: Gd6DefenseOutcome; label: string; color: string }> = [
  { value: 'PASSED', label: 'Đạt (PASSED)', color: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30' },
  { value: 'PASSED_WITH_REVISIONS', label: 'Đạt có điều kiện (PASSED_WITH_REVISIONS)', color: 'bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30' },
  { value: 'FAILED', label: 'Không đạt (FAILED)', color: 'bg-red-500/10 text-red-700 dark:text-red-300 border-red-500/30' },
];

/**
 * Modal form for Chair/Secretary to set defense outcome for a project.
 * Endpoint: POST council/projects/<id>/outcome/
 */
export const OutcomeForm: React.FC<OutcomeFormProps> = ({
  projectId,
  projectTitle,
  studentName,
  currentOutcome,
  currentRequirements,
  currentDeadline,
  onClose,
  onSaved,
}) => {
  const initialDeadline = currentDeadline ? currentDeadline.slice(0, 10) : '';
  const [outcome, setOutcome] = useState<Gd6DefenseOutcome>(currentOutcome || 'PASSED');
  const [requirements, setRequirements] = useState(currentRequirements || '');
  const [deadline, setDeadline] = useState(initialDeadline);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const needsRevisionFields = outcome === 'PASSED_WITH_REVISIONS';
  const isDirty =
    outcome !== (currentOutcome || 'PASSED') ||
    requirements.trim() !== (currentRequirements || '').trim() ||
    deadline !== initialDeadline;

  const { requestClose, handleOverlayClick } = useModalGuard({
    isOpen: true,
    onClose,
    isDirty,
    confirmMessage: 'Bạn có thay đổi kết quả bảo vệ chưa lưu. Đóng mà không lưu?',
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (needsRevisionFields) {
      if (!requirements.trim()) {
        setError('Yêu cầu chỉnh sửa là bắt buộc khi kết quả là Đạt có điều kiện.');
        return;
      }
      if (!deadline) {
        setError('Hạn chỉnh sửa là bắt buộc khi kết quả là Đạt có điều kiện.');
        return;
      }
    }

    try {
      setSubmitting(true);
      const body: Parameters<typeof setProjectOutcome>[1] = { outcome };
      if (needsRevisionFields) {
        body.revision_requirements = requirements.trim();
        body.revision_deadline = deadline;
      }
      const res = await setProjectOutcome(projectId, body);
      notify.success(res.message || 'Đã cập nhật kết quả bảo vệ!');
      onSaved();
      onClose();
    } catch (err: any) {
      const msg = err?.response?.data?.detail || err?.response?.data?.error || err?.message || 'Lỗi cập nhật kết quả bảo vệ.';
      setError(msg);
      notifyError('Lỗi kết quả bảo vệ', err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4 z-[1200]"
      onClick={handleOverlayClick}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Kết quả bảo vệ - ${studentName}`}
        className="utc-live-surface p-6 rounded-xl max-w-lg w-full max-h-[90dvh] overflow-y-auto shadow-2xl space-y-4"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
          <div>
            <span className="text-[11px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded bg-purple-500/10 text-purple-600 dark:text-purple-400 border border-purple-500/30">
              Kết quả bảo vệ
            </span>
            <h3 className="text-sm font-bold utc-live-title mt-2">{studentName}</h3>
            <p className="text-xs utc-live-muted mt-0.5 max-w-sm line-clamp-2">{projectTitle}</p>
          </div>
          <button
            type="button"
            onClick={requestClose}
            aria-label="Đóng hộp thoại kết quả bảo vệ"
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-300 text-sm px-2 py-1 ml-2"
          >
            ✕
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {/* Outcome selector */}
          <div className="space-y-2">
            <label className="block text-xs font-semibold utc-live-muted">Kết quả bảo vệ chính thức</label>
            <div className="space-y-2">
              {OUTCOME_OPTIONS.map((opt) => (
                <label
                  key={opt.value}
                  className={`flex items-center gap-3 p-3 rounded-xl border cursor-pointer transition ${
                    outcome === opt.value ? opt.color : 'utc-live-subsurface border-transparent'
                  }`}
                >
                  <input
                    type="radio"
                    name="outcome"
                    value={opt.value}
                    checked={outcome === opt.value}
                    onChange={() => setOutcome(opt.value)}
                    className="accent-blue-600"
                  />
                  <span className="text-xs font-semibold">{opt.label}</span>
                </label>
              ))}
            </div>
          </div>

          {/* Revision fields – only for PASSED_WITH_REVISIONS */}
          {needsRevisionFields && (
            <div className="space-y-3 p-4 bg-amber-500/5 border border-amber-500/20 rounded-xl">
              <div>
                <label className="block text-xs font-semibold utc-live-muted mb-1">
                  Yêu cầu chỉnh sửa <span className="text-red-500">*</span>
                </label>
                <textarea
                  rows={3}
                  value={requirements}
                  onChange={(e) => setRequirements(e.target.value)}
                  placeholder="Mô tả cụ thể những điểm sinh viên cần chỉnh sửa và bổ sung..."
                  className="w-full px-3 py-2 utc-live-input rounded-lg text-xs focus:outline-none focus:border-amber-500"
                  required={needsRevisionFields}
                />
              </div>
              <div>
                <label className="block text-xs font-semibold utc-live-muted mb-1">
                  Hạn nộp chỉnh sửa <span className="text-red-500">*</span>
                </label>
                <input
                  type="date"
                  value={deadline}
                  onChange={(e) => setDeadline(e.target.value)}
                  className="w-full px-3 py-2 utc-live-input rounded-lg text-xs focus:outline-none focus:border-amber-500"
                  required={needsRevisionFields}
                />
              </div>
            </div>
          )}

          {error && (
            <p className="text-xs text-red-500 p-2 bg-red-500/10 rounded-lg border border-red-500/20">{error}</p>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={requestClose}
              className="px-4 py-2 rounded-lg utc-live-btn-neutral text-xs"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-5 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-md shadow-blue-600/30 disabled:opacity-50"
            >
              {submitting ? 'Đang lưu...' : 'Lưu kết quả bảo vệ'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

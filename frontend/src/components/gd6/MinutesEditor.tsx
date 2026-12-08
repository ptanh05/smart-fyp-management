import React, { useState, useEffect, useRef } from 'react';
import { getMinutes, putMinutes } from '../../services/gd6Api';
import type { Gd6Minutes } from '../../types/gd6';
import { notify, getErrorMessage, confirmDialog } from '../../utils/notify';

interface MinutesEditorProps {
  projectId: number;
  projectTitle: string;
  studentName: string;
  /** Whether the current user can edit (Chair/Secretary when council not locked). */
  canEdit: boolean;
  onClose: () => void;
}

/**
 * Per-project minutes editor modal.
 * GET/PUT council/projects/<id>/minutes/
 */
export const MinutesEditor: React.FC<MinutesEditorProps> = ({
  projectId,
  projectTitle,
  studentName,
  canEdit,
  onClose,
}) => {
  const [minutes, setMinutes] = useState<Gd6Minutes>({
    questions: '',
    answers: '',
    conclusion: '',
    updated_at: null,
    updated_by_name: null,
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const originalRef = useRef<string>(
    JSON.stringify({ questions: '', answers: '', conclusion: '' })
  );

  useEffect(() => {
    setLoading(true);
    getMinutes(projectId)
      .then((data) => {
        setMinutes(data);
        originalRef.current = JSON.stringify({
          questions: data.questions ?? '',
          answers: data.answers ?? '',
          conclusion: data.conclusion ?? '',
        });
        setLoading(false);
      })
      .catch((err) => {
        // 404 means no minutes yet – start with blank fields
        const status = err?.response?.status;
        if (status === 404) {
          originalRef.current = JSON.stringify({ questions: '', answers: '', conclusion: '' });
          setLoading(false);
        } else {
          setError(getErrorMessage(err, 'Không thể tải biên bản.'));
          setLoading(false);
        }
      });
  }, [projectId]);

  const isDirty = JSON.stringify({
    questions: minutes.questions,
    answers: minutes.answers,
    conclusion: minutes.conclusion,
  }) !== (() => {
    try {
      const orig = JSON.parse(originalRef.current);
      return JSON.stringify({ questions: orig.questions, answers: orig.answers, conclusion: orig.conclusion });
    } catch {
      return '';
    }
  })();

  const handleSave = async () => {
    setError(null);
    try {
      setSaving(true);
      const saved = await putMinutes(projectId, {
        questions: minutes.questions,
        answers: minutes.answers,
        conclusion: minutes.conclusion,
      });
      setMinutes(saved);
      originalRef.current = JSON.stringify({
        questions: saved.questions ?? '',
        answers: saved.answers ?? '',
        conclusion: saved.conclusion ?? '',
      });
      notify.success('Đã lưu biên bản bảo vệ!');
    } catch (err: any) {
      const msg = getErrorMessage(err, 'Lỗi lưu biên bản.');
      setError(msg);
      notify.error(`Lỗi lưu biên bản: ${msg}`);
    } finally {
      setSaving(false);
    }
  };

  const closingConfirmRef = useRef(false);
  const handleCloseRef = useRef<() => void>(() => {});

  const handleClose = async () => {
    if (isDirty && canEdit) {
      if (closingConfirmRef.current) return;
      closingConfirmRef.current = true;
      const ok = await confirmDialog('Bạn có thay đổi biên bản chưa lưu. Đóng mà không lưu?', {
        title: 'Chưa lưu biên bản bảo vệ',
        confirmText: 'Đóng không lưu',
        cancelText: 'Tiếp tục soạn',
        danger: true,
      });
      closingConfirmRef.current = false;
      if (!ok) return;
    }
    onClose();
  };

  handleCloseRef.current = () => {
    void handleClose();
  };

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' || event.key === 'Esc') {
        event.preventDefault();
        handleCloseRef.current();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <div
      className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4 z-[1200]"
      onClick={handleClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Biên bản bảo vệ - ${studentName}`}
        className="utc-live-surface p-6 rounded-xl max-w-2xl w-full shadow-2xl space-y-4 max-h-[90dvh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between border-b border-slate-200 dark:border-slate-800 pb-3 flex-shrink-0">
          <div>
            <span className="text-[11px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border border-indigo-500/30">
              Biên bản bảo vệ
            </span>
            <h3 className="text-sm font-bold utc-live-title mt-2">{studentName}</h3>
            <p className="text-xs utc-live-muted mt-0.5 max-w-sm line-clamp-1">{projectTitle}</p>
            {minutes.updated_at && (
              <p className="text-[11px] utc-live-muted mt-1">
                Cập nhật lần cuối: {new Date(minutes.updated_at).toLocaleString('vi-VN')}
                {minutes.updated_by_name ? ` bởi ${minutes.updated_by_name}` : ''}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Đóng biên bản bảo vệ"
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-300 text-sm px-2 py-1 ml-2 flex-shrink-0"
          >
            ✕
          </button>
        </div>

        {loading ? (
          <p className="text-xs utc-live-muted text-center py-8">Đang tải biên bản...</p>
        ) : (
          <div className="flex-1 overflow-y-auto space-y-4">
            {!canEdit && (
              <div className="p-3 bg-amber-500/10 border border-amber-500/30 rounded-xl text-amber-700 dark:text-amber-300 text-xs">
                Bạn chỉ có quyền xem biên bản. Chủ tịch hoặc Thư ký mới có thể chỉnh sửa.
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold utc-live-muted mb-1">
                Câu hỏi của Hội đồng
              </label>
              <textarea
                rows={4}
                value={minutes.questions}
                disabled={!canEdit}
                onChange={(e) => setMinutes((prev) => ({ ...prev, questions: e.target.value }))}
                placeholder="Ghi lại các câu hỏi phản biện của thành viên Hội đồng đặt ra cho sinh viên..."
                className="w-full px-3 py-2 utc-live-input rounded-lg text-xs focus:outline-none focus:border-indigo-500 disabled:opacity-60"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold utc-live-muted mb-1">
                Câu trả lời của sinh viên
              </label>
              <textarea
                rows={4}
                value={minutes.answers}
                disabled={!canEdit}
                onChange={(e) => setMinutes((prev) => ({ ...prev, answers: e.target.value }))}
                placeholder="Tóm tắt câu trả lời và giải trình của sinh viên trước Hội đồng..."
                className="w-full px-3 py-2 utc-live-input rounded-lg text-xs focus:outline-none focus:border-indigo-500 disabled:opacity-60"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold utc-live-muted mb-1">
                Kết luận của Hội đồng
              </label>
              <textarea
                rows={3}
                value={minutes.conclusion}
                disabled={!canEdit}
                onChange={(e) => setMinutes((prev) => ({ ...prev, conclusion: e.target.value }))}
                placeholder="Kết luận và nhận xét tổng quan của Hội đồng về đề tài..."
                className="w-full px-3 py-2 utc-live-input rounded-lg text-xs focus:outline-none focus:border-indigo-500 disabled:opacity-60"
              />
            </div>

            {error && (
              <p className="text-xs text-red-500 p-2 bg-red-500/10 rounded-lg border border-red-500/20">{error}</p>
            )}
          </div>
        )}

        <div className="flex justify-end gap-2 pt-2 border-t border-slate-200 dark:border-slate-800 flex-shrink-0">
          <button
            type="button"
            onClick={handleClose}
            className="px-4 py-2 rounded-lg utc-live-btn-neutral text-xs"
          >
            {canEdit ? 'Đóng' : 'Đóng'}
          </button>
          {canEdit && !loading && (
            <button
              type="button"
              onClick={handleSave}
              disabled={saving || !isDirty}
              className="px-5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold shadow-md shadow-indigo-600/30 disabled:opacity-50"
            >
              {saving ? 'Đang lưu...' : '💾 Lưu biên bản'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

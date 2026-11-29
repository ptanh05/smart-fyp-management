import React, { useState, useEffect } from 'react';
import { getScoreHistory } from '../../services/gd6Api';
import type { Gd6ScoreHistoryItem } from '../../types/gd6';
import { getErrorMessage } from '../../utils/notify';

interface ScoreHistoryModalProps {
  projectId: number;
  projectTitle: string;
  onClose: () => void;
}

/**
 * Modal showing score change log for one project.
 * Endpoint: GET council/projects/<id>/score-history/
 */
export const ScoreHistoryModal: React.FC<ScoreHistoryModalProps> = ({
  projectId,
  projectTitle,
  onClose,
}) => {
  const [items, setItems] = useState<Gd6ScoreHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    getScoreHistory(projectId)
      .then((data) => {
        setItems(data.items || []);
        setLoading(false);
      })
      .catch((err) => {
        setError(getErrorMessage(err));
        setLoading(false);
      });
  }, [projectId]);

  return (
    <div
      className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4 z-50"
      onClick={onClose}
    >
      <div
        className="utc-live-surface p-6 rounded-xl max-w-2xl w-full shadow-2xl space-y-4 max-h-[85vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between border-b border-slate-200 dark:border-slate-800 pb-3 flex-shrink-0">
          <div>
            <span className="text-[11px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/30">
              Lịch sử điểm số
            </span>
            <h3 className="text-sm font-bold utc-live-title mt-2 max-w-md line-clamp-2">
              {projectTitle}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-300 text-sm px-2 py-1 ml-2 flex-shrink-0"
          >
            ✕
          </button>
        </div>

        <div className="flex-1 overflow-y-auto space-y-2">
          {loading && (
            <p className="text-xs utc-live-muted text-center py-8">Đang tải lịch sử điểm...</p>
          )}
          {error && (
            <p className="text-xs text-red-500 text-center py-4">{error}</p>
          )}
          {!loading && !error && items.length === 0 && (
            <p className="text-xs utc-live-muted text-center py-8">Chưa có lịch sử thay đổi điểm cho đề tài này.</p>
          )}
          {!loading && !error && items.map((item) => (
            <div
              key={item.id}
              className="p-3 rounded-xl border utc-live-subsurface text-xs space-y-1"
            >
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span className="font-bold utc-live-title">{item.changed_by_name}</span>
                <span className="text-[11px] utc-live-muted">
                  {new Date(item.created_at).toLocaleString('vi-VN')}
                </span>
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="px-2 py-0.5 rounded bg-blue-500/10 text-blue-700 dark:text-blue-300 border border-blue-500/20 font-semibold">
                  {item.change_type_label || item.change_type}
                </span>
                {item.member_role && (
                  <span className="text-[11px] utc-live-muted">{item.member_role}</span>
                )}
              </div>
              {(item.old_value !== null || item.new_value !== null) && (
                <div className="flex items-center gap-2 text-[11px] utc-live-muted flex-wrap">
                  {item.old_value !== null && (
                    <span className="line-through text-red-500/80">{item.old_value}</span>
                  )}
                  {item.old_value !== null && item.new_value !== null && <span>→</span>}
                  {item.new_value !== null && (
                    <span className="text-emerald-600 dark:text-emerald-400 font-semibold">{item.new_value}</span>
                  )}
                </div>
              )}
              {item.reason && (
                <p className="text-[11px] utc-live-muted italic">Lý do: {item.reason}</p>
              )}
            </div>
          ))}
        </div>

        <div className="flex justify-end pt-2 border-t border-slate-200 dark:border-slate-800 flex-shrink-0">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-lg utc-live-btn-neutral text-xs"
          >
            Đóng
          </button>
        </div>
      </div>
    </div>
  );
};

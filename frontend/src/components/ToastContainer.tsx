import React from 'react';
import { useToast, type ToastType } from '../contexts/ToastContext';
import './Toast.css';

const TOAST_TITLES: Record<ToastType, string> = {
  success: 'Thành công',
  warning: 'Lưu ý',
  error: 'Có lỗi xảy ra',
  info: 'Thông báo',
};

const ToastIconSvg: React.FC<{ type: ToastType }> = ({ type }) => {
  switch (type) {
    case 'success':
      return (
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 10.5l3.5 3.5 7.5-8" />
        </svg>
      );
    case 'warning':
      return (
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M10 3L2.5 16.5h15L10 3z" />
          <path strokeLinecap="round" d="M10 8v4M10 14.2h.01" />
        </svg>
      );
    case 'error':
      return (
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M6 6l8 8M14 6l-8 8" />
        </svg>
      );
    case 'info':
    default:
      return (
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
          <circle cx="10" cy="6.2" r="0.9" fill="currentColor" stroke="none" />
          <path strokeLinecap="round" d="M10 9.5v5" />
        </svg>
      );
  }
};

const cleanToastMessage = (message: string) => {
  if (!message) return '';
  return message.replace(/^([\u26A0\uFE0F\u274C\u2705\u2139\u2713\u2715]|[\u{1F514}\u2757]\s*)+/gu, '').trim();
};

export const ToastContainer: React.FC = () => {
  const { toasts, removeToast } = useToast();

  if (toasts.length === 0) return null;

  return (
    <div className="toast-portal-container" aria-live="polite">
      {toasts.map((toast) => (
        <div key={toast.id} className={`toast-card toast-${toast.type}`} role="alert">
          <span className="toast-icon-badge">
            <ToastIconSvg type={toast.type} />
          </span>
          <div className="toast-body">
            <div className="toast-title">{TOAST_TITLES[toast.type]}</div>
            <div className="toast-message">{cleanToastMessage(toast.message)}</div>
          </div>
          <button
            type="button"
            className="toast-close-btn"
            onClick={() => removeToast(toast.id)}
            aria-label="Đóng thông báo"
          >
            ✕
          </button>
          {toast.duration > 0 && (
            <span
              className="toast-progress"
              style={{ animationDuration: `${toast.duration}ms` }}
            />
          )}
        </div>
      ))}
    </div>
  );
};

export default ToastContainer;

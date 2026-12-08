import React, { useEffect, useRef, useState } from 'react';
import { DIALOG_EVENT, type DialogRequest } from '../utils/notify';
import './DialogHost.css';

const DialogHeaderIcon: React.FC<{ isPrompt: boolean; isAlert: boolean; danger?: boolean }> = ({
  isPrompt,
  isAlert,
  danger,
}) => {
  if (danger) {
    return (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 3L2 20h20L12 3z" />
        <path strokeLinecap="round" d="M12 9.5v4.5M12 17h.01" />
      </svg>
    );
  }
  if (isPrompt) {
    return (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z" />
      </svg>
    );
  }
  if (isAlert) {
    return (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <path strokeLinecap="round" d="M12 11v5M12 8h.01" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path strokeLinecap="round" strokeLinejoin="round" d="M8.5 12.5l2.5 2.5 5-5.5" />
    </svg>
  );
};

/**
 * Hộp thoại xác nhận/nhập liệu dạng form dùng chung, mount 1 lần ở App.
 * Bàn phím: Esc hủy; Enter kích hoạt nút đang focus; Ctrl/Cmd+Enter gửi ô nhập;
 * Tab/Shift+Tab giữ focus trong hộp thoại. Theo dark mode.
 */
const DialogHost: React.FC = () => {
  const [queue, setQueue] = useState<DialogRequest[]>([]);
  const [value, setValue] = useState('');
  const [touched, setTouched] = useState(false);
  const current = queue[0];
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handler = (e: Event) => {
      const req = (e as CustomEvent<DialogRequest>).detail;
      if (req) setQueue((q) => [...q, req]);
    };
    window.addEventListener(DIALOG_EVENT, handler);
    return () => window.removeEventListener(DIALOG_EVENT, handler);
  }, []);

  useEffect(() => {
    if (!current) return;
    setValue(current.defaultValue ?? '');
    setTouched(false);
    const prevFocus = document.activeElement as HTMLElement | null;
    const t = setTimeout(() => (current.kind === 'prompt' ? inputRef.current : confirmRef.current)?.focus(), 0);
    return () => {
      clearTimeout(t);
      prevFocus?.focus?.();
    };
  }, [current]);

  const isPrompt = current?.kind === 'prompt';
  const isAlert = current?.kind === 'alert';
  const trimmed = value.trim();
  const minLen = current?.minLength ?? 0;
  const validationError = !current || !isPrompt
    ? null
    : current.required && trimmed.length === 0
      ? 'Vui lòng nhập đầy đủ thông tin.'
      : minLen > 0 && trimmed.length < minLen
        ? `Vui lòng nhập ít nhất ${minLen} ký tự.`
        : null;
  const canConfirm = !!current && !validationError;

  const close = (result: any) => {
    if (!current) return;
    current.resolve(result);
    setQueue((q) => q.slice(1));
  };
  const onCancel = () => close(isPrompt ? null : isAlert ? undefined : false);
  const onConfirm = () => {
    setTouched(true);
    if (!canConfirm) return;
    close(isPrompt ? trimmed : isAlert ? undefined : true);
  };

  // Luôn trỏ tới handler mới nhất để listener toàn cục không đọc state cũ.
  const handlersRef = useRef({ onCancel, onConfirm, isPrompt });
  handlersRef.current = { onCancel, onConfirm, isPrompt };

  /**
   * Bàn phím được xử lý ở window (pha capture) thay vì trên overlay:
   * - Hoạt động kể cả khi focus rơi khỏi nút (ví dụ click vào phần chữ).
   * - Chặn Esc lan xuống modal bên dưới (useModalGuard nghe ở window, pha bubble).
   */
  useEffect(() => {
    if (!current) return;

    const onKeyDown = (e: KeyboardEvent) => {
      const box = boxRef.current;
      if (!box) return;
      const target = e.target as HTMLElement | null;
      const { onCancel, onConfirm, isPrompt } = handlersRef.current;

      if (e.key === 'Escape' || e.key === 'Esc') {
        e.preventDefault();
        e.stopImmediatePropagation();
        onCancel();
        return;
      }

      if (e.key === 'Enter') {
        // Enter trên một nút: để trình duyệt kích hoạt CHÍNH nút đang focus
        // (Hủy -> hủy, Xác nhận -> xác nhận). Không ghi đè hành vi mặc định.
        if (target?.tagName === 'BUTTON' && box.contains(target)) return;
        // Ô nhập nhiều dòng: Enter xuống dòng, Ctrl/Cmd+Enter để gửi.
        if (isPrompt && target?.tagName === 'TEXTAREA' && box.contains(target)) {
          if (e.ctrlKey || e.metaKey) {
            e.preventDefault();
            onConfirm();
          }
          return;
        }
        // Focus không nằm trên phần tử tương tác nào: không tự xác nhận.
        e.preventDefault();
        return;
      }

      if (e.key === 'Tab') {
        const focusables = Array.from(
          box.querySelectorAll<HTMLElement>('button:not([disabled]), textarea')
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        const active = document.activeElement as HTMLElement | null;
        const inside = !!active && box.contains(active) && active !== box;
        if (!inside) {
          e.preventDefault();
          (e.shiftKey ? last : first).focus();
        } else if (e.shiftKey && active === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && active === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener('keydown', onKeyDown, true);
    return () => window.removeEventListener('keydown', onKeyDown, true);
  }, [current]);

  if (!current) return null;

  const title =
    current.title ??
    (isPrompt ? 'Nhập thông tin' : isAlert ? 'Thông báo' : current.danger ? 'Xác nhận thao tác' : 'Xác nhận');
  const toneClass = current.danger ? 'is-danger' : isPrompt ? 'is-prompt' : 'is-primary';

  return (
    <div className="app-dialog-overlay" onMouseDown={(e) => e.target === e.currentTarget && onCancel()}>
      <div
        ref={boxRef}
        tabIndex={-1}
        className={`app-dialog ${toneClass}`}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="app-dialog-title"
        aria-describedby="app-dialog-message"
      >
        <div className="app-dialog-header">
          <div className={`app-dialog-icon-badge ${toneClass}`}>
            <DialogHeaderIcon isPrompt={isPrompt} isAlert={isAlert} danger={current.danger} />
          </div>
          <div className="app-dialog-header-text">
            <h3 id="app-dialog-title" className="app-dialog-title">
              {title}
            </h3>
            <p id="app-dialog-message" className="app-dialog-message">
              {current.message}
            </p>
          </div>
        </div>

        <form
          className="app-dialog-form"
          onSubmit={(e) => {
            e.preventDefault();
            onConfirm();
          }}
        >
          {current.contextNote && (
            <div className="app-dialog-context-note">{current.contextNote}</div>
          )}

          {isPrompt && (
            <div className="app-dialog-field">
              <label htmlFor="app-dialog-input" className="app-dialog-label">
                {current.label ?? 'Nội dung nhập'}
                {current.required && <span className="app-dialog-required">*</span>}
              </label>
              <textarea
                id="app-dialog-input"
                ref={inputRef}
                className={`app-dialog-input ${touched && validationError ? 'has-error' : ''}`}
                rows={3}
                value={value}
                maxLength={current.maxLength}
                placeholder={current.placeholder}
                onChange={(e) => {
                  setValue(e.target.value);
                  if (!touched) setTouched(true);
                }}
              />
              <div className="app-dialog-field-meta">
                {touched && validationError ? (
                  <span className="app-dialog-error">{validationError}</span>
                ) : (
                  <span className="app-dialog-hint">{current.hint ?? 'Ctrl+Enter để gửi nhanh'}</span>
                )}
                {current.maxLength && (
                  <span className="app-dialog-counter">
                    {value.length}/{current.maxLength}
                  </span>
                )}
              </div>
            </div>
          )}

          <div className="app-dialog-actions">
            {!isAlert && (
              <button type="button" className="app-dialog-btn app-dialog-btn-cancel" onClick={onCancel}>
                {current.cancelText ?? 'Hủy'}
              </button>
            )}
            <button
              ref={confirmRef}
              type="button"
              className={`app-dialog-btn ${current.danger ? 'app-dialog-btn-danger' : 'app-dialog-btn-primary'}`}
              onClick={onConfirm}
              disabled={!canConfirm}
            >
              {current.confirmText ?? 'Xác nhận'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

export default DialogHost;

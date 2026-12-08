import { useEffect, useCallback, useRef } from 'react';
import { confirmDialog } from './notify';

interface UseModalGuardOptions {
  isOpen: boolean;
  onClose: () => void;
  isDirty?: boolean;
  confirmMessage?: string;
  enableEscape?: boolean;
}

/**
 * Hook to manage modal closing with ESC key support and dirty-form protection.
 * - When Escape is pressed: closes immediately if clean, opens styled confirmDialog if dirty.
 * - Provides requestClose() callback for overlay clicks and close buttons.
 */
export const useModalGuard = ({
  isOpen,
  onClose,
  isDirty = false,
  confirmMessage = 'Bạn có dữ liệu đang nhập dở chưa lưu. Bạn có chắc chắn muốn đóng mà không lưu không?',
  enableEscape = true,
}: UseModalGuardOptions) => {
  const closingConfirmRef = useRef(false);

  const requestClose = useCallback(async () => {
    if (isDirty) {
      if (closingConfirmRef.current) return false;
      closingConfirmRef.current = true;
      try {
        const confirmed = await confirmDialog(confirmMessage, {
          title: 'Dữ liệu chưa được lưu',
          confirmText: 'Đóng không lưu',
          cancelText: 'Tiếp tục chỉnh sửa',
          danger: true,
        });
        if (!confirmed) {
          return false;
        }
      } finally {
        closingConfirmRef.current = false;
      }
    }
    onClose();
    return true;
  }, [isDirty, confirmMessage, onClose]);

  useEffect(() => {
    if (!isOpen || !enableEscape) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' || event.key === 'Esc') {
        event.preventDefault();
        event.stopPropagation();
        requestClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, enableEscape, requestClose]);

  const handleOverlayClick = useCallback(
    (e: React.MouseEvent) => {
      if (e.target === e.currentTarget) {
        e.preventDefault();
        requestClose();
      }
    },
    [requestClose]
  );

  return {
    requestClose,
    handleOverlayClick,
  };
};

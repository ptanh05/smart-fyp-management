import { notify } from '../utils/notify';
import { useReplayAnimation } from '../utils/motion';
import React, { useState, useRef, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import utcLogo from '../asset/images/utc_logo.webp';
import type { Student, Supervisor, CommitteeMember, UserType } from '../types';
import { useTranslation } from 'react-i18next';
import { useTheme } from '../contexts/ThemeContext';
import { getLocalizedStageText, isEnglish, tr } from '../utils/i18nHelper';
import { BatchProgressProvider } from '../contexts/BatchProgressContext';
import {
  GRADUATION_STAGES,
  getHighestStudentStage,
  getProjectStageNumber,
  getProjectWorkflow,
  getStageAccess,
  workflowStageToBarStatus,
  type ProjectWorkflow,
} from '../utils/graduationStages';
import { formatFullName } from '../utils/nameHelper';
import ChangePasswordModal from './ChangePasswordModal';
import NotificationDropdown from './NotificationDropdown';
import GlobalSearchBar from './GlobalSearchBar';
import BatchProgressBar, { type BatchProgressData } from './BatchProgressBar';
import UTCNewsModal, { type UTCNewsItem, UTC_NEWS_DATA } from './UTCNewsModal';
import { apiService } from '../services/api';
import './UTCAppLayout.css';

interface UTCAppLayoutProps {
  user: Student | Supervisor | CommitteeMember | null;
  onLogout: () => void;
  children: React.ReactNode;
  activeTab?: string;
  onTabChange?: (tab: string) => void;
  currentStageNumber?: number; // 1 to 6 (for student)
  stageCounts?: Record<number, number>; // { 1: count, 2: count, ... 6: count } (for supervisor)
  selectedBatchId?: number | null;
  /**
   * Portal to render, independent of the account's primary user_type.
   * Needed for dual-role accounts (e.g. a supervisor who is also a committee member):
   * the committee portal must still render only the committee navigation.
   */
  portalRole?: UserType;
}

const UTCAppLayout: React.FC<UTCAppLayoutProps> = ({
  user,
  onLogout,
  children,
  activeTab = 'overview',
  onTabChange,
  currentStageNumber,
  stageCounts,
  selectedBatchId,
  portalRole,
}) => {
  const pageRef = useReplayAnimation<HTMLElement>(activeTab);
  const { t, i18n } = useTranslation();
  const isEn = isEnglish(i18n?.resolvedLanguage || i18n?.language);
  const { toggleTheme, isDark } = useTheme();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(() => {
    if (typeof window !== 'undefined') {
      return window.innerWidth > 768;
    }
    return true;
  });
  const [showChangePassword, setShowChangePassword] = useState(false);
  const [userDropdownOpen, setUserDropdownOpen] = useState(false);
  const userMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!userDropdownOpen) return;
    const handleOutsideClick = (e: MouseEvent) => {
      if (userMenuRef.current && !userMenuRef.current.contains(e.target as Node)) {
        setUserDropdownOpen(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setUserDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutsideClick);
    window.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleOutsideClick);
      window.removeEventListener('keydown', handleEscape);
    };
  }, [userDropdownOpen]);

  const handleKeyActivate = (action: () => void) => (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      action();
    }
  };
  const [newsModalOpen, setNewsModalOpen] = useState(false);
  const [selectedNewsArticle, setSelectedNewsArticle] = useState<UTCNewsItem | null>(null);
  const [newsPortalCategory, setNewsPortalCategory] = useState<'all' | 'school' | 'training' | 'recruitment'>('all');

  // ===== Tiến trình đợt đồ án (6 giai đoạn) =====
  const [batchProgress, setBatchProgress] = useState<BatchProgressData | null>(null);
  const [batchProgressLoading, setBatchProgressLoading] = useState<boolean>(true);

  const fetchBatchProgress = async (background = false) => {
    try {
      if (!background) setBatchProgressLoading(true);
      const data = await apiService.getBatchProgress(selectedBatchId);
      setBatchProgress(data);
    } catch (err) {
      console.error('Failed to load batch progress:', err);
      if (!background) setBatchProgress(null);
    } finally {
      if (!background) setBatchProgressLoading(false);
    }
  };

  React.useEffect(() => {
    setBatchProgress(null);
    fetchBatchProgress(false);
    const timer = window.setInterval(() => fetchBatchProgress(true), 90000);
    return () => window.clearInterval(timer);
  }, [selectedBatchId]);

  const handleOpenNewsItem = (articleId: string) => {
    const article = UTC_NEWS_DATA.find((item) => item.id === articleId) || null;
    setSelectedNewsArticle(article);
    setNewsModalOpen(true);
  };

  const handleOpenNewsPortal = (category: 'all' | 'school' | 'training' | 'recruitment' = 'all') => {
    setSelectedNewsArticle(null);
    setNewsPortalCategory(category);
    setNewsModalOpen(true);
  };

  // Auto-expand sidebar when resizing from mobile back to desktop
  React.useEffect(() => {
    let prevWidth = typeof window !== 'undefined' ? window.innerWidth : 1024;
    const handleResize = () => {
      const currentWidth = window.innerWidth;
      if (prevWidth <= 768 && currentWidth > 768) {
        setSidebarOpen(true);
      }
      prevWidth = currentWidth;
    };
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  const handleNavClick = (tabKey: string) => {
    if (onTabChange) {
      onTabChange(tabKey);
    }
    // Automatically close sidebar drawer on mobile after clicking an item
    if (typeof window !== 'undefined' && window.innerWidth <= 768) {
      setSidebarOpen(false);
    }
  };

  // Format dynamic greeting based on current hour
  const getGreeting = () => {
    const hour = new Date().getHours();
    if (i18n.language.startsWith('en')) {
      if (hour < 12) return 'Good morning,';
      if (hour < 18) return 'Good afternoon,';
      return 'Good evening,';
    }
    if (hour < 12) return 'Chào buổi sáng,';
    if (hour < 18) return 'Chào buổi trưa,';
    return 'Chào buổi tối,';
  };

  // Get current date string formatted in Vietnamese / English
  const getCurrentDateString = () => {
    const now = new Date();
    if (i18n.language.startsWith('en')) {
      return now.toLocaleDateString('en-US', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });
    }
    const days = ['Chủ Nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy'];
    const dayName = days[now.getDay()];
    const date = now.getDate().toString().padStart(2, '0');
    const month = (now.getMonth() + 1).toString().padStart(2, '0');
    const year = now.getFullYear();
    return `${dayName}, ngày ${date}/${month}/${year}`;
  };

  const toggleLanguage = () => {
    const nextLng = isEn ? 'vi' : 'en';
    if (typeof window !== 'undefined') {
      window.localStorage.setItem('i18nextLng', nextLng);
    }
    i18n.changeLanguage(nextLng);
  };

  const getUserDisplayName = () => {
    if (!user) return 'Người dùng UTC';
    if ('user' in user && user.user) {
      // Tài khoản UTC lưu theo chuẩn Django: last_name là họ + tên đệm,
      // first_name là tên gọi (có thể gồm nhiều từ). Luôn ghép theo thứ tự
      // tên Việt Nam cho mọi vai trò, ví dụ "Đinh" + "Công Tùng".
      const firstName = (user.user.first_name || '').trim();
      const lastName = (user.user.last_name || '').trim();
      const vietnameseFullName = `${lastName} ${firstName}`.trim();
      if (vietnameseFullName) return vietnameseFullName;
      return formatFullName(user.user);
    }
    return formatFullName(user as any, null, 'Người dùng UTC');
  };

  const getUserRoleLabel = () => {
    if (portalRole) {
      return t(`roles.${portalRole}`, portalRole);
    }
    if (!user) return 'UTC Member';
    if ('user' in user && user.user) {
      const type = user.user.user_type;
      return t(`roles.${type}`, type);
    }
    return 'Thành Viên UTC';
  };

  const getUserType = (): UserType => {
    if (portalRole) return portalRole;
    if (!user) return 'student';
    if ('user' in user && user.user) {
      return user.user.user_type;
    }
    return 'student';
  };
  const userType = getUserType();

  // For Student: Determine the single current active stage to display on the sidebar
  // Cho phép sinh viên mở các giai đoạn tương ứng với tiến độ thực tế của đề tài cá nhân (ví dụ đã được duyệt đề cương -> mở GĐ 4)
  const studentProject = (user as any)?.graduation_project;
  const assignedSupervisor = studentProject?.supervisor;
  const supervisorName = studentProject?.supervisor_name || assignedSupervisor?.full_name || '';
  const supervisorAcademicTitle = studentProject?.supervisor_academic_title || assignedSupervisor?.academic_title || '';
  const supervisorEmail = studentProject?.supervisor_email || assignedSupervisor?.email || '';
  const formatSupervisorDisplayName = (academicTitle: string, fullName: string) => {
    const cleanName = String(fullName || '')
      .replace(/^(GS\.?|PGS\.?\s*TS\.?|PGS\.?|TS\.?|ThS\.?|THS\.?|Tiến\s+sĩ|Thạc\s+sĩ)\s*/i, '')
      .trim();
    const rawTitle = String(academicTitle || '').trim();
    const normalizedTitle = rawTitle && /^[A-Za-z.]+$/.test(rawTitle)
      ? `${rawTitle.replace(/\.+$/, '')}.`
      : rawTitle;
    return [normalizedTitle, cleanName].filter(Boolean).join(' ');
  };
  const supervisorDisplayName = formatSupervisorDisplayName(supervisorAcademicTitle, supervisorName);
  // NGUỒN SỰ THẬT DUY NHẤT cho Sinh viên: `workflow` do backend tính
  // (app/workflow_stages.py). Sidebar, thanh tiến trình và nội dung trang đều đọc
  // cùng một object này nên không thể lệch nhau. Fallback chỉ dùng khi đang tải.
  const studentWorkflow: ProjectWorkflow | null =
    getProjectWorkflow(batchProgress?.workflow) ||
    getProjectWorkflow(batchProgress?.my_project) ||
    getProjectWorkflow(studentProject) ||
    getProjectWorkflow((user as any)?.workflow);
  const effectiveStageNumber = studentWorkflow
    ? studentWorkflow.current_stage_number
    : currentStageNumber || getProjectStageNumber(studentProject);
  const supervisorHighestStage = userType === 'supervisor' ? getHighestStudentStage(stageCounts) : 0;
  const rawSupervisorBatchStage = batchProgress?.current_stage_number || 1;
  // GVHD: đồng bộ thanh tiến trình & sidebar theo max(giai đoạn chung của Đợt, giai đoạn cao nhất SV hướng dẫn đã mở khóa).
  const synchronizedStageNumber = userType === 'supervisor'
    ? Math.min(6, Math.max(rawSupervisorBatchStage, supervisorHighestStage))
    : effectiveStageNumber;

  const synchronizedProgress = React.useMemo<BatchProgressData | null>(() => {
    if (!batchProgress || !['student', 'supervisor'].includes(userType)) return batchProgress;
    const useWorkflow = userType === 'student' ? studentWorkflow : null;

    const stages = (batchProgress.stages ?? []).map((stage) => {
      const studentStage = GRADUATION_STAGES.find((item) => item.number === stage.number);
      const relabeled = {
        ...stage,
        label: studentStage?.label || stage.label,
        short_label: studentStage?.shortLabel || stage.short_label,
        icon: studentStage?.icon || stage.icon,
        description: studentStage?.description || stage.description,
      };
      if (useWorkflow) {
        const wf = useWorkflow.stages.find((item) => item.number === stage.number);
        const status = wf ? workflowStageToBarStatus(wf.status) : relabeled.status;
        return {
          ...relabeled,
          status,
          percent: status === 'done' ? 100 : status === 'active' ? stage.percent : 0,
          action_hint: wf?.reason || relabeled.action_hint,
        };
      }
      if (userType === 'student') {
        // Chưa có workflow (đang tải): suy ra từ số giai đoạn fallback.
        const status = stage.number < synchronizedStageNumber
          ? 'done' as const
          : stage.number === synchronizedStageNumber
          ? 'active' as const
          : 'locked' as const;
        return { ...relabeled, status, percent: status === 'done' ? 100 : status === 'active' ? stage.percent : 0 };
      }
      if (userType === 'supervisor' && synchronizedStageNumber > rawSupervisorBatchStage) {
        const svCount = stageCounts?.[stage.number] ?? 0;
        const status = stage.number < synchronizedStageNumber
          ? 'done' as const
          : stage.number === synchronizedStageNumber
          ? 'active' as const
          : relabeled.status;
        return {
          ...relabeled,
          status,
          percent: status === 'done' ? 100 : status === 'active' ? Math.max(stage.percent || 0, 25) : 0,
          stats: svCount > 0 ? { ...(relabeled.stats || {}), 'SV hướng dẫn ở GĐ này': svCount } : relabeled.stats,
        };
      }
      return relabeled;
    });
    const currentStage = stages.find((stage) => stage.number === synchronizedStageNumber);
    const syncedOverallPercent = useWorkflow
      ? useWorkflow.overall_percent
      : userType === 'supervisor' && synchronizedStageNumber > rawSupervisorBatchStage
      ? Math.max(batchProgress.overall_percent || 0, Math.round(((synchronizedStageNumber - 1) / 6) * 100))
      : batchProgress.overall_percent;

    return {
      ...batchProgress,
      current_stage_number: synchronizedStageNumber,
      current_stage: currentStage,
      overall_percent: syncedOverallPercent,
      stages,
      next_actions:
        userType === 'student' && currentStage
          ? [studentWorkflow?.current_step_label || studentWorkflow?.blocked_reason || currentStage.description]
          : userType === 'supervisor' && synchronizedStageNumber > rawSupervisorBatchStage && currentStage
          ? [`Đợt chung đang ở GĐ ${rawSupervisorBatchStage}/6 · Đã có sinh viên hướng dẫn mở khóa tới ${currentStage.label}`]
          : batchProgress.next_actions,
    };
  }, [batchProgress, synchronizedStageNumber, rawSupervisorBatchStage, stageCounts, userType, studentWorkflow]);

  const handleNotificationNavigate = (url: string) => {
    const [path, queryString] = url.split('?');
    const searchParams = new URLSearchParams(queryString || '');
    const tab = searchParams.get('tab');
    const subtab = searchParams.get('subtab');

    if (onTabChange) {
      if (subtab) {
        onTabChange(subtab);
      } else if (tab) {
        onTabChange(tab === 'utc_graduation' ? 'project' : tab);
      }
    }

    if (queryString) {
      navigate(`${path}?${queryString}`);
    } else {
      navigate(path);
    }

    if (subtab) {
      window.dispatchEvent(new CustomEvent('app:switch-subtab', { detail: { subtab } }));
    }

    if (typeof window !== 'undefined' && window.innerWidth <= 768) {
      setSidebarOpen(false);
    }
  };

  return (
    <BatchProgressProvider
      progress={synchronizedProgress}
      loading={batchProgressLoading}
      refresh={fetchBatchProgress}
    >
      <div className={`utc-dashboard-wrapper ${sidebarOpen ? 'sidebar-expanded' : 'sidebar-collapsed'}`}>
      {/* Mobile Backdrop Overlay */}
      {sidebarOpen && (
        <div
          className="utc-sidebar-backdrop"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* 1. Left Sidebar Navigation */}
      <aside className="utc-sidebar">
        <div className="utc-sidebar-logo">
          <span className="utc-seal">
            <img src={utcLogo} alt="UTC Logo" style={{ width: '100%', height: '100%', objectFit: 'contain', borderRadius: '50%' }} />
          </span>
          <div className="utc-logo-text-group">
            <span className="utc-school-title">SMART FYP UTC</span>
            <span className="utc-school-title-sub">
              {userType === 'student'
                ? tr(isEn, 'CỔNG SINH VIÊN', 'STUDENT PORTAL')
                : userType === 'supervisor'
                ? tr(isEn, 'CỔNG GIẢNG VIÊN', 'SUPERVISOR PORTAL')
                : tr(isEn, 'HỘI ĐỒNG ĐÁNH GIÁ', 'EVALUATION COMMITTEE')}
            </span>
          </div>
          <button
            type="button"
            className="utc-sidebar-close-btn"
            onClick={() => setSidebarOpen(false)}
            title={tr(isEn, 'Đóng menu', 'Close menu')}
            aria-label={tr(isEn, 'Đóng menu', 'Close menu')}
          >
            ✕
          </button>
        </div>

        <nav className="utc-sidebar-nav">
          {userType === 'student' ? (
            <>
              {/* 1. TỔNG QUAN HỆ THỐNG */}
              <div className="utc-sidebar-section-title">{tr(isEn, 'TỔNG QUAN HỆ THỐNG', 'SYSTEM OVERVIEW')}</div>
              <div
                className={`utc-nav-item ${activeTab === 'overview' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('overview')}
                onKeyDown={handleKeyActivate(() => handleNavClick('overview'))}
                title={tr(isEn, 'Tổng Quan Dashboard & Tiến Độ Học Vụ', 'Dashboard Overview & Academic Progress')}
              >
                <span className="utc-nav-icon">📊</span>
                <span className="utc-nav-label">{tr(isEn, 'Tổng Quan Dashboard', 'Dashboard Overview')}</span>
              </div>

              {/* 2. QUY TRÌNH ĐỒ ÁN UTC (6 GIAI ĐOẠN) */}
              <div className="utc-sidebar-section-title">
                {tr(isEn, 'QUY TRÌNH ĐỒ ÁN UTC', 'UTC THESIS WORKFLOW')} ({effectiveStageNumber}/6)
              </div>
              {GRADUATION_STAGES.map((st) => {
                const isCurrent = st.number === effectiveStageNumber;
                const stageAccess = getStageAccess(studentWorkflow, st.number, effectiveStageNumber);
                const isAccessible = stageAccess.accessible;
                const isActive =
                  activeTab === st.key ||
                  (st.number === 1 && (activeTab === 'project' || activeTab === 'utc_graduation'));
                const stageLoc = getLocalizedStageText(st.number, st, isEn);

                const handleStageActivate = () => {
                  if (!isAccessible) {
                    notify.warning(stageAccess.reason || `Bạn cần hoàn thành và được Khoa/GVHD duyệt các bước trước để mở ${st.label}!`);
                    return;
                  }
                  handleNavClick(st.key);
                };

                return (
                  <div
                    key={st.key}
                    className={`utc-nav-item ${isActive ? 'active' : ''} ${!isAccessible ? 'locked' : ''}`}
                    role="button"
                    tabIndex={0}
                    aria-disabled={!isAccessible}
                    onClick={handleStageActivate}
                    onKeyDown={handleKeyActivate(handleStageActivate)}
                    title={
                      !isAccessible
                        ? stageAccess.reason || tr(isEn, `Chờ hoàn thành bước trước để mở ${stageLoc.label}`, `Complete previous stage to unlock ${stageLoc.label}`)
                        : `${stageLoc.label} ${isCurrent ? tr(isEn, '- Giai đoạn bạn đang thực hiện', '- Current stage') : ''}`
                    }
                  >
                    <span className="utc-nav-icon">{isAccessible ? st.icon : '🔒'}</span>
                    <span className="utc-nav-label">{stageLoc.sidebarLabel}</span>
                    {isCurrent && (
                      <span
                        className="utc-nav-badge"
                        style={{
                          background: '#0284c7',
                          color: '#ffffff',
                          fontWeight: 800,
                          borderRadius: '12px',
                          padding: '2px 8px',
                          fontSize: '0.7rem',
                        }}
                      >
                        {tr(isEn, `GĐ ${st.number}`, `S${st.number}`)}
                      </span>
                    )}
                  </div>
                );
              })}

              {/* 3. TRAO ĐỔI & THẢO LUẬN */}
              <div className="utc-sidebar-section-title">{tr(isEn, 'TRAO ĐỔI & THẢO LUẬN', 'DISCUSSION & CHAT')}</div>
              <div
                className={`utc-nav-item ${activeTab === 'chat' || activeTab === 'groups' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('chat')}
                onKeyDown={handleKeyActivate(() => handleNavClick('chat'))}
                title={tr(isEn, 'Nhóm Đồ Án & Kênh Chat Trực Tiếp GVHD', 'Project Group & Direct Supervisor Chat')}
              >
                <span className="utc-nav-icon">💬</span>
                <span className="utc-nav-label">{tr(isEn, 'Nhóm Đồ Án & Chat GVHD', 'Project Group & Supervisor Chat')}</span>
              </div>

              {/* 4. TÀI NGUYÊN & TIỆN ÍCH */}
              <div className="utc-sidebar-section-title">{tr(isEn, 'TÀI NGUYÊN & TIỆN ÍCH', 'RESOURCES & UTILITIES')}</div>
              <div
                className={`utc-nav-item ${activeTab === 'templates' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('templates')}
                onKeyDown={handleKeyActivate(() => handleNavClick('templates'))}
                title={tr(isEn, 'Kho Biểu Mẫu Chuẩn & Quy Định ĐATN UTC', 'UTC Official Templates & Thesis Guidelines')}
              >
                <span className="utc-nav-icon">📑</span>
                <span className="utc-nav-label">{tr(isEn, 'Biểu Mẫu Chuẩn UTC', 'UTC Official Templates')}</span>
              </div>

            </>
          ) : userType === 'committee_member' ? (
            // Committee member navigation: ONLY defense schedule, students/projects and grading
            <>
              <div className="utc-sidebar-section-title">{tr(isEn, 'HỘI ĐỒNG ĐÁNH GIÁ', 'EVALUATION COMMITTEE')}</div>
              <div
                className={`utc-nav-item ${activeTab === 'utc_live_defense' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('utc_live_defense')}
                onKeyDown={handleKeyActivate(() => handleNavClick('utc_live_defense'))}
                title={tr(isEn, 'Lịch bảo vệ, phòng/ca bảo vệ và chấm điểm trực tiếp', 'Defense schedule, rooms/sessions and live grading')}
              >
                <span className="utc-nav-icon">🏛️</span>
                <span className="utc-nav-label">{tr(isEn, 'Lịch Bảo Vệ', 'Defense Schedule')}</span>
              </div>
              <div
                className={`utc-nav-item ${activeTab === 'groups' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('groups')}
                onKeyDown={handleKeyActivate(() => handleNavClick('groups'))}
                title={tr(isEn, 'Sinh viên và đồ án thuộc Hội đồng của bạn', 'Students and projects assigned to your committee')}
              >
                <span className="utc-nav-icon">👥</span>
                <span className="utc-nav-label">{tr(isEn, 'Sinh Viên & Đồ Án', 'Students & Projects')}</span>
              </div>
              <div
                className={`utc-nav-item ${activeTab === 'evaluations' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('evaluations')}
                onKeyDown={handleKeyActivate(() => handleNavClick('evaluations'))}
                title={tr(isEn, 'Chấm điểm Hội đồng cho sinh viên', 'Committee grading for students')}
              >
                <span className="utc-nav-icon">📝</span>
                <span className="utc-nav-label">{tr(isEn, 'Chấm Điểm', 'Evaluations')}</span>
              </div>
            </>
          ) : (
            // Supervisor navigation (Hiện TẤT CẢ các giai đoạn ở bên cạnh + số sinh viên ở giai đoạn đó)
            <>
              {/* 1. TỔNG QUAN */}
              <div className="utc-sidebar-section-title">{tr(isEn, 'TỔNG QUAN HỆ THỐNG', 'SYSTEM OVERVIEW')}</div>
              <div
                className={`utc-nav-item ${activeTab === 'overview' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('overview')}
                onKeyDown={handleKeyActivate(() => handleNavClick('overview'))}
                title={tr(isEn, 'Trang Chủ & Thống Kê Giảng Viên', 'Supervisor Home & Statistics')}
              >
                <span className="utc-nav-icon">🏠</span>
                <span className="utc-nav-label">{tr(isEn, 'Tổng Quan Dashboard', 'Dashboard Overview')}</span>
              </div>

              {/* 2. QUY TRÌNH HƯỚNG DẪN ĐATN (HIỂN THỊ TẤT CẢ 6 GIAI ĐOẠN + SỐ SINH VIÊN CÒN LẠI) */}
              <div className="utc-sidebar-section-title">{tr(isEn, 'QUY TRÌNH HƯỚNG DẪN ĐATN', 'THESIS SUPERVISION WORKFLOW')}</div>
              {GRADUATION_STAGES.map((st) => {
                const count = stageCounts?.[st.number] ?? 0;
                const currentBatchStage = synchronizedProgress?.current_stage_number ?? 1;
                const highestStudentStage = getHighestStudentStage(stageCounts);
                const effectiveUnlockedStage = Math.max(currentBatchStage, highestStudentStage);
                const isAccessible = st.number <= effectiveUnlockedStage || count > 0;
                const isTabActive =
                  activeTab === `stage_${st.number}` ||
                  activeTab === st.key ||
                  (st.number === 1 && (activeTab === 'students' || activeTab === 'project' || activeTab === 'utc_graduation')) ||
                  (st.number === 2 && activeTab === 'survey') ||
                  (st.number === 3 && activeTab === 'outlines') ||
                  (st.number === 4 && activeTab === 'weekly') ||
                  (st.number === 5 && activeTab === 'supervision') ||
                  (st.number === 6 && activeTab === 'eval');
                const stageLoc = getLocalizedStageText(st.number, st, isEn);

                const handleSupervisorStageActivate = () => {
                  if (!isAccessible) {
                    notify.warning(`Đợt đang ở GĐ ${currentBatchStage}. Hãy hoàn thành giai đoạn trước để mở ${st.sidebarLabel}.`);
                    return;
                  }
                  handleNavClick(`stage_${st.number}`);
                };

                return (
                  <div
                    key={st.number}
                    className={`utc-nav-item ${isTabActive ? 'active' : ''} ${!isAccessible ? 'locked' : ''}`}
                    role="button"
                    tabIndex={0}
                    aria-disabled={!isAccessible}
                    onClick={handleSupervisorStageActivate}
                    onKeyDown={handleKeyActivate(handleSupervisorStageActivate)}
                    title={!isAccessible
                      ? tr(isEn, `Chưa mở: đợt hiện đang ở GĐ ${currentBatchStage}`, `Locked: batch is currently at Stage ${currentBatchStage}`)
                      : tr(isEn, `${stageLoc.sidebarLabel} - Hiện có ${count} sinh viên đang ở giai đoạn này`, `${stageLoc.sidebarLabel} - ${count} student(s) in this stage`)}
                  >
                    <span className="utc-nav-icon">{isAccessible ? st.icon : '🔒'}</span>
                    <span className="utc-nav-label">{stageLoc.sidebarLabel}</span>
                    <span
                      className="utc-nav-badge"
                      style={{
                        background: count > 0 ? '#0284c7' : 'rgba(255, 255, 255, 0.12)',
                        color: count > 0 ? '#ffffff' : '#94a3b8',
                        fontWeight: 700,
                        borderRadius: '12px',
                        padding: '2px 8px',
                        fontSize: '0.72rem',
                        boxShadow: count > 0 ? '0 0 8px rgba(2, 132, 199, 0.35)' : 'none',
                      }}
                    >
                      {count} {tr(isEn, 'SV', 'ST')}
                    </span>
                  </div>
                );
              })}

              {/* 3. ĐÁNH GIÁ & BẢO LƯU */}
              <div className="utc-sidebar-section-title">{tr(isEn, 'ĐÁNH GIÁ & BẢO LƯU', 'REVIEW & DEFERRALS')}</div>
              <div
                className={`utc-nav-item ${activeTab === 'reviewer_schedule' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('reviewer_schedule')}
                onKeyDown={handleKeyActivate(() => handleNavClick('reviewer_schedule'))}
                title={tr(isEn, 'Lịch phản biện được Khoa phân công', 'Assigned peer-review schedule')}
              >
                <span className="utc-nav-icon">🗓️</span>
                <span className="utc-nav-label">{tr(isEn, 'Lịch Phản Biện', 'Review Schedule')}</span>
              </div>
              <div
                className={`utc-nav-item ${activeTab === 'reviewer' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('reviewer')}
                onKeyDown={handleKeyActivate(() => handleNavClick('reviewer'))}
                title={tr(isEn, 'Đồ Án Phản Biện Độc Lập', 'Independent Peer Review Projects')}
              >
                <span className="utc-nav-icon">🔍</span>
                <span className="utc-nav-label">{tr(isEn, 'Đồ Án Phản Biện', 'Reviewed Projects')}</span>
              </div>
              <div
                className={`utc-nav-item ${activeTab === 'deferrals' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('deferrals')}
                onKeyDown={handleKeyActivate(() => handleNavClick('deferrals'))}
                title={tr(isEn, 'Đơn Xin Hoãn / Bảo Lưu Đồ Án Tốt Nghiệp', 'Thesis Deferral Requests')}
              >
                <span className="utc-nav-icon">📋</span>
                <span className="utc-nav-label">{tr(isEn, 'Đơn Xin Bảo Lưu', 'Deferral Requests')}</span>
              </div>

              {/* 4. TRAO ĐỔI & TIỆN ÍCH */}
              <div className="utc-sidebar-section-title">{tr(isEn, 'TRAO ĐỔI & TIỆN ÍCH', 'CHAT & UTILITIES')}</div>
              <div
                className={`utc-nav-item ${activeTab === 'chat' || activeTab === 'groups' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('chat')}
                onKeyDown={handleKeyActivate(() => handleNavClick('chat'))}
                title={tr(isEn, 'Nhóm Đồ Án & Kênh Chat Trực Tiếp Sinh Viên', 'Project Groups & Student Direct Chat')}
              >
                <span className="utc-nav-icon">💬</span>
                <span className="utc-nav-label">{tr(isEn, 'Nhóm Đồ Án & Chat', 'Project Groups & Chat')}</span>
              </div>
              <div
                className={`utc-nav-item ${activeTab === 'templates' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('templates')}
                onKeyDown={handleKeyActivate(() => handleNavClick('templates'))}
                title={tr(isEn, 'Kho Biểu Mẫu Chuẩn & Quy Định ĐATN UTC', 'UTC Official Templates & Thesis Guidelines')}
              >
                <span className="utc-nav-icon">📑</span>
                <span className="utc-nav-label">{tr(isEn, 'Biểu Mẫu Chuẩn UTC', 'UTC Official Templates')}</span>
              </div>
              <div
                className={`utc-nav-item ${activeTab === 'audit' ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => handleNavClick('audit')}
                onKeyDown={handleKeyActivate(() => handleNavClick('audit'))}
                title={tr(isEn, 'Nhật Ký Hoạt Động & Thống Kê', 'Activity Audit Logs & Statistics')}
              >
                <span className="utc-nav-icon">📈</span>
                <span className="utc-nav-label">{tr(isEn, 'Nhật Ký Hệ Thống', 'System Audit Logs')}</span>
              </div>
            </>
          )}
        </nav>

        <div className="utc-sidebar-footer">
          <div className="utc-system-version">Smart FYP UTC v2.5</div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="utc-main-container">
        {/* 2. Top Header Bar */}
        <header className="utc-topbar">
          <div className="utc-topbar-left">
            <button
              className="utc-toggle-sidebar-btn"
              onClick={() => setSidebarOpen(!sidebarOpen)}
              title="Sidebar"
            >
              ☰
            </button>
            <GlobalSearchBar
              className="utc-header-global-search"
              placeholder={tr(
                isEn,
                'Tìm kiếm đề tài, sinh viên, GV, biểu mẫu... (Ctrl+K)',
                'Search projects, students, supervisors, templates... (Ctrl+K)'
              )}
            />
          </div>

          <div className="utc-topbar-right">
            <button
              className="utc-top-btn"
              onClick={toggleLanguage}
              title={tr(isEn, 'Chuyển sang Tiếng Anh (EN)', 'Switch to Vietnamese (VI)')}
            >
              {!isEn ? '🇻🇳 VI' : '🇬🇧 EN'}
            </button>

            <button
              className="utc-top-btn"
              onClick={toggleTheme}
              title={isDark ? tr(isEn, 'Chuyển sang chế độ sáng', 'Switch to light mode') : tr(isEn, 'Chuyển sang chế độ tối', 'Switch to dark mode')}
              aria-label={isDark ? tr(isEn, 'Chuyển sang chế độ sáng', 'Switch to light mode') : tr(isEn, 'Chuyển sang chế độ tối', 'Switch to dark mode')}
              aria-pressed={isDark}
            >
              {isDark ? '☀️' : '🌙'}
            </button>

            <NotificationDropdown onNavigate={handleNotificationNavigate} />

            <div className="utc-user-profile-menu" ref={userMenuRef}>
              <div
                className="utc-user-pill"
                role="button"
                tabIndex={0}
                aria-expanded={userDropdownOpen}
                aria-haspopup="menu"
                onClick={() => setUserDropdownOpen(!userDropdownOpen)}
                onKeyDown={handleKeyActivate(() => setUserDropdownOpen(!userDropdownOpen))}
              >
                <div className="utc-user-avatar">
                  {getUserDisplayName().charAt(0).toUpperCase()}
                </div>
                <div className="utc-user-name-group">
                  <span className="utc-display-name">{getUserDisplayName()}</span>
                  <span className="utc-role-tag">{getUserRoleLabel()}</span>
                </div>
                <span className="dropdown-arrow">▾</span>
              </div>

              {userDropdownOpen && (
                <div className="utc-user-dropdown" role="menu">
                  <div className="dropdown-header">
                    <strong>{getUserDisplayName()}</strong>
                    <div className="role-sub">{getUserRoleLabel()}</div>
                  </div>
                  <div
                    className="dropdown-item"
                    role="menuitem"
                    tabIndex={0}
                    onClick={() => { toggleLanguage(); setUserDropdownOpen(false); }}
                    onKeyDown={handleKeyActivate(() => { toggleLanguage(); setUserDropdownOpen(false); })}
                  >
                    {!isEn ? '🇻🇳 Tiếng Việt → English' : '🇬🇧 English → Tiếng Việt'}
                  </div>
                  <div
                    className="dropdown-item"
                    role="menuitem"
                    tabIndex={0}
                    onClick={() => { setShowChangePassword(true); setUserDropdownOpen(false); }}
                    onKeyDown={handleKeyActivate(() => { setShowChangePassword(true); setUserDropdownOpen(false); })}
                  >
                    🔐 {t('nav.changePassword', 'Đổi mật khẩu')}
                  </div>
                  <div
                    className="dropdown-item logout"
                    role="menuitem"
                    tabIndex={0}
                    onClick={() => { onLogout(); setUserDropdownOpen(false); }}
                    onKeyDown={handleKeyActivate(() => { onLogout(); setUserDropdownOpen(false); })}
                  >
                    🚪 {t('nav.logout', 'Đăng xuất')}
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* 2.1 Thanh tiến trình đợt đồ án (theo dõi giai đoạn) */}
        {userType !== 'committee_member' && (
          <BatchProgressBar
            data={synchronizedProgress}
            loading={batchProgressLoading}
            variant="portal"
            onRefresh={fetchBatchProgress}
            onStageClick={(stage) => {
              const st = GRADUATION_STAGES.find((item) => item.number === stage.number);
              if (!st) return;
              if (userType === 'student') {
                const access = getStageAccess(studentWorkflow, st.number, effectiveStageNumber);
                if (!access.accessible) {
                  notify.warning(access.reason || `Bạn cần hoàn thành và được Khoa/GVHD duyệt các bước trước để mở ${st.label}!`);
                  return;
                }
                handleNavClick(st.key);
                return;
              }
              if (userType === 'supervisor') {
                const count = stageCounts?.[st.number] ?? 0;
                const isAccessible = st.number <= synchronizedStageNumber || count > 0;
                if (!isAccessible) {
                  notify.warning(`Đợt đang ở GĐ ${rawSupervisorBatchStage}. Hãy hoàn thành giai đoạn trước để mở ${st.sidebarLabel}.`);
                  return;
                }
                handleNavClick(`stage_${st.number}`);
              }
            }}
            title="Tiến Trình Đợt Đồ Án"
          />
        )}

        {/* 3. Hero Banner, Quick Actions & News ONLY rendered on Overview Tab */}
        {(activeTab === 'overview' || activeTab === 'dashboard') && (
          <>
            <section className="utc-hero-banner">
              <div className="utc-hero-text-block">
                <span className="utc-greeting-time">{getGreeting()}</span>
                <h1 className="utc-hero-user-name">{getUserDisplayName()}</h1>
                <div className="utc-hero-date">
                  📅 {getCurrentDateString()}
                </div>
              </div>
              <div className="utc-hero-badge">
                <img src={utcLogo} alt="UTC Logo" style={{ width: '75%', height: '75%', objectFit: 'contain' }} />
              </div>
            </section>

            {userType === 'student' && (
              <section className={`utc-supervisor-summary ${supervisorDisplayName ? 'is-assigned' : 'is-unassigned'}`}>
                <div className="utc-supervisor-summary-icon" aria-hidden="true">
                  {supervisorDisplayName ? '👨‍🏫' : '⏳'}
                </div>
                <div className="utc-supervisor-summary-content">
                  <span className="utc-supervisor-summary-label">
                    {tr(isEn, 'GIẢNG VIÊN HƯỚNG DẪN CỦA BẠN', 'YOUR ACADEMIC SUPERVISOR')}
                  </span>
                  <h3>{supervisorDisplayName || tr(isEn, 'Chưa được phân giảng viên hướng dẫn', 'Supervisor not assigned yet')}</h3>
                  <p>
                    {supervisorDisplayName
                      ? supervisorEmail || tr(isEn, 'Giảng viên đã được Khoa phân công hướng dẫn đồ án của bạn.', 'Faculty has assigned this supervisor to guide your thesis.')
                      : tr(isEn, 'Khoa đang thực hiện phân công. Thông tin giảng viên sẽ xuất hiện tại đây sau khi hoàn tất.', 'Faculty is currently allocating supervisors. Details will appear here once finalized.')}
                  </p>
                </div>
                <span className="utc-supervisor-summary-status">
                  {supervisorDisplayName ? tr(isEn, '✓ Đã phân công', '✓ Assigned') : tr(isEn, 'Đang chờ phân công', 'Pending Allocation')}
                </span>
              </section>
            )}

            {userType !== 'committee_member' && (
              <>
                <section className="utc-quick-actions-grid">
                  {userType === 'student' ? (
                    <>
                      <div
                        className="utc-quick-card action-blue"
                        role="button"
                        tabIndex={0}
                        onClick={() => handleNavClick('project')}
                        onKeyDown={handleKeyActivate(() => handleNavClick('project'))}
                      >
                        <div className="qc-icon icon-bg-blue">📘</div>
                        <div className="qc-text">
                          <span className="qc-tag">{tr(isEn, 'HỌC TẬP', 'ACADEMIC')}</span>
                          <h4 className="qc-title">{tr(isEn, 'Đăng ký & Thông tin đồ án', 'Project Registration')}</h4>
                        </div>
                      </div>

                      <div
                        className="utc-quick-card action-amber"
                        role="button"
                        tabIndex={0}
                        onClick={() => handleNavClick('templates')}
                        onKeyDown={handleKeyActivate(() => handleNavClick('templates'))}
                      >
                        <div className="qc-icon icon-bg-amber">📅</div>
                        <div className="qc-text">
                          <span className="qc-tag">{tr(isEn, 'BIỂU MẪU', 'TEMPLATES')}</span>
                          <h4 className="qc-title">{tr(isEn, 'Biểu mẫu & Lịch trình', 'Timeline & Templates')}</h4>
                        </div>
                      </div>

                      <div
                        className="utc-quick-card action-green"
                        role="button"
                        tabIndex={0}
                        onClick={() => handleNavClick('outline')}
                        onKeyDown={handleKeyActivate(() => handleNavClick('outline'))}
                      >
                        <div className="qc-icon icon-bg-green">📑</div>
                        <div className="qc-text">
                          <span className="qc-tag">{tr(isEn, 'ĐỀ CƯƠNG', 'OUTLINE')}</span>
                          <h4 className="qc-title">{tr(isEn, 'Nộp & Xem đề cương', 'Submit Outline')}</h4>
                        </div>
                      </div>

                      <div
                        className="utc-quick-card action-red"
                        role="button"
                        tabIndex={0}
                        onClick={() => handleNavClick('grade')}
                        onKeyDown={handleKeyActivate(() => handleNavClick('grade'))}
                      >
                        <div className="qc-icon icon-bg-red">📊</div>
                        <div className="qc-text">
                          <span className="qc-tag">{tr(isEn, 'ĐIỂM SỐ', 'GRADES')}</span>
                          <h4 className="qc-title">{tr(isEn, 'Kết quả & Phúc khảo', 'Grades & Appeals')}</h4>
                        </div>
                      </div>
                    </>
                  ) : (
                    <>
                      <div
                        className="utc-quick-card action-blue"
                        role="button"
                        tabIndex={0}
                        onClick={() => handleNavClick('students')}
                        onKeyDown={handleKeyActivate(() => handleNavClick('students'))}
                      >
                        <div className="qc-icon icon-bg-blue">🎓</div>
                        <div className="qc-text">
                          <span className="qc-tag">{tr(isEn, 'HƯỚNG DẪN', 'SUPERVISION')}</span>
                          <h4 className="qc-title">{tr(isEn, 'Sinh viên hướng dẫn', 'Supervised Students')}</h4>
                        </div>
                      </div>

                      <div
                        className="utc-quick-card action-amber"
                        role="button"
                        tabIndex={0}
                        onClick={() => handleNavClick('reviewer_schedule')}
                        onKeyDown={handleKeyActivate(() => handleNavClick('reviewer_schedule'))}
                      >
                        <div className="qc-icon icon-bg-amber">📅</div>
                        <div className="qc-text">
                          <span className="qc-tag">{tr(isEn, 'PHẢN BIỆN', 'REVIEWER')}</span>
                          <h4 className="qc-title">{tr(isEn, 'Lịch chấm phản biện', 'Reviewer Schedule')}</h4>
                        </div>
                      </div>

                      <div
                        className="utc-quick-card action-green"
                        role="button"
                        tabIndex={0}
                        onClick={() => handleNavClick('documents')}
                        onKeyDown={handleKeyActivate(() => handleNavClick('documents'))}
                      >
                        <div className="qc-icon icon-bg-green">📑</div>
                        <div className="qc-text">
                          <span className="qc-tag">{tr(isEn, 'TÀI LIỆU', 'DOCUMENTS')}</span>
                          <h4 className="qc-title">{tr(isEn, 'Duyệt báo cáo & Đề cương', 'Review Submissions')}</h4>
                        </div>
                      </div>

                      <div
                        className="utc-quick-card action-red"
                        role="button"
                        tabIndex={0}
                        onClick={() => handleNavClick('eval')}
                        onKeyDown={handleKeyActivate(() => handleNavClick('eval'))}
                      >
                        <div className="qc-icon icon-bg-red">📊</div>
                        <div className="qc-text">
                          <span className="qc-tag">{tr(isEn, 'ĐÁNH GIÁ', 'EVALUATIONS')}</span>
                          <h4 className="qc-title">{tr(isEn, 'Chấm điểm & Đánh giá', 'Scores & Evaluations')}</h4>
                        </div>
                      </div>
                    </>
                  )}
                </section>

                <section className="utc-news-grid">
                  <div className="utc-news-card">
                    <div className="utc-news-header">
                      <h3 className="utc-news-title blue-border">
                        {tr(isEn, '| TIN NHÀ TRƯỜNG', '| UNIVERSITY NEWS')}
                      </h3>
                      <button
                        type="button"
                        onClick={() => handleOpenNewsPortal('school')}
                        className="utc-news-link"
                        style={{ border: 'none', cursor: 'pointer' }}
                        title={tr(isEn, 'Xem toàn bộ thông báo nhà trường', 'View all university news')}
                      >
                        {tr(isEn, 'Xem tất cả', 'View all')}
                      </button>
                    </div>
                    <ul className="utc-news-list">
                      <li>
                        <span className="pin-icon">📌</span>
                        <div className="news-content">
                          <a
                            href="#news-policy"
                            onClick={(e) => {
                              e.preventDefault();
                              handleOpenNewsItem('news-policy-2026');
                            }}
                            title="Nhấp để xem chi tiết thông báo"
                          >
                            Thực hiện chế độ chính sách sinh viên học kỳ I năm học 2026 - 2027
                          </a>
                          <span className="news-date">📅 11/08/2026</span>
                        </div>
                      </li>
                      <li>
                        <span className="pin-icon">📌</span>
                        <div className="news-content">
                          <a
                            href="#news-hoangphat"
                            onClick={(e) => {
                              e.preventDefault();
                              handleOpenNewsItem('news-hoangphat-recruit');
                            }}
                            title="Nhấp để xem chi tiết thông báo tuyển dụng"
                          >
                            Công ty TNHH Tư vấn & Công nghệ Xây dựng Hoàng Phát tuyển dụng sinh viên UTC
                          </a>
                          <span className="news-date">📅 22/07/2026</span>
                        </div>
                      </li>
                      <li>
                        <span className="pin-icon">📌</span>
                        <div className="news-content">
                          <a
                            href="#news-vatm"
                            onClick={(e) => {
                              e.preventDefault();
                              handleOpenNewsItem('news-vatm-recruit');
                            }}
                            title="Nhấp để xem chi tiết thông báo tuyển dụng VATM"
                          >
                            Tổng công ty Quản lý bay Việt Nam thông báo tuyển dụng lao động năm 2026
                          </a>
                          <span className="news-date">📅 16/07/2026</span>
                        </div>
                      </li>
                    </ul>
                  </div>

                  <div className="utc-news-card">
                    <div className="utc-news-header">
                      <h3 className="utc-news-title blue-border">
                        {tr(isEn, '| TIN ĐÀO TẠO & ĐỒ ÁN TỐT NGHIỆP', '| ACADEMIC & THESIS ANNOUNCEMENTS')}
                      </h3>
                      <button
                        type="button"
                        onClick={() => handleOpenNewsPortal('training')}
                        className="utc-news-link"
                        style={{ border: 'none', cursor: 'pointer' }}
                        title={tr(isEn, 'Xem toàn bộ thông báo đào tạo và đồ án', 'View all academic & thesis announcements')}
                      >
                        {tr(isEn, 'Xem tất cả', 'View all')}
                      </button>
                    </div>
                    <ul className="utc-news-list">
                      <li>
                        <span className="pin-icon">📌</span>
                        <div className="news-content">
                          <a
                            href="#train-ielts"
                            onClick={(e) => {
                              e.preventDefault();
                              handleOpenNewsItem('train-ielts-k61');
                            }}
                            title="Nhấp để xem chi tiết chuẩn đầu ra ngoại ngữ"
                          >
                            THÔNG BÁO VỀ VIỆC SỬ DỤNG CHỨNG CHỈ IELTS / CHUẨN ĐẦU RA TRONG QUÁ TRÌNH ĐÀO TẠO ĐỒ ÁN K61
                          </a>
                          <span className="news-date">📅 14/08/2026</span>
                        </div>
                      </li>
                      <li>
                        <span className="pin-icon">📌</span>
                        <div className="news-content">
                          <a
                            href="#train-timeline"
                            onClick={(e) => {
                              e.preventDefault();
                              handleOpenNewsItem('train-timeline-k62');
                            }}
                            title="Nhấp để xem lịch duyệt đề cương"
                          >
                            Thông báo lịch đăng ký bổ sung, duyệt đề cương Đồ án Tốt nghiệp đợt 1 năm học 2026 - 2027
                          </a>
                          <span className="news-date">📅 10/08/2026</span>
                        </div>
                      </li>
                      <li>
                        <span className="pin-icon">📌</span>
                        <div className="news-content">
                          <a
                            href="#train-midterm"
                            onClick={(e) => {
                              e.preventDefault();
                              handleOpenNewsItem('train-midterm-eval');
                            }}
                            title="Nhấp để xem lịch báo cáo giữa kỳ"
                          >
                            Lịch báo cáo Đánh giá Giữa kỳ Đồ án Tốt nghiệp các Khoa CNTT, Điện tử, Cầu đường (10/08 - 23/08)
                          </a>
                          <span className="news-date">📅 06/08/2026</span>
                        </div>
                      </li>
                    </ul>
                  </div>
                </section>
              </>
            )}
          </>
        )}

        {/* 6. Children Inner Content (Dynamic Dashboard Tabs) */}
        <main className="utc-dashboard-body-content" ref={pageRef}>
          {children}
        </main>
      </div>

      {/* Change Password Modal */}
      {showChangePassword && (
        <ChangePasswordModal isOpen={showChangePassword} onClose={() => setShowChangePassword(false)} />
      )}

      {/* UTC Official News & Bulletin Modal */}
      <UTCNewsModal
        isOpen={newsModalOpen}
        onClose={() => setNewsModalOpen(false)}
        newsItem={selectedNewsArticle}
        initialCategory={newsPortalCategory}
        onSelectNews={(item) => setSelectedNewsArticle(item)}
      />
      </div>
    </BatchProgressProvider>
  );
};

export default UTCAppLayout;

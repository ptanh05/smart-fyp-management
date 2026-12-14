import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { BatchProgressProvider } from '../../contexts/BatchProgressContext';
import { UTCSupervisorGraduationView } from '../UTCSupervisorGraduationView';
import { apiClient, apiService } from '../../services/api';

vi.mock('../DocumentViewerModal', () => ({
  default: ({ isOpen, title, documentUrl }: any) =>
    isOpen ? (
      <div data-testid="mock-doc-viewer">
        <span>{title}</span>
        <span>{documentUrl}</span>
      </div>
    ) : null,
}));

const sampleBatch = {
  id: 1,
  batch_code: 'HK1-2026',
  batch_name: 'Đợt 1 HK1 2026-2027',
  program_type: 'BACHELOR',
  current_stage: 'PHASE_5_IN_PROGRESS',
  is_active: true,
  is_closed: false,
};

const sampleProjects = [
  {
    id: 101,
    batch: 1,
    student_name: 'Hà Lê Thị',
    student_reg_no: '221230800',
    student_class: 'CNTT1-K63',
    topic_category_name: 'Hệ thống thông tin',
    topic_title_vi: 'Xây dựng hệ thống quản lý đồ án tốt nghiệp UTC',
    topic_title_en: 'Smart FYP Management System for UTC',
    status: 'IN_PROGRESS',
    workflow_stage_number: 5,
    workflow: { current_stage_number: 5, stages: [] },
    tasks: [],
    meeting_logs: [],
    weekly_reports: [
      {
        id: 501,
        project: 101,
        week_number: 1,
        summary_content: 'Hoàn thành thiết kế CSDL và API đăng nhập JWT',
        planned_tasks: 'Xây dựng giao diện dashboard và kiểm thử tích hợp',
        git_commit_link: 'https://github.com/utc-student/smart-fyp/commits/main',
        attached_file: '/media/weekly_reports/Bao_cao_tuan_1_ban_nhap.pdf',
        supervisor_rating: 'ACCEPTABLE',
        supervisor_rating_display: 'Chấp nhận được',
        supervisor_feedback: 'Tiến độ ổn, cần bổ sung test cho API.',
        submitted_at: '2026-11-20T09:30:00Z',
        reviewed_at: '2026-11-21T10:00:00Z',
      },
      {
        id: 502,
        project: 101,
        week_number: 2,
        summary_content: 'Triển khai khung UI cơ bản',
        planned_tasks: '',
        git_commit_link: '',
        attached_file: null,
        supervisor_rating: 'PENDING',
        supervisor_rating_display: 'Chưa đánh giá',
        supervisor_feedback: '',
        submitted_at: '2026-11-27T08:00:00Z',
        reviewed_at: null,
      },
    ],
  },
];

describe('UTCSupervisorGraduationView weekly reports display', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiService, 'getMyCouncils').mockResolvedValue([]);
    vi.spyOn(apiService, 'getAdminDeferralRequests').mockResolvedValue([]);
    vi.spyOn(apiService, 'downloadFile').mockResolvedValue(undefined);
    vi.spyOn(apiClient, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/supervisor/graduation-projects/')) {
        return { data: sampleProjects } as any;
      }
      return { data: [] } as any;
    });
  });

  it('displays project info and all weekly report fields on cards and inside the review modal', async () => {
    render(
      <BatchProgressProvider progress={null} loading={false}>
        <UTCSupervisorGraduationView
          initialTab="supervision"
          batches={[sampleBatch]}
          selectedBatchId={1}
        />
      </BatchProgressProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Hoàn thành thiết kế CSDL và API đăng nhập JWT')).toBeInTheDocument();
    });

    // Project metadata in weekly reports section
    expect(screen.getAllByText(/Xây dựng hệ thống quản lý đồ án tốt nghiệp UTC/).length).toBeGreaterThan(0);
    expect(screen.getAllByText('CNTT1-K63').length).toBeGreaterThan(0);

    // All 4 fields of Week 1 report on card
    expect(screen.getByText('Xây dựng giao diện dashboard và kiểm thử tích hợp')).toBeInTheDocument();
    const gitLink = screen.getByRole('link', {
      name: /https:\/\/github\.com\/utc-student\/smart-fyp\/commits\/main/,
    });
    expect(gitLink).toHaveAttribute('href', 'https://github.com/utc-student/smart-fyp/commits/main');
    expect(screen.getByText(/Bao_cao_tuan_1_ban_nhap\.pdf/)).toBeInTheDocument();

    // Empty-field placeholders on Week 2 report
    expect(screen.getByText('Chưa cập nhật')).toBeInTheDocument();
    expect(screen.getByText('Chưa đính kèm')).toBeInTheDocument();
    expect(screen.getByText('Không có file đính kèm')).toBeInTheDocument();

    // Download & preview buttons work on card
    fireEvent.click(screen.getByRole('button', { name: /Tải về/ }));
    expect(apiService.downloadFile).toHaveBeenCalledWith(
      '/media/weekly_reports/Bao_cao_tuan_1_ban_nhap.pdf',
      'Bao_cao_tuan_1_ban_nhap.pdf'
    );

    // Open review modal for Week 1
    const reviewButtons = screen.getAllByRole('button', { name: /Đánh giá \/ Sửa nhận xét/ });
    fireEvent.click(reviewButtons[0]);

    const modalHeading = await screen.findByText('Đánh giá Báo cáo Tuần 1');
    const modalContainer = modalHeading.closest('.rounded-2xl') as HTMLElement;
    expect(modalContainer).toBeTruthy();

    // Modal shows student/project context and all submitted fields
    expect(within(modalContainer).getByText('Hà Lê Thị')).toBeInTheDocument();
    expect(within(modalContainer).getByText(/Xây dựng hệ thống quản lý đồ án tốt nghiệp UTC/)).toBeInTheDocument();
    expect(within(modalContainer).getByText('Hoàn thành thiết kế CSDL và API đăng nhập JWT')).toBeInTheDocument();
    expect(within(modalContainer).getByText('Xây dựng giao diện dashboard và kiểm thử tích hợp')).toBeInTheDocument();
    expect(
      within(modalContainer).getByRole('link', {
        name: /https:\/\/github\.com\/utc-student\/smart-fyp\/commits\/main/,
      })
    ).toBeInTheDocument();
    expect(within(modalContainer).getByText(/Bao_cao_tuan_1_ban_nhap\.pdf/)).toBeInTheDocument();

    // Pre-populated rating & feedback match existing review
    const ratingSelect = within(modalContainer).getByRole('combobox') as HTMLSelectElement;
    expect(ratingSelect.value).toBe('ACCEPTABLE');
    expect(within(modalContainer).getByDisplayValue('Tiến độ ổn, cần bổ sung test cho API.')).toBeInTheDocument();

    // Clicking "Xem file" inside modal opens DocumentViewerModal
    fireEvent.click(within(modalContainer).getByRole('button', { name: /Xem file/ }));
    expect(screen.getByTestId('mock-doc-viewer')).toHaveTextContent('Bao_cao_tuan_1_ban_nhap.pdf');
  });
});

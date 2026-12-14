import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';

const apiGetMock = vi.fn();

vi.mock('../../services/api', () => ({
  API_BASE_URL: '/app',
  apiClient: {
    get: (...args: any[]) => apiGetMock(...args),
    post: vi.fn(),
  },
  apiService: {
    signCouncilMinutes: vi.fn(),
    exportCouncilMinutesPdf: vi.fn(),
  },
}));

vi.mock('../../utils/notify', () => ({
  notify: { success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() },
  notifyError: vi.fn(),
  confirmDialog: vi.fn().mockResolvedValue(true),
}));

import { UTCCouncilLiveDefenseView } from '../UTCCouncilLiveDefenseView';

describe('UTCCouncilLiveDefenseView polling behavior', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    apiGetMock.mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('stops 5s auto-sync polling after a 404 (not assigned to a council)', async () => {
    apiGetMock.mockRejectedValue({ response: { status: 404 } });

    render(<UTCCouncilLiveDefenseView batchId={16} />);

    // Wait for initial fetch effect
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(apiGetMock).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Không tìm thấy phiên bảo vệ/i)).toBeInTheDocument();

    // Advance several 5s intervals; polling must NOT keep firing 404s.
    await act(async () => {
      vi.advanceTimersByTime(20000);
      await Promise.resolve();
    });

    expect(apiGetMock).toHaveBeenCalledTimes(1);
  });

  it('allows reviewer (GVPB) inside 5-member council to score normally and shows auto-sync notice', async () => {
    apiGetMock.mockResolvedValue({
      data: {
        council: {
          id: 22,
          council_number: 1,
          council_name: 'Hội đồng 1',
          session_date: '2026-12-01',
          session_time: 'Ca sáng',
          defense_room: 'P301',
          my_role: 'Ủy viên',
          my_role_code: 'MEMBER',
          my_user_id: 509,
          is_locked: false,
          members: [{ member_id: 1, user_id: 509, name: 'Nguyễn Văn Long', role: 'Ủy viên', role_code: 'MEMBER' }],
        },
        projects: [
          {
            id: 310,
            student_reg_no: '999000001',
            student_name: 'Nguyễn Test Một',
            student_class: '',
            topic_title_vi: 'Đề tài E2E',
            defense_status: 'DEFENDING',
            supervisor: { full_name: 'Vũ Huấn' },
            reviewer: { full_name: 'Nguyễn Văn Long' },
            supervisor_score: 8.5,
            reviewer_score: null,
            scoring_summary: {
              submitted_count: 1,
              total_eligible_members: 5,
              pending_count: 4,
              is_fully_graded: false,
              members_breakdown: [
                {
                  member_id: 1,
                  user_id: 509,
                  name: 'Nguyễn Văn Long',
                  role: 'Ủy viên',
                  is_supervisor: false,
                  is_reviewer: true,
                  has_submitted: false,
                },
              ],
            },
          },
        ],
      },
    });

    render(<UTCCouncilLiveDefenseView councilId={22} batchId={17} />);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    // GVPB is NOT blocked by conflict of interest
    expect(screen.queryByText(/🚫 GVPB/i)).not.toBeInTheDocument();
    const gradeButtons = screen.getAllByRole('button', { name: /Chấm điểm/i });
    expect(gradeButtons.length).toBeGreaterThanOrEqual(1);
    gradeButtons.forEach((btn) => expect(btn).not.toBeDisabled());

    // Opening scoring modal shows GVPB 20% auto-sync explanation
    fireEvent.click(gradeButtons[0]);
    expect(screen.getByText(/tự động được hệ thống ghi nhận làm/i)).toBeInTheDocument();
    expect(screen.getByText(/Tổng điểm Phản biện \(Thang 10\):/i)).toBeInTheDocument();
  });

  it('still blocks scoring for supervisor (GVHD) conflict of interest', async () => {
    apiGetMock.mockResolvedValue({
      data: {
        council: {
          id: 22,
          council_number: 1,
          council_name: 'Hội đồng 1',
          session_date: '2026-12-01',
          session_time: 'Ca sáng',
          defense_room: 'P301',
          my_role: 'Ủy viên',
          my_role_code: 'MEMBER',
          my_user_id: 601,
          is_locked: false,
          members: [{ member_id: 2, user_id: 601, name: 'Vũ Huấn', role: 'Ủy viên', role_code: 'MEMBER' }],
        },
        projects: [
          {
            id: 310,
            student_reg_no: '999000001',
            student_name: 'Nguyễn Test Một',
            student_class: '',
            topic_title_vi: 'Đề tài E2E',
            defense_status: 'DEFENDING',
            supervisor: { full_name: 'Vũ Huấn' },
            reviewer: { full_name: 'Nguyễn Văn Long' },
            supervisor_score: 8.5,
            reviewer_score: 8.0,
            scoring_summary: {
              submitted_count: 1,
              total_eligible_members: 4,
              pending_count: 3,
              is_fully_graded: false,
              members_breakdown: [
                {
                  member_id: 2,
                  user_id: 601,
                  name: 'Vũ Huấn',
                  role: 'Ủy viên',
                  is_supervisor: true,
                  is_reviewer: false,
                  has_submitted: false,
                },
              ],
            },
          },
        ],
      },
    });

    render(<UTCCouncilLiveDefenseView councilId={22} batchId={17} />);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    const conflictButtons = screen.getAllByText(/🚫 GVHD \(Không chấm HĐ\)/i);
    expect(conflictButtons.length).toBeGreaterThanOrEqual(1);
    conflictButtons.forEach((btn) => expect(btn).toBeDisabled());
  });
});

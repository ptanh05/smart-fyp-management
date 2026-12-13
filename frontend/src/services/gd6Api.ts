/**
 * GD6 API helpers – thin wrappers around apiClient following the
 * same pattern as the rest of src/services/api.ts.
 *
 * All paths are under the existing API_BASE_URL (/app or configured value).
 * Error responses: { "detail": "...", "error": "optional-code" }  (use
 * getErrorMessage from utils/notify which already handles this convention).
 */

import { apiClient, API_BASE_URL as API_BASE } from './api';
import type {
  Gd6Minutes,
  Gd6ScoreHistoryResponse,
  Gd6Appeal,
  Gd6RevisionStatus,
  Gd6DefenseOutcome,
} from '../types/gd6';

// ---- Council: Outcome ------------------------------------------------------

export interface SetOutcomeBody {
  outcome: Gd6DefenseOutcome;
  revision_requirements?: string;
  revision_deadline?: string;
}

export interface SetOutcomeResponse {
  message: string;
  project_id: number;
  defense_outcome: Gd6DefenseOutcome;
  status: string;
  revision_requirements: string;
  revision_deadline: string | null;
}

export async function setProjectOutcome(
  projectId: number,
  body: SetOutcomeBody
): Promise<SetOutcomeResponse> {
  const res = await apiClient.post<SetOutcomeResponse>(
    `${API_BASE}/council/projects/${projectId}/outcome/`,
    body
  );
  return res.data;
}

// ---- Council: Minutes ------------------------------------------------------

export async function getMinutes(projectId: number): Promise<Gd6Minutes> {
  const res = await apiClient.get<Gd6Minutes>(
    `${API_BASE}/council/projects/${projectId}/minutes/`
  );
  return res.data;
}

export async function putMinutes(
  projectId: number,
  body: { questions: string; answers: string; conclusion: string }
): Promise<Gd6Minutes> {
  const res = await apiClient.put<Gd6Minutes>(
    `${API_BASE}/council/projects/${projectId}/minutes/`,
    body
  );
  return res.data;
}

// ---- Council: Reorder ------------------------------------------------------

export interface ReorderResponse {
  message: string;
  order: Array<{ project_id: number; defense_order: number }>;
}

export async function reorderProjects(
  councilId: number,
  projectIds: number[]
): Promise<ReorderResponse> {
  const res = await apiClient.post<ReorderResponse>(`${API_BASE}/council/reorder/`, {
    council_id: councilId,
    project_ids: projectIds,
  });
  return res.data;
}

// ---- Council: Score History ------------------------------------------------

export async function getScoreHistory(projectId: number): Promise<Gd6ScoreHistoryResponse> {
  const res = await apiClient.get<Gd6ScoreHistoryResponse>(
    `${API_BASE}/council/projects/${projectId}/score-history/`
  );
  return res.data;
}

// ---- Student: Revision -----------------------------------------------------

export async function getStudentRevision(): Promise<Gd6RevisionStatus> {
  const res = await apiClient.get<Gd6RevisionStatus>(`${API_BASE}/student/revision/`);
  return res.data;
}

export async function submitStudentRevision(note: string): Promise<Gd6RevisionStatus> {
  const res = await apiClient.post<Gd6RevisionStatus>(`${API_BASE}/student/revision/`, {
    revision_note: note,
  });
  return res.data;
}

// ---- Supervisor: Approve Revision ------------------------------------------

export interface ApproveRevisionBody {
  approved: boolean;
  note: string;
}

export async function approveRevision(
  projectId: number,
  body: ApproveRevisionBody
): Promise<{ message: string }> {
  const res = await apiClient.post<{ message: string }>(
    `${API_BASE}/supervisor/projects/${projectId}/approve-revision/`,
    body
  );
  return res.data;
}

// ---- Student: Appeals ------------------------------------------------------

export async function getStudentAppeals(): Promise<{ items: Gd6Appeal[] }> {
  const res = await apiClient.get<{ items: Gd6Appeal[] }>(`${API_BASE}/student/appeals/`);
  return res.data;
}

export interface SubmitAppealBody {
  appeal_type: 'REVIEW' | 'RE_DEFENSE';
  reason: string;
}

export async function submitStudentAppeal(body: SubmitAppealBody): Promise<Gd6Appeal> {
  const res = await apiClient.post<Gd6Appeal>(`${API_BASE}/student/appeals/`, body);
  return res.data;
}

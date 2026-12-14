/**
 * GD6 (Phase 6 – Live Defense) TypeScript types.
 * Generated from the API contract in .claude_tmp/gd6_api_contract.md.
 */

// ---- Policy ----------------------------------------------------------------

export interface Gd6PolicyCriterion {
  key: string;
  label: string;
  max: number;
}

export interface Gd6Policy {
  weight_supervisor: number;
  weight_reviewer: number;
  weight_council: number;
  criteria: Gd6PolicyCriterion[];
}

/** Fallback criteria when policy is absent from the response. */
export const DEFAULT_CRITERIA: Gd6PolicyCriterion[] = [
  { key: 'score_presentation', label: 'Thuyết trình & Báo cáo', max: 3 },
  { key: 'score_content', label: 'Chất lượng nội dung chuyên môn', max: 3 },
  { key: 'score_qa', label: 'Trả lời câu hỏi phản biện', max: 2 },
  { key: 'score_demo', label: 'Sản phẩm Demo / Ứng dụng', max: 2 },
];

export const DEFAULT_WEIGHTS = {
  weight_supervisor: 0.3,
  weight_reviewer: 0.2,
  weight_council: 0.5,
};

// ---- Council ---------------------------------------------------------------

export interface Gd6CouncilMember {
  member_id: number;
  user_id: number;
  name: string;
  role: string;
  role_code: string;
}

export interface Gd6CouncilConflict {
  message: string;
  conflict_type: string;
}

export interface Gd6CouncilData {
  id: number;
  council_number: number;
  council_name: string;
  defense_room: string | null;
  session_date: string | null;
  session_time: string | null;
  /** Display string in Vietnamese (existing field). */
  my_role: string;
  /** Machine code – new in GD6. */
  my_role_code: 'CHAIR' | 'SECRETARY' | 'MEMBER' | null;
  my_user_id: number;
  /** Chair / Secretary / admin can manage outcomes, minutes, reorder. */
  can_manage: boolean;
  can_lock: boolean;
  is_locked: boolean;
  is_finalized: boolean;
  /** ISO datetime when the council was locked, or null. */
  locked_at: string | null;
  /** Display name of the person who locked it (existing field). */
  locked_by: string | null;
  /** Also provided – same value. */
  locked_by_name: string | null;
  has_conflict: boolean;
  total_conflicts: number;
  conflicts: Gd6CouncilConflict[];
  members: Gd6CouncilMember[];
}

// ---- Minutes ---------------------------------------------------------------

export interface Gd6Minutes {
  questions: string;
  answers: string;
  conclusion: string;
  updated_at: string | null;
  updated_by_name: string | null;
}

// ---- Projects --------------------------------------------------------------

export type Gd6DefenseOutcome = '' | 'PASSED' | 'PASSED_WITH_REVISIONS' | 'FAILED';

export interface Gd6ScoringMember {
  member_id: number;
  user_id: number;
  name: string;
  role: string;
  role_code?: string;
  is_supervisor: boolean;
  is_reviewer: boolean;
  is_exempt?: boolean;
  counts_as_reviewer?: boolean;
  has_submitted: boolean;
  total_score: number | null;
}

export interface Gd6ScoringBreakdown {
  submitted_count: number;
  total_eligible_members: number;
  pending_count: number;
  is_fully_graded: boolean;
  members_breakdown: Gd6ScoringMember[];
}

export interface Gd6MyScore {
  score_presentation: number;
  score_content: number;
  score_qa: number;
  score_demo: number;
  comments: string;
  total_score: number;
}

export interface Gd6FinalGrade {
  final_score_10: number | null;
  final_score_4: number | null;
  final_letter_grade: string | null;
  is_passed: boolean | null;
  council_avg_score: number | null;
  classification?: string;
}

export interface Gd6MinutesSignatureMember {
  member_id: number;
  user_id: number;
  name: string;
  role: string;
  signed: boolean;
  note: string;
}

export interface Gd6MinutesSignatures {
  signed_by_me: boolean;
  signed_count: number;
  total_members: number;
  members: Gd6MinutesSignatureMember[];
}

export interface Gd6Project {
  id: number;
  student_reg_no: string;
  student_name: string;
  student_class: string;
  topic_title_vi: string;
  status: string;
  defense_status: string;
  defense_order: number | null;
  defense_started_at: string | null;
  defense_ended_at: string | null;
  defense_outcome: Gd6DefenseOutcome;
  revision_requirements: string;
  revision_deadline: string | null;
  revision_submitted_at: string | null;
  revision_note: string;
  revision_approved_at: string | null;
  supervisor: { id?: number; full_name: string } | null;
  reviewer: { id?: number; full_name: string } | null;
  supervisor_score: number | null;
  reviewer_score: number | null;
  has_conflict: boolean;
  conflicts: Gd6CouncilConflict[];
  my_score: Gd6MyScore | null;
  scoring_summary: Gd6ScoringBreakdown | null;
  final_grade: Gd6FinalGrade | null;
  minutes_signatures: Gd6MinutesSignatures | null;
  minutes: Gd6Minutes | null;
}

// ---- Live Session Response -------------------------------------------------

export interface Gd6LiveSessionResponse {
  server_time: string;
  policy: Gd6Policy;
  council: Gd6CouncilData;
  projects: Gd6Project[];
}

// ---- Score History ---------------------------------------------------------

export interface Gd6ScoreHistoryItem {
  id: number;
  change_type: string;
  change_type_label: string;
  old_value: string | null;
  new_value: string | null;
  reason: string;
  changed_by_name: string;
  member_role: string;
  created_at: string;
}

export interface Gd6ScoreHistoryResponse {
  project_id: number;
  items: Gd6ScoreHistoryItem[];
}

// ---- Appeals ---------------------------------------------------------------

export type Gd6AppealType = 'REVIEW' | 'RE_DEFENSE';
export type Gd6AppealStatus = 'PENDING' | 'APPROVED' | 'REJECTED';

export interface Gd6Appeal {
  id: number;
  appeal_type: Gd6AppealType;
  appeal_type_label: string;
  reason: string;
  status: Gd6AppealStatus;
  status_label: string;
  decision_note: string | null;
  decided_at: string | null;
  created_at: string;
}

// ---- Revision Status -------------------------------------------------------

export interface Gd6RevisionStatus {
  defense_outcome: string;
  revision_requirements: string;
  revision_deadline: string | null;
  revision_submitted_at: string | null;
  revision_note: string;
  revision_approved_at: string | null;
}

// ---- Score Validation Helpers ----------------------------------------------

/** Validate a single score value against a criterion's max. */
export function validateScore(value: number, max: number): string | null {
  if (isNaN(value)) return `Điểm không hợp lệ.`;
  if (value < 0) return `Điểm không được âm.`;
  if (value > max) return `Điểm vượt quá tối đa ${max}.`;
  return null;
}

/** Validate all four council scores using the provided criteria list. */
export function validateCouncilScores(
  values: Record<string, number>,
  criteria: Gd6PolicyCriterion[]
): string | null {
  for (const c of criteria) {
    const v = values[c.key];
    const err = validateScore(v, c.max);
    if (err) return `${c.label}: ${err}`;
  }
  return null;
}

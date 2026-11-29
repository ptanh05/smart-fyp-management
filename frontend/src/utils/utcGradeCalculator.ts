/**
 * UTC Grade Calculator & Conversion Utility
 * Converts 10-point scale grades to UTC 4.0 scale GPA, Letter Grades, and computes weighted totals.
 */

export interface UTCGradeResult {
  score10: number;
  gpa4: number;
  letterGrade: string;
  classification: string;
  isPass: boolean;
  color: string;
}

/**
 * Calculate UTC Letter Grade, 4.0 GPA, and Classification from a 10-point score
 */
export function convertScoreToUTCGrade(score10: number): UTCGradeResult {
  const score = Math.max(0, Math.min(10, Math.round(score10 * 100) / 100));
  const bands = [
    { min: 9.5, gpa4: 4.0, letterGrade: 'A+', classification: 'Giỏi', color: '#15803d' },
    { min: 8.5, gpa4: 3.8, letterGrade: 'A', classification: 'Giỏi', color: '#16a34a' },
    { min: 8.0, gpa4: 3.5, letterGrade: 'B+', classification: 'Khá', color: '#2563eb' },
    { min: 7.0, gpa4: 3.0, letterGrade: 'B', classification: 'Khá', color: '#0284c7' },
    { min: 6.0, gpa4: 2.5, letterGrade: 'C+', classification: 'Trung Bình', color: '#d97706' },
    { min: 5.5, gpa4: 2.0, letterGrade: 'C', classification: 'Trung Bình', color: '#ca8a04' },
    { min: 4.5, gpa4: 1.5, letterGrade: 'D+', classification: 'Trung Bình Yếu', color: '#ea580c' },
    { min: 4.0, gpa4: 1.0, letterGrade: 'D', classification: 'Trung Bình Yếu', color: '#d97706' },
    { min: 2.0, gpa4: 0.5, letterGrade: 'F+', classification: 'Kém', color: '#dc2626' },
    { min: 0.0, gpa4: 0.0, letterGrade: 'F', classification: 'Kém', color: '#991b1b' },
  ] as const;
  const band = bands.find((item) => score >= item.min) ?? bands[bands.length - 1];

  return {
    score10: score,
    gpa4: band.gpa4,
    letterGrade: band.letterGrade,
    classification: band.classification,
    isPass: score >= 4.0,
    color: band.color,
  };
}

/**
 * Calculate Weighted Final Score according to UTC Standard:
 * - Supervisor Score (GVHD): 30%
 * - Reviewer / External Examiner Score (Phản Biện): 20%
 * - Committee Panel Score (Hội Đồng): 50%
 */
export function calculateUTCWeightedScore(
  supervisorScore: number,
  reviewerScore: number,
  committeeScore: number
): UTCGradeResult {
  const weightedTotal =
    supervisorScore * 0.3 + reviewerScore * 0.2 + committeeScore * 0.5;
  return convertScoreToUTCGrade(weightedTotal);
}

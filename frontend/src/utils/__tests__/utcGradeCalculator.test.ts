import { describe, expect, it } from 'vitest';
import { convertScoreToUTCGrade } from '../utcGradeCalculator';

describe('UTC grade conversion from K59 onward', () => {
  const cases = [
    [10, 4.0, 'A+', 'Giỏi'], [9.5, 4.0, 'A+', 'Giỏi'],
    [9.4, 3.8, 'A', 'Giỏi'], [8.5, 3.8, 'A', 'Giỏi'],
    [8.4, 3.5, 'B+', 'Khá'], [8.0, 3.5, 'B+', 'Khá'],
    [7.9, 3.0, 'B', 'Khá'], [7.0, 3.0, 'B', 'Khá'],
    [6.9, 2.5, 'C+', 'Trung Bình'], [6.0, 2.5, 'C+', 'Trung Bình'],
    [5.9, 2.0, 'C', 'Trung Bình'], [5.5, 2.0, 'C', 'Trung Bình'],
    [5.4, 1.5, 'D+', 'Trung Bình Yếu'], [4.5, 1.5, 'D+', 'Trung Bình Yếu'],
    [4.4, 1.0, 'D', 'Trung Bình Yếu'], [4.0, 1.0, 'D', 'Trung Bình Yếu'],
    [3.9, 0.5, 'F+', 'Kém'], [2.0, 0.5, 'F+', 'Kém'],
    [1.9, 0.0, 'F', 'Kém'], [0, 0.0, 'F', 'Kém'],
  ] as const;

  it.each(cases)('converts %s to GPA %s and letter %s', (score, gpa4, letter, classification) => {
    const result = convertScoreToUTCGrade(score);
    expect(result.gpa4).toBe(gpa4);
    expect(result.letterGrade).toBe(letter);
    expect(result.classification).toBe(classification);
    expect(result.isPass).toBe(score >= 4.0);
  });
});

/**
 * Tests for GD6 pure helpers:
 * - computeServerOffset / elapsedFromStarted (from UTCCouncilLiveDefenseView internals)
 * - validateScore / validateCouncilScores (from types/gd6.ts)
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import {
  validateScore,
  validateCouncilScores,
  DEFAULT_CRITERIA,
} from '../../types/gd6';

// --- Inline helpers (duplicated from the component so tests are self-contained) ---

function computeServerOffset(serverTimeIso: string): number {
  try {
    return new Date(serverTimeIso).getTime() - Date.now();
  } catch {
    return 0;
  }
}

function elapsedFromStarted(startedAt: string, serverOffset: number): number {
  const startMs = new Date(startedAt).getTime();
  const nowMs = Date.now() + serverOffset;
  return Math.max(0, Math.floor((nowMs - startMs) / 1000));
}

// --- Tests ---

describe('computeServerOffset', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    // Fix Date.now() = 1_000_000_000_000 ms (year ~2001)
    vi.setSystemTime(1_000_000_000_000);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('returns 0 when server time equals client time', () => {
    const serverIso = new Date(1_000_000_000_000).toISOString();
    expect(computeServerOffset(serverIso)).toBe(0);
  });

  it('returns positive offset when server is ahead of client', () => {
    // server is 5 seconds ahead
    const serverIso = new Date(1_000_000_005_000).toISOString();
    expect(computeServerOffset(serverIso)).toBe(5000);
  });

  it('returns negative offset when server is behind client', () => {
    const serverIso = new Date(1_000_000_000_000 - 3000).toISOString();
    expect(computeServerOffset(serverIso)).toBe(-3000);
  });
});

describe('elapsedFromStarted', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(1_000_000_060_000); // "now" = T+60s
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('computes elapsed seconds since defense started', () => {
    const startedAt = new Date(1_000_000_000_000).toISOString(); // 60s ago
    expect(elapsedFromStarted(startedAt, 0)).toBe(60);
  });

  it('applies server offset to elapsed time', () => {
    const startedAt = new Date(1_000_000_000_000).toISOString();
    // server is 10s ahead → effective now = now + 10s → elapsed = 70s
    expect(elapsedFromStarted(startedAt, 10_000)).toBe(70);
  });

  it('never returns negative elapsed', () => {
    // startedAt is in the future relative to now + offset
    const startedAt = new Date(1_000_000_120_000).toISOString();
    expect(elapsedFromStarted(startedAt, 0)).toBe(0);
  });
});

describe('validateScore', () => {
  it('passes for valid score within range', () => {
    expect(validateScore(2.5, 3)).toBeNull();
    expect(validateScore(0, 3)).toBeNull();
    expect(validateScore(3, 3)).toBeNull();
  });

  it('fails for negative score', () => {
    expect(validateScore(-1, 3)).not.toBeNull();
  });

  it('fails for score exceeding max', () => {
    expect(validateScore(3.1, 3)).not.toBeNull();
    expect(validateScore(10, 2)).not.toBeNull();
  });

  it('fails for NaN', () => {
    expect(validateScore(NaN, 3)).not.toBeNull();
  });
});

describe('validateCouncilScores', () => {
  it('passes when all scores are within their criterion max', () => {
    const values: Record<string, number> = {
      score_presentation: 2.5,
      score_content: 3.0,
      score_qa: 2.0,
      score_demo: 1.5,
    };
    expect(validateCouncilScores(values, DEFAULT_CRITERIA)).toBeNull();
  });

  it('fails when one score exceeds max', () => {
    const values: Record<string, number> = {
      score_presentation: 5, // max is 3
      score_content: 3.0,
      score_qa: 2.0,
      score_demo: 1.5,
    };
    const result = validateCouncilScores(values, DEFAULT_CRITERIA);
    expect(result).not.toBeNull();
    expect(result).toContain('Thuyết trình');
  });

  it('fails for negative score in any criterion', () => {
    const values: Record<string, number> = {
      score_presentation: -0.5,
      score_content: 3.0,
      score_qa: 2.0,
      score_demo: 1.5,
    };
    expect(validateCouncilScores(values, DEFAULT_CRITERIA)).not.toBeNull();
  });
});

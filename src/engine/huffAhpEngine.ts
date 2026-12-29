import { haversineKm } from './h3Engine';
import {
  AhpResult,
  EvaluatedCandidate,
  ExistingStore,
  H3HexCell,
  HuffCandidateImpact,
  PcaResult,
  ScoreWeights,
  StudyConfig,
} from '../types/geo';

export interface AhpCriterionMeta {
  key: keyof ScoreWeights;
  code: string;
  label: string;
  shortLabel: string;
}

export const AHP_CRITERIA: AhpCriterionMeta[] = [
  { key: 'demografia', code: 'C1', label: 'Demografia / PEA-Dia', shortLabel: 'Demografia' },
  { key: 'renda', code: 'C2', label: 'Renda & Classe-Alvo', shortLabel: 'Renda' },
  { key: 'pois', code: 'C3', label: 'POIs & Geradores Fluxo', shortLabel: 'POIs' },
  { key: 'concorrencia', code: 'C4', label: 'Concorrência', shortLabel: 'Concorr.' },
  { key: 'acessibilidade', code: 'C5', label: 'Acessibilidade Viária', shortLabel: 'Acesso' },
];

export const SAATY_SCALE_OPTIONS: { value: number; label: string }[] = [
  { value: 1 / 9, label: '1/9 (Extremamente menor)' },
  { value: 1 / 7, label: '1/7 (Muito menor)' },
  { value: 1 / 5, label: '1/5 (Forte menor)' },
  { value: 1 / 3, label: '1/3 (Moderado menor)' },
  { value: 1 / 2, label: '1/2 (Leve menor)' },
  { value: 1, label: '1 (Igual importância)' },
  { value: 2, label: '2 (Leve maior)' },
  { value: 3, label: '3 (Moderado maior)' },
  { value: 5, label: '5 (Forte maior)' },
  { value: 7, label: '7 (Muito maior)' },
  { value: 9, label: '9 (Extremo maior)' },
];

function buildReciprocalMatrix(upperValues: number[][]): number[][] {
  const n = 5;
  const mat: number[][] = Array.from({ length: n }, () => Array(n).fill(1));
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const val = upperValues[i]?.[j - i - 1] ?? 1;
      mat[i][j] = val;
      mat[j][i] = 1 / val;
    }
  }
  return mat;
}

export interface AhpPreset {
  id: string;
  label: string;
  subtitle: string;
  matrix: number[][];
}

export const AHP_PRESETS: AhpPreset[] = [
  {
    id: 'equilibrado',
    label: 'Varejo Geral Equilibrado',
    subtitle: 'Demografia + Renda lideram com POIs de apoio (CR < 0,03)',
    matrix: buildReciprocalMatrix([
      [1, 2, 3, 2], // Demografia vs Renda, POIs, Conc, Acesso
      [2, 3, 2], // Renda vs POIs, Conc, Acesso
      [2, 1], // POIs vs Conc, Acesso
      [1 / 2], // Conc vs Acesso
    ]),
  },
  {
    id: 'conveniencia_fluxo',
    label: 'Fluxo Diurno / Conveniência',
    subtitle: 'Cafeterias, farmácias e varejo de passagem (PEA-Dia + POIs + Acesso)',
    matrix: buildReciprocalMatrix([
      [3, 1, 5, 2], // Demografia vs Renda, POIs, Conc, Acesso
      [1 / 3, 2, 1 / 2], // Renda vs POIs, Conc, Acesso
      [5, 2], // POIs vs Conc, Acesso
      [1 / 3], // Conc vs Acesso
    ]),
  },
  {
    id: 'premium_renda',
    label: 'Renda Alta / Premium',
    subtitle: 'Serviços especializados e marcas A/B1 (Renda domina o score)',
    matrix: buildReciprocalMatrix([
      [1 / 3, 1, 2, 1], // Demografia vs Renda, POIs, Conc, Acesso
      [3, 5, 3], // Renda vs POIs, Conc, Acesso
      [2, 1], // POIs vs Conc, Acesso
      [1 / 2], // Conc vs Acesso
    ]),
  },
  {
    id: 'expansao_baixa_conc',
    label: 'Expansão / Baixa Concorrência',
    subtitle: 'Academias de bairro e áreas brancas (Demografia + baixa saturação)',
    matrix: buildReciprocalMatrix([
      [2, 3, 1, 3], // Demografia vs Renda, POIs, Conc, Acesso
      [2, 1 / 2, 2], // Renda vs POIs, Conc, Acesso
      [1 / 3, 1], // POIs vs Conc, Acesso
      [3], // Conc vs Acesso
    ]),
  },
];

export const DEFAULT_AHP_MATRIX: number[][] = AHP_PRESETS[0].matrix;

/** Normalize a positive vector of length 5 into integer percentages summing exactly to 100. */
function vectorToIntegerWeights(vec: number[]): ScoreWeights {
  const safe = vec.map((v) => (Number.isFinite(v) && v > 0 ? v : 0.0001));
  const sum = safe.reduce((a, b) => a + b, 0);
  const rawPct = safe.map((v) => (v / sum) * 100);
  const floored = rawPct.map((v) => Math.floor(v));
  let remainder = 100 - floored.reduce((a, b) => a + b, 0);

  const order = rawPct
    .map((v, idx) => ({ idx, frac: v - floored[idx] }))
    .sort((a, b) => b.frac - a.frac);

  for (let i = 0; i < order.length && remainder > 0; i++) {
    floored[order[i].idx] += 1;
    remainder -= 1;
  }

  return {
    demografia: floored[0],
    renda: floored[1],
    pois: floored[2],
    concorrencia: floored[3],
    acessibilidade: floored[4],
  };
}

/**
 * Analytic Hierarchy Process (Saaty, 1980; Roig-Tierno et al., 2013)
 * Uses power iteration for the principal eigenvector, computes lambda_max, CI and CR (RI_5 = 1.12).
 */
export function calculateAhpWeights(inputMatrix?: number[][]): AhpResult {
  const n = 5;
  const RI_5 = 1.12;

  const isValid =
    Array.isArray(inputMatrix) &&
    inputMatrix.length === n &&
    inputMatrix.every(
      (row) =>
        Array.isArray(row) &&
        row.length === n &&
        row.every((v) => typeof v === 'number' && Number.isFinite(v) && v > 0)
    );

  const A = isValid ? inputMatrix : DEFAULT_AHP_MATRIX;

  // Power iteration to obtain principal right eigenvector
  let w = Array(n).fill(1 / n);
  for (let iter = 0; iter < 60; iter++) {
    const next = Array(n).fill(0);
    for (let i = 0; i < n; i++) {
      let s = 0;
      for (let j = 0; j < n; j++) {
        s += A[i][j] * w[j];
      }
      next[i] = s;
    }
    const norm = next.reduce((a, b) => a + b, 0) || 1;
    const normalized = next.map((v) => v / norm);
    let diff = 0;
    for (let i = 0; i < n; i++) {
      diff += Math.abs(normalized[i] - w[i]);
    }
    w = normalized;
    if (diff < 1e-10) break;
  }

  // Compute lambda_max = mean((A * w)_i / w_i)
  let lambdaSum = 0;
  for (let i = 0; i < n; i++) {
    let aw = 0;
    for (let j = 0; j < n; j++) {
      aw += A[i][j] * w[j];
    }
    lambdaSum += aw / Math.max(w[i], 1e-12);
  }
  const lambdaMax = lambdaSum / n;
  const ci = Math.max(0, (lambdaMax - n) / (n - 1));
  const cr = ci / RI_5;

  return {
    weights: vectorToIntegerWeights(w),
    rawVector: w.map((v) => Number(v.toFixed(4))),
    lambdaMax: Number(lambdaMax.toFixed(4)),
    ci: Number(ci.toFixed(4)),
    cr: Number(cr.toFixed(4)),
    isConsistent: cr < 0.1,
  };
}

/**
 * Objective Multicriteria Weighting via Principal Component Analysis (Dantas, 2021).
 * Standardizes the 5 normalized score pillars across all H3 cells in the city, builds the
 * 5x5 correlation matrix, extracts PC1 via power iteration, and derives objective weights from |loading_i|.
 */
export function calculatePcaWeights(grid: H3HexCell[]): PcaResult {
  const nVars = 5;
  const nObs = grid.length;

  if (nObs < 3) {
    return {
      weights: { demografia: 20, renda: 20, pois: 20, concorrencia: 20, acessibilidade: 20 },
      rawLoadings: [0.2, 0.2, 0.2, 0.2, 0.2],
      explainedVariancePct: 20,
    };
  }

  const X: number[][] = grid.map((c) => [
    c.breakdown.demografia,
    c.breakdown.renda,
    c.breakdown.pois,
    c.breakdown.concorrencia,
    c.breakdown.acessibilidade,
  ]);

  const means = Array(nVars).fill(0);
  for (let r = 0; r < nObs; r++) {
    for (let c = 0; c < nVars; c++) {
      means[c] += X[r][c];
    }
  }
  for (let c = 0; c < nVars; c++) means[c] /= nObs;

  const stds = Array(nVars).fill(0);
  for (let r = 0; r < nObs; r++) {
    for (let c = 0; c < nVars; c++) {
      const d = X[r][c] - means[c];
      stds[c] += d * d;
    }
  }
  for (let c = 0; c < nVars; c++) {
    stds[c] = Math.sqrt(stds[c] / Math.max(1, nObs - 1));
    if (stds[c] < 1e-9) stds[c] = 1;
  }

  // Standardized matrix Z
  const Z = X.map((row) => row.map((val, c) => (val - means[c]) / stds[c]));

  // Correlation matrix R (5x5)
  const R: number[][] = Array.from({ length: nVars }, () => Array(nVars).fill(0));
  for (let i = 0; i < nVars; i++) {
    for (let j = i; j < nVars; j++) {
      let s = 0;
      for (let r = 0; r < nObs; r++) {
        s += Z[r][i] * Z[r][j];
      }
      const corr = s / Math.max(1, nObs - 1);
      R[i][j] = corr;
      R[j][i] = corr;
    }
  }

  // Power iteration for largest eigenvector of symmetric correlation matrix R
  let v = [0.45, 0.45, 0.45, 0.45, 0.45];
  let lambda1 = 1;
  for (let iter = 0; iter < 80; iter++) {
    const Rv = Array(nVars).fill(0);
    for (let i = 0; i < nVars; i++) {
      let s = 0;
      for (let j = 0; j < nVars; j++) {
        s += R[i][j] * v[j];
      }
      Rv[i] = s;
    }
    const norm2 = Math.sqrt(Rv.reduce((a, b) => a + b * b, 0)) || 1;
    const next = Rv.map((val) => val / norm2);
    lambda1 = norm2;
    let diff = 0;
    for (let i = 0; i < nVars; i++) diff += Math.abs(next[i] - v[i]);
    v = next;
    if (diff < 1e-10) break;
  }

  const absLoadings = v.map((val) => Math.abs(val));
  const sumAbs = absLoadings.reduce((a, b) => a + b, 0) || 1;
  const relLoadings = absLoadings.map((val) => val / sumAbs);
  const explainedVariancePct = Math.min(100, Math.max(20, (lambda1 / nVars) * 100));

  return {
    weights: vectorToIntegerWeights(relLoadings),
    rawLoadings: relLoadings.map((val) => Number(val.toFixed(4))),
    explainedVariancePct: Number(explainedVariancePct.toFixed(1)),
  };
}

interface SupplyPoint {
  id: string;
  kind: 'own' | 'competitor' | 'candidate';
  lat: number;
  lng: number;
  attractiveness: number;
}

/**
 * Probabilistic Huff Model (Huff, 1963; Montejano & Cruz Bello, 2018; Baviera-Puig et al., 2016)
 * + Competitive MaxCap (Goodchild, 1984; ReVelle, 1986).
 *
 * Computes Before (existing network + competitors) vs After (adding candidate j) market share,
 * net network gain, Huff-derived cannibalization, and paints the spatial probability surface P_ij
 * onto the H3 grid for the active candidate.
 */
export function applyHuffModelToStudy(params: {
  grid: H3HexCell[];
  candidates: EvaluatedCandidate[];
  stores: ExistingStore[];
  config: StudyConfig;
  activeCandidateId: string | null;
}): {
  grid: H3HexCell[];
  evaluatedCandidates: EvaluatedCandidate[];
  focusCandidateLabel: string | null;
} {
  const { grid, candidates, stores, config, activeCandidateId } = params;
  const beta = Math.max(0.5, Math.min(4.0, config.huffBeta || 2.0));
  const defaultCandAttr = Math.max(30, config.huffCandidateAttr || 120);

  if (grid.length === 0) {
    return { grid, evaluatedCandidates: candidates, focusCandidateLabel: null };
  }

  // 1. Build existing supply points: Own stores + spatial competitor poles from top-competitor H3 cells
  const ownSupply: SupplyPoint[] = stores.map((st) => ({
    id: st.id,
    kind: 'own',
    lat: st.lat,
    lng: st.lng,
    attractiveness: Math.max(50, Math.round(st.monthlyRevenue / 2200)),
  }));

  const competitorCells = [...grid]
    .filter((c) => c.concorrentes > 0)
    .sort((a, b) => b.concorrentes - a.concorrentes)
    .slice(0, 18);

  const compSupply: SupplyPoint[] = competitorCells.map((cell, idx) => ({
    id: `comp-${idx}`,
    kind: 'competitor',
    lat: cell.lat,
    lng: cell.lng,
    attractiveness: Math.max(25, cell.concorrentes * 18),
  }));

  const baseSupply: SupplyPoint[] = [...ownSupply, ...compSupply];
  const nCells = grid.length;
  const demands = grid.map((c) => Math.max(1, c.publicoAlvoEstimado));
  const totalDemand = demands.reduce((a, b) => a + b, 0) || 1;

  // Precompute baseline utilities and nearest existing supply distance per cell (for Huff & MaxCap)
  const baseDenom = new Float64Array(nCells);
  const baseOwnNum = new Float64Array(nCells);
  const nearestExistingDistM = new Float64Array(nCells);

  for (let i = 0; i < nCells; i++) {
    const cell = grid[i];
    let denom = 0;
    let ownNum = 0;
    let minD = Number.POSITIVE_INFINITY;

    for (let j = 0; j < baseSupply.length; j++) {
      const sp = baseSupply[j];
      const distM = Math.max(120, haversineKm(cell.lat, cell.lng, sp.lat, sp.lng) * 1000);
      if (distM < minD) minD = distM;
      const u = sp.attractiveness / Math.pow(distM, beta);
      denom += u;
      if (sp.kind === 'own') ownNum += u;
    }

    // Ensure non-zero market competition floor if city has no stores/competitors
    if (denom <= 0) {
      denom = 1e-9;
    }
    baseDenom[i] = denom;
    baseOwnNum[i] = ownNum;
    nearestExistingDistM[i] = minD;
  }

  let ownDemandBefore = 0;
  for (let i = 0; i < nCells; i++) {
    if (baseDenom[i] > 0) {
      ownDemandBefore += demands[i] * (baseOwnNum[i] / baseDenom[i]);
    }
  }
  const networkShareBeforePct = (ownDemandBefore / totalDemand) * 100;

  // Determine which candidate paints the H3 probability layer
  const focusCandidate =
    candidates.find((c) => c.id === activeCandidateId) ?? candidates[0] ?? null;
  const focusProbArray = new Float64Array(nCells);
  const focusCustomersArray = new Float64Array(nCells);

  // 2. Evaluate each candidate via Before vs After Huff + MaxCap
  const enrichedCandidates: EvaluatedCandidate[] = candidates.map((cand) => {
    const candAttr =
      cand.areaSqm && cand.areaSqm > 0
        ? Math.max(40, Math.min(500, cand.areaSqm))
        : defaultCandAttr;

    let capturedDemand = 0;
    let ownDemandAfterExisting = 0;
    let maxcapDemand = 0;
    const isFocus = focusCandidate?.id === cand.id;

    for (let i = 0; i < nCells; i++) {
      const cell = grid[i];
      const distM = Math.max(120, haversineKm(cell.lat, cell.lng, cand.lat, cand.lng) * 1000);
      const uCand = candAttr / Math.pow(distM, beta);
      const newDenom = baseDenom[i] + uCand;
      const pCand = uCand / newDenom;

      const expectedCand = demands[i] * pCand;
      capturedDemand += expectedCand;
      ownDemandAfterExisting += demands[i] * (baseOwnNum[i] / newDenom);

      // Competitive MaxCap (Goodchild 1984 / ReVelle 1986): captures cell if strictly closer than any existing store/competitor
      if (distM < nearestExistingDistM[i]) {
        maxcapDemand += demands[i];
      }

      if (isFocus) {
        focusProbArray[i] = pCand * 100;
        focusCustomersArray[i] = expectedCand;
      }
    }

    const totalOwnAfter = ownDemandAfterExisting + capturedDemand;
    const netNetworkGain = Math.max(0, totalOwnAfter - ownDemandBefore);
    const cannibalizedDemand = Math.max(0, ownDemandBefore - ownDemandAfterExisting);
    const cannibalizationPct =
      capturedDemand > 0 ? Math.min(100, (cannibalizedDemand / capturedDemand) * 100) : 0;

    const huff: HuffCandidateImpact = {
      capturedDemand: Math.round(capturedDemand),
      marketSharePct: Number(((capturedDemand / totalDemand) * 100).toFixed(1)),
      netNetworkGain: Math.round(netNetworkGain),
      cannibalizedDemand: Math.round(cannibalizedDemand),
      cannibalizationPct: Number(cannibalizationPct.toFixed(1)),
      networkShareBeforePct: Number(networkShareBeforePct.toFixed(1)),
      networkShareAfterPct: Number(((totalOwnAfter / totalDemand) * 100).toFixed(1)),
      maxcapDemand: Math.round(maxcapDemand),
      competitorCountModeled: compSupply.length,
    };

    return {
      ...cand,
      huff,
    };
  });

  // 3. Enrich H3 grid with focus candidate's Huff probability surface
  const enrichedGrid: H3HexCell[] = grid.map((cell, i) => ({
    ...cell,
    huffProbabilityPct: focusCandidate ? Number(focusProbArray[i].toFixed(1)) : 0,
    huffExpectedCustomers: focusCandidate ? Math.round(focusCustomersArray[i]) : 0,
  }));

  return {
    grid: enrichedGrid,
    evaluatedCandidates: enrichedCandidates,
    focusCandidateLabel: focusCandidate
      ? `#${focusCandidate.rank} ${focusCandidate.label} (${focusCandidate.neighborhood})`
      : null,
  };
}

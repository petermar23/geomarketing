import { cellToBoundary, cellToLatLng, gridDisk, latLngToCell } from 'h3-js';
import { ABEP_CLASS_INFO, FGV_CLASS_INFO } from '../data/cities';
import {
  AbepClass,
  CandidatePoint,
  CityPreset,
  ClassificationMethod,
  ClassificationResult,
  ColorPaletteMode,
  EvaluatedCandidate,
  ExistingStore,
  FgvClass,
  FourPsDiagnosis,
  GeocodingPrecision,
  H3HexCell,
  MapMetricLayer,
  StudyConfig,
  TerritorialClusterSummary,
  TerritoryOverlap,
} from '../types/geo';

const EARTH_RADIUS_KM = 6371;

export function haversineKm(lat1: number, lng1: number, lat2: number, lng2: number): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  return EARTH_RADIUS_KM * c;
}

function hashH3(h3Index: string, salt = 0): number {
  let h = 2166136261 ^ salt;
  for (let i = 0; i < h3Index.length; i++) {
    h ^= h3Index.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return ((h >>> 0) % 1000) / 1000;
}

export function classifyAbep(points: number): AbepClass {
  if (points >= 45) return 'A';
  if (points >= 38) return 'B1';
  if (points >= 29) return 'B2';
  if (points >= 23) return 'C1';
  if (points >= 17) return 'C2';
  return 'DE';
}

export function classifyFgv(income: number): FgvClass {
  if (income >= 21770) return 'A';
  if (income >= 10886) return 'B';
  if (income >= 2525) return 'C';
  if (income >= 1263) return 'D';
  return 'E';
}

export const GEOCODING_PRECISION_META: Record<
  GeocodingPrecision,
  { label: string; accuracy: string; riskLevel: 'alta' | 'media' | 'baixa'; note: string }
> = {
  coordenadas: {
    label: 'Coordenadas (Lat/Lng)',
    accuracy: 'Precisão máxima (< 5 m)',
    riskLevel: 'baixa',
    note: 'Coordenadas exatas; não há dois pontos no mesmo par lat/lng.',
  },
  endereco_completo: {
    label: 'Endereço completo',
    accuracy: 'Alta precisão (~10–25 m)',
    riskLevel: 'baixa',
    note: 'Logradouro, número, bairro/cidade informados com completude.',
  },
  rua_sem_numero: {
    label: 'Rua sem número',
    accuracy: 'Média (~100–500 m)',
    riskLevel: 'media',
    note: 'Ponto aproximado no centro da via; no varejo intraurbano, valide o quarteirão no Street View.',
  },
  so_cep: {
    label: 'Somente CEP',
    accuracy: 'Variável (trecho ou cidade)',
    riskLevel: 'media',
    note: 'Pode representar apenas um trecho de rua ou o município inteiro em cidades menores.',
  },
  so_municipio: {
    label: 'Somente município',
    accuracy: 'Macro (centroide municipal)',
    riskLevel: 'alta',
    note: 'Aceitável para visão macro/B2B, mas inadequado para decisão de ponto intraurbano.',
  },
  so_rua: {
    label: 'Só rua (sem cidade/bairro)',
    accuracy: 'Alto risco de homônimo',
    riskLevel: 'alta',
    note: 'Nomes comuns (ex.: Av. Brasil) existem em centenas de municípios; complete o cadastro.',
  },
};

export function inferGeocodingPrecision(address: string): GeocodingPrecision {
  const clean = address.trim();
  if (!clean) return 'coordenadas';
  if (/^-?\d+(\.\d+)?\s*,\s*-?\d+(\.\d+)?$/.test(clean)) return 'coordenadas';
  if (/^\d{5}-?\d{3}$/.test(clean)) return 'so_cep';
  const hasStreet = /(rua|av\.?|avenida|al\.?|alameda|travessa|estrada|rod\.?|rodovia|praça|r\.)/i.test(clean);
  const hasNumber = /\b\d{1,5}\b/.test(clean);
  const hasSeparator = clean.includes('—') || clean.includes('-') || clean.includes(',');
  if (hasStreet && hasNumber) return 'endereco_completo';
  if (hasStreet && !hasNumber && hasSeparator) return 'rua_sem_numero';
  if (hasStreet && !hasNumber) return 'so_rua';
  return 'so_municipio';
}

const ABEP_RANK: Record<AbepClass, number> = { A: 5, B1: 4, B2: 3, C1: 2, C2: 1, DE: 0 };
const FGV_RANK: Record<FgvClass, number> = { A: 4, B: 3, C: 2, D: 1, E: 0 };

function computeTargetAlignment(
  cellAbep: AbepClass,
  cellFgv: FgvClass,
  config: StudyConfig
): number {
  if (config.criterion === 'abep') {
    const diff = Math.abs(ABEP_RANK[cellAbep] - ABEP_RANK[config.targetClassAbep]);
    if (diff === 0) return 94;
    if (diff === 1) return 72;
    if (diff === 2) return 44;
    if (diff === 3) return 22;
    return 10;
  }
  const diff = Math.abs(FGV_RANK[cellFgv] - FGV_RANK[config.targetClassFgv]);
  if (diff === 0) return 94;
  if (diff === 1) return 68;
  if (diff === 2) return 36;
  return 14;
}

const CLUSTER_COLORS = ['#0f766e', '#2563eb', '#d97706', '#64748b'];

/**
 * Multi-attribute deterministic K-Means clustering (k=4) over normalized
 * [rendaMedia, peaDia, populacaoResidente, concorrentes] to segment territories
 * per Aula 2.3 (Segmentação: Definir -> Variáveis -> Clusterizar -> Nomear).
 */
export function clusterH3Cells(cells: H3HexCell[]): TerritorialClusterSummary[] {
  if (cells.length === 0) return [];

  const maxIncome = Math.max(...cells.map((c) => c.rendaMedia), 1);
  const maxPea = Math.max(...cells.map((c) => c.peaDia), 1);
  const maxRes = Math.max(...cells.map((c) => c.populacaoResidente), 1);
  const maxComp = Math.max(...cells.map((c) => c.concorrentes), 1);

  const vectors = cells.map((c) => [
    c.rendaMedia / maxIncome,
    c.peaDia / maxPea,
    c.populacaoResidente / maxRes,
    c.concorrentes / maxComp,
  ]);

  // Deterministic initial centroids representing 4 distinct urban archetypes
  let centroids: number[][] = [
    [0.85, 0.85, 0.65, 0.7], // High income + strong daytime hub
    [0.8, 0.48, 0.65, 0.35], // High income residential / low competition
    [0.32, 0.88, 0.82, 0.78], // High traffic popular / commercial corridor
    [0.35, 0.35, 0.6, 0.25], // Secondary residential / expansion frontier
  ];

  const assignments = new Array<number>(cells.length).fill(0);

  for (let iter = 0; iter < 10; iter++) {
    for (let i = 0; i < vectors.length; i++) {
      let bestK = 0;
      let bestDist = Infinity;
      const v = vectors[i];
      for (let k = 0; k < 4; k++) {
        const c = centroids[k];
        const d =
          (v[0] - c[0]) ** 2 +
          (v[1] - c[1]) ** 2 +
          (v[2] - c[2]) ** 2 +
          (v[3] - c[3]) ** 2;
        if (d < bestDist) {
          bestDist = d;
          bestK = k;
        }
      }
      assignments[i] = bestK;
    }

    // Recompute centroids
    const sums = Array.from({ length: 4 }, () => [0, 0, 0, 0]);
    const counts = [0, 0, 0, 0];
    for (let i = 0; i < vectors.length; i++) {
      const k = assignments[i];
      counts[k]++;
      sums[k][0] += vectors[i][0];
      sums[k][1] += vectors[i][1];
      sums[k][2] += vectors[i][2];
      sums[k][3] += vectors[i][3];
    }
    centroids = centroids.map((old, k) =>
      counts[k] > 0
        ? [sums[k][0] / counts[k], sums[k][1] / counts[k], sums[k][2] / counts[k], sums[k][3] / counts[k]]
        : old
    );
  }

  // Name clusters semantically based on their actual centroid characteristics
  const rawStats = Array.from({ length: 4 }, (_, k) => {
    const group = cells.filter((_, idx) => assignments[idx] === k);
    const n = group.length || 1;
    return {
      k,
      count: group.length,
      avgScore: Math.round(group.reduce((s, c) => s + c.score, 0) / n),
      avgIncome: Math.round(group.reduce((s, c) => s + c.rendaMedia, 0) / n),
      avgPeaDia: Math.round(group.reduce((s, c) => s + c.peaDia, 0) / n),
      avgResidente: Math.round(group.reduce((s, c) => s + c.populacaoResidente, 0) / n),
      avgCompetitors: Number((group.reduce((s, c) => s + c.concorrentes, 0) / n).toFixed(1)),
    };
  });

  // Sort by income * 0.55 + peaDiaRank * 0.45 so labels map cleanly
  const ordered = [...rawStats].sort((a, b) => b.avgIncome + b.avgPeaDia * 4 - (a.avgIncome + a.avgPeaDia * 4));

  const personaTemplates = [
    {
      name: 'Polo Corporativo & Alta Renda',
      shortName: 'Polo A / PEA-Dia',
      description: 'Concentração de renda elevada e intenso fluxo diurno de trabalhadores e serviços.',
      recommendedAction: 'Priorizar mix premium, ticket alto e operação de alto giro em horário comercial.',
    },
    {
      name: 'Eixo Residencial Qualificado',
      shortName: 'Residencial B1/A',
      description: 'Bairros de alto poder aquisitivo com menor pressão concorrencial e demanda recorrente.',
      recommendedAction: 'Expandir com foco em fidelização de vizinhança, conveniência e entrega local.',
    },
    {
      name: 'Corredor Comercial de Alto Fluxo',
      shortName: 'Comércio Popular',
      description: 'Grande circulação diurna e densidade popular; exige atenção à Armadilha 1 para tickets altos.',
      recommendedAction: 'Adequar portfólio para volume, giro rápido e precificação competitiva.',
    },
    {
      name: 'Fronteira de Expansão & Baixa Saturação',
      shortName: 'Fronteira / Expansão',
      description: 'Áreas de adensamento residencial com baixa concorrência e aluguéis mais acessíveis.',
      recommendedAction: 'Avaliar abertura oportunista (Pulverizar) ou cobertura de vendas para ganho de share.',
    },
  ];

  // Assign personas to each cluster id
  const kToMeta = new Map<number, TerritorialClusterSummary>();
  ordered.forEach((stat, rankIdx) => {
    const tpl = personaTemplates[rankIdx];
    kToMeta.set(stat.k, {
      id: rankIdx,
      name: tpl.name,
      shortName: tpl.shortName,
      color: CLUSTER_COLORS[rankIdx],
      description: tpl.description,
      recommendedAction: tpl.recommendedAction,
      cellCount: stat.count,
      sharePct: Math.round((stat.count / cells.length) * 100),
      avgScore: stat.avgScore,
      avgIncome: stat.avgIncome,
      avgPeaDia: stat.avgPeaDia,
      avgResidente: stat.avgResidente,
      avgCompetitors: stat.avgCompetitors,
    });
  });

  // Mutate cells with finalized ordered clusterId & clusterName
  for (let i = 0; i < cells.length; i++) {
    const meta = kToMeta.get(assignments[i]);
    if (meta) {
      cells[i].clusterId = meta.id;
      cells[i].clusterName = meta.name;
    }
  }

  return Array.from(kToMeta.values()).sort((a, b) => a.id - b.id);
}

/**
 * Generates real Uber H3 hexagons covering the city's active study anchors:
 * Res 8 (~460m - Bairro/Macro), Res 9 (~174m - Setor Censitário), Res 10 (~66-75m - Quarteirão Geofusion).
 */
export function generateCityH3Grid(
  city: CityPreset,
  config: StudyConfig,
  extraPoints: { lat: number; lng: number }[] = []
): { cells: H3HexCell[]; clusters: TerritorialClusterSummary[] } {
  const res = config.resolution;
  const diskRadius = res === 10 ? 5 : res === 9 ? 4 : 3;
  const uniqueCells = new Set<string>();

  for (const anchor of city.anchors) {
    const centerCell = latLngToCell(anchor.lat, anchor.lng, res);
    for (const h of gridDisk(centerCell, diskRadius)) {
      uniqueCells.add(h);
    }
  }

  for (const pt of extraPoints) {
    const centerCell = latLngToCell(pt.lat, pt.lng, res);
    for (const h of gridDisk(centerCell, res === 10 ? 3 : 2)) {
      uniqueCells.add(h);
    }
  }

  const areaScale = res === 10 ? 0.22 : res === 9 ? 1.0 : 4.2;

  const totalW =
    config.weights.demografia +
      config.weights.renda +
      config.weights.pois +
      config.weights.concorrencia +
      config.weights.acessibilidade || 1;
  const wDemo = config.weights.demografia / totalW;
  const wRenda = config.weights.renda / totalW;
  const wPois = config.weights.pois / totalW;
  const wConc = config.weights.concorrencia / totalW;
  const wAcess = config.weights.acessibilidade / totalW;

  const cells: H3HexCell[] = [];

  for (const h3Index of uniqueCells) {
    const [lat, lng] = cellToLatLng(h3Index);
    const boundary = cellToBoundary(h3Index) as [number, number][];

    let weightSum = 0;
    let resDensity = 0;
    let daytimeWork = 0;
    let avgIncome = 0;
    let abepScore = 0;
    let poiIntensity = 0;
    let competitorIntensity = 0;
    let roadAccess = 0;

    let nearestDist = Infinity;
    let nearestDistrict = city.anchors[0]?.name ?? city.name;

    for (const anchor of city.anchors) {
      const dist = haversineKm(lat, lng, anchor.lat, anchor.lng);
      if (dist < nearestDist) {
        nearestDist = dist;
        nearestDistrict = anchor.name;
      }
      const sigma = Math.max(anchor.radiusKm, 0.9);
      const influence = Math.exp(-(dist * dist) / (2 * sigma * sigma));
      weightSum += influence;
      resDensity += anchor.resDensity * influence;
      daytimeWork += anchor.daytimeWork * influence;
      avgIncome += anchor.avgIncome * influence;
      abepScore += anchor.abepScore * influence;
      poiIntensity += anchor.poiIntensity * influence;
      competitorIntensity += anchor.competitorIntensity * influence;
      roadAccess += anchor.roadAccess * influence;
    }

    const n1 = (hashH3(h3Index, 11) - 0.5) * 0.16;
    const n2 = (hashH3(h3Index, 29) - 0.5) * 0.18;
    const n3 = (hashH3(h3Index, 47) - 0.5) * 0.14;

    const norm = Math.max(weightSum, 0.12);
    const falloff = Math.min(1, weightSum * 1.15);

    const effResDensity = Math.max(0.12, Math.min(1, (resDensity / norm) * (0.45 + 0.55 * falloff) + n1));
    const effDaytimeWork = Math.max(0.08, Math.min(1, (daytimeWork / norm) * (0.35 + 0.65 * falloff) + n2));
    const effIncome = Math.round(Math.max(1650, (avgIncome / norm) * (1 + n1 * 0.85)));
    const effAbepPoints = Math.round(Math.max(12, Math.min(68, (abepScore / norm) * (1 + n3 * 0.7))));
    const effPois = Math.max(0.05, Math.min(1, (poiIntensity / norm) * (0.3 + 0.7 * falloff) + n2));
    const effComp = Math.max(0.04, Math.min(1, (competitorIntensity / norm) * (0.25 + 0.75 * falloff) + n3));
    const effAccess = Math.max(0.18, Math.min(1, (roadAccess / norm) * (0.4 + 0.6 * falloff) + n1 * 0.5));

    const cityDensityMult = city.id === 'sao-paulo-sp' ? 2.4 : city.state === 'SP' ? 1.45 : 1.05;

    const populacaoResidente = Math.max(
      18,
      Math.round(effResDensity * 1450 * cityDensityMult * areaScale)
    );
    const trabalhadoresDiurnos = Math.max(
      12,
      Math.round(effDaytimeWork * 2150 * cityDensityMult * areaScale)
    );
    const residentesInativos = Math.round(populacaoResidente * 0.34);
    const peaDia = trabalhadoresDiurnos + residentesInativos;

    const poisCnefe = Math.max(2, Math.round(effPois * 185 * cityDensityMult * areaScale));
    const concorrentes = Math.max(
      0,
      Math.round(effComp * 14 * (res === 10 ? 0.45 : res === 8 ? 2.6 : 1))
    );
    const acessibilidade = Math.round(effAccess * 100);

    const classeAbep = classifyAbep(effAbepPoints);
    const classeFgv = classifyFgv(effIncome);
    const targetAlignmentPct = computeTargetAlignment(classeAbep, classeFgv, config);

    const activePop =
      config.demographicBase === 'pea_dia'
        ? peaDia
        : config.demographicBase === 'residente'
          ? populacaoResidente
          : Math.round(peaDia * 0.5 + populacaoResidente * 0.5);

    const publicoAlvoEstimado = Math.round(activePop * (targetAlignmentPct / 100));

    const demoCap = (config.demographicBase === 'pea_dia' ? 2200 : 1400) * cityDensityMult * areaScale;
    const rawDemoScore = Math.min(100, Math.round((activePop / demoCap) * 100));
    const subDemo = Math.round(rawDemoScore * 0.45 + targetAlignmentPct * 0.55);

    const incomeNorm = Math.min(100, Math.round((effIncome / 24000) * 100));
    const subRenda = Math.round(targetAlignmentPct * 0.72 + incomeNorm * 0.28);

    const subPois = Math.min(100, Math.round(effPois * 100));
    const subConc =
      config.competitionMode === 'confrontar'
        ? Math.min(100, Math.round(effComp * 100))
        : Math.max(8, Math.round((1 - effComp * 0.85) * 100));
    const subAcess = acessibilidade;

    const score = Math.max(
      1,
      Math.min(
        99,
        Math.round(
          subDemo * wDemo +
            subRenda * wRenda +
            subPois * wPois +
            subConc * wConc +
            subAcess * wAcess
        )
      )
    );

    cells.push({
      h3Index,
      lat,
      lng,
      boundary,
      nearestDistrict,
      populacaoResidente,
      trabalhadoresDiurnos,
      residentesInativos,
      peaDia,
      rendaMedia: effIncome,
      pontuacaoAbep: effAbepPoints,
      classeAbep,
      classeFgv,
      poisCnefe,
      concorrentes,
      acessibilidade,
      targetAlignmentPct,
      publicoAlvoEstimado,
      score,
      breakdown: {
        demografia: subDemo,
        renda: subRenda,
        pois: subPois,
        concorrencia: subConc,
        acessibilidade: subAcess,
      },
      clusterId: 0,
      clusterName: '',
    });
  }

  const clusters = clusterH3Cells(cells);
  return { cells, clusters };
}

/** Extracts numeric value for a thematic map layer */
export function getCellMetricValue(cell: H3HexCell, layer: MapMetricLayer): number {
  switch (layer) {
    case 'score':
      return cell.score;
    case 'huff_probability':
      return cell.huffProbabilityPct ?? 0;
    case 'pea_dia':
      return cell.peaDia;
    case 'populacao_residente':
      return cell.populacaoResidente;
    case 'renda_media':
      return cell.rendaMedia;
    case 'pois_cnefe':
      return cell.poisCnefe;
    case 'concorrentes':
      return cell.concorrentes;
    case 'acessibilidade':
      return cell.acessibilidade;
    case 'segmento_cluster':
      return cell.clusterId;
  }
}

/**
 * Exact 1D Jenks Natural Breaks (Fisher-Jenks dynamic programming) for k=5 classes.
 * Minimizes within-class variance so real spatial clusters stand out cleanly.
 */
function computeJenksBreaks5(sorted: number[]): [number, number, number, number] {
  const n = sorted.length;
  const k = 5;
  if (n <= k) {
    const min = sorted[0] ?? 0;
    const max = sorted[n - 1] ?? 100;
    const step = (max - min) / 5;
    return [min + step, min + step * 2, min + step * 3, min + step * 4];
  }

  // Subsample evenly if array > 240 to keep real-time slider dragging < 4ms
  const data =
    n > 240
      ? Array.from({ length: 240 }, (_, i) => sorted[Math.floor((i * (n - 1)) / 239)])
      : sorted;
  const m = data.length;

  const lowerClassLimits: number[][] = Array.from({ length: m + 1 }, () =>
    new Array<number>(k + 1).fill(0)
  );
  const varianceCombinations: number[][] = Array.from({ length: m + 1 }, () =>
    new Array<number>(k + 1).fill(Infinity)
  );

  for (let i = 1; i <= k; i++) {
    lowerClassLimits[1][i] = 1;
    varianceCombinations[1][i] = 0;
  }

  for (let l = 2; l <= m; l++) {
    let sum = 0;
    let sumSquares = 0;
    let w = 0;

    for (let u = 1; u <= l; u++) {
      const lowerClassLimit = l - u + 1;
      const val = data[lowerClassLimit - 1];
      w++;
      sum += val;
      sumSquares += val * val;
      const variance = sumSquares - (sum * sum) / w;

      if (lowerClassLimit > 1) {
        for (let j = 2; j <= k; j++) {
          const candidate = variance + varianceCombinations[lowerClassLimit - 1][j - 1];
          if (varianceCombinations[l][j] >= candidate) {
            lowerClassLimits[l][j] = lowerClassLimit;
            varianceCombinations[l][j] = candidate;
          }
        }
      }
    }
    lowerClassLimits[l][1] = 1;
    varianceCombinations[l][1] = sumSquares - (sum * sum) / w;
  }

  const breaks: number[] = [];
  let kClass = m;
  for (let j = k; j >= 2; j--) {
    const id = lowerClassLimits[kClass][j] - 1;
    breaks.unshift(data[Math.max(0, Math.min(m - 1, id))]);
    kClass = lowerClassLimits[kClass][j] - 1;
  }

  return [breaks[0], breaks[1], breaks[2], breaks[3]];
}

/**
 * Computes 5-class choropleth breaks using the selected cartographic method (Aula 2.2).
 */
export function computeClassification(
  values: number[],
  method: ClassificationMethod,
  manualBreaks?: [number, number, number, number]
): ClassificationResult {
  if (values.length === 0) {
    return {
      method,
      breaks: [20, 40, 60, 80],
      min: 0,
      max: 100,
      mean: 50,
      stdDev: 15,
      counts: [0, 0, 0, 0, 0],
    };
  }

  const sorted = [...values].sort((a, b) => a - b);
  const min = sorted[0];
  const max = sorted[sorted.length - 1];
  const mean = sorted.reduce((s, v) => s + v, 0) / sorted.length;
  const variance =
    sorted.reduce((s, v) => s + (v - mean) * (v - mean), 0) / sorted.length;
  const stdDev = Math.sqrt(variance);

  let breaks: [number, number, number, number];

  if (method === 'equal_interval') {
    const step = (max - min) / 5;
    breaks = [min + step, min + step * 2, min + step * 3, min + step * 4];
  } else if (method === 'quantile') {
    const q = (p: number) => sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * p))];
    breaks = [q(0.2), q(0.4), q(0.6), q(0.8)];
  } else if (method === 'std_dev') {
    breaks = [
      Math.max(min, mean - 1.2 * stdDev),
      Math.max(min, mean - 0.4 * stdDev),
      Math.min(max, mean + 0.4 * stdDev),
      Math.min(max, mean + 1.2 * stdDev),
    ];
  } else if (method === 'manual' && manualBreaks) {
    breaks = [...manualBreaks].sort((a, b) => a - b) as [number, number, number, number];
  } else {
    breaks = computeJenksBreaks5(sorted);
  }

  const counts: [number, number, number, number, number] = [0, 0, 0, 0, 0];
  for (const v of sorted) {
    const bin = getClassIndex(v, breaks);
    counts[bin]++;
  }

  const fmtVal = (v: number) => (max - min < 25 ? Number(v.toFixed(1)) : Math.round(v));

  return {
    method,
    breaks: [
      fmtVal(breaks[0]),
      fmtVal(breaks[1]),
      fmtVal(breaks[2]),
      fmtVal(breaks[3]),
    ],
    min: fmtVal(min),
    max: fmtVal(max),
    mean: fmtVal(mean),
    stdDev: fmtVal(stdDev),
    counts,
  };
}

export function getClassIndex(value: number, breaks: [number, number, number, number]): 0 | 1 | 2 | 3 | 4 {
  if (value <= breaks[0]) return 0;
  if (value <= breaks[1]) return 1;
  if (value <= breaks[2]) return 2;
  if (value <= breaks[3]) return 3;
  return 4;
}

/** 5-stop cartographic palettes: Sequential (progressive single-hue teal) vs Diverging (alert-to-high) */
export const SEQUENTIAL_PALETTE = ['#e2f1ef', '#99d5cd', '#4bb5a8', '#158c80', '#0a524c'] as const;
export const DIVERGING_PALETTE = ['#dc2626', '#f97316', '#f59e0b', '#14b8a6', '#0f766e'] as const;

export function getClassifiedColor(
  value: number,
  breaks: [number, number, number, number],
  paletteMode: ColorPaletteMode,
  invert = false
): string {
  const palette = paletteMode === 'sequential' ? SEQUENTIAL_PALETTE : DIVERGING_PALETTE;
  const idx = getClassIndex(value, breaks);
  const finalIdx = invert ? 4 - idx : idx;
  return palette[finalIdx];
}

export function getClusterColor(clusterId: number): string {
  return CLUSTER_COLORS[clusterId % CLUSTER_COLORS.length];
}

export function calculateCircleOverlap(
  r1: number,
  r2: number,
  d: number
): { overlapPctA: number; overlapPctB: number } {
  if (d >= r1 + r2) return { overlapPctA: 0, overlapPctB: 0 };

  const area1 = Math.PI * r1 * r1;
  const area2 = Math.PI * r2 * r2;

  if (d <= Math.abs(r1 - r2)) {
    const smaller = Math.min(area1, area2);
    return {
      overlapPctA: Math.round((smaller / area1) * 100),
      overlapPctB: Math.round((smaller / area2) * 100),
    };
  }

  const part1 =
    r1 * r1 * Math.acos(Math.max(-1, Math.min(1, (d * d + r1 * r1 - r2 * r2) / (2 * d * r1))));
  const part2 =
    r2 * r2 * Math.acos(Math.max(-1, Math.min(1, (d * d + r2 * r2 - r1 * r1) / (2 * d * r2))));
  const part3 =
    0.5 * Math.sqrt(Math.max(0, (-d + r1 + r2) * (d + r1 - r2) * (d - r1 + r2) * (d + r1 + r2)));

  const intersectionArea = part1 + part2 - part3;

  return {
    overlapPctA: Math.min(100, Math.round((intersectionArea / area1) * 100)),
    overlapPctB: Math.min(100, Math.round((intersectionArea / area2) * 100)),
  };
}

export function computeStoreOverlaps(stores: ExistingStore[]): TerritoryOverlap[] {
  const overlaps: TerritoryOverlap[] = [];

  for (let i = 0; i < stores.length; i++) {
    for (let j = i + 1; j < stores.length; j++) {
      const storeA = stores[i];
      const storeB = stores[j];
      const distanceKm = haversineKm(storeA.lat, storeA.lng, storeB.lat, storeB.lng);
      const { overlapPctA, overlapPctB } = calculateCircleOverlap(
        storeA.radiusKm,
        storeB.radiusKm,
        distanceKm
      );
      const maxOverlapPercent = Math.max(overlapPctA, overlapPctB);

      if (maxOverlapPercent > 0) {
        overlaps.push({
          id: `${storeA.id}__${storeB.id}`,
          storeA,
          storeB,
          distanceKm: Number(distanceKm.toFixed(2)),
          overlapPercentA: overlapPctA,
          overlapPercentB: overlapPctB,
          maxOverlapPercent,
          severity: maxOverlapPercent >= 35 ? 'alta' : maxOverlapPercent >= 15 ? 'media' : 'baixa',
        });
      }
    }
  }

  return overlaps.sort((a, b) => b.maxOverlapPercent - a.maxOverlapPercent);
}

export function buildStreetViewUrl(lat: number, lng: number): string {
  return `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${lat.toFixed(6)},${lng.toFixed(6)}`;
}

export function buildGoogleMapsUrl(lat: number, lng: number): string {
  return `https://www.google.com/maps/search/?api=1&query=${lat.toFixed(6)},${lng.toFixed(6)}`;
}

export function buildOsmUrl(lat: number, lng: number): string {
  return `https://www.openstreetmap.org/?mlat=${lat.toFixed(6)}&mlon=${lng.toFixed(6)}#map=17/${lat.toFixed(6)}/${lng.toFixed(6)}`;
}

function buildFourPsDiagnosis(
  cell: H3HexCell,
  catchmentTarget: number,
  catchmentCompetitors: number,
  cannibalizationRiskPct: number,
  config: StudyConfig
): FourPsDiagnosis {
  const activeClass = config.criterion === 'abep' ? cell.classeAbep : cell.classeFgv;
  const targetClass =
    config.criterion === 'abep' ? config.targetClassAbep : config.targetClassFgv;

  const isHigherRealClass =
    config.criterion === 'abep'
      ? ABEP_RANK[cell.classeAbep] > ABEP_RANK[config.targetClassAbep] + 1
      : FGV_RANK[cell.classeFgv] > FGV_RANK[config.targetClassFgv] + 1;

  const isLowerRealClass =
    config.criterion === 'abep'
      ? ABEP_RANK[cell.classeAbep] < ABEP_RANK[config.targetClassAbep] - 1
      : FGV_RANK[cell.classeFgv] < FGV_RANK[config.targetClassFgv] - 1;

  const pracaStatus: 'favoravel' | 'atencao' | 'critico' =
    cannibalizationRiskPct >= 35
      ? 'critico'
      : cell.breakdown.demografia >= 68
        ? 'favoravel'
        : 'atencao';
  const pracaSummary =
    cannibalizationRiskPct >= 35
      ? `Sobreposição de ${cannibalizationRiskPct}% com unidade da rede; risco de canibalização e meta inflada.`
      : cell.breakdown.demografia >= 68
        ? `Demanda consistente (${catchmentTarget.toLocaleString('pt-BR')} pessoas do público-alvo no entorno) com espaço para captura.`
        : `Volume moderado de público-alvo; calibre metas de venda para evitar expectativa inchada.`;

  const produtoStatus: 'favoravel' | 'atencao' | 'critico' =
    cell.targetAlignmentPct >= 70
      ? 'favoravel'
      : cell.targetAlignmentPct >= 40
        ? 'atencao'
        : 'critico';
  const produtoSummary =
    cell.targetAlignmentPct >= 70
      ? `Forte aderência do mix: território predominante Classe ${activeClass} casa diretamente com o público-alvo ${targetClass}.`
      : `Aderência parcial (${cell.targetAlignmentPct}%): adapte sortimento e linha de entrada ao perfil real Classe ${activeClass}.`;

  let precoStatus: 'favoravel' | 'atencao' | 'critico' = 'favoravel';
  let mismatchAlert: string | null = null;
  let precoSummary = `Posicionamento de preço compatível com renda média de R$ ${cell.rendaMedia.toLocaleString('pt-BR')}/mês.`;

  if (isHigherRealClass) {
    precoStatus = 'critico';
    mismatchAlert = `Desalinhamento de Preço: alvo configurado em Classe ${targetClass}, mas o território real é Classe ${activeClass}. Preço "popular" pode afastar o cliente certo.`;
    precoSummary = `Território com poder aquisitivo acima do alvo (${activeClass} vs. ${targetClass}). Revise precificação e percepção de valor.`;
  } else if (isLowerRealClass) {
    precoStatus = 'critico';
    mismatchAlert = `Teto de Renda: alvo configurado em Classe ${targetClass}, porém o entorno é Classe ${activeClass} (R$ ${cell.rendaMedia.toLocaleString('pt-BR')}/mês). Risco de rejeição por ticket elevado.`;
    precoSummary = `Ticket alvo acima da capacidade média local. Exige revisão de preço ou troca de endereço.`;
  } else if (cell.targetAlignmentPct < 70) {
    precoStatus = 'atencao';
    precoSummary = `Faixa intermediária entre ${activeClass} e ${targetClass}; teste elasticidade com portfólio escalonado.`;
  }

  const propagandaStatus: 'favoravel' | 'atencao' | 'critico' =
    config.competitionMode === 'confrontar'
      ? catchmentCompetitors >= 10
        ? 'favoravel'
        : 'atencao'
      : cell.peaDia > cell.populacaoResidente * 1.25
        ? 'favoravel'
        : 'atencao';
  const propagandaSummary =
    config.competitionMode === 'confrontar'
      ? `Estratégia de confronto direto: ${catchmentCompetitors} concorrentes no entorno permitem mídia geolocalizada de captura imediata.`
      : cell.peaDia > cell.populacaoResidente * 1.25
        ? `Forte fluxo diurno (PEA-Dia ${Math.round((cell.peaDia / Math.max(1, cell.populacaoResidente)) * 100)}% da pop. residente): priorize fachada, OOH diurno e mídia em horário comercial.`
        : `Perfil mais residencial: direcione mídia local e campanhas de recorrência no raio de vizinhança.`;

  return {
    praca: {
      status: pracaStatus,
      summary: pracaSummary,
      metricLabel: `${catchmentTarget.toLocaleString('pt-BR')} alvo no raio`,
    },
    produto: {
      status: produtoStatus,
      summary: produtoSummary,
      metricLabel: `${cell.targetAlignmentPct}% aderência`,
    },
    preco: {
      status: precoStatus,
      summary: precoSummary,
      mismatchAlert,
    },
    propaganda: {
      status: propagandaStatus,
      summary: propagandaSummary,
      metricLabel: `${catchmentCompetitors} concorrentes no entorno`,
    },
  };
}

export function evaluateCandidates(
  candidates: CandidatePoint[],
  grid: H3HexCell[],
  stores: ExistingStore[],
  config: StudyConfig
): EvaluatedCandidate[] {
  const cellMap = new Map<string, H3HexCell>();
  for (const c of grid) {
    cellMap.set(c.h3Index, c);
  }

  let avgRevenuePerScore = 4400;
  if (stores.length > 0) {
    let totalRatio = 0;
    let counted = 0;
    for (const st of stores) {
      const stH3 = latLngToCell(st.lat, st.lng, config.resolution);
      const stCell = cellMap.get(stH3);
      if (stCell && stCell.score > 0) {
        totalRatio += st.monthlyRevenue / stCell.score;
        counted++;
      }
    }
    if (counted > 0) {
      avgRevenuePerScore = totalRatio / counted;
    }
  }

  const evaluated: EvaluatedCandidate[] = candidates.map((cand) => {
    const h3Index = latLngToCell(cand.lat, cand.lng, config.resolution);
    const directCell = cellMap.get(h3Index);

    let cell = directCell;
    if (!cell && grid.length > 0) {
      let bestDist = Infinity;
      for (const g of grid) {
        const d = haversineKm(cand.lat, cand.lng, g.lat, g.lng);
        if (d < bestDist) {
          bestDist = d;
          cell = g;
        }
      }
    }

    const ringRadius = config.resolution === 10 ? 3 : config.resolution === 9 ? 2 : 1;
    const ringIndexes = gridDisk(h3Index, ringRadius);
    let catchmentPopulation = 0;
    let catchmentPeaDia = 0;
    let catchmentTargetAudience = 0;
    let catchmentPois = 0;
    let catchmentCompetitors = 0;
    let incomeWeightedSum = 0;
    let matchedCells = 0;

    for (const idx of ringIndexes) {
      const rc = cellMap.get(idx);
      if (rc) {
        catchmentPopulation += rc.populacaoResidente;
        catchmentPeaDia += rc.peaDia;
        catchmentTargetAudience += rc.publicoAlvoEstimado;
        catchmentPois += rc.poisCnefe;
        catchmentCompetitors += rc.concorrentes;
        incomeWeightedSum += rc.rendaMedia;
        matchedCells++;
      }
    }

    const safeCell: H3HexCell = cell ?? {
      h3Index,
      lat: cand.lat,
      lng: cand.lng,
      boundary: cellToBoundary(h3Index) as [number, number][],
      nearestDistrict: cand.neighborhood || 'Área Externa',
      populacaoResidente: 450,
      trabalhadoresDiurnos: 380,
      residentesInativos: 150,
      peaDia: 530,
      rendaMedia: 6500,
      pontuacaoAbep: 32,
      classeAbep: 'B2',
      classeFgv: 'C',
      poisCnefe: 45,
      concorrentes: 4,
      acessibilidade: 72,
      targetAlignmentPct: 60,
      publicoAlvoEstimado: 318,
      score: 62,
      breakdown: { demografia: 60, renda: 62, pois: 58, concorrencia: 66, acessibilidade: 72 },
      clusterId: 3,
      clusterName: 'Fronteira de Expansão & Baixa Saturação',
    };

    if (matchedCells === 0) {
      catchmentPopulation = safeCell.populacaoResidente * 7;
      catchmentPeaDia = safeCell.peaDia * 7;
      catchmentTargetAudience = safeCell.publicoAlvoEstimado * 7;
      catchmentPois = safeCell.poisCnefe * 7;
      catchmentCompetitors = safeCell.concorrentes * 5;
      incomeWeightedSum = safeCell.rendaMedia;
      matchedCells = 1;
    }

    const avgCatchmentIncome = Math.round(incomeWeightedSum / matchedCells);

    let nearestStore: ExistingStore | null = null;
    let nearestStoreDistanceKm: number | null = null;
    let cannibalizationRiskPct = 0;

    for (const st of stores) {
      const dist = haversineKm(cand.lat, cand.lng, st.lat, st.lng);
      if (nearestStoreDistanceKm === null || dist < nearestStoreDistanceKm) {
        nearestStoreDistanceKm = Number(dist.toFixed(2));
        nearestStore = st;
      }
      const { overlapPctA } = calculateCircleOverlap(1.5, st.radiusKm, dist);
      if (overlapPctA > cannibalizationRiskPct) {
        cannibalizationRiskPct = overlapPctA;
      }
    }

    const cannibalPenalty = 1 - (cannibalizationRiskPct / 100) * 0.42;
    const alignmentFactor = 0.72 + (safeCell.targetAlignmentPct / 100) * 0.42;
    const estimatedMonthlyRevenue =
      Math.round((safeCell.score * avgRevenuePerScore * cannibalPenalty * alignmentFactor) / 1000) *
      1000;

    const revenuePerSqm =
      cand.areaSqm && cand.areaSqm > 0 ? Math.round(estimatedMonthlyRevenue / cand.areaSqm) : null;

    const geocodingPrecision: GeocodingPrecision =
      cand.geocodingPrecision ?? inferGeocodingPrecision(cand.address);
    const precisionMeta = GEOCODING_PRECISION_META[geocodingPrecision];
    const geocodingWarning =
      precisionMeta.riskLevel !== 'baixa'
        ? `${precisionMeta.label}: ${precisionMeta.note}`
        : null;

    let trap1Warning: string | null = null;
    if (
      safeCell.targetAlignmentPct < 45 &&
      (safeCell.peaDia > 320 || safeCell.populacaoResidente > 280)
    ) {
      trap1Warning = `Armadilha 1 detectada: fluxo alto (${safeCell.peaDia.toLocaleString('pt-BR')} PEA-Dia na célula), porém apenas ${safeCell.targetAlignmentPct}% de aderência ao público-alvo selecionado. Contar gente não é contar o público certo.`;
    }

    const trap2Comparison = `ABEP Critério Brasil: Classe ${safeCell.classeAbep} (${safeCell.pontuacaoAbep} pts · ${ABEP_CLASS_INFO[safeCell.classeAbep].pointsRange}) | FGV Social 2024: Classe ${safeCell.classeFgv} (R$ ${safeCell.rendaMedia.toLocaleString('pt-BR')}/mês · ${FGV_CLASS_INFO[safeCell.classeFgv].incomeRange}).`;

    const fourPs = buildFourPsDiagnosis(
      safeCell,
      catchmentTargetAudience,
      catchmentCompetitors,
      cannibalizationRiskPct,
      config
    );

    return {
      ...cand,
      rank: 0,
      h3Index,
      cell: safeCell,
      geocodingPrecision,
      geocodingWarning,
      catchmentPopulation,
      catchmentPeaDia,
      catchmentTargetAudience,
      catchmentPois,
      catchmentCompetitors,
      avgCatchmentIncome,
      nearestStore,
      nearestStoreDistanceKm,
      cannibalizationRiskPct,
      estimatedMonthlyRevenue,
      revenuePerSqm,
      streetViewUrl: buildStreetViewUrl(cand.lat, cand.lng),
      googleMapsUrl: buildGoogleMapsUrl(cand.lat, cand.lng),
      osmUrl: buildOsmUrl(cand.lat, cand.lng),
      trap1Warning,
      trap2Comparison,
      fourPs,
    };
  });

  evaluated.sort((a, b) => b.cell.score - a.cell.score);
  evaluated.forEach((item, index) => {
    item.rank = index + 1;
  });

  return evaluated;
}

export function exportH3ToGeoJSON(grid: H3HexCell[], city: CityPreset, config: StudyConfig): string {
  const features = grid.map((cell) => {
    const ring = cell.boundary.map(([lat, lng]) => [Number(lng.toFixed(6)), Number(lat.toFixed(6))]);
    if (ring.length > 0) {
      ring.push(ring[0]);
    }
    return {
      type: 'Feature',
      properties: {
        h3_index: cell.h3Index,
        h3_resolution: config.resolution,
        municipio: city.name,
        uf: city.state,
        codigo_ibge: city.ibgeCode,
        distrito_ref: cell.nearestDistrict,
        cluster_segmento: cell.clusterName,
        score_ponderado: cell.score,
        populacao_censo22: cell.populacaoResidente,
        trabalhadores_diurnos: cell.trabalhadoresDiurnos,
        residentes_inativos: cell.residentesInativos,
        pea_dia: cell.peaDia,
        publico_alvo_est: cell.publicoAlvoEstimado,
        aderencia_alvo_pct: cell.targetAlignmentPct,
        renda_media_brl: cell.rendaMedia,
        abep_pontos: cell.pontuacaoAbep,
        classe_abep: cell.classeAbep,
        classe_fgv_2024: cell.classeFgv,
        criterio_ativo: config.criterion,
        classificacao_cor: config.classificationMethod,
        pois_cnefe_osm: cell.poisCnefe,
        concorrentes: cell.concorrentes,
        acessibilidade_viaria: cell.acessibilidade,
        huff_prob_pct: cell.huffProbabilityPct ?? 0,
        huff_clientes_est: cell.huffExpectedCustomers ?? 0,
      },
      geometry: {
        type: 'Polygon',
        coordinates: [ring],
      },
    };
  });

  return JSON.stringify(
    {
      type: 'FeatureCollection',
      name: `grade_h3_res${config.resolution}_${city.id}`,
      crs: { type: 'name', properties: { name: 'urn:ogc:def:crs:OGC:1.3:CRS84' } },
      features,
    },
    null,
    2
  );
}

export function formatBRL(val: number): string {
  return val.toLocaleString('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    maximumFractionDigits: 0,
  });
}

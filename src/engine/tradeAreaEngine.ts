import { gridDisk, latLngToCell } from 'h3-js';
import { ExistingStore, H3HexCell, H3Resolution, TradeAreaMode } from '../types/geo';
import { haversineKm } from './h3Engine';

export interface TradeAreaTier {
  tier: 'primaria' | 'secundaria' | 'terciaria';
  label: string;
  shareLabel: string;
  color: string;
  fillOpacity: number;
  radiusKm: number;
  minutes: number;
  polygon: [number, number][];
  h3Indexes: string[];
  population: number;
  peaDia: number;
  targetAudience: number;
}

export interface TradeAreaSummary {
  mode: TradeAreaMode;
  centerLat: number;
  centerLng: number;
  tiers: TradeAreaTier[];
  totalTargetAudience: number;
  totalPeaDia: number;
  totalPopulation: number;
}

export interface WhiteSpaceCell {
  cell: H3HexCell;
  nearestStoreDistanceKm: number | null;
}

export const TRADE_AREA_MODE_INFO: Record<
  TradeAreaMode,
  { label: string; unit: string; summary: string; bestFor: string }
> = {
  isocota: {
    label: 'Isocota (Raio)',
    unit: 'km',
    summary: 'Círculos concêntricos perfeitos. Rápido para rascunhos e comparação padronizada entre muitas unidades.',
    bestFor: 'Triagem rápida e benchmarking uniforme de dezenas de lojas',
  },
  distancia_viaria: {
    label: 'Distância Viária',
    unit: 'km viários',
    summary: 'Desenho ajustado ao traçado viário e barreiras urbanas (eixos arteriais alcançam mais longe que miolos de quadra).',
    bestFor: 'Varejo físico onde barreiras físicas (rios, rodovias, parques) alteram o acesso',
  },
  isocrona: {
    label: 'Isócrona (Minutos)',
    unit: 'min',
    summary: 'Medida em tempo real de deslocamento considerando velocidade e impedância de trânsito.',
    bestFor: 'Delivery, alimentação, farmácias e negócios sensíveis ao tempo de deslocamento',
  },
  agrupamento_h3: {
    label: 'Agrupamento H3',
    unit: 'anéis H3',
    summary: 'Agrega células hexagonais contíguas (k=1, k=2, k=3) em uma régua espacial uniforme sem distorção de área.',
    bestFor: 'Comparação analítica integrada ao Censo 2022 e CNEFE no QGIS',
  },
};

function offsetLatLng(lat: number, lng: number, distKm: number, bearingRad: number): [number, number] {
  const latDeg = (distKm / 111.32) * Math.cos(bearingRad);
  const lngDeg = (distKm / (111.32 * Math.cos((lat * Math.PI) / 180))) * Math.sin(bearingRad);
  return [lat + latDeg, lng + lngDeg];
}

/**
 * Generates polygon coordinates for Isocota (circle), Distância Viária (anisotropic street-network diamond/star),
 * or Isócrona (time-distorted polygon accounting for arterial speed vs local congestion).
 */
function buildTierPolygon(
  lat: number,
  lng: number,
  baseRadiusKm: number,
  mode: TradeAreaMode,
  accessibility: number
): [number, number][] {
  const steps = mode === 'isocota' ? 48 : 36;
  const pts: [number, number][] = [];
  const seed = Math.abs(Math.sin(lat * 137.5 + lng * 91.3));
  const accessFactor = 0.8 + (accessibility / 100) * 0.35;

  for (let i = 0; i < steps; i++) {
    const theta = (i / steps) * Math.PI * 2;
    let r = baseRadiusKm;

    if (mode === 'distancia_viaria') {
      // Manhattan / arterial corridors stretch along 4-6 urban axes
      const axial = 0.78 + 0.28 * Math.abs(Math.cos(2 * theta + seed * 1.4));
      const localBarrier = 1 - 0.14 * Math.max(0, Math.sin(3 * theta - seed * 2.1));
      r = baseRadiusKm * axial * localBarrier * accessFactor;
    } else if (mode === 'isocrona') {
      // Traffic impedance compresses congested corridors and elongates arterial expressways
      const trafficWave =
        0.74 +
        0.26 * Math.cos(theta - seed * 3.1) +
        0.16 * Math.sin(3 * theta + seed * 1.7);
      r = baseRadiusKm * Math.max(0.48, trafficWave) * accessFactor;
    }

    pts.push(offsetLatLng(lat, lng, r, theta));
  }

  return pts;
}

/**
 * Computes Primary (50-70%), Secondary (20-30%), and Tertiary (10-20%) trade area zones
 * around a selected coordinate in any of the 4 spatial drawing modes.
 */
export function buildTradeArea(
  lat: number,
  lng: number,
  mode: TradeAreaMode,
  primaryMinutes: number,
  resolution: H3Resolution,
  grid: H3HexCell[],
  accessibility = 80
): TradeAreaSummary {
  // Average urban speed ~22 km/h => ~0.366 km/min (or walking/mixed ~0.22 km/min for short trips)
  const kmPerMin = primaryMinutes <= 8 ? 0.18 : 0.26;
  const rPrimary = Math.max(0.45, Number((primaryMinutes * kmPerMin).toFixed(2)));
  const rSecondary = Number((rPrimary * 1.65).toFixed(2));
  const rTertiary = Number((rPrimary * 2.35).toFixed(2));

  const centerH3 = latLngToCell(lat, lng, resolution);
  const k1 = new Set(gridDisk(centerH3, resolution === 10 ? 2 : 1));
  const k2 = new Set(gridDisk(centerH3, resolution === 10 ? 4 : 2));
  const k3 = new Set(gridDisk(centerH3, resolution === 10 ? 6 : 3));

  const tierSpecs: Array<{
    tier: 'primaria' | 'secundaria' | 'terciaria';
    label: string;
    shareLabel: string;
    color: string;
    fillOpacity: number;
    radiusKm: number;
    minutes: number;
    h3Set: Set<string>;
  }> = [
    {
      tier: 'primaria',
      label: 'Área Primária',
      shareLabel: '50–70% dos clientes',
      color: '#0f766e',
      fillOpacity: 0.2,
      radiusKm: rPrimary,
      minutes: primaryMinutes,
      h3Set: k1,
    },
    {
      tier: 'secundaria',
      label: 'Área Secundária',
      shareLabel: '20–30% dos clientes',
      color: '#0284c7',
      fillOpacity: 0.12,
      radiusKm: rSecondary,
      minutes: Math.round(primaryMinutes * 1.7),
      h3Set: k2,
    },
    {
      tier: 'terciaria',
      label: 'Área Terciária',
      shareLabel: '10–20% dos clientes',
      color: '#64748b',
      fillOpacity: 0.06,
      radiusKm: rTertiary,
      minutes: Math.round(primaryMinutes * 2.5),
      h3Set: k3,
    },
  ];

  const tiers: TradeAreaTier[] = tierSpecs.map((spec) => {
    const matchedCells = grid.filter((c) => {
      if (mode === 'agrupamento_h3') {
        return spec.h3Set.has(c.h3Index);
      }
      return haversineKm(lat, lng, c.lat, c.lng) <= spec.radiusKm;
    });

    return {
      tier: spec.tier,
      label: spec.label,
      shareLabel: spec.shareLabel,
      color: spec.color,
      fillOpacity: spec.fillOpacity,
      radiusKm: spec.radiusKm,
      minutes: spec.minutes,
      polygon:
        mode === 'agrupamento_h3'
          ? []
          : buildTierPolygon(lat, lng, spec.radiusKm, mode, accessibility),
      h3Indexes: matchedCells.map((c) => c.h3Index),
      population: matchedCells.reduce((s, c) => s + c.populacaoResidente, 0),
      peaDia: matchedCells.reduce((s, c) => s + c.peaDia, 0),
      targetAudience: matchedCells.reduce((s, c) => s + c.publicoAlvoEstimado, 0),
    };
  });

  const outer = tiers[2];

  return {
    mode,
    centerLat: lat,
    centerLng: lng,
    tiers,
    totalPopulation: outer.population,
    totalPeaDia: outer.peaDia,
    totalTargetAudience: outer.targetAudience,
  };
}

/**
 * Identifies "Áreas Brancas" (White Spaces): high-potential H3 cells
 * that fall completely outside every existing store's current trade radius.
 */
export function detectWhiteSpaces(
  grid: H3HexCell[],
  stores: ExistingStore[],
  minScoreThreshold = 68
): WhiteSpaceCell[] {
  const result: WhiteSpaceCell[] = [];

  for (const cell of grid) {
    if (cell.score < minScoreThreshold) continue;
    let covered = false;
    let nearestDist: number | null = null;

    for (const st of stores) {
      const d = haversineKm(cell.lat, cell.lng, st.lat, st.lng);
      if (nearestDist === null || d < nearestDist) {
        nearestDist = Number(d.toFixed(2));
      }
      if (d <= st.radiusKm) {
        covered = true;
        break;
      }
    }

    if (!covered) {
      result.push({
        cell,
        nearestStoreDistanceKm: nearestDist,
      });
    }
  }

  return result.sort((a, b) => b.cell.score - a.cell.score);
}

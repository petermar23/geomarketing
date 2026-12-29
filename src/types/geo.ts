export type StateCode = 'MS' | 'SP';

export type H3Resolution = 8 | 9 | 10;

export type SocioeconomicCriterion = 'abep' | 'fgv';

export type AbepClass = 'A' | 'B1' | 'B2' | 'C1' | 'C2' | 'DE';
export type FgvClass = 'A' | 'B' | 'C' | 'D' | 'E';

export type DemographicBase = 'pea_dia' | 'residente' | 'hibrido';

export type CompetitionMode = 'evitar' | 'confrontar';

export type ClassificationMethod =
  | 'jenks'
  | 'quantile'
  | 'equal_interval'
  | 'std_dev'
  | 'manual';

export type ColorPaletteMode = 'sequential' | 'diverging';

export type GeocodingPrecision =
  | 'coordenadas'
  | 'endereco_completo'
  | 'rua_sem_numero'
  | 'so_cep'
  | 'so_municipio'
  | 'so_rua';

export type TerritorialStrategyId =
  | 'concentrar_midia'
  | 'concentrar_intraurbana'
  | 'pulverizar_oportunidade'
  | 'confrontar_direto';

export type BusinessAreaId =
  | 'expansao'
  | 'vendas'
  | 'marketing_trade'
  | 'rh'
  | 'gestao'
  | 'inteligencia_mercado';

export type MapMetricLayer =
  | 'score'
  | 'huff_probability'
  | 'pea_dia'
  | 'populacao_residente'
  | 'renda_media'
  | 'pois_cnefe'
  | 'concorrentes'
  | 'acessibilidade'
  | 'segmento_cluster';

export type WeightCalibrationMethod = 'manual' | 'ahp' | 'pca';

export type AppView = 'inicio' | 'mapa' | 'comparativo' | 'lojas' | 'estrategia';

export type BusinessUseCaseId =
  | 'creche'
  | 'hotdog_lanchonete'
  | 'academia_bairro'
  | 'cafeteria_padaria'
  | 'farmacia'
  | 'mercado_bairro';

export interface ScoreWeights {
  demografia: number;
  renda: number;
  pois: number;
  concorrencia: number;
  acessibilidade: number;
}

export interface AhpResult {
  weights: ScoreWeights;
  rawVector: number[];
  lambdaMax: number;
  ci: number;
  cr: number;
  isConsistent: boolean;
}

export interface PcaResult {
  weights: ScoreWeights;
  rawLoadings: number[];
  explainedVariancePct: number;
}

export interface HuffCandidateImpact {
  capturedDemand: number;
  marketSharePct: number;
  netNetworkGain: number;
  cannibalizedDemand: number;
  cannibalizationPct: number;
  networkShareBeforePct: number;
  networkShareAfterPct: number;
  maxcapDemand: number;
  competitorCountModeled: number;
}

export interface SpatialAnchor {
  id: string;
  name: string;
  lat: number;
  lng: number;
  radiusKm: number;
  resDensity: number;
  daytimeWork: number;
  avgIncome: number;
  abepScore: number;
  poiIntensity: number;
  competitorIntensity: number;
  roadAccess: number;
  profileLabel: string;
}

export interface ExistingStore {
  id: string;
  cityId: string;
  name: string;
  neighborhood: string;
  lat: number;
  lng: number;
  monthlyRevenue: number;
  avgTicket: number;
  radiusKm: number;
  salesperson: string;
  openedYear: number;
  geocodingPrecision?: GeocodingPrecision;
}

export interface CandidatePoint {
  id: string;
  cityId: string;
  label: string;
  address: string;
  neighborhood: string;
  lat: number;
  lng: number;
  rentEstimate?: number;
  areaSqm?: number;
  notes?: string;
  geocodingPrecision?: GeocodingPrecision;
}

export interface CityPreset {
  id: string;
  name: string;
  state: StateCode;
  ibgeCode: string;
  center: [number, number];
  defaultZoom: number;
  population2022: number;
  cnefeAddresses: number;
  anchors: SpatialAnchor[];
  defaultStores: ExistingStore[];
  defaultCandidates: CandidatePoint[];
}

export interface ScoreBreakdown {
  demografia: number;
  renda: number;
  pois: number;
  concorrencia: number;
  acessibilidade: number;
}

export interface TerritorialClusterSummary {
  id: number;
  name: string;
  shortName: string;
  color: string;
  description: string;
  recommendedAction: string;
  cellCount: number;
  sharePct: number;
  avgScore: number;
  avgIncome: number;
  avgPeaDia: number;
  avgResidente: number;
  avgCompetitors: number;
}

export interface H3HexCell {
  h3Index: string;
  lat: number;
  lng: number;
  boundary: [number, number][];
  nearestDistrict: string;
  populacaoResidente: number;
  trabalhadoresDiurnos: number;
  residentesInativos: number;
  peaDia: number;
  rendaMedia: number;
  pontuacaoAbep: number;
  classeAbep: AbepClass;
  classeFgv: FgvClass;
  poisCnefe: number;
  concorrentes: number;
  acessibilidade: number;
  targetAlignmentPct: number;
  publicoAlvoEstimado: number;
  score: number;
  breakdown: ScoreBreakdown;
  clusterId: number;
  clusterName: string;
  huffProbabilityPct?: number;
  huffExpectedCustomers?: number;
}

export interface ClassificationResult {
  method: ClassificationMethod;
  /** 4 internal cut points splitting values into 5 classes */
  breaks: [number, number, number, number];
  min: number;
  max: number;
  mean: number;
  stdDev: number;
  counts: [number, number, number, number, number];
}

export interface TerritoryOverlap {
  id: string;
  storeA: ExistingStore;
  storeB: ExistingStore;
  distanceKm: number;
  overlapPercentA: number;
  overlapPercentB: number;
  maxOverlapPercent: number;
  severity: 'alta' | 'media' | 'baixa';
}

export interface FourPsDiagnosis {
  praca: {
    status: 'favoravel' | 'atencao' | 'critico';
    summary: string;
    metricLabel: string;
  };
  produto: {
    status: 'favoravel' | 'atencao' | 'critico';
    summary: string;
    metricLabel: string;
  };
  preco: {
    status: 'favoravel' | 'atencao' | 'critico';
    summary: string;
    mismatchAlert: string | null;
  };
  propaganda: {
    status: 'favoravel' | 'atencao' | 'critico';
    summary: string;
    metricLabel: string;
  };
}

export interface EvaluatedCandidate extends CandidatePoint {
  rank: number;
  h3Index: string;
  cell: H3HexCell;
  geocodingPrecision: GeocodingPrecision;
  geocodingWarning: string | null;
  catchmentPopulation: number;
  catchmentPeaDia: number;
  catchmentTargetAudience: number;
  catchmentPois: number;
  catchmentCompetitors: number;
  avgCatchmentIncome: number;
  nearestStore: ExistingStore | null;
  nearestStoreDistanceKm: number | null;
  cannibalizationRiskPct: number;
  estimatedMonthlyRevenue: number;
  revenuePerSqm: number | null;
  streetViewUrl: string;
  googleMapsUrl: string;
  osmUrl: string;
  trap1Warning: string | null;
  trap2Comparison: string;
  fourPs: FourPsDiagnosis;
  huff?: HuffCandidateImpact;
}

export type TradeAreaMode = 'isocota' | 'distancia_viaria' | 'isocrona' | 'agrupamento_h3';

export interface StudyConfig {
  cityId: string;
  resolution: H3Resolution;
  strategy: TerritorialStrategyId;
  businessArea: BusinessAreaId;
  criterion: SocioeconomicCriterion;
  targetClassAbep: AbepClass;
  targetClassFgv: FgvClass;
  demographicBase: DemographicBase;
  competitionMode: CompetitionMode;
  classificationMethod: ClassificationMethod;
  paletteMode: ColorPaletteMode;
  manualBreaks: [number, number, number, number];
  weights: ScoreWeights;
  weightMethod: WeightCalibrationMethod;
  ahpMatrix: number[][];
  huffBeta: number;
  huffCandidateAttr: number;
  activeLayer: MapMetricLayer;
  showHexGrid: boolean;
  showStores: boolean;
  showOverlapZones: boolean;
  showCandidates: boolean;
  showWhiteSpaces: boolean;
  tradeAreaMode: TradeAreaMode;
  tradeAreaPrimaryMinutes: number;
  minViableRevenue: number;
  studyObjective: string;
}

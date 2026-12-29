import { useEffect, useMemo, useState } from 'react';
import {
  BUSINESS_USE_CASES,
  BusinessUseCasePreset,
  CITY_PRESETS,
  TERRITORIAL_STRATEGIES,
} from './data/cities';
import {
  computeClassification,
  computeStoreOverlaps,
  evaluateCandidates,
  exportH3ToGeoJSON,
  generateCityH3Grid,
  getCellMetricValue,
} from './engine/h3Engine';
import {
  DEFAULT_AHP_MATRIX,
  applyHuffModelToStudy,
  calculateAhpWeights,
  calculatePcaWeights,
} from './engine/huffAhpEngine';
import { buildTradeArea, detectWhiteSpaces } from './engine/tradeAreaEngine';
import { BasicGuidedView } from './components/BasicGuidedView';
import { ComparisonView } from './components/ComparisonView';
import { LeftControlRail } from './components/LeftControlRail';
import { MapWorkspace } from './components/MapWorkspace';
import { RightInspector } from './components/RightInspector';
import { StoresOverlapView } from './components/StoresOverlapView';
import { StrategyMatrixView } from './components/StrategyMatrixView';
import { TopBar } from './components/TopBar';
import {
  AppView,
  BusinessUseCaseId,
  CandidatePoint,
  ExistingStore,
  GeocodingPrecision,
  H3HexCell,
  ScoreWeights,
  StudyConfig,
  TerritorialStrategyId,
} from './types/geo';
import { downloadTextFile, generateExecutiveReportHtml } from './utils/reportGenerator';

const STORAGE_KEY = 'territorio_h3_state_v1';

const DEFAULT_CONFIG: StudyConfig = {
  cityId: 'bonito-ms',
  resolution: 9,
  strategy: 'pulverizar_oportunidade',
  businessArea: 'expansao',
  criterion: 'abep',
  targetClassAbep: 'C1',
  targetClassFgv: 'C',
  demographicBase: 'residente',
  competitionMode: 'evitar',
  classificationMethod: 'jenks',
  paletteMode: 'diverging',
  manualBreaks: [40, 55, 70, 82],
  weights: {
    demografia: 40,
    renda: 15,
    pois: 10,
    concorrencia: 20,
    acessibilidade: 15,
  },
  weightMethod: 'manual',
  ahpMatrix: DEFAULT_AHP_MATRIX,
  huffBeta: 2.3,
  huffCandidateAttr: 120,
  activeLayer: 'score',
  showHexGrid: true,
  showStores: true,
  showOverlapZones: true,
  showCandidates: true,
  showWhiteSpaces: false,
  tradeAreaMode: 'isocrona',
  tradeAreaPrimaryMinutes: 10,
  minViableRevenue: 240000,
  studyObjective:
    'Em Bonito (MS), quais bairros concentram mais moradores e famílias a até 10 minutos, com menor concorrência para instalar uma Creche?',
};

interface PersistedData {
  config: StudyConfig;
  candidatesByCity: Record<string, CandidatePoint[]>;
  storesByCity: Record<string, ExistingStore[]>;
}

function loadInitialState(): PersistedData {
  const defaultCandidates: Record<string, CandidatePoint[]> = {};
  const defaultStores: Record<string, ExistingStore[]> = {};
  for (const city of CITY_PRESETS) {
    defaultCandidates[city.id] = city.defaultCandidates;
    defaultStores[city.id] = city.defaultStores;
  }

  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<PersistedData>;
      return {
        config: { ...DEFAULT_CONFIG, ...(parsed.config ?? {}) },
        candidatesByCity: { ...defaultCandidates, ...(parsed.candidatesByCity ?? {}) },
        storesByCity: { ...defaultStores, ...(parsed.storesByCity ?? {}) },
      };
    }
  } catch {
    // Fallback cleanly to defaults
  }

  return {
    config: DEFAULT_CONFIG,
    candidatesByCity: defaultCandidates,
    storesByCity: defaultStores,
  };
}

export default function App() {
  const initial = useMemo(() => loadInitialState(), []);

  const [activeView, setActiveView] = useState<AppView>('inicio');
  const [activeUseCaseId, setActiveUseCaseId] = useState<BusinessUseCaseId>('creche');
  const [config, setConfig] = useState<StudyConfig>(initial.config);
  const [candidatesByCity, setCandidatesByCity] = useState<Record<string, CandidatePoint[]>>(
    initial.candidatesByCity
  );
  const [storesByCity, setStoresByCity] = useState<Record<string, ExistingStore[]>>(
    initial.storesByCity
  );

  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(
    initial.candidatesByCity[initial.config.cityId]?.[0]?.id ?? null
  );
  const [selectedHexId, setSelectedHexId] = useState<string | null>(null);
  const [isAddPointMode, setIsAddPointMode] = useState(false);

  // Persist to localStorage
  useEffect(() => {
    try {
      const payload: PersistedData = { config, candidatesByCity, storesByCity };
      localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
    } catch {
      // Ignore storage quota issues
    }
  }, [config, candidatesByCity, storesByCity]);

  const activeCity = useMemo(
    () => CITY_PRESETS.find((c) => c.id === config.cityId) ?? CITY_PRESETS[0],
    [config.cityId]
  );

  const cityCandidates = candidatesByCity[activeCity.id] ?? [];
  const cityStores = storesByCity[activeCity.id] ?? [];

  // Reset selection when switching city
  useEffect(() => {
    const firstId = (candidatesByCity[activeCity.id] ?? [])[0]?.id ?? null;
    setSelectedCandidateId(firstId);
    setSelectedHexId(null);
    setIsAddPointMode(false);
  }, [activeCity.id]);

  // 1. Generate H3 Grid + K-Means Clusters
  const { cells: rawGrid, clusters } = useMemo(() => {
    const extraPts = [
      ...cityCandidates.map((c) => ({ lat: c.lat, lng: c.lng })),
      ...cityStores.map((s) => ({ lat: s.lat, lng: s.lng })),
    ];
    return generateCityH3Grid(activeCity, config, extraPts);
  }, [activeCity, config, cityCandidates, cityStores]);

  // 1B. AHP & PCA Scientific Weight Calibration
  const ahpResult = useMemo(
    () => calculateAhpWeights(config.ahpMatrix),
    [config.ahpMatrix]
  );

  const pcaResult = useMemo(() => calculatePcaWeights(rawGrid), [rawGrid]);

  // 2. Evaluate Candidate Points + Probabilistic Huff Model (1963) & MaxCap
  const rawEvaluatedCandidates = useMemo(
    () => evaluateCandidates(cityCandidates, rawGrid, cityStores, config),
    [cityCandidates, rawGrid, cityStores, config]
  );

  const { grid, evaluatedCandidates, focusCandidateLabel } = useMemo(
    () =>
      applyHuffModelToStudy({
        grid: rawGrid,
        candidates: rawEvaluatedCandidates,
        stores: cityStores,
        config,
        activeCandidateId: selectedCandidateId,
      }),
    [rawGrid, rawEvaluatedCandidates, cityStores, config, selectedCandidateId]
  );

  // 3. Choropleth Classification (Jenks / Quantile / Equal Interval / Std Dev / Manual)
  const classification = useMemo(() => {
    const values = grid.map((c) => getCellMetricValue(c, config.activeLayer));
    return computeClassification(values, config.classificationMethod, config.manualBreaks);
  }, [grid, config.activeLayer, config.classificationMethod, config.manualBreaks]);

  const overlaps = useMemo(() => computeStoreOverlaps(cityStores), [cityStores]);

  const whiteSpaces = useMemo(
    () => detectWhiteSpaces(grid, cityStores, 68),
    [grid, cityStores]
  );

  const selectedCandidate = useMemo(
    () => evaluatedCandidates.find((c) => c.id === selectedCandidateId) ?? null,
    [evaluatedCandidates, selectedCandidateId]
  );

  const selectedHex = useMemo(
    () => (selectedHexId ? grid.find((c) => c.h3Index === selectedHexId) ?? null : null),
    [grid, selectedHexId]
  );

  // 4. Compute 3-Ring Trade Area for the currently inspected point
  const activeTradeArea = useMemo(() => {
    const pt = selectedCandidate
      ? {
          lat: selectedCandidate.lat,
          lng: selectedCandidate.lng,
          access: selectedCandidate.cell.acessibilidade,
        }
      : selectedHex
        ? {
            lat: selectedHex.lat,
            lng: selectedHex.lng,
            access: selectedHex.acessibilidade,
          }
        : null;

    if (!pt) return null;

    return buildTradeArea(
      pt.lat,
      pt.lng,
      config.tradeAreaMode,
      config.tradeAreaPrimaryMinutes,
      config.resolution,
      grid,
      pt.access
    );
  }, [
    selectedCandidate,
    selectedHex,
    config.tradeAreaMode,
    config.tradeAreaPrimaryMinutes,
    config.resolution,
    grid,
  ]);

  const handleUpdateConfig = (patch: Partial<StudyConfig>) => {
    setConfig((prev) => ({ ...prev, ...patch }));
  };

  const handleSelectUseCase = (preset: BusinessUseCasePreset) => {
    setActiveUseCaseId(preset.id);
    setConfig((prev) => ({
      ...prev,
      demographicBase: preset.demographicBase,
      targetClassAbep: preset.targetClassAbep,
      targetClassFgv: preset.targetClassFgv,
      competitionMode: preset.competitionMode,
      resolution: preset.resolution,
      tradeAreaMode: preset.tradeAreaMode,
      tradeAreaPrimaryMinutes: preset.tradeAreaPrimaryMinutes,
      huffBeta: preset.huffBeta,
      weights: { ...preset.weights },
      weightMethod: 'manual',
      strategy: preset.strategy,
      activeLayer: 'score',
      studyObjective: preset.questionTemplate(`${activeCity.name} (${activeCity.state})`),
    }));
  };

  const handleSelectCityFromHome = (cityId: string) => {
    const nextCity = CITY_PRESETS.find((c) => c.id === cityId) ?? activeCity;
    const currentPreset =
      BUSINESS_USE_CASES.find((u) => u.id === activeUseCaseId) ?? BUSINESS_USE_CASES[0];
    setConfig((prev) => ({
      ...prev,
      cityId,
      studyObjective: currentPreset.questionTemplate(`${nextCity.name} (${nextCity.state})`),
    }));
  };

  const handleApplyStrategy = (strategyId: TerritorialStrategyId) => {
    const strat = TERRITORIAL_STRATEGIES.find((s) => s.id === strategyId);
    if (!strat) return;
    setConfig((prev) => ({
      ...prev,
      strategy: strategyId,
      weightMethod: 'manual',
      weights: { ...strat.recommendedWeights },
      competitionMode: strat.recommendedCompetitionMode,
    }));
  };

  const handleApplyAhpWeights = (weights: ScoreWeights) => {
    setConfig((prev) => ({ ...prev, weights, weightMethod: 'ahp' }));
  };

  const handleApplyPcaWeights = (weights: ScoreWeights) => {
    setConfig((prev) => ({ ...prev, weights, weightMethod: 'pca' }));
  };

  const addCandidateRecord = (params: {
    address: string;
    neighborhood: string;
    lat: number;
    lng: number;
    geocodingPrecision: GeocodingPrecision;
  }) => {
    const existing = candidatesByCity[activeCity.id] ?? [];
    const nextLetter = String.fromCharCode(65 + (existing.length % 26));
    const newId = `cand-${Date.now()}`;
    const nextCandidate: CandidatePoint = {
      id: newId,
      cityId: activeCity.id,
      label: `Ponto ${nextLetter}`,
      address: params.address,
      neighborhood: params.neighborhood,
      lat: params.lat,
      lng: params.lng,
      geocodingPrecision: params.geocodingPrecision,
    };
    setCandidatesByCity((prev) => ({
      ...prev,
      [activeCity.id]: [...(prev[activeCity.id] ?? []), nextCandidate],
    }));
    setSelectedCandidateId(newId);
    setSelectedHexId(null);
    setIsAddPointMode(false);
  };

  const handleMapClickAddPoint = (lat: number, lng: number) => {
    addCandidateRecord({
      address: `Ponto marcado (${lat.toFixed(5)}, ${lng.toFixed(5)})`,
      neighborhood: activeCity.name,
      lat,
      lng,
      geocodingPrecision: 'coordenadas',
    });
  };

  const handlePromoteHexToCandidate = (cell: H3HexCell) => {
    addCandidateRecord({
      address: `${cell.nearestDistrict} (H3 ${cell.h3Index})`,
      neighborhood: cell.nearestDistrict,
      lat: cell.lat,
      lng: cell.lng,
      geocodingPrecision: 'coordenadas',
    });
    setActiveView('mapa');
  };

  const handleRemoveCandidate = (id: string) => {
    setCandidatesByCity((prev) => {
      const nextList = (prev[activeCity.id] ?? []).filter((c) => c.id !== id);
      return { ...prev, [activeCity.id]: nextList };
    });
    if (selectedCandidateId === id) {
      setSelectedCandidateId(null);
    }
  };

  const handleAddStore = (storeData: Omit<ExistingStore, 'id' | 'cityId'>) => {
    const newStore: ExistingStore = {
      ...storeData,
      id: `st-${Date.now()}`,
      cityId: activeCity.id,
    };
    setStoresByCity((prev) => ({
      ...prev,
      [activeCity.id]: [...(prev[activeCity.id] ?? []), newStore],
    }));
  };

  const handleRemoveStore = (id: string) => {
    setStoresByCity((prev) => ({
      ...prev,
      [activeCity.id]: (prev[activeCity.id] ?? []).filter((s) => s.id !== id),
    }));
  };

  const handleImportStoresCsv = (csvText: string): number => {
    const lines = csvText
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    const parsed: ExistingStore[] = [];

    for (let i = 0; i < lines.length; i++) {
      const cols = lines[i].split(/[;,]/).map((s) => s.trim());
      if (cols.length < 4) continue;
      const lat = parseFloat(cols[2]);
      const lng = parseFloat(cols[3]);
      if (Number.isNaN(lat) || Number.isNaN(lng)) continue;
      parsed.push({
        id: `st-csv-${Date.now()}-${i}`,
        cityId: activeCity.id,
        name: cols[0] || `Unidade ${i + 1}`,
        neighborhood: cols[1] || activeCity.name,
        lat,
        lng,
        monthlyRevenue: Number(cols[4]) || 250000,
        avgTicket: 160,
        radiusKm: Number(cols[5]) || 1.5,
        salesperson: cols[6] || 'Equipe Comercial',
        openedYear: new Date().getFullYear(),
        geocodingPrecision: 'coordenadas',
      });
    }

    if (parsed.length > 0) {
      setStoresByCity((prev) => ({
        ...prev,
        [activeCity.id]: [...(prev[activeCity.id] ?? []), ...parsed],
      }));
    }

    return parsed.length;
  };

  const handleExportGeoJSON = () => {
    const geojson = exportH3ToGeoJSON(grid, activeCity, config);
    downloadTextFile(
      `grade_h3_res${config.resolution}_${activeCity.id}.geojson`,
      geojson,
      'application/geo+json;charset=utf-8'
    );
  };

  const handleExportHtmlReport = () => {
    const html = generateExecutiveReportHtml({
      city: activeCity,
      config,
      candidates: evaluatedCandidates,
      stores: cityStores,
      overlaps,
      clusters,
      whiteSpaceCount: whiteSpaces.length,
      ahpResult,
      pcaResult,
    });
    downloadTextFile(
      `relatorio_geomarketing_${activeCity.id}.html`,
      html,
      'text/html;charset=utf-8'
    );
  };

  const handleExportCsv = () => {
    const header = [
      'rank',
      'ponto',
      'bairro',
      'endereco',
      'h3_index',
      'lat',
      'lng',
      'score_ponderado',
      'pea_dia_raio',
      'populacao_residente_raio',
      'publico_alvo_raio',
      'renda_media_brl',
      'classe_abep',
      'classe_fgv',
      'pois_cnefe',
      'concorrentes',
      'faturamento_estimado_brl',
      'risco_overlap_pct',
      'huff_demanda',
      'huff_share_pct',
      'huff_ganho_liquido',
      'huff_canibalizacao_pct',
      'maxcap_demanda',
      'street_view_url',
    ].join(';');

    const rows = evaluatedCandidates.map((c) =>
      [
        c.rank,
        `"${c.label}"`,
        `"${c.neighborhood}"`,
        `"${c.address}"`,
        c.h3Index,
        c.lat.toFixed(6),
        c.lng.toFixed(6),
        c.cell.score,
        c.catchmentPeaDia,
        c.catchmentPopulation,
        c.catchmentTargetAudience,
        c.avgCatchmentIncome,
        c.cell.classeAbep,
        c.cell.classeFgv,
        c.catchmentPois,
        c.catchmentCompetitors,
        c.estimatedMonthlyRevenue,
        c.cannibalizationRiskPct,
        c.huff?.capturedDemand ?? '',
        c.huff?.marketSharePct.toFixed(2) ?? '',
        c.huff?.netNetworkGain ?? '',
        c.huff?.cannibalizationPct.toFixed(2) ?? '',
        c.huff?.maxcapDemand ?? '',
        `"${c.streetViewUrl}"`,
      ].join(';')
    );

    downloadTextFile(
      `comparativo_enderecos_${activeCity.id}.csv`,
      '\uFEFF' + [header, ...rows].join('\n'),
      'text/csv;charset=utf-8'
    );
  };

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-slate-50 text-slate-900">
      <TopBar
        activeView={activeView}
        onChangeView={setActiveView}
        candidateCount={evaluatedCandidates.length}
        overlapCount={overlaps.length}
        onExportReport={handleExportHtmlReport}
      />

      {activeView === 'inicio' && (
        <BasicGuidedView
          city={activeCity}
          config={config}
          activeUseCaseId={activeUseCaseId}
          grid={grid}
          candidates={evaluatedCandidates}
          whiteSpaceCount={whiteSpaces.length}
          onSelectCity={handleSelectCityFromHome}
          onSelectUseCase={handleSelectUseCase}
          onPromoteHexAndOpenMap={handlePromoteHexToCandidate}
          onOpenCandidateOnMap={(id) => {
            setSelectedCandidateId(id);
            setSelectedHexId(null);
            setActiveView('mapa');
          }}
          onOpenMap={() => setActiveView('mapa')}
          onOpenComparison={() => setActiveView('comparativo')}
        />
      )}

      {activeView === 'mapa' && (
        <main className="flex-1 min-h-0 flex overflow-hidden">
          <LeftControlRail
            config={config}
            onUpdateConfig={handleUpdateConfig}
            onApplyStrategy={handleApplyStrategy}
            isAddPointMode={isAddPointMode}
            onToggleAddPointMode={() => setIsAddPointMode((v) => !v)}
            onAddCandidateFromSearch={addCandidateRecord}
            whiteSpaceCount={whiteSpaces.length}
            onOpenAhpLab={() => setActiveView('estrategia')}
          />

          <MapWorkspace
            city={activeCity}
            config={config}
            grid={grid}
            clusters={clusters}
            classification={classification}
            candidates={evaluatedCandidates}
            stores={cityStores}
            overlaps={overlaps}
            whiteSpaces={whiteSpaces}
            activeTradeArea={activeTradeArea}
            selectedCandidateId={selectedCandidateId}
            selectedHexId={selectedHexId}
            isAddPointMode={isAddPointMode}
            focusCandidateLabel={focusCandidateLabel}
            onSelectCandidate={(id) => {
              setSelectedCandidateId(id);
              setSelectedHexId(null);
            }}
            onSelectHex={(h3Index) => {
              setSelectedHexId(h3Index);
              setSelectedCandidateId(null);
            }}
            onMapClickAddPoint={handleMapClickAddPoint}
            onExportGeoJSON={handleExportGeoJSON}
          />

          <RightInspector
            config={config}
            candidates={evaluatedCandidates}
            selectedCandidate={selectedCandidate}
            selectedHex={selectedHex}
            activeTradeArea={activeTradeArea}
            onSelectCandidate={(id) => {
              setSelectedCandidateId(id);
              setSelectedHexId(null);
            }}
            onRemoveCandidate={handleRemoveCandidate}
            onPromoteHexToCandidate={handlePromoteHexToCandidate}
            onOpenComparison={() => setActiveView('comparativo')}
            onShowHuffLayer={() =>
              handleUpdateConfig({ activeLayer: 'huff_probability', showHexGrid: true })
            }
          />
        </main>
      )}

      {activeView === 'comparativo' && (
        <ComparisonView
          city={activeCity}
          config={config}
          candidates={evaluatedCandidates}
          onSelectCandidateOnMap={(id) => {
            setSelectedCandidateId(id);
            setSelectedHexId(null);
            setActiveView('mapa');
          }}
          onRemoveCandidate={handleRemoveCandidate}
          onExportHtmlReport={handleExportHtmlReport}
          onExportCsv={handleExportCsv}
          onExportGeoJson={handleExportGeoJSON}
        />
      )}

      {activeView === 'lojas' && (
        <StoresOverlapView
          city={activeCity}
          config={config}
          grid={grid}
          stores={cityStores}
          overlaps={overlaps}
          whiteSpaces={whiteSpaces}
          onAddStore={handleAddStore}
          onRemoveStore={handleRemoveStore}
          onUpdateMinViableRevenue={(val) => handleUpdateConfig({ minViableRevenue: val })}
          onPromoteHexToCandidate={handlePromoteHexToCandidate}
          onImportStoresCsv={handleImportStoresCsv}
        />
      )}

      {activeView === 'estrategia' && (
        <StrategyMatrixView
          city={activeCity}
          config={config}
          clusters={clusters}
          candidates={evaluatedCandidates}
          whiteSpaceCount={whiteSpaces.length}
          overlapCount={overlaps.length}
          ahpResult={ahpResult}
          pcaResult={pcaResult}
          focusCandidateLabel={focusCandidateLabel}
          onUpdateConfig={handleUpdateConfig}
          onApplyStrategy={handleApplyStrategy}
          onApplyAhpWeights={handleApplyAhpWeights}
          onApplyPcaWeights={handleApplyPcaWeights}
          onGoToMapWithClusters={() => {
            handleUpdateConfig({ activeLayer: 'segmento_cluster', showHexGrid: true });
            setActiveView('mapa');
          }}
          onGoToMapWithHuff={() => {
            handleUpdateConfig({ activeLayer: 'huff_probability', showHexGrid: true });
            setActiveView('mapa');
          }}
        />
      )}
    </div>
  );
}

import { useState } from 'react';
import {
  Crosshair,
  Loader2,
  MapPin,
  Search,
  SlidersHorizontal,
} from 'lucide-react';
import {
  ABEP_CLASS_INFO,
  CITY_PRESETS,
  FGV_CLASS_INFO,
  TERRITORIAL_STRATEGIES,
} from '../data/cities';
import { inferGeocodingPrecision } from '../engine/h3Engine';
import { TRADE_AREA_MODE_INFO } from '../engine/tradeAreaEngine';
import {
  AbepClass,
  ClassificationMethod,
  ColorPaletteMode,
  DemographicBase,
  FgvClass,
  GeocodingPrecision,
  H3Resolution,
  MapMetricLayer,
  ScoreWeights,
  StudyConfig,
  TerritorialStrategyId,
  TradeAreaMode,
} from '../types/geo';

interface LeftControlRailProps {
  config: StudyConfig;
  onUpdateConfig: (patch: Partial<StudyConfig>) => void;
  onApplyStrategy: (strategyId: TerritorialStrategyId) => void;
  isAddPointMode: boolean;
  onToggleAddPointMode: () => void;
  onAddCandidateFromSearch: (params: {
    address: string;
    neighborhood: string;
    lat: number;
    lng: number;
    geocodingPrecision: GeocodingPrecision;
  }) => void;
  whiteSpaceCount: number;
  onOpenAhpLab?: () => void;
}

const LAYER_OPTIONS: { id: MapMetricLayer; label: string }[] = [
  { id: 'score', label: 'Score Ponderado (0–100)' },
  { id: 'huff_probability', label: 'Probabilidade de Huff (1963)' },
  { id: 'pea_dia', label: 'PEA-Dia (Fluxo Diurno)' },
  { id: 'populacao_residente', label: 'Pop. Residente (Censo 22)' },
  { id: 'renda_media', label: 'Renda Média Domiciliar' },
  { id: 'pois_cnefe', label: 'Endereços & POIs (CNEFE/OSM)' },
  { id: 'concorrentes', label: 'Densidade de Concorrência' },
  { id: 'acessibilidade', label: 'Acessibilidade Viária' },
  { id: 'segmento_cluster', label: 'Clusters Territoriais (K-Means)' },
];

const CLASSIFICATION_OPTIONS: { id: ClassificationMethod; label: string; hint: string }[] = [
  { id: 'jenks', label: 'Quebra Natural (Jenks)', hint: 'Corta nos saltos reais' },
  { id: 'quantile', label: 'Quantis (Iguais)', hint: 'Mesma qtd. por faixa' },
  { id: 'equal_interval', label: 'Intervalos Iguais', hint: 'Faixas de mesma largura' },
  { id: 'std_dev', label: 'Desvio Padrão', hint: 'Destaca desvios da média' },
  { id: 'manual', label: 'Cortes Manuais', hint: 'Metas de negócio' },
];

export function LeftControlRail({
  config,
  onUpdateConfig,
  onApplyStrategy,
  isAddPointMode,
  onToggleAddPointMode,
  onAddCandidateFromSearch,
  whiteSpaceCount,
  onOpenAhpLab,
}: LeftControlRailProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [searchFeedback, setSearchFeedback] = useState<string | null>(null);

  const activeCity = CITY_PRESETS.find((c) => c.id === config.cityId) ?? CITY_PRESETS[0];

  const handleAddressSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = searchQuery.trim();
    if (!q) return;

    setSearching(true);
    setSearchFeedback(null);

    // Check if direct lat, lng coordinates were entered
    const coordMatch = q.match(/^(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)$/);
    if (coordMatch) {
      const lat = parseFloat(coordMatch[1]);
      const lng = parseFloat(coordMatch[2]);
      if (!Number.isNaN(lat) && !Number.isNaN(lng)) {
        onAddCandidateFromSearch({
          address: `${lat.toFixed(5)}, ${lng.toFixed(5)}`,
          neighborhood: activeCity.name,
          lat,
          lng,
          geocodingPrecision: 'coordenadas',
        });
        setSearchQuery('');
        setSearchFeedback('Ponto adicionado por coordenadas exatas.');
        setSearching(false);
        return;
      }
    }

    const precision = inferGeocodingPrecision(q);

    try {
      const url = `https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=br&q=${encodeURIComponent(
        `${q}, ${activeCity.name}, ${activeCity.state}, Brasil`
      )}`;
      const res = await fetch(url, {
        headers: { Accept: 'application/json' },
      });
      if (res.ok) {
        const data = (await res.json()) as Array<{
          lat: string;
          lon: string;
          display_name: string;
        }>;
        if (data.length > 0) {
          const hit = data[0];
          const parts = hit.display_name.split(',').map((s) => s.trim());
          onAddCandidateFromSearch({
            address: q,
            neighborhood: parts[1] || activeCity.name,
            lat: parseFloat(hit.lat),
            lng: parseFloat(hit.lon),
            geocodingPrecision: precision,
          });
          setSearchQuery('');
          setSearchFeedback(`Geocodificado em ${parts[0] || q}.`);
          setSearching(false);
          return;
        }
      }
      setSearchFeedback(
        'Endereço não localizado pelo Nominatim. Clique direto no mapa ou informe lat, lng.'
      );
    } catch {
      setSearchFeedback('Busca indisponível offline. Clique no mapa ou digite lat, lng.');
    } finally {
      setSearching(false);
    }
  };

  const updateWeight = (key: keyof ScoreWeights, value: number) => {
    onUpdateConfig({
      weightMethod: 'manual',
      weights: {
        ...config.weights,
        [key]: value,
      },
    });
  };

  const weightTotal =
    config.weights.demografia +
    config.weights.renda +
    config.weights.pois +
    config.weights.concorrencia +
    config.weights.acessibilidade;

  const normPct = (val: number) => (weightTotal > 0 ? Math.round((val / weightTotal) * 100) : 20);

  return (
    <aside className="no-print w-[336px] shrink-0 bg-white border-r border-slate-200 overflow-y-auto flex flex-col divide-y divide-slate-200">
      {/* 1. Praça & Busca de Endereço */}
      <section className="p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold text-slate-900 tracking-tight">
            1. Praça & Endereços (MS / SP)
          </h2>
          <span className="text-[11px] font-mono text-slate-500 tabular-nums">
            IBGE {activeCity.ibgeCode}
          </span>
        </div>

        <select
          aria-label="Selecionar município"
          value={config.cityId}
          onChange={(e) => onUpdateConfig({ cityId: e.target.value })}
          className="w-full px-3 py-2 text-sm font-medium text-slate-900 bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
        >
          <optgroup label="Mato Grosso do Sul (MS)">
            {CITY_PRESETS.filter((c) => c.state === 'MS').map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} — {c.state} ({c.population2022.toLocaleString('pt-BR')} hab.)
              </option>
            ))}
          </optgroup>
          <optgroup label="São Paulo (SP)">
            {CITY_PRESETS.filter((c) => c.state === 'SP').map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} — {c.state} ({c.population2022.toLocaleString('pt-BR')} hab.)
              </option>
            ))}
          </optgroup>
        </select>

        <form onSubmit={handleAddressSearch} className="flex gap-1.5">
          <div className="relative flex-1">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Endereço completo ou lat, lng..."
              className="w-full pl-8 pr-2.5 py-2 text-xs text-slate-900 bg-white border border-slate-200 rounded-lg placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-teal-700"
            />
          </div>
          <button
            type="submit"
            disabled={searching}
            className="px-3 py-2 text-xs font-semibold text-white bg-slate-900 hover:bg-slate-800 rounded-lg transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-50"
          >
            {searching ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : 'Buscar'}
          </button>
        </form>

        {searchFeedback && <p className="text-[11px] text-slate-600">{searchFeedback}</p>}

        <button
          type="button"
          onClick={onToggleAddPointMode}
          className={`w-full flex items-center justify-center gap-2 px-3 py-2 text-xs font-semibold rounded-lg border transition-colors cursor-pointer ${
            isAddPointMode
              ? 'bg-teal-700 text-white border-teal-700'
              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
          }`}
        >
          {isAddPointMode ? (
            <>
              <Crosshair className="w-3.5 h-3.5" />
              Clique no mapa para posicionar ponto
            </>
          ) : (
            <>
              <MapPin className="w-3.5 h-3.5" />
              Marcar novo ponto candidato no mapa
            </>
          )}
        </button>
      </section>

      {/* 2. Escala H3, Camada Temática & Classificação Coroplética */}
      <section className="p-4 space-y-3">
        <h2 className="text-xs font-semibold text-slate-900 tracking-tight">
          2. Escala H3 & Leitura Cartográfica
        </h2>

        <div>
          <label className="block text-[11px] font-medium text-slate-600 mb-1.5">
            Escala espacial (a escala muda a resposta)
          </label>
          <div className="grid grid-cols-3 gap-1 p-1 bg-slate-100 rounded-lg">
            {(
              [
                { res: 8 as H3Resolution, title: 'Res 8', sub: '~460m · Bairro' },
                { res: 9 as H3Resolution, title: 'Res 9', sub: '~174m · Setor' },
                { res: 10 as H3Resolution, title: 'Res 10', sub: '~75m · Quadra' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.res}
                type="button"
                onClick={() => onUpdateConfig({ resolution: opt.res })}
                className={`py-1.5 px-1 rounded-md text-center transition-colors cursor-pointer ${
                  config.resolution === opt.res
                    ? 'bg-white text-teal-800 shadow-sm font-semibold'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <div className="text-xs leading-tight">{opt.title}</div>
                <div className="text-[10px] text-slate-500 leading-tight mt-0.5">{opt.sub}</div>
              </button>
            ))}
          </div>
        </div>

        <div>
          <label className="block text-[11px] font-medium text-slate-600 mb-1">
            Variável pintada nos hexágonos
          </label>
          <select
            value={config.activeLayer}
            onChange={(e) => onUpdateConfig({ activeLayer: e.target.value as MapMetricLayer })}
            className="w-full px-3 py-2 text-xs font-medium text-slate-900 bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
          >
            {LAYER_OPTIONS.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        {config.activeLayer === 'huff_probability' && (
          <div className="bg-teal-50/60 border border-teal-200 rounded-lg p-2.5 space-y-2">
            <div>
              <div className="flex items-center justify-between text-[11px] text-teal-900 mb-0.5">
                <span>Fricção espacial (β Huff)</span>
                <span className="font-mono tabular-nums font-semibold">
                  {config.huffBeta.toFixed(1)}
                </span>
              </div>
              <input
                type="range"
                min={1.0}
                max={3.5}
                step={0.1}
                value={config.huffBeta}
                onChange={(e) => onUpdateConfig({ huffBeta: Number(e.target.value) })}
                className="w-full weight-slider"
              />
            </div>
            <div>
              <div className="flex items-center justify-between text-[11px] text-teal-900 mb-0.5">
                <span>Atratividade candidato (Sⱼ)</span>
                <span className="font-mono tabular-nums font-semibold">
                  {config.huffCandidateAttr}
                </span>
              </div>
              <input
                type="range"
                min={60}
                max={400}
                step={10}
                value={config.huffCandidateAttr}
                onChange={(e) => onUpdateConfig({ huffCandidateAttr: Number(e.target.value) })}
                className="w-full weight-slider"
              />
            </div>
          </div>
        )}

        {config.activeLayer !== 'segmento_cluster' && (
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[11px] font-medium text-slate-600 mb-1">
                Método de corte
              </label>
              <select
                value={config.classificationMethod}
                onChange={(e) =>
                  onUpdateConfig({ classificationMethod: e.target.value as ClassificationMethod })
                }
                className="w-full px-2.5 py-1.5 text-xs text-slate-900 bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
              >
                {CLASSIFICATION_OPTIONS.map((opt) => (
                  <option key={opt.id} value={opt.id}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-medium text-slate-600 mb-1">
                Escala de cor
              </label>
              <select
                value={config.paletteMode}
                onChange={(e) =>
                  onUpdateConfig({ paletteMode: e.target.value as ColorPaletteMode })
                }
                className="w-full px-2.5 py-1.5 text-xs text-slate-900 bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
              >
                <option value="diverging">Contrastante (Alerta/Alto)</option>
                <option value="sequential">Degradê Progressivo</option>
              </select>
            </div>
          </div>
        )}

        {config.classificationMethod === 'manual' && config.activeLayer === 'score' && (
          <div className="space-y-1">
            <label className="block text-[11px] text-slate-500">
              Cortes manuais de Score (4 limites)
            </label>
            <div className="grid grid-cols-4 gap-1.5">
              {config.manualBreaks.map((brk, i) => (
                <input
                  key={i}
                  type="number"
                  min={1}
                  max={99}
                  value={brk}
                  onChange={(e) => {
                    const next = [...config.manualBreaks] as [number, number, number, number];
                    next[i] = Number(e.target.value) || 0;
                    onUpdateConfig({ manualBreaks: next });
                  }}
                  className="px-2 py-1 text-xs font-mono tabular-nums border border-slate-200 rounded-md text-center"
                />
              ))}
            </div>
          </div>
        )}

        <div className="pt-1 grid grid-cols-2 gap-x-3 gap-y-1.5 text-xs text-slate-700">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.showHexGrid}
              onChange={(e) => onUpdateConfig({ showHexGrid: e.target.checked })}
              className="accent-teal-700 rounded"
            />
            Grade H3
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.showCandidates}
              onChange={(e) => onUpdateConfig({ showCandidates: e.target.checked })}
              className="accent-teal-700 rounded"
            />
            Candidatos
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.showStores}
              onChange={(e) => onUpdateConfig({ showStores: e.target.checked })}
              className="accent-teal-700 rounded"
            />
            Lojas & Raios
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.showOverlapZones}
              onChange={(e) => onUpdateConfig({ showOverlapZones: e.target.checked })}
              className="accent-teal-700 rounded"
            />
            Sobreposição
          </label>
          <label className="flex items-center gap-2 cursor-pointer col-span-2">
            <input
              type="checkbox"
              checked={config.showWhiteSpaces}
              onChange={(e) => onUpdateConfig({ showWhiteSpaces: e.target.checked })}
              className="accent-teal-700 rounded"
            />
            <span>
              Áreas Brancas (alto score sem cobertura ·{' '}
              <span className="font-mono tabular-nums font-semibold text-teal-800">
                {whiteSpaceCount}
              </span>
              )
            </span>
          </label>
        </div>
      </section>

      {/* 3. Critério Socioeconômico Único & Base Demográfica (Aula 2.1) */}
      <section className="p-4 space-y-3">
        <h2 className="text-xs font-semibold text-slate-900 tracking-tight">
          3. Público-Alvo, PEA-Dia & Critério Único
        </h2>

        <div>
          <label className="block text-[11px] font-medium text-slate-600 mb-1.5">
            Base demográfica (Armadilha 1)
          </label>
          <div className="grid grid-cols-3 gap-1 p-1 bg-slate-100 rounded-lg">
            {(
              [
                { id: 'pea_dia' as DemographicBase, label: 'PEA-Dia' },
                { id: 'residente' as DemographicBase, label: 'Residente' },
                { id: 'hibrido' as DemographicBase, label: 'Híbrido' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => onUpdateConfig({ demographicBase: opt.id })}
                className={`py-1.5 text-xs rounded-md transition-colors cursor-pointer whitespace-nowrap ${
                  config.demographicBase === opt.id
                    ? 'bg-white text-teal-800 shadow-sm font-semibold'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="block text-[11px] font-medium text-slate-600 mb-1">
              Critério (Armadilha 2)
            </label>
            <select
              value={config.criterion}
              onChange={(e) =>
                onUpdateConfig({ criterion: e.target.value as 'abep' | 'fgv' })
              }
              className="w-full px-2.5 py-1.5 text-xs text-slate-900 bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
            >
              <option value="abep">ABEP (6 grupos)</option>
              <option value="fgv">FGV Social 2024</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-slate-600 mb-1">
              Classe-alvo do negócio
            </label>
            {config.criterion === 'abep' ? (
              <select
                value={config.targetClassAbep}
                onChange={(e) =>
                  onUpdateConfig({ targetClassAbep: e.target.value as AbepClass })
                }
                className="w-full px-2.5 py-1.5 text-xs text-slate-900 bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
              >
                {(Object.keys(ABEP_CLASS_INFO) as AbepClass[]).map((cls) => (
                  <option key={cls} value={cls}>
                    {ABEP_CLASS_INFO[cls].label} ({ABEP_CLASS_INFO[cls].pointsRange})
                  </option>
                ))}
              </select>
            ) : (
              <select
                value={config.targetClassFgv}
                onChange={(e) =>
                  onUpdateConfig({ targetClassFgv: e.target.value as FgvClass })
                }
                className="w-full px-2.5 py-1.5 text-xs text-slate-900 bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
              >
                {(Object.keys(FGV_CLASS_INFO) as FgvClass[]).map((cls) => (
                  <option key={cls} value={cls}>
                    {FGV_CLASS_INFO[cls].label} ({FGV_CLASS_INFO[cls].incomeRange})
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>
      </section>

      {/* 4. Desenho da Área de Influência */}
      <section className="p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold text-slate-900 tracking-tight">
            4. Área de Influência (3 Anéis)
          </h2>
          <span className="text-[11px] font-mono text-slate-500 tabular-nums">
            Primária: {config.tradeAreaPrimaryMinutes} min
          </span>
        </div>

        <div className="grid grid-cols-2 gap-1.5">
          {(Object.keys(TRADE_AREA_MODE_INFO) as TradeAreaMode[]).map((mode) => (
            <button
              key={mode}
              type="button"
              onClick={() => onUpdateConfig({ tradeAreaMode: mode })}
              className={`px-2.5 py-1.5 text-xs rounded-lg border text-left transition-colors cursor-pointer whitespace-nowrap truncate ${
                config.tradeAreaMode === mode
                  ? 'border-teal-700 bg-teal-50 text-teal-900 font-semibold'
                  : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              {TRADE_AREA_MODE_INFO[mode].label}
            </button>
          ))}
        </div>

        <div>
          <div className="flex items-center justify-between text-[11px] text-slate-600 mb-1">
            <span>Deslocamento da Área Primária (50–70%)</span>
            <span className="font-mono tabular-nums font-medium text-slate-900">
              {config.tradeAreaPrimaryMinutes} min
            </span>
          </div>
          <input
            type="range"
            min={3}
            max={20}
            step={1}
            value={config.tradeAreaPrimaryMinutes}
            onChange={(e) =>
              onUpdateConfig({ tradeAreaPrimaryMinutes: Number(e.target.value) })
            }
            className="w-full weight-slider"
          />
        </div>
      </section>

      {/* 5. Fórmula de Score Ponderado & Estratégia Territorial */}
      <section className="p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold text-slate-900 tracking-tight flex items-center gap-1.5">
            <SlidersHorizontal className="w-3.5 h-3.5 text-teal-700" />
            5. Fórmula do Score Ponderado
          </h2>
          <span className="text-[11px] font-mono text-teal-800 font-semibold">
            {config.weightMethod === 'ahp'
              ? 'AHP'
              : config.weightMethod === 'pca'
                ? 'PCA'
                : 'Manual'}
          </span>
        </div>

        <div>
          <label className="block text-[11px] font-medium text-slate-600 mb-1">
            Preset por Estratégia Territorial
          </label>
          <select
            value={config.strategy}
            onChange={(e) => onApplyStrategy(e.target.value as TerritorialStrategyId)}
            className="w-full px-2.5 py-1.5 text-xs font-medium text-slate-900 bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
          >
            {TERRITORIAL_STRATEGIES.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title} — {s.subtitle}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-2.5 pt-1">
          {(
            [
              { key: 'demografia' as const, label: 'Demografia / Público-Alvo' },
              { key: 'renda' as const, label: 'Renda & Aderência Classe' },
              { key: 'pois' as const, label: 'POIs & Endereços (CNEFE)' },
              { key: 'concorrencia' as const, label: 'Concorrência' },
              { key: 'acessibilidade' as const, label: 'Acessibilidade Viária' },
            ] as const
          ).map((item) => (
            <div key={item.key}>
              <div className="flex items-center justify-between text-[11px] mb-1">
                <span className="text-slate-700">{item.label}</span>
                <span className="font-mono tabular-nums font-semibold text-slate-900">
                  {normPct(config.weights[item.key])}%
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={60}
                step={5}
                value={config.weights[item.key]}
                onChange={(e) => updateWeight(item.key, Number(e.target.value))}
                className="w-full weight-slider"
              />
            </div>
          ))}
        </div>

        <div className="pt-1 flex items-center justify-between text-xs">
          <span className="text-slate-600 text-[11px]">Lógica da concorrência:</span>
          <div className="flex gap-1 p-0.5 bg-slate-100 rounded-md">
            <button
              type="button"
              onClick={() => onUpdateConfig({ competitionMode: 'evitar' })}
              className={`px-2 py-1 text-[11px] rounded transition-colors cursor-pointer ${
                config.competitionMode === 'evitar'
                  ? 'bg-white text-slate-900 font-semibold shadow-sm'
                  : 'text-slate-600'
              }`}
            >
              Evitar
            </button>
            <button
              type="button"
              onClick={() => onUpdateConfig({ competitionMode: 'confrontar' })}
              className={`px-2 py-1 text-[11px] rounded transition-colors cursor-pointer ${
                config.competitionMode === 'confrontar'
                  ? 'bg-white text-teal-800 font-semibold shadow-sm'
                  : 'text-slate-600'
              }`}
            >
              Confrontar
            </button>
          </div>
        </div>

        {onOpenAhpLab && (
          <button
            type="button"
            onClick={onOpenAhpLab}
            className="w-full mt-1 px-3 py-2 text-xs font-semibold text-teal-800 bg-teal-50 hover:bg-teal-100 border border-teal-200 rounded-lg transition-colors cursor-pointer text-center"
          >
            Calibrar via Matriz AHP / PCA →
          </button>
        )}
      </section>
    </aside>
  );
}

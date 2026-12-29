import React from 'react';
import {
  CheckCircle2,
  AlertTriangle,
  Sliders,
  Sparkles,
  Download,
  Map as MapIcon,
  Layers,
  Sigma,
} from 'lucide-react';
import {
  AHP_CRITERIA,
  AHP_PRESETS,
  SAATY_SCALE_OPTIONS,
} from '../engine/huffAhpEngine';
import {
  AhpResult,
  EvaluatedCandidate,
  PcaResult,
  ScoreWeights,
  StudyConfig,
} from '../types/geo';

interface AhpHuffLabSectionProps {
  config: StudyConfig;
  candidates: EvaluatedCandidate[];
  ahpResult: AhpResult;
  pcaResult: PcaResult;
  focusCandidateLabel: string | null;
  onUpdateConfig: (partial: Partial<StudyConfig>) => void;
  onApplyAhpWeights: (weights: ScoreWeights) => void;
  onApplyPcaWeights: (weights: ScoreWeights) => void;
  onGoToMapWithHuff: () => void;
}

function formatReciprocalValue(val: number): string {
  if (!Number.isFinite(val) || val <= 0) return '1';
  if (Math.abs(val - 1) < 0.01) return '1';
  if (val > 1) {
    const rounded = Math.round(val);
    return Math.abs(val - rounded) < 0.05 ? String(rounded) : val.toFixed(2);
  }
  const inv = Math.round(1 / val);
  if (inv >= 2 && inv <= 9 && Math.abs(val - 1 / inv) < 0.02) {
    return `1/${inv}`;
  }
  return val.toFixed(2);
}

function snapSaatyValue(val: number): number {
  let closest = SAATY_SCALE_OPTIONS[0].value;
  let minDiff = Math.abs(val - closest);
  for (const opt of SAATY_SCALE_OPTIONS) {
    const diff = Math.abs(val - opt.value);
    if (diff < minDiff) {
      minDiff = diff;
      closest = opt.value;
    }
  }
  return closest;
}

export const AhpHuffLabSection: React.FC<AhpHuffLabSectionProps> = ({
  config,
  candidates,
  ahpResult,
  pcaResult,
  focusCandidateLabel,
  onUpdateConfig,
  onApplyAhpWeights,
  onApplyPcaWeights,
  onGoToMapWithHuff,
}) => {
  const matrix = config.ahpMatrix;

  const handleCellChange = (rowIdx: number, colIdx: number, newVal: number) => {
    const next = matrix.map((row) => [...row]);
    next[rowIdx][colIdx] = newVal;
    next[colIdx][rowIdx] = 1 / newVal;
    onUpdateConfig({ ahpMatrix: next });
  };

  const handleSelectPreset = (presetMatrix: number[][]) => {
    const cloned = presetMatrix.map((row) => [...row]);
    onUpdateConfig({ ahpMatrix: cloned });
  };

  return (
    <div className="space-y-6">
      {/* 1. Matriz Pareada AHP 5x5 */}
      <section className="bg-white border border-slate-200 rounded-xl p-5">
        <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-slate-100">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700">
              <Sigma className="w-3.5 h-3.5" />
              Calibração Multicritério · AHP (Saaty, 1980; Roig-Tierno et al., 2013)
            </div>
            <h2 className="text-base font-bold text-slate-900 mt-1">
              Matriz de Comparação Pareada 5×5 (Autovetor Principal)
            </h2>
            <p className="text-xs text-slate-600 mt-0.5">
              Compare cada critério da linha frente ao critério da coluna na escala fundamental de Saaty (1/9 a 9). A consistência exige Razão de Consistência CR &lt; 0,10.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onApplyAhpWeights(ahpResult.weights)}
              className="px-3.5 py-2 text-xs font-semibold text-white bg-teal-700 hover:bg-teal-800 rounded-lg transition-colors cursor-pointer"
            >
              Aplicar Pesos AHP ao Simulador
            </button>
          </div>
        </div>

        {/* Presets AHP */}
        <div className="mt-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-2">
            Perfis de Referência Pré-Calibrados
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
            {AHP_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                onClick={() => handleSelectPreset(preset.matrix)}
                className="text-left p-2.5 rounded-lg border border-slate-200 hover:border-teal-600 hover:bg-teal-50/40 transition-colors cursor-pointer"
              >
                <div className="text-xs font-semibold text-slate-900">{preset.label}</div>
                <div className="text-[11px] text-slate-500 mt-0.5 leading-snug">{preset.subtitle}</div>
              </button>
            ))}
          </div>
        </div>

        {/* Matriz 5x5 + Resultados */}
        <div className="mt-4 grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          <div className="xl:col-span-8 overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2 px-2 text-left font-semibold">Critério (Linha vs. Coluna)</th>
                  {AHP_CRITERIA.map((crit) => (
                    <th key={crit.key} className="py-2 px-2 text-center font-semibold">
                      <span className="font-mono text-[11px] text-slate-400 mr-1">{crit.code}</span>
                      {crit.shortLabel}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {AHP_CRITERIA.map((rowCrit, i) => (
                  <tr key={rowCrit.key} className="border-b border-slate-100">
                    <td className="py-2 px-2 font-medium text-slate-800 whitespace-nowrap">
                      <span className="font-mono text-[11px] text-teal-700 mr-1.5">{rowCrit.code}</span>
                      {rowCrit.label}
                    </td>
                    {AHP_CRITERIA.map((colCrit, j) => {
                      const val = matrix[i]?.[j] ?? 1;
                      if (i === j) {
                        return (
                          <td
                            key={colCrit.key}
                            className="py-2 px-2 text-center font-mono text-slate-400 bg-slate-50"
                          >
                            1
                          </td>
                        );
                      }
                      if (i < j) {
                        return (
                          <td key={colCrit.key} className="py-1.5 px-1.5 text-center">
                            <select
                              aria-label={`${rowCrit.shortLabel} versus ${colCrit.shortLabel}`}
                              value={snapSaatyValue(val)}
                              onChange={(e) => handleCellChange(i, j, Number(e.target.value))}
                              className="w-full min-w-[78px] px-1.5 py-1 text-xs font-mono text-slate-900 bg-white border border-slate-300 rounded focus:outline-none focus:border-teal-600"
                            >
                              {SAATY_SCALE_OPTIONS.map((opt) => (
                                <option key={opt.label} value={opt.value}>
                                  {opt.label.split(' ')[0]}
                                </option>
                              ))}
                            </select>
                          </td>
                        );
                      }
                      return (
                        <td
                          key={colCrit.key}
                          className="py-2 px-2 text-center font-mono text-slate-500 bg-slate-50/60 tabular-nums"
                          title={`Recíproco automático: 1 / (${colCrit.shortLabel} vs ${rowCrit.shortLabel})`}
                        >
                          {formatReciprocalValue(val)}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Resumo Autovetor + Consistência */}
          <div className="xl:col-span-4 bg-slate-50 border border-slate-200 rounded-lg p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-800">Vetor de Prioridades (Autovetor)</span>
              <span className="text-[11px] font-mono text-slate-500">
                {config.weightMethod === 'ahp' ? 'Ativo no mapa' : 'Pronto para aplicar'}
              </span>
            </div>

            <div className="space-y-2">
              {AHP_CRITERIA.map((crit) => {
                const pct = ahpResult.weights[crit.key];
                return (
                  <div key={crit.key} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-slate-700">{crit.label}</span>
                      <span className="font-mono font-semibold text-slate-900 tabular-nums">
                        {pct}%
                      </span>
                    </div>
                    <div className="h-1.5 w-full bg-slate-200 rounded-full overflow-hidden">
                      <div
                        className="h-full bg-teal-700 rounded-full"
                        style={{ width: `${Math.min(100, pct)}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="pt-3 border-t border-slate-200 grid grid-cols-3 gap-2 text-center">
              <div className="bg-white border border-slate-200 rounded p-2">
                <div className="text-[10px] uppercase tracking-wider text-slate-500">λ máx</div>
                <div className="text-xs font-mono font-bold text-slate-900 tabular-nums mt-0.5">
                  {ahpResult.lambdaMax.toFixed(3)}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded p-2">
                <div className="text-[10px] uppercase tracking-wider text-slate-500">IC (CI)</div>
                <div className="text-xs font-mono font-bold text-slate-900 tabular-nums mt-0.5">
                  {ahpResult.ci.toFixed(3)}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded p-2">
                <div className="text-[10px] uppercase tracking-wider text-slate-500">RC (CR)</div>
                <div
                  className={`text-xs font-mono font-bold tabular-nums mt-0.5 ${
                    ahpResult.isConsistent ? 'text-emerald-700' : 'text-red-700'
                  }`}
                >
                  {ahpResult.cr.toFixed(3)}
                </div>
              </div>
            </div>

            <div
              className={`flex items-start gap-2 p-2.5 rounded-lg border text-xs ${
                ahpResult.isConsistent
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                  : 'bg-red-50 border-red-200 text-red-900'
              }`}
            >
              {ahpResult.isConsistent ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0 mt-0.5" />
              ) : (
                <AlertTriangle className="w-4 h-4 text-red-700 shrink-0 mt-0.5" />
              )}
              <div>
                <div className="font-semibold">
                  {ahpResult.isConsistent
                    ? 'Matriz Consistente (CR < 0,10)'
                    : 'Matriz Inconsistente (CR ≥ 0,10)'}
                </div>
                <div className="text-[11px] opacity-90 mt-0.5">
                  {ahpResult.isConsistent
                    ? 'Os julgamentos pareados respeitam a transitividade lógica (RI₅ = 1,12).'
                    : 'Há contradição entre pares (ex.: A > B, B > C, mas C > A). Revise os valores acima da diagonal.'}
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 2. Ponderação Objetiva via PCA (Dantas, 2021) */}
      <section className="bg-white border border-slate-200 rounded-xl p-5">
        <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-slate-100">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-600">
              <Sparkles className="w-3.5 h-3.5 text-teal-700" />
              Ponderação Estatística Sem Viés Subjetivo · PCA (Dantas, 2021)
            </div>
            <h2 className="text-base font-bold text-slate-900 mt-1">
              Pesos Objetivos por Análise de Componentes Principais (PC1)
            </h2>
            <p className="text-xs text-slate-600 mt-0.5">
              Extraídos diretamente da matriz de correlação das células H3 da cidade ativa. O 1º Componente Principal explica{' '}
              <strong className="font-mono text-slate-900 tabular-nums">
                {pcaResult.explainedVariancePct.toFixed(1)}%
              </strong>{' '}
              da variância territorial combinada.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onApplyPcaWeights(pcaResult.weights)}
            className="px-3.5 py-2 text-xs font-semibold text-slate-800 bg-slate-100 hover:bg-slate-200 border border-slate-300 rounded-lg transition-colors cursor-pointer"
          >
            Aplicar Pesos PCA ao Simulador
          </button>
        </div>

        <div className="mt-4 grid grid-cols-2 sm:grid-cols-5 gap-3">
          {AHP_CRITERIA.map((crit, idx) => {
            const pct = pcaResult.weights[crit.key];
            const loading = pcaResult.rawLoadings[idx] ?? 0;
            return (
              <div
                key={crit.key}
                className="p-3 rounded-lg bg-slate-50 border border-slate-200"
              >
                <div className="text-[11px] font-medium text-slate-600">{crit.shortLabel}</div>
                <div className="text-xl font-bold font-mono text-slate-900 tabular-nums mt-1">
                  {pct}%
                </div>
                <div className="text-[10px] font-mono text-slate-500 tabular-nums">
                  Carga |v₁|: {loading.toFixed(3)}
                </div>
                <div className="h-1.5 w-full bg-slate-200 rounded-full overflow-hidden mt-2">
                  <div
                    className="h-full bg-slate-700 rounded-full"
                    style={{ width: `${Math.min(100, pct)}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* 3. Simulador Probabilístico de Huff (1963) & MaxCap */}
      <section className="bg-white border border-slate-200 rounded-xl p-5">
        <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-slate-100">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700">
              <Sliders className="w-3.5 h-3.5" />
              Interação Espacial Gravitacional · Huff (1963) & MaxCap (Goodchild, 1984; ReVelle, 1986)
            </div>
            <h2 className="text-base font-bold text-slate-900 mt-1">
              Simulador de Market Share Antes vs. Depois & Canibalização Probabilística
            </h2>
            <p className="text-xs text-slate-600 mt-0.5">
              Estima a probabilidade <span className="font-mono">Pᵢⱼ = (Sⱼ / dᵢⱼ^β) / Σ(Sₖ / dᵢₖ^β)</span> de cada célula H3 consumir no novo ponto frente às lojas da rede e polos concorrentes.
            </p>
          </div>
          <button
            type="button"
            onClick={onGoToMapWithHuff}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-white bg-teal-700 hover:bg-teal-800 rounded-lg transition-colors cursor-pointer"
          >
            <MapIcon className="w-3.5 h-3.5" />
            Pintar Probabilidade Huff no Mapa
          </button>
        </div>

        {/* Sliders de calibração Huff */}
        <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-4 bg-slate-50 border border-slate-200 rounded-lg p-4">
          <div>
            <div className="flex items-center justify-between text-xs mb-1.5">
              <label htmlFor="huff-beta-slider" className="font-semibold text-slate-800">
                Fricção da Distância (β)
              </label>
              <span className="font-mono font-bold text-teal-800 tabular-nums">
                β = {config.huffBeta.toFixed(1)}
              </span>
            </div>
            <input
              id="huff-beta-slider"
              type="range"
              min={1.0}
              max={3.5}
              step={0.1}
              value={config.huffBeta}
              onChange={(e) => onUpdateConfig({ huffBeta: Number(e.target.value) })}
              className="w-full accent-teal-700 cursor-pointer"
            />
            <div className="flex justify-between text-[10px] text-slate-500 mt-1">
              <span>1,0 (Destino raro / alta mobilidade)</span>
              <span>2,0 (Padrão urbano)</span>
              <span>3,5 (Proximidade estrita)</span>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between text-xs mb-1.5">
              <label htmlFor="huff-attr-slider" className="font-semibold text-slate-800">
                Atratividade Padrão da Nova Loja (Sⱼ · m² eq.)
              </label>
              <span className="font-mono font-bold text-teal-800 tabular-nums">
                Sⱼ = {config.huffCandidateAttr}
              </span>
            </div>
            <input
              id="huff-attr-slider"
              type="range"
              min={60}
              max={400}
              step={10}
              value={config.huffCandidateAttr}
              onChange={(e) => onUpdateConfig({ huffCandidateAttr: Number(e.target.value) })}
              className="w-full accent-teal-700 cursor-pointer"
            />
            <div className="flex justify-between text-[10px] text-slate-500 mt-1">
              <span>60 (Loja compacta)</span>
              <span>120–200 (Padrão bairro)</span>
              <span>400 (Âncora / Flagship)</span>
            </div>
          </div>
        </div>

        {/* Tabela Antes vs Depois por Candidato */}
        <div className="mt-4 overflow-x-auto">
          {candidates.length === 0 ? (
            <div className="text-xs text-slate-500 py-6 text-center bg-slate-50 rounded-lg border border-dashed border-slate-200">
              Cadastre ao menos um endereço candidato no mapa para simular a captura probabilística de Huff.
            </div>
          ) : (
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b-2 border-slate-200 text-slate-500">
                  <th className="py-2 px-2 text-left font-semibold">Candidato</th>
                  <th className="py-2 px-2 text-right font-semibold">Demanda Huff</th>
                  <th className="py-2 px-2 text-right font-semibold">Share Loja</th>
                  <th className="py-2 px-2 text-right font-semibold">Ganho Líq. Rede</th>
                  <th className="py-2 px-2 text-right font-semibold">Canibaliz. Huff</th>
                  <th className="py-2 px-2 text-right font-semibold">Share Rede (Antes → Depois)</th>
                  <th className="py-2 px-2 text-right font-semibold">MaxCap (Mais Próx.)</th>
                </tr>
              </thead>
              <tbody>
                {candidates.map((cand) => {
                  const h = cand.huff;
                  if (!h) return null;
                  const highCannib = h.cannibalizationPct >= 30;
                  return (
                    <tr key={cand.id} className="border-b border-slate-100 hover:bg-slate-50/70">
                      <td className="py-2.5 px-2">
                        <div className="font-semibold text-slate-900">
                          #{cand.rank} · {cand.label}
                        </div>
                        <div className="text-[11px] text-slate-500">{cand.neighborhood}</div>
                      </td>
                      <td className="py-2.5 px-2 text-right font-mono font-semibold text-slate-900 tabular-nums">
                        {h.capturedDemand.toLocaleString('pt-BR')}
                      </td>
                      <td className="py-2.5 px-2 text-right font-mono font-semibold text-teal-800 tabular-nums">
                        {h.marketSharePct.toFixed(1)}%
                      </td>
                      <td className="py-2.5 px-2 text-right font-mono font-semibold text-emerald-700 tabular-nums">
                        +{h.netNetworkGain.toLocaleString('pt-BR')}
                      </td>
                      <td
                        className={`py-2.5 px-2 text-right font-mono font-semibold tabular-nums ${
                          highCannib ? 'text-red-700' : 'text-slate-700'
                        }`}
                      >
                        {h.cannibalizationPct.toFixed(1)}%
                      </td>
                      <td className="py-2.5 px-2 text-right font-mono text-slate-700 tabular-nums">
                        {h.networkShareBeforePct.toFixed(1)}% →{' '}
                        <strong className="text-slate-900">{h.networkShareAfterPct.toFixed(1)}%</strong>
                      </td>
                      <td className="py-2.5 px-2 text-right font-mono text-slate-700 tabular-nums">
                        {h.maxcapDemand.toLocaleString('pt-BR')}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>

        {focusCandidateLabel && (
          <div className="mt-3 text-[11px] text-slate-500 flex items-center justify-between flex-wrap gap-2">
            <span>
              Superfície ativa na camada <strong className="text-slate-700">Probabilidade de Huff</strong>:{' '}
              <strong className="text-teal-800">{focusCandidateLabel}</strong>. Clique em outro candidato no mapa para alternar a superfície.
            </span>
          </div>
        )}
      </section>

      {/* 4. Plugin PyQGIS Instalável */}
      <section className="bg-white border border-slate-200 rounded-xl p-5">
        <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-slate-100">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-600">
              <Layers className="w-3.5 h-3.5 text-teal-700" />
              Portabilidade Desktop · QGIS 3.28+ / 4.x (PyQGIS Qt5/Qt6)
            </div>
            <h2 className="text-base font-bold text-slate-900 mt-1">
              Plugin Instalável para QGIS — Território H3 Geomarketing (5 Algoritmos)
            </h2>
            <p className="text-xs text-slate-600 mt-0.5">
              Pacote completo pronto para rodar no Processing Toolbox com dados reais (Censo IBGE, CNEFE, OSM e base própria de lojas), replicando exatamente o pipeline científico de 2 estágios deste simulador.
            </p>
          </div>
          <a
            href="/downloads/territorio_h3_geomarketing.zip"
            download="territorio_h3_geomarketing.zip"
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold text-white bg-slate-900 hover:bg-slate-800 rounded-lg transition-colors"
          >
            <Download className="w-3.5 h-3.5" />
            Baixar Plugin QGIS (.zip)
          </a>
        </div>

        <div className="mt-4 grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-7 space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Arquitetura de 2 Estágios (Salgado et al., 2019 · Processing Toolbox)
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
              <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                <div className="font-mono text-[11px] font-bold text-teal-800">1A · Grade H3 & Geodemanda</div>
                <div className="text-[11px] text-slate-600 mt-0.5">
                  Spatial Join Censo + CNEFE/OSM, PEA-Dia, critério único ABEP/FGV e KDE de concorrência.
                </div>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                <div className="font-mono text-[11px] font-bold text-teal-800">1B · Score AHP / PCA / OLS + Clusters</div>
                <div className="text-[11px] text-slate-600 mt-0.5">
                  Autovetor AHP (CR &lt; 0,10), PCA (Dantas, 2021), Regressão OLS, K-Means e áreas brancas.
                </div>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                <div className="font-mono text-[11px] font-bold text-teal-800">2A · Áreas de Influência & Overlap</div>
                <div className="text-[11px] text-slate-600 mt-0.5">
                  Isocotas, isócronas viárias (ORS/QNEAT3), 3 anéis (60/25/15%) e matriz de sobreposição.
                </div>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                <div className="font-mono text-[11px] font-bold text-teal-800">2B · Huff + MaxCap + Similaridade</div>
                <div className="text-[11px] text-slate-600 mt-0.5">
                  Probabilidade Huff (Antes vs. Depois), ganho líquido, canibalização, MaxCap e loja-espelho.
                </div>
              </div>
              <div className="sm:col-span-2 p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                <div className="font-mono text-[11px] font-bold text-teal-800">2C · Relatório Executivo HTML + Street View</div>
                <div className="text-[11px] text-slate-600 mt-0.5">
                  Exporta dossiê autônomo pronto para PDF (Ctrl+P) com links diretos para vistoria no Google Street View e nota LGPD (Banerjee, 2019).
                </div>
              </div>
            </div>
          </div>

          <div className="lg:col-span-5 bg-slate-50 border border-slate-200 rounded-lg p-3.5 text-xs space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-600">
              Instalação no QGIS Desktop (3 Passos)
            </div>
            <ol className="list-decimal list-inside space-y-1.5 text-slate-700 leading-relaxed">
              <li>
                Baixe o arquivo <span className="font-mono text-slate-900">territorio_h3_geomarketing.zip</span> acima.
              </li>
              <li>
                No QGIS, acesse <strong>Complementos → Gerenciar e Instalar Complementos → Instalar a partir do ZIP</strong> e selecione o arquivo.
              </li>
              <li>
                Abra a <strong>Caixa de Ferramentas de Processamento</strong> (<span className="font-mono">Ctrl+Alt+T</span>) e expanda o provedor <strong>Território H3 Geomarketing</strong>.
              </li>
            </ol>
            <div className="pt-2 border-t border-slate-200 text-[11px] text-slate-500">
              Inclui suporte nativo a <span className="font-mono">numpy</span> (embutido no QGIS) com fallback em Python puro, sem dependências externas obrigatórias.
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};

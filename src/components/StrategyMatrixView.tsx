import { useState } from 'react';
import { Check, CheckCircle2, Compass, Layers, Target } from 'lucide-react';
import {
  ABEP_CLASS_INFO,
  BUSINESS_AREAS,
  FGV_CLASS_INFO,
  TERRITORIAL_STRATEGIES,
} from '../data/cities';
import { formatBRL } from '../engine/h3Engine';
import { TRADE_AREA_MODE_INFO } from '../engine/tradeAreaEngine';
import { AhpHuffLabSection } from './AhpHuffLabSection';
import {
  AhpResult,
  BusinessAreaId,
  CityPreset,
  EvaluatedCandidate,
  PcaResult,
  ScoreWeights,
  StudyConfig,
  TerritorialClusterSummary,
  TerritorialStrategyId,
  TradeAreaMode,
} from '../types/geo';

interface StrategyMatrixViewProps {
  city: CityPreset;
  config: StudyConfig;
  clusters: TerritorialClusterSummary[];
  candidates: EvaluatedCandidate[];
  whiteSpaceCount: number;
  overlapCount: number;
  ahpResult: AhpResult;
  pcaResult: PcaResult;
  focusCandidateLabel: string | null;
  onUpdateConfig: (patch: Partial<StudyConfig>) => void;
  onApplyStrategy: (strategyId: TerritorialStrategyId) => void;
  onApplyAhpWeights: (weights: ScoreWeights) => void;
  onApplyPcaWeights: (weights: ScoreWeights) => void;
  onGoToMapWithClusters: () => void;
  onGoToMapWithHuff: () => void;
}

const SIX_SEGMENTATION_CRITERIA = [
  {
    id: 'identificavel',
    title: 'Identificável',
    question: 'Dá para saber sem esforço a qual grupo cada célula H3 ou loja pertence?',
    autoPass: true,
    evidence: 'Cada célula H3 recebe cluster determinístico K-Means + índice H3 rastreável.',
  },
  {
    id: 'substancial',
    title: 'Substancial',
    question: 'Os clusters têm volume suficiente para justificar ação própria?',
    autoPass: true,
    evidence: 'Distribuição equilibrada em 4 arquétipos com massa crítica de PEA-Dia e renda.',
  },
  {
    id: 'acessivel',
    title: 'Acessível',
    question: 'A empresa consegue alcançar o grupo via mídia geolocalizada, ponto ou vendedor?',
    autoPass: true,
    evidence: 'Células exportáveis em GeoJSON (QGIS) para segmentação de mídia e rotas.',
  },
  {
    id: 'estavel',
    title: 'Estável',
    question: 'As variáveis estruturais continuam válidas no horizonte de 12+ meses?',
    autoPass: true,
    evidence: 'Ancorado em Censo IBGE 2022 + CNEFE + infraestrutura viária OSM.',
  },
  {
    id: 'diferenciavel',
    title: 'Diferenciável',
    question: 'Os grupos são distintos entre si a ponto de exigirem oferta/preço diferentes?',
    autoPass: true,
    evidence: 'Separação clara entre polos corporativos A, eixos residenciais e comércio popular.',
  },
  {
    id: 'acionavel',
    title: 'Acionável',
    question: 'O grupo se converte em decisão prática com retorno mensurável?',
    autoPass: true,
    evidence: 'Cada cluster está vinculado a recomendação de mix, preço e estratégia de entrada.',
  },
];

export function StrategyMatrixView({
  city,
  config,
  clusters,
  candidates,
  whiteSpaceCount,
  overlapCount,
  ahpResult,
  pcaResult,
  focusCandidateLabel,
  onUpdateConfig,
  onApplyStrategy,
  onApplyAhpWeights,
  onApplyPcaWeights,
  onGoToMapWithClusters,
  onGoToMapWithHuff,
}: StrategyMatrixViewProps) {
  const [checkedCriteria, setCheckedCriteria] = useState<Record<string, boolean>>({
    identificavel: true,
    substancial: true,
    acessivel: true,
    estavel: true,
    diferenciavel: true,
    acionavel: true,
  });

  const activeArea =
    BUSINESS_AREAS.find((a) => a.id === config.businessArea) ?? BUSINESS_AREAS[0];
  const topCandidate = candidates[0] ?? null;

  const passedCount = Object.values(checkedCriteria).filter(Boolean).length;

  return (
    <div className="flex-1 overflow-y-auto bg-slate-50">
      <div className="max-w-[1360px] mx-auto px-6 py-6 space-y-6">
        {/* Header */}
        <div className="border-b border-slate-200 pb-5">
          <div className="text-xs text-slate-500">
            Fundamentos & Governança do Estudo · {city.name} ({city.state})
          </div>
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight mt-1">
            Matriz Estratégica, 4 Ps Geográficos & Segmentação
          </h1>
          <p className="text-sm text-slate-600 mt-1 max-w-3xl">
            Sem o pilar estratégico, o software e os dados viram ferramenta sem rumo. Defina a
            pergunta de negócio, audite as fontes e alinhe estratégia territorial, desenho de área e
            clusters antes de decidir.
          </p>
        </div>

        {/* 1. Pilar Estratégico + Método em 4 Etapas */}
        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Target className="w-4 h-4 text-teal-700" />
              Etapa 1 — Pergunta de Negócio (Pilar Estratégico)
            </h2>
            <span className="text-xs text-slate-500">
              A ordem separa análise de achismo: Pergunta → Fontes → Cruzamento → Área
            </span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 space-y-2">
              <label className="block text-xs font-medium text-slate-700">
                Escreva a pergunta com critério de resposta (incluída no Relatório Executivo)
              </label>
              <input
                type="text"
                value={config.studyObjective}
                onChange={(e) => onUpdateConfig({ studyObjective: e.target.value })}
                className="w-full px-3.5 py-2.5 text-sm text-slate-900 bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
              />
              <div className="flex flex-wrap gap-2 pt-1 text-[11px]">
                <button
                  type="button"
                  onClick={() =>
                    onUpdateConfig({
                      studyObjective:
                        'Qual ponto concentra mais público-alvo no trajeto casa-trabalho (PEA-Dia) com baixa canibalização?',
                      demographicBase: 'pea_dia',
                      tradeAreaMode: 'isocrona',
                    })
                  }
                  className="text-teal-800 hover:underline cursor-pointer"
                >
                  Modelo Cafeteria / Farmácia (PEA-Dia · Isócrona)
                </button>
                <span className="text-slate-300">·</span>
                <button
                  type="button"
                  onClick={() =>
                    onUpdateConfig({
                      studyObjective:
                        'Qual endereço concentra mais moradores recorrentes a 10 minutos a pé, com renda aderente e baixa concorrência?',
                      demographicBase: 'residente',
                      tradeAreaMode: 'isocrona',
                      tradeAreaPrimaryMinutes: 10,
                    })
                  }
                  className="text-teal-800 hover:underline cursor-pointer"
                >
                  Modelo Academia de Bairro (Residente · 10 min)
                </button>
                <span className="text-slate-300">·</span>
                <button
                  type="button"
                  onClick={() =>
                    onUpdateConfig({
                      studyObjective:
                        'Onde existem áreas brancas de alto potencial fora da sobreposição dos representantes atuais?',
                      showWhiteSpaces: true,
                      tradeAreaMode: 'isocota',
                    })
                  }
                  className="text-teal-800 hover:underline cursor-pointer"
                >
                  Modelo Indústria / Vendas (Áreas Brancas · Isocota)
                </button>
              </div>
            </div>

            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3.5 text-xs space-y-2">
              <div className="font-semibold text-slate-900">Os 3 Pilares no Estudo Atual</div>
              <div className="space-y-1.5 text-slate-600">
                <div>
                  <strong className="text-slate-900">Técnico:</strong> Grade H3 Res {config.resolution} ·{' '}
                  {TRADE_AREA_MODE_INFO[config.tradeAreaMode].label}
                </div>
                <div>
                  <strong className="text-slate-900">Metodológico:</strong> Critério único{' '}
                  {config.criterion === 'abep' ? 'ABEP Brasil' : 'FGV Social 2024'} · Base{' '}
                  {config.demographicBase === 'pea_dia'
                    ? 'PEA-Dia'
                    : config.demographicBase === 'residente'
                      ? 'Residente'
                      : 'Híbrida'}
                </div>
                <div>
                  <strong className="text-slate-900">Estratégico:</strong> {activeArea.label} ·{' '}
                  {
                    TERRITORIAL_STRATEGIES.find((s) => s.id === config.strategy)?.title
                  }
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 1B. Laboratório Científico: Matriz AHP, PCA, Modelo de Huff & Plugin QGIS */}
        <AhpHuffLabSection
          config={config}
          candidates={candidates}
          ahpResult={ahpResult}
          pcaResult={pcaResult}
          focusCandidateLabel={focusCandidateLabel}
          onUpdateConfig={onUpdateConfig}
          onApplyAhpWeights={onApplyAhpWeights}
          onApplyPcaWeights={onApplyPcaWeights}
          onGoToMapWithHuff={onGoToMapWithHuff}
        />

        {/* 2. As 4 Estratégias Territoriais (Interactive Weight Presets) */}
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900">
              4 Formas de Vencer no Território (clique para calibrar a fórmula H3)
            </h2>
            <span className="text-xs text-slate-500">
              Nenhuma está certa isoladamente — depende da lógica do negócio
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            {TERRITORIAL_STRATEGIES.map((st) => {
              const active = config.strategy === st.id;
              return (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => onApplyStrategy(st.id)}
                  className={`text-left p-4 rounded-xl border transition-all cursor-pointer flex flex-col justify-between gap-3 ${
                    active
                      ? 'bg-teal-50/60 border-teal-700 ring-1 ring-teal-700'
                      : 'bg-white border-slate-200 hover:border-slate-300'
                  }`}
                >
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-teal-800">{st.subtitle}</span>
                      {active && <CheckCircle2 className="w-4 h-4 text-teal-700 shrink-0" />}
                    </div>
                    <div className="text-base font-bold text-slate-900">{st.title}</div>
                    <p className="text-xs text-slate-600 leading-relaxed">{st.logic}</p>
                  </div>
                  <div className="pt-2 border-t border-slate-200/80 text-[11px] text-slate-500">
                    <strong className="text-slate-700">Exemplo:</strong> {st.example}
                  </div>
                </button>
              );
            })}
          </div>
        </section>

        {/* 3. Aplicações por Área de Negócio + 4 Desenhos de Área de Influência */}
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
            <h2 className="text-sm font-bold text-slate-900">
              Onde o Geomarketing Atua em Cada Área
            </h2>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              {BUSINESS_AREAS.map((area) => {
                const active = config.businessArea === area.id;
                return (
                  <button
                    key={area.id}
                    type="button"
                    onClick={() => onUpdateConfig({ businessArea: area.id as BusinessAreaId })}
                    className={`px-3 py-2 text-xs font-medium rounded-lg border text-left transition-colors cursor-pointer ${
                      active
                        ? 'border-teal-700 bg-teal-50 text-teal-900 font-semibold'
                        : 'border-slate-200 text-slate-700 hover:bg-slate-50'
                    }`}
                  >
                    {area.label}
                  </button>
                );
              })}
            </div>
            <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 space-y-1.5 text-xs">
              <div className="font-semibold text-slate-900">{activeArea.label}</div>
              <p className="text-slate-700">{activeArea.coreQuestion}</p>
              <div className="text-[11px] text-slate-500 pt-1">
                <strong>Foco na plataforma:</strong> {activeArea.focusMetric}
              </div>
              <div className="text-[11px] font-mono text-teal-800 pt-1">
                {city.name}: {candidates.length} candidatos · {overlapCount} sobreposições ·{' '}
                {whiteSpaceCount} áreas brancas H3
              </div>
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Compass className="w-4 h-4 text-teal-700" />
              4 Formas de Desenhar a Área de Influência
            </h2>
            <div className="space-y-2">
              {(Object.keys(TRADE_AREA_MODE_INFO) as TradeAreaMode[]).map((mode) => {
                const info = TRADE_AREA_MODE_INFO[mode];
                const active = config.tradeAreaMode === mode;
                return (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => onUpdateConfig({ tradeAreaMode: mode })}
                    className={`w-full text-left p-3 rounded-lg border transition-colors cursor-pointer ${
                      active
                        ? 'border-teal-700 bg-teal-50/60'
                        : 'border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs font-semibold text-slate-900">
                      <span>{info.label}</span>
                      <span className="font-mono text-[11px] text-teal-800">
                        {active ? 'Ativo no mapa' : info.unit}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-600 mt-0.5">{info.summary}</p>
                    <div className="text-[10px] text-slate-500 mt-1">
                      <strong>Ideal para:</strong> {info.bestFor}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </section>

        {/* 4. Segmentação Territorial (K-Means) + Teste dos 6 Critérios (Aula 2.3) */}
        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <Layers className="w-4 h-4 text-teal-700" />
                Segmentação Territorial Multiatributos (Clusters K-Means) & Teste dos 6 Critérios
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Processo em 4 etapas aplicado automaticamente à grade H3 de {city.name}: Definir →
                Variáveis (Renda, PEA-Dia, Residente, Concorrência) → Clusterizar → Nomear.
              </p>
            </div>
            <button
              type="button"
              onClick={onGoToMapWithClusters}
              className="px-3.5 py-2 text-xs font-semibold text-teal-800 bg-teal-50 hover:bg-teal-100 rounded-lg cursor-pointer whitespace-nowrap"
            >
              Ver Clusters no Mapa H3 →
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {clusters.map((cl) => (
              <div
                key={cl.id}
                className="border border-slate-200 rounded-xl p-4 space-y-2.5 flex flex-col justify-between"
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className="w-3 h-3 rounded-sm shrink-0"
                      style={{ backgroundColor: cl.color }}
                    />
                    <span className="font-mono tabular-nums text-[11px] text-slate-500">
                      {cl.cellCount} hex ({cl.sharePct}%)
                    </span>
                  </div>
                  <h3 className="text-sm font-bold text-slate-900">{cl.name}</h3>
                  <p className="text-xs text-slate-600 leading-relaxed">{cl.description}</p>
                </div>

                <div className="pt-2.5 border-t border-slate-100 space-y-1 text-[11px]">
                  <div className="flex justify-between">
                    <span className="text-slate-500">Score / Renda média</span>
                    <span className="font-mono tabular-nums font-semibold text-slate-900">
                      {cl.avgScore} · {formatBRL(cl.avgIncome)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">PEA-Dia / Residente</span>
                    <span className="font-mono tabular-nums text-slate-700">
                      {cl.avgPeaDia.toLocaleString('pt-BR')} /{' '}
                      {cl.avgResidente.toLocaleString('pt-BR')}
                    </span>
                  </div>
                  <div className="pt-1.5 text-slate-700">
                    <strong>Ação:</strong> {cl.recommendedAction}
                  </div>
                </div>
              </div>
            ))}
          </div>

          {/* 6 Criteria Checklist */}
          <div className="pt-3 border-t border-slate-200 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold text-slate-900">
                Auditoria dos 6 Critérios da Segmentação (Decisão vs. Relatório)
              </h3>
              <span className="text-xs font-mono tabular-nums font-semibold text-teal-800">
                {passedCount}/6 validados
              </span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {SIX_SEGMENTATION_CRITERIA.map((cr) => {
                const checked = Boolean(checkedCriteria[cr.id]);
                return (
                  <button
                    key={cr.id}
                    type="button"
                    onClick={() =>
                      setCheckedCriteria((prev) => ({ ...prev, [cr.id]: !prev[cr.id] }))
                    }
                    className={`text-left p-3 rounded-lg border transition-colors cursor-pointer ${
                      checked
                        ? 'bg-slate-50 border-teal-700/40'
                        : 'bg-white border-slate-200 opacity-75'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs font-semibold text-slate-900">
                      <span>{cr.title}</span>
                      <span
                        className={`w-4 h-4 rounded flex items-center justify-center ${
                          checked
                            ? 'bg-teal-700 text-white'
                            : 'border border-slate-300 bg-white'
                        }`}
                      >
                        {checked && <Check className="w-3 h-3" />}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-600 mt-1">{cr.question}</p>
                    <p className="text-[10px] text-slate-500 mt-1">{cr.evidence}</p>
                  </button>
                );
              })}
            </div>
          </div>
        </section>

        {/* 5. Auditoria ABEP vs FGV Social (Armadilha 2 Reference) */}
        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-900">
              Auditoria de Fontes (Armadilha 2): ABEP Critério Brasil vs. FGV Social 2024
            </h2>
            <span className="text-xs text-slate-500">
              Critério ativo único neste estudo:{' '}
              <strong className="text-teal-800">
                {config.criterion === 'abep' ? 'ABEP (6 grupos por pontos)' : 'FGV Social (renda)'}
              </strong>
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 text-xs">
            <div className="space-y-2">
              <div className="font-semibold text-slate-900">
                ABEP — Critério Brasil (Pontuação de bens, escolaridade e saneamento)
              </div>
              <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg">
                {(Object.keys(ABEP_CLASS_INFO) as Array<keyof typeof ABEP_CLASS_INFO>).map((k) => (
                  <div key={k} className="px-3 py-1.5 flex justify-between">
                    <span className="font-semibold text-slate-800">{ABEP_CLASS_INFO[k].label}</span>
                    <span className="font-mono text-slate-600">
                      {ABEP_CLASS_INFO[k].pointsRange} · {ABEP_CLASS_INFO[k].avgIncomeRef}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="space-y-2">
              <div className="font-semibold text-slate-900">
                FGV Social (2024 — Faixas diretas de renda mensal domiciliar)
              </div>
              <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg">
                {(Object.keys(FGV_CLASS_INFO) as Array<keyof typeof FGV_CLASS_INFO>).map((k) => (
                  <div key={k} className="px-3 py-1.5 flex justify-between">
                    <span className="font-semibold text-slate-800">{FGV_CLASS_INFO[k].label}</span>
                    <span className="font-mono text-slate-600">{FGV_CLASS_INFO[k].incomeRange}</span>
                  </div>
                ))}
              </div>
              {topCandidate && (
                <p className="text-[11px] text-slate-600 pt-1">
                  <strong>Exemplo vivo (#1 {topCandidate.neighborhood}):</strong>{' '}
                  {topCandidate.trap2Comparison}
                </p>
              )}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}

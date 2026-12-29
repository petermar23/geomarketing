import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  Eye,
  FileJson,
  FileSpreadsheet,
  Printer,
  Trash2,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { formatBRL, GEOCODING_PRECISION_META } from '../engine/h3Engine';
import { CityPreset, EvaluatedCandidate, StudyConfig } from '../types/geo';

interface ComparisonViewProps {
  city: CityPreset;
  config: StudyConfig;
  candidates: EvaluatedCandidate[];
  onSelectCandidateOnMap: (id: string) => void;
  onRemoveCandidate: (id: string) => void;
  onExportHtmlReport: () => void;
  onExportCsv: () => void;
  onExportGeoJson: () => void;
}

const SERIES_COLORS = ['#0f766e', '#2563eb', '#d97706', '#64748b'];

export function ComparisonView({
  city,
  config,
  candidates,
  onSelectCandidateOnMap,
  onRemoveCandidate,
  onExportHtmlReport,
  onExportCsv,
  onExportGeoJson,
}: ComparisonViewProps) {
  const top = candidates[0] ?? null;

  // Radar chart comparing up to 4 top candidates
  const topFour = candidates.slice(0, 4);
  const radarData = [
    {
      dimension: 'Demografia',
      ...Object.fromEntries(topFour.map((c) => [c.label, c.cell.breakdown.demografia])),
    },
    {
      dimension: 'Renda / Classe',
      ...Object.fromEntries(topFour.map((c) => [c.label, c.cell.breakdown.renda])),
    },
    {
      dimension: 'POIs CNEFE',
      ...Object.fromEntries(topFour.map((c) => [c.label, c.cell.breakdown.pois])),
    },
    {
      dimension: 'Concorrência',
      ...Object.fromEntries(topFour.map((c) => [c.label, c.cell.breakdown.concorrencia])),
    },
    {
      dimension: 'Acesso Viário',
      ...Object.fromEntries(topFour.map((c) => [c.label, c.cell.breakdown.acessibilidade])),
    },
  ];

  // Bar chart comparing PEA-Dia vs População Residente vs Público-Alvo Qualificado (Trap 1 visual!)
  const audienceData = candidates.map((c) => ({
    name: `${c.label} (${c.neighborhood.slice(0, 12)})`,
    'PEA-Dia': c.catchmentPeaDia,
    'Pop. Residente': c.catchmentPopulation,
    'Público-Alvo': c.catchmentTargetAudience,
  }));

  // Audit the 3 classic errors (Aula 4.1) against current setup
  const hasTrap1Candidate = candidates.some((c) => c.trap1Warning !== null);
  const auditChecks = [
    {
      title: '1. Raio fixo sem validação',
      ok: config.tradeAreaMode !== 'isocota',
      detail:
        config.tradeAreaMode === 'isocota'
          ? 'Você está usando Isocota (círculo perfeito). Ótimo para triagem uniforme entre muitas lojas, mas valide em Isócrona ou Distância Viária antes de assinar o ponto.'
          : `Desenho validado via ${
              config.tradeAreaMode === 'isocrona'
                ? `Isócrona (${config.tradeAreaPrimaryMinutes} min)`
                : config.tradeAreaMode === 'distancia_viaria'
                  ? 'Distância Viária'
                  : 'Agrupamento H3'
            }, respeitando deslocamento real.`,
    },
    {
      title: '2. Densidade tratada como potencial',
      ok: !hasTrap1Candidate,
      detail: hasTrap1Candidate
        ? 'Atenção: há ponto(s) com alto fluxo bruto mas baixa aderência à classe-alvo. Densidade impressiona; aderência decide.'
        : 'Todos os pontos estão filtrados por aderência à classe-alvo sob critério único documentado.',
    },
    {
      title: '3. Deslocamento de passagem vs. destino',
      ok: true,
      detail:
        config.demographicBase === 'pea_dia'
          ? 'Base em PEA-Dia (ideal para fluxo diurno / passagem: cafeterias, farmácias, alimentação).'
          : config.demographicBase === 'residente'
            ? 'Base em População Residente (ideal para destino recorrente de vizinhança: academias, supermercados de bairro).'
            : 'Base Híbrida combinando 50% PEA-Dia e 50% População Residente.',
    },
  ];

  return (
    <div className="flex-1 overflow-y-auto bg-slate-50">
      <div className="max-w-[1360px] mx-auto px-6 py-6 space-y-6">
        {/* Header & Export Toolbar */}
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-slate-200 pb-5">
          <div>
            <div className="text-xs text-slate-500">
              {city.name} ({city.state}) · IBGE {city.ibgeCode} ·{' '}
              {config.criterion === 'abep' ? 'Critério ABEP Brasil' : 'Critério FGV Social 2024'}
            </div>
            <h1 className="text-2xl font-bold text-slate-900 tracking-tight mt-1">
              Comparativo Executivo de Endereços ({candidates.length})
            </h1>
          </div>

          <div className="no-print flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onExportHtmlReport}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-white bg-teal-700 hover:bg-teal-800 rounded-lg transition-colors cursor-pointer whitespace-nowrap"
            >
              <Download className="w-3.5 h-3.5" />
              Resumo Executivo (HTML)
            </button>
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-slate-800 bg-white border border-slate-200 hover:bg-slate-50 rounded-lg transition-colors cursor-pointer whitespace-nowrap"
            >
              <Printer className="w-3.5 h-3.5" />
              Imprimir / Salvar PDF
            </button>
            <button
              type="button"
              onClick={onExportCsv}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-slate-800 bg-white border border-slate-200 hover:bg-slate-50 rounded-lg transition-colors cursor-pointer whitespace-nowrap"
            >
              <FileSpreadsheet className="w-3.5 h-3.5" />
              Exportar CSV
            </button>
            <button
              type="button"
              onClick={onExportGeoJson}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-slate-800 bg-white border border-slate-200 hover:bg-slate-50 rounded-lg transition-colors cursor-pointer whitespace-nowrap"
            >
              <FileJson className="w-3.5 h-3.5 text-teal-700" />
              Grade H3 (GeoJSON QGIS)
            </button>
            <a
              href="/downloads/territorio_h3_geomarketing.zip"
              download="territorio_h3_geomarketing.zip"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-slate-800 bg-white border border-slate-200 hover:bg-slate-50 rounded-lg transition-colors whitespace-nowrap"
            >
              <Download className="w-3.5 h-3.5 text-teal-700" />
              Plugin QGIS (.zip)
            </a>
          </div>
        </div>

        {/* Auto-Generated 1-Sentence Recommendation (Etapa 4) */}
        {top && (
          <section className="bg-white border border-slate-200 rounded-xl p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div className="space-y-1 max-w-3xl">
              <div className="text-xs font-semibold text-teal-800">
                Recomendação Executiva em 1 Frase (Etapa 4)
              </div>
              <p className="text-sm text-slate-900 leading-relaxed">
                O ponto prioritário é{' '}
                <strong>
                  {top.label} ({top.neighborhood} — {top.address})
                </strong>{' '}
                com Score H3 de <strong className="font-mono">{top.cell.score}/100</strong>,
                concentrando{' '}
                <strong className="font-mono">
                  {top.catchmentTargetAudience.toLocaleString('pt-BR')}
                </strong>{' '}
                consumidores do público-alvo no entorno ({top.cell.targetAlignmentPct}% de
                aderência), potencial estimado de{' '}
                <strong className="font-mono">{formatBRL(top.estimatedMonthlyRevenue)}/mês</strong>{' '}
                e <strong className="font-mono">{top.cannibalizationRiskPct}%</strong> de risco de
                sobreposição com a rede atual.
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <a
                href={top.streetViewUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold text-white bg-slate-900 hover:bg-slate-800 rounded-lg transition-colors whitespace-nowrap"
              >
                <Eye className="w-3.5 h-3.5" />
                Validar #1 no Street View
              </a>
            </div>
          </section>
        )}

        {/* Audit of the 3 Classic Errors */}
        <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {auditChecks.map((chk) => (
            <div
              key={chk.title}
              className="bg-white border border-slate-200 rounded-xl p-4 space-y-1.5"
            >
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
                {chk.ok ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                )}
                <span>{chk.title}</span>
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">{chk.detail}</p>
            </div>
          ))}
        </section>

        {/* Side-by-Side Comparison Table */}
        {candidates.length === 0 ? (
          <div className="bg-white border border-slate-200 rounded-xl p-10 text-center space-y-2">
            <p className="text-sm font-semibold text-slate-900">Nenhum ponto candidato na praça</p>
            <p className="text-xs text-slate-500">
              Volte ao Mapa & Grade H3 para buscar endereços ou clicar no mapa e adicionar pontos.
            </p>
          </div>
        ) : (
          <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-900">
                Matriz Comparativa Lado a Lado (N Endereços)
              </h2>
              <span className="text-xs text-slate-500">
                Meta mínima de sustentabilidade:{' '}
                <strong className="font-mono text-slate-800">
                  {formatBRL(config.minViableRevenue)}/mês
                </strong>
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <th className="py-3 px-4 font-semibold">Rank / Endereço</th>
                    <th className="py-3 px-3 font-semibold text-right">Score</th>
                    <th className="py-3 px-3 font-semibold text-right">PEA-Dia (Raio)</th>
                    <th className="py-3 px-3 font-semibold text-right">Residente</th>
                    <th className="py-3 px-3 font-semibold text-right">Público-Alvo</th>
                    <th className="py-3 px-3 font-semibold text-right">Renda / Classe</th>
                    <th className="py-3 px-3 font-semibold text-right">POIs / Conc.</th>
                    <th className="py-3 px-3 font-semibold text-right">Potencial Mês</th>
                    <th className="py-3 px-3 font-semibold text-right">Overlap</th>
                    <th className="py-3 px-3 font-semibold text-right">Huff Share / Líq.</th>
                    <th className="py-3 px-4 font-semibold">Street View & Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {candidates.map((c) => {
                    const activeClass =
                      config.criterion === 'abep' ? c.cell.classeAbep : c.cell.classeFgv;
                    const meetsMin = c.estimatedMonthlyRevenue >= config.minViableRevenue;
                    return (
                      <tr key={c.id} className="hover:bg-slate-50/80 transition-colors">
                        <td className="py-3 px-4 max-w-[260px]">
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-bold text-teal-800">#{c.rank}</span>
                            <button
                              type="button"
                              onClick={() => onSelectCandidateOnMap(c.id)}
                              className="font-semibold text-slate-900 hover:text-teal-700 text-left cursor-pointer"
                            >
                              {c.label} — {c.neighborhood}
                            </button>
                          </div>
                          <div className="text-[11px] text-slate-500 mt-0.5">{c.address}</div>
                          <div className="text-[10px] font-mono text-slate-400 mt-0.5">
                            {c.h3Index} · {GEOCODING_PRECISION_META[c.geocodingPrecision].label}
                          </div>
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums font-bold text-sm text-teal-800">
                          {c.cell.score}
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums text-slate-900">
                          {c.catchmentPeaDia.toLocaleString('pt-BR')}
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums text-slate-700">
                          {c.catchmentPopulation.toLocaleString('pt-BR')}
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums">
                          <div className="font-semibold text-slate-900">
                            {c.catchmentTargetAudience.toLocaleString('pt-BR')}
                          </div>
                          <div className="text-[10px] text-slate-500">
                            {c.cell.targetAlignmentPct}% aderência
                          </div>
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums">
                          <div className="text-slate-900">{formatBRL(c.avgCatchmentIncome)}</div>
                          <div className="text-[10px] text-slate-500">Classe {activeClass}</div>
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums text-slate-700">
                          {c.catchmentPois} / {c.catchmentCompetitors}
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums">
                          <div className="font-semibold text-slate-900">
                            {formatBRL(c.estimatedMonthlyRevenue)}
                          </div>
                          <div
                            className={`text-[10px] font-sans font-medium ${
                              meetsMin ? 'text-emerald-700' : 'text-red-700'
                            }`}
                          >
                            {meetsMin ? 'Viável' : 'Abaixo do mínimo'}
                          </div>
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums">
                          <span
                            className={
                              c.cannibalizationRiskPct >= 35
                                ? 'text-red-700 font-bold'
                                : c.cannibalizationRiskPct >= 15
                                  ? 'text-amber-700 font-semibold'
                                  : 'text-emerald-700'
                            }
                          >
                            {c.cannibalizationRiskPct}%
                          </span>
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums">
                          {c.huff ? (
                            <>
                              <div className="font-semibold text-teal-800">
                                {c.huff.marketSharePct.toFixed(1)}%
                              </div>
                              <div className="text-[10px] text-emerald-700">
                                +{c.huff.netNetworkGain.toLocaleString('pt-BR')} líq.
                              </div>
                              <div className="text-[10px] text-slate-500">
                                Canib. {c.huff.cannibalizationPct.toFixed(1)}%
                              </div>
                            </>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>
                        <td className="py-3 px-4">
                          <div className="flex items-center gap-2">
                            <a
                              href={c.streetViewUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 text-[11px] font-semibold text-teal-800 bg-teal-50 hover:bg-teal-100 rounded-md whitespace-nowrap"
                            >
                              <Eye className="w-3 h-3" />
                              Street View
                            </a>
                            <a
                              href={c.googleMapsUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              title="Abrir no Google Maps"
                              className="p-1.5 text-slate-500 hover:text-slate-900"
                            >
                              <ExternalLink className="w-3.5 h-3.5" />
                            </a>
                            <button
                              type="button"
                              onClick={() => onRemoveCandidate(c.id)}
                              title="Remover ponto"
                              className="no-print p-1.5 text-slate-400 hover:text-red-600 cursor-pointer"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* Visual Charts Row: Radar (5 Dimensions) + Bar (PEA-Dia vs Residente vs Alvo) */}
        {candidates.length > 0 && (
          <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white border border-slate-200 rounded-xl p-5">
              <div className="mb-3">
                <h3 className="text-sm font-bold text-slate-900">
                  Perfil Comparativo por Dimensão do Score
                </h3>
                <p className="text-xs text-slate-500">
                  Top {topFour.length} endereços nas 5 variáveis ponderadas da grade H3
                </p>
              </div>
              <div className="h-[290px]">
                <ResponsiveContainer width="100%" height="100%">
                  <RadarChart data={radarData}>
                    <PolarGrid stroke="#e2e8f0" />
                    <PolarAngleAxis dataKey="dimension" tick={{ fontSize: 11, fill: '#475569' }} />
                    <PolarRadiusAxis angle={30} domain={[0, 100]} tick={{ fontSize: 10 }} />
                    {topFour.map((c, idx) => (
                      <Radar
                        key={c.id}
                        name={`${c.label} (${c.neighborhood})`}
                        dataKey={c.label}
                        stroke={SERIES_COLORS[idx % SERIES_COLORS.length]}
                        fill={SERIES_COLORS[idx % SERIES_COLORS.length]}
                        fillOpacity={0.14}
                        strokeWidth={2}
                      />
                    ))}
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Tooltip />
                  </RadarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5">
              <div className="mb-3">
                <h3 className="text-sm font-bold text-slate-900">
                  Densidade Bruta vs. Público-Alvo Qualificado (Armadilha 1)
                </h3>
                <p className="text-xs text-slate-500">
                  Compara PEA-Dia e População Residente contra quem realmente adere à classe-alvo
                </p>
              </div>
              <div className="h-[290px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={audienceData} margin={{ top: 8, right: 12, left: 0, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#475569' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#475569' }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="PEA-Dia" fill="#94a3b8" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="Pop. Residente" fill="#cbd5e1" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="Público-Alvo" fill="#0f766e" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </section>
        )}

        {/* 4 Ps Geographic Diagnosis per Candidate */}
        {candidates.length > 0 && (
          <section className="space-y-3">
            <h2 className="text-sm font-bold text-slate-900">
              Diagnóstico dos 4 Ps Geográficos & Auditoria ABEP vs. FGV por Endereço
            </h2>
            <div className="grid grid-cols-1 gap-4">
              {candidates.map((c) => (
                <div
                  key={c.id}
                  className="bg-white border border-slate-200 rounded-xl p-5 space-y-3"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-100 pb-3">
                    <div>
                      <span className="font-mono font-bold text-teal-800 mr-2">#{c.rank}</span>
                      <span className="text-sm font-bold text-slate-900">
                        {c.label} — {c.neighborhood}
                      </span>
                      <span className="text-xs text-slate-500 ml-2">
                        · {c.cell.clusterName}
                      </span>
                    </div>
                    <a
                      href={c.streetViewUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-xs font-semibold text-teal-700 hover:text-teal-800 inline-flex items-center gap-1"
                    >
                      Abrir Street View <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>

                  {(c.trap1Warning || c.fourPs.preco.mismatchAlert) && (
                    <div className="space-y-2">
                      {c.trap1Warning && (
                        <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-900">
                          <strong>Auditoria Armadilha 1:</strong> {c.trap1Warning}
                        </div>
                      )}
                      {c.fourPs.preco.mismatchAlert && (
                        <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900">
                          <strong>Alerta de Preço:</strong> {c.fourPs.preco.mismatchAlert}
                        </div>
                      )}
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-xs">
                    <div className="space-y-1">
                      <div className="font-semibold text-slate-900">Praça</div>
                      <p className="text-slate-600 leading-relaxed">{c.fourPs.praca.summary}</p>
                    </div>
                    <div className="space-y-1">
                      <div className="font-semibold text-slate-900">Produto</div>
                      <p className="text-slate-600 leading-relaxed">{c.fourPs.produto.summary}</p>
                    </div>
                    <div className="space-y-1">
                      <div className="font-semibold text-slate-900">Preço</div>
                      <p className="text-slate-600 leading-relaxed">{c.fourPs.preco.summary}</p>
                    </div>
                    <div className="space-y-1">
                      <div className="font-semibold text-slate-900">Propaganda</div>
                      <p className="text-slate-600 leading-relaxed">
                        {c.fourPs.propaganda.summary}
                      </p>
                    </div>
                  </div>

                  <div className="pt-2 border-t border-slate-100 text-[11px] text-slate-500">
                    <strong className="text-slate-700">Auditoria Armadilha 2 (Fontes):</strong>{' '}
                    {c.trap2Comparison}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}

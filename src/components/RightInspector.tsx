import {
  AlertTriangle,
  ExternalLink,
  Eye,
  MapPin,
  Plus,
  Trash2,
} from 'lucide-react';
import { formatBRL, GEOCODING_PRECISION_META } from '../engine/h3Engine';
import { TRADE_AREA_MODE_INFO, TradeAreaSummary } from '../engine/tradeAreaEngine';
import { EvaluatedCandidate, H3HexCell, StudyConfig } from '../types/geo';

interface RightInspectorProps {
  config: StudyConfig;
  candidates: EvaluatedCandidate[];
  selectedCandidate: EvaluatedCandidate | null;
  selectedHex: H3HexCell | null;
  activeTradeArea: TradeAreaSummary | null;
  onSelectCandidate: (id: string) => void;
  onRemoveCandidate: (id: string) => void;
  onPromoteHexToCandidate: (cell: H3HexCell) => void;
  onOpenComparison: () => void;
  onShowHuffLayer?: () => void;
}

export function RightInspector({
  config,
  candidates,
  selectedCandidate,
  selectedHex,
  activeTradeArea,
  onSelectCandidate,
  onRemoveCandidate,
  onPromoteHexToCandidate,
  onOpenComparison,
  onShowHuffLayer,
}: RightInspectorProps) {
  const cell = selectedCandidate ? selectedCandidate.cell : selectedHex;

  return (
    <aside className="no-print w-[356px] shrink-0 bg-white border-l border-slate-200 overflow-y-auto flex flex-col divide-y divide-slate-200">
      {/* Ranked Candidate Quick Switcher */}
      <section className="p-4 space-y-2.5">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold text-slate-900 tracking-tight">
            Ranking de Endereços ({candidates.length})
          </h2>
          <button
            type="button"
            onClick={onOpenComparison}
            className="text-xs font-medium text-teal-700 hover:text-teal-800 cursor-pointer whitespace-nowrap"
          >
            Comparar todos →
          </button>
        </div>

        <div className="space-y-1.5">
          {candidates.map((c) => {
            const active = selectedCandidate?.id === c.id;
            return (
              <div
                key={c.id}
                onClick={() => onSelectCandidate(c.id)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') onSelectCandidate(c.id);
                }}
                className={`p-2.5 rounded-lg border transition-colors cursor-pointer flex items-center justify-between gap-2 ${
                  active
                    ? 'border-teal-700 bg-teal-50/50'
                    : 'border-slate-200 bg-white hover:bg-slate-50'
                }`}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-900 truncate">
                    <span className="font-mono text-teal-800">#{c.rank}</span>
                    <span className="truncate">
                      {c.label} · {c.neighborhood}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-500 truncate mt-0.5">{c.address}</div>
                </div>
                <div className="text-right shrink-0">
                  <div className="font-mono tabular-nums text-sm font-bold text-slate-900">
                    {c.cell.score}
                  </div>
                  <div className="text-[10px] font-mono tabular-nums text-slate-500">
                    {formatBRL(c.estimatedMonthlyRevenue)}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Contextual Detail for Selected Candidate OR Raw H3 Hexagon */}
      {cell ? (
        <div className="divide-y divide-slate-200">
          {/* Header & Score */}
          <section className="p-4 space-y-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="text-xs text-slate-500">
                  {selectedCandidate
                    ? `Candidato #${selectedCandidate.rank} · ${selectedCandidate.neighborhood}`
                    : `Célula H3 · ${cell.nearestDistrict}`}
                </div>
                <h3 className="text-sm font-bold text-slate-900 mt-0.5 leading-snug">
                  {selectedCandidate ? selectedCandidate.address : cell.clusterName}
                </h3>
                <div className="text-[11px] font-mono text-slate-500 mt-1">
                  H3 {cell.h3Index} · {cell.lat.toFixed(5)}, {cell.lng.toFixed(5)}
                </div>
              </div>
              <div className="text-right shrink-0">
                <div className="text-2xl font-display font-bold font-mono tabular-nums text-teal-800 leading-none">
                  {cell.score}
                </div>
                <div className="text-[10px] text-slate-500 mt-1">Score / 100</div>
              </div>
            </div>

            {/* Direct Street View + Map Links */}
            <div className="flex items-center gap-2">
              <a
                href={
                  selectedCandidate
                    ? selectedCandidate.streetViewUrl
                    : `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${cell.lat.toFixed(6)},${cell.lng.toFixed(6)}`
                }
                target="_blank"
                rel="noopener noreferrer"
                className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold text-white bg-teal-700 hover:bg-teal-800 rounded-lg transition-colors whitespace-nowrap"
              >
                <Eye className="w-3.5 h-3.5" />
                Abrir Google Street View
              </a>
              {selectedCandidate ? (
                <button
                  type="button"
                  onClick={() => onRemoveCandidate(selectedCandidate.id)}
                  title="Remover candidato"
                  className="p-2 text-slate-500 hover:text-red-600 hover:bg-red-50 border border-slate-200 rounded-lg transition-colors cursor-pointer"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => onPromoteHexToCandidate(cell)}
                  className="inline-flex items-center gap-1 px-3 py-2 text-xs font-semibold text-slate-800 bg-slate-100 hover:bg-slate-200 rounded-lg transition-colors cursor-pointer whitespace-nowrap"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Avaliar Ponto
                </button>
              )}
            </div>

            {/* Warnings: Trap 1, Price Mismatch, Geocoding Precision */}
            {selectedCandidate?.trap1Warning && (
              <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs text-red-900 flex gap-2">
                <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
                <span>{selectedCandidate.trap1Warning}</span>
              </div>
            )}
            {selectedCandidate?.fourPs.preco.mismatchAlert && (
              <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900 flex gap-2">
                <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                <span>{selectedCandidate.fourPs.preco.mismatchAlert}</span>
              </div>
            )}
            {selectedCandidate?.geocodingWarning && (
              <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-700 flex gap-2">
                <MapPin className="w-4 h-4 text-slate-500 shrink-0 mt-0.5" />
                <span>{selectedCandidate.geocodingWarning}</span>
              </div>
            )}
          </section>

          {/* Score Breakdown */}
          <section className="p-4 space-y-2.5">
            <h4 className="text-xs font-semibold text-slate-900">Decomposição do Score</h4>
            {(
              [
                { label: 'Demografia & Público-Alvo', val: cell.breakdown.demografia },
                { label: 'Renda & Aderência Classe', val: cell.breakdown.renda },
                { label: 'POIs & Endereços (CNEFE)', val: cell.breakdown.pois },
                {
                  label:
                    config.competitionMode === 'confrontar'
                      ? 'Concorrência (Confronto)'
                      : 'Concorrência (Folga)',
                  val: cell.breakdown.concorrencia,
                },
                { label: 'Acessibilidade Viária', val: cell.breakdown.acessibilidade },
              ] as const
            ).map((row) => (
              <div key={row.label} className="space-y-1">
                <div className="flex justify-between text-[11px]">
                  <span className="text-slate-600">{row.label}</span>
                  <span className="font-mono tabular-nums font-semibold text-slate-900">
                    {row.val}/100
                  </span>
                </div>
                <div className="h-1.5 w-full bg-slate-100 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-teal-700 rounded-full transition-all duration-200"
                    style={{ width: `${row.val}%` }}
                  />
                </div>
              </div>
            ))}
          </section>

          {/* PEA-Dia vs Residente + ABEP vs FGV (Aula 2.1) */}
          <section className="p-4 space-y-3">
            <h4 className="text-xs font-semibold text-slate-900">
              Demografia Real & Auditoria de Fonte
            </h4>

            <div className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <div className="text-[11px] text-slate-500">PEA-Dia (célula)</div>
                <div className="font-mono tabular-nums text-sm font-bold text-slate-900">
                  {cell.peaDia.toLocaleString('pt-BR')}
                </div>
                <div className="text-[10px] text-slate-500 font-mono tabular-nums">
                  {cell.trabalhadoresDiurnos.toLocaleString('pt-BR')} trab. +{' '}
                  {cell.residentesInativos.toLocaleString('pt-BR')} inat.
                </div>
              </div>
              <div>
                <div className="text-[11px] text-slate-500">Residente (Censo 22)</div>
                <div className="font-mono tabular-nums text-sm font-bold text-slate-900">
                  {cell.populacaoResidente.toLocaleString('pt-BR')}
                </div>
                <div className="text-[10px] text-slate-500">
                  Aderência alvo: <strong className="text-slate-700">{cell.targetAlignmentPct}%</strong>
                </div>
              </div>
            </div>

            <div className="pt-2 border-t border-slate-100 text-[11px] space-y-1">
              <div className="flex justify-between">
                <span className="text-slate-500">ABEP Critério Brasil:</span>
                <span className="font-mono font-semibold text-slate-900">
                  Classe {cell.classeAbep} ({cell.pontuacaoAbep} pts)
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">FGV Social (2024):</span>
                <span className="font-mono font-semibold text-slate-900">
                  Classe {cell.classeFgv} ({formatBRL(cell.rendaMedia)}/mês)
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Cluster Territorial:</span>
                <span className="font-medium text-slate-800">{cell.clusterName}</span>
              </div>
              {selectedCandidate && (
                <div className="flex justify-between">
                  <span className="text-slate-500">Precisão Geocod.:</span>
                  <span className="font-medium text-slate-800">
                    {GEOCODING_PRECISION_META[selectedCandidate.geocodingPrecision].label}
                  </span>
                </div>
              )}
            </div>
          </section>

          {/* Trade Area 3 Rings + Sustainability Check */}
          {activeTradeArea && (
            <section className="p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-semibold text-slate-900">
                  Área de Influência · {TRADE_AREA_MODE_INFO[activeTradeArea.mode].label}
                </h4>
              </div>

              <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg text-xs">
                {activeTradeArea.tiers.map((t) => (
                  <div key={t.tier} className="px-3 py-2 flex items-center justify-between">
                    <div>
                      <div className="font-semibold text-slate-800 flex items-center gap-1.5">
                        <span
                          className="w-2.5 h-2.5 rounded-sm inline-block"
                          style={{ backgroundColor: t.color }}
                        />
                        {t.label}
                      </div>
                      <div className="text-[10px] text-slate-500">
                        {t.shareLabel} · {t.minutes} min (~{t.radiusKm} km)
                      </div>
                    </div>
                    <div className="text-right font-mono tabular-nums">
                      <div className="font-semibold text-slate-900">
                        {t.targetAudience.toLocaleString('pt-BR')}
                      </div>
                      <div className="text-[10px] text-slate-500">público-alvo</div>
                    </div>
                  </div>
                ))}
              </div>

              {selectedCandidate && (
                <div className="pt-1 text-xs space-y-1">
                  <div className="flex justify-between">
                    <span className="text-slate-600">Potencial mensal estimado:</span>
                    <span className="font-mono tabular-nums font-bold text-slate-900">
                      {formatBRL(selectedCandidate.estimatedMonthlyRevenue)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-600">Mínimo de sustentabilidade:</span>
                    <span className="font-mono tabular-nums text-slate-700">
                      {formatBRL(config.minViableRevenue)}
                    </span>
                  </div>
                  <div
                    className={`text-[11px] font-medium pt-0.5 ${
                      selectedCandidate.estimatedMonthlyRevenue >= config.minViableRevenue
                        ? 'text-emerald-700'
                        : 'text-red-700'
                    }`}
                  >
                    {selectedCandidate.estimatedMonthlyRevenue >= config.minViableRevenue
                      ? 'Cenário viável: sobra mercado dentro da área de influência.'
                      : 'Abaixo do mínimo: não adianta esticar o raio no mapa — revise a praça ou proposta de valor.'}
                  </div>
                  {selectedCandidate.nearestStore && (
                    <div className="text-[11px] text-slate-500 pt-1 flex items-center justify-between">
                      <span>Loja mais próxima: {selectedCandidate.nearestStore.name}</span>
                      <span className="font-mono tabular-nums">
                        {selectedCandidate.nearestStoreDistanceKm} km ·{' '}
                        {selectedCandidate.cannibalizationRiskPct}% overlap
                      </span>
                    </div>
                  )}
                </div>
              )}

              {selectedCandidate && (
                <div className="pt-1 flex items-center gap-3 text-[11px]">
                  <a
                    href={selectedCandidate.googleMapsUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-slate-600 hover:text-teal-700"
                  >
                    Google Maps <ExternalLink className="w-3 h-3" />
                  </a>
                  <span className="text-slate-300">·</span>
                  <a
                    href={selectedCandidate.osmUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-slate-600 hover:text-teal-700"
                  >
                    OpenStreetMap <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
              )}
            </section>
          )}

          {/* Huff Model (1963) Before vs. After Simulation */}
          {selectedCandidate?.huff && (
            <section className="p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-semibold text-slate-900">
                  Modelo de Huff (1963) · Antes vs. Depois
                </h4>
                <span className="text-[11px] font-mono text-slate-500 tabular-nums">
                  β = {config.huffBeta.toFixed(1)}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-[10px] text-slate-500">Demanda Capturada</div>
                  <div className="font-mono tabular-nums font-bold text-slate-900 mt-0.5">
                    {selectedCandidate.huff.capturedDemand.toLocaleString('pt-BR')}
                  </div>
                  <div className="text-[10px] font-mono tabular-nums text-teal-800">
                    {selectedCandidate.huff.marketSharePct.toFixed(1)}% share
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-[10px] text-slate-500">Ganho Líquido Rede</div>
                  <div className="font-mono tabular-nums font-bold text-emerald-700 mt-0.5">
                    +{selectedCandidate.huff.netNetworkGain.toLocaleString('pt-BR')}
                  </div>
                  <div className="text-[10px] font-mono tabular-nums text-slate-500">
                    MaxCap: {selectedCandidate.huff.maxcapDemand.toLocaleString('pt-BR')}
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-[10px] text-slate-500">Canibalização Huff</div>
                  <div
                    className={`font-mono tabular-nums font-bold mt-0.5 ${
                      selectedCandidate.huff.cannibalizationPct >= 30
                        ? 'text-red-700'
                        : selectedCandidate.huff.cannibalizationPct >= 15
                          ? 'text-amber-700'
                          : 'text-emerald-700'
                    }`}
                  >
                    {selectedCandidate.huff.cannibalizationPct.toFixed(1)}%
                  </div>
                  <div className="text-[10px] font-mono tabular-nums text-slate-500">
                    -{selectedCandidate.huff.cannibalizedDemand.toLocaleString('pt-BR')} rede
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-[10px] text-slate-500">Share Rede (Antes → Dep.)</div>
                  <div className="font-mono tabular-nums font-bold text-slate-900 mt-0.5">
                    {selectedCandidate.huff.networkShareBeforePct.toFixed(1)}% →{' '}
                    {selectedCandidate.huff.networkShareAfterPct.toFixed(1)}%
                  </div>
                  <div className="text-[10px] font-mono tabular-nums text-slate-500">
                    Sⱼ = {config.huffCandidateAttr}
                  </div>
                </div>
              </div>

              {onShowHuffLayer && (
                <button
                  type="button"
                  onClick={onShowHuffLayer}
                  className="w-full px-3 py-2 text-xs font-semibold text-teal-800 bg-teal-50 hover:bg-teal-100 border border-teal-200 rounded-lg transition-colors cursor-pointer"
                >
                  Pintar Probabilidade Huff no Mapa
                </button>
              )}
            </section>
          )}
        </div>
      ) : (
        <div className="p-6 text-center text-xs text-slate-500">
          Clique em qualquer hexágono H3 ou marcador candidato no mapa para inspecionar métricas,
          PEA-Dia, área de influência e Street View.
        </div>
      )}
    </aside>
  );
}

import { useMemo, useState } from 'react';
import { latLngToCell } from 'h3-js';
import {
  AlertTriangle,
  Compass,
  Eye,
  Plus,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { buildStreetViewUrl, formatBRL, haversineKm } from '../engine/h3Engine';
import { WhiteSpaceCell } from '../engine/tradeAreaEngine';
import {
  CityPreset,
  ExistingStore,
  H3HexCell,
  StudyConfig,
  TerritoryOverlap,
} from '../types/geo';

interface StoresOverlapViewProps {
  city: CityPreset;
  config: StudyConfig;
  grid: H3HexCell[];
  stores: ExistingStore[];
  overlaps: TerritoryOverlap[];
  whiteSpaces: WhiteSpaceCell[];
  onAddStore: (store: Omit<ExistingStore, 'id' | 'cityId'>) => void;
  onRemoveStore: (id: string) => void;
  onUpdateMinViableRevenue: (val: number) => void;
  onPromoteHexToCandidate: (cell: H3HexCell) => void;
  onImportStoresCsv: (csvText: string) => number;
}

export function StoresOverlapView({
  city,
  config,
  grid,
  stores,
  overlaps,
  whiteSpaces,
  onAddStore,
  onRemoveStore,
  onUpdateMinViableRevenue,
  onPromoteHexToCandidate,
  onImportStoresCsv,
}: StoresOverlapViewProps) {
  const [lensMode, setLensMode] = useState<'varejo' | 'territorio'>('varejo');
  const [referenceStoreId, setReferenceStoreId] = useState<string>(stores[0]?.id ?? '');
  const [showAddForm, setShowAddForm] = useState(false);
  const [importFeedback, setImportFeedback] = useState<string | null>(null);

  const [formName, setFormName] = useState('');
  const [formNeighborhood, setFormNeighborhood] = useState('');
  const [formLat, setFormLat] = useState(city.center[0].toFixed(4));
  const [formLng, setFormLng] = useState(city.center[1].toFixed(4));
  const [formRevenue, setFormRevenue] = useState('280000');
  const [formTicket, setFormTicket] = useState('165');
  const [formRadius, setFormRadius] = useState('1.5');
  const [formSalesperson, setFormSalesperson] = useState('');

  const cellMap = useMemo(() => new Map(grid.map((c) => [c.h3Index, c])), [grid]);

  const enrichedStores = useMemo(() => {
    return stores.map((st) => {
      const h3Index = latLngToCell(st.lat, st.lng, config.resolution);
      const cell = cellMap.get(h3Index);
      return {
        ...st,
        h3Index,
        h3Score: cell?.score ?? 65,
        localIncome: cell?.rendaMedia ?? 7500,
        localPeaDia: cell?.peaDia ?? 650,
      };
    });
  }, [stores, cellMap, config.resolution]);

  const activeRefStore =
    enrichedStores.find((s) => s.id === referenceStoreId) ?? enrichedStores[0] ?? null;

  /**
   * Comparador de Similaridade (Aula 4.2):
   * Finds Top 5 non-overlapping H3 cells in the city most similar to the selected flagship store!
   */
  const similarTerritories = useMemo(() => {
    if (!activeRefStore || grid.length === 0) return [];
    const refCell = cellMap.get(activeRefStore.h3Index);
    if (!refCell) return [];

    const maxInc = Math.max(...grid.map((c) => c.rendaMedia), 1);
    const maxPea = Math.max(...grid.map((c) => c.peaDia), 1);
    const maxRes = Math.max(...grid.map((c) => c.populacaoResidente), 1);
    const maxPois = Math.max(...grid.map((c) => c.poisCnefe), 1);

    const refVec = [
      refCell.rendaMedia / maxInc,
      refCell.peaDia / maxPea,
      refCell.populacaoResidente / maxRes,
      refCell.poisCnefe / maxPois,
      refCell.acessibilidade / 100,
    ];

    const scored = grid
      .filter((c) => {
        // Exclude cells already inside any existing store's primary territory
        for (const st of stores) {
          if (haversineKm(c.lat, c.lng, st.lat, st.lng) < st.radiusKm * 0.9) return false;
        }
        return true;
      })
      .map((c) => {
        const v = [
          c.rendaMedia / maxInc,
          c.peaDia / maxPea,
          c.populacaoResidente / maxRes,
          c.poisCnefe / maxPois,
          c.acessibilidade / 100,
        ];
        const dist = Math.sqrt(
          (v[0] - refVec[0]) ** 2 * 1.4 +
            (v[1] - refVec[1]) ** 2 * 1.2 +
            (v[2] - refVec[2]) ** 2 +
            (v[3] - refVec[3]) ** 2 +
            (v[4] - refVec[4]) ** 2 * 0.8
        );
        const similarityPct = Math.max(12, Math.min(99, Math.round((1 - dist / 1.8) * 100)));
        return { cell: c, similarityPct };
      })
      .sort((a, b) => b.similarityPct - a.similarityPct);

    // Diversify districts so we don't return 5 adjacent cells in the exact same block
    const picked: Array<{ cell: H3HexCell; similarityPct: number }> = [];
    for (const item of scored) {
      const tooClose = picked.some(
        (p) => haversineKm(p.cell.lat, p.cell.lng, item.cell.lat, item.cell.lng) < 0.7
      );
      if (!tooClose) picked.push(item);
      if (picked.length >= 5) break;
    }

    return picked;
  }, [activeRefStore, cellMap, grid, stores]);

  const totalRevenue = stores.reduce((s, st) => s + st.monthlyRevenue, 0);
  const avgTicket =
    stores.length > 0
      ? Math.round(stores.reduce((s, st) => s + st.avgTicket, 0) / stores.length)
      : 0;

  const chartData = enrichedStores.map((s) => ({
    name: s.name.replace(/^(Unidade|Loja|Flagship)\s+/i, ''),
    'Faturamento (R$ mil)': Math.round(s.monthlyRevenue / 1000),
    'Score H3': s.h3Score,
  }));

  const handleSubmitStore = (e: React.FormEvent) => {
    e.preventDefault();
    if (!formName.trim()) return;
    onAddStore({
      name: formName.trim(),
      neighborhood: formNeighborhood.trim() || city.name,
      lat: parseFloat(formLat) || city.center[0],
      lng: parseFloat(formLng) || city.center[1],
      monthlyRevenue: Number(formRevenue) || 250000,
      avgTicket: Number(formTicket) || 150,
      radiusKm: Number(formRadius) || 1.5,
      salesperson: formSalesperson.trim() || 'Equipe Comercial',
      openedYear: new Date().getFullYear(),
      geocodingPrecision: 'coordenadas',
    });
    setFormName('');
    setFormNeighborhood('');
    setFormSalesperson('');
    setShowAddForm(false);
  };

  const handleCsvUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const count = onImportStoresCsv(String(reader.result || ''));
      setImportFeedback(
        count > 0
          ? `${count} unidade(s) importada(s) do CSV com sucesso.`
          : 'Nenhuma linha válida encontrada. Use colunas: nome,bairro,lat,lng,faturamento,raio_km,vendedor'
      );
    };
    reader.readAsText(file);
    e.target.value = '';
  };

  return (
    <div className="flex-1 overflow-y-auto bg-slate-50">
      <div className="max-w-[1360px] mx-auto px-6 py-6 space-y-6">
        {/* Header + Lens Switcher (Varejo vs Território de Atuação) */}
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-slate-200 pb-5">
          <div>
            <div className="text-xs text-slate-500">
              Benchmarking Comercial · {city.name} ({city.state})
            </div>
            <h1 className="text-2xl font-bold text-slate-900 tracking-tight mt-1">
              Lojas, Sobreposição Territorial & Similaridade
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-1 p-1 bg-slate-200/70 rounded-lg">
              <button
                type="button"
                onClick={() => setLensMode('varejo')}
                className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors cursor-pointer whitespace-nowrap ${
                  lensMode === 'varejo'
                    ? 'bg-white text-slate-900 shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Lente: Ponto Físico (Varejo)
              </button>
              <button
                type="button"
                onClick={() => setLensMode('territorio')}
                className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors cursor-pointer whitespace-nowrap ${
                  lensMode === 'territorio'
                    ? 'bg-white text-slate-900 shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Lente: Território de Atuação (Vendas / Indústria)
              </button>
            </div>

            <label className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold text-slate-800 bg-white border border-slate-200 hover:bg-slate-50 rounded-lg cursor-pointer whitespace-nowrap">
              <Upload className="w-3.5 h-3.5" />
              Importar CSV
              <input type="file" accept=".csv,.txt" onChange={handleCsvUpload} className="hidden" />
            </label>

            <button
              type="button"
              onClick={() => setShowAddForm((prev) => !prev)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-white bg-teal-700 hover:bg-teal-800 rounded-lg cursor-pointer whitespace-nowrap"
            >
              <Plus className="w-3.5 h-3.5" />
              {lensMode === 'varejo' ? 'Nova Unidade' : 'Novo Representante'}
            </button>
          </div>
        </div>

        {importFeedback && (
          <div className="p-3 bg-white border border-slate-200 rounded-lg text-xs text-slate-700">
            {importFeedback}
          </div>
        )}

        {/* KPI Strip */}
        <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Faturamento Mensal da Rede</div>
            <div className="text-2xl font-display font-bold font-mono tabular-nums text-slate-900 mt-1">
              {formatBRL(totalRevenue)}
            </div>
            <div className="text-[11px] text-slate-500 mt-1">
              {stores.length} {lensMode === 'varejo' ? 'unidades ativas' : 'territórios mapeados'} ·
              Ticket médio {formatBRL(avgTicket)}
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Sobreposições de Território</div>
            <div
              className={`text-2xl font-display font-bold font-mono tabular-nums mt-1 ${
                overlaps.length > 0 ? 'text-amber-700' : 'text-emerald-700'
              }`}
            >
              {overlaps.length}
            </div>
            <div className="text-[11px] text-slate-500 mt-1">
              {overlaps.length > 0
                ? `Máx. ${overlaps[0].maxOverlapPercent}% de interseção geométrica`
                : 'Territórios equilibrados sem interseção'}
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Áreas Brancas (Alto Potencial)</div>
            <div className="text-2xl font-display font-bold font-mono tabular-nums text-teal-800 mt-1">
              {whiteSpaces.length}
            </div>
            <div className="text-[11px] text-slate-500 mt-1">
              Células H3 com Score ≥ 68 fora de qualquer raio atual
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>Mínimo de Sustentabilidade</span>
              <span className="font-mono text-slate-700">R$/mês</span>
            </div>
            <input
              type="number"
              step={10000}
              min={50000}
              value={config.minViableRevenue}
              onChange={(e) => onUpdateMinViableRevenue(Number(e.target.value) || 200000)}
              className="mt-1.5 w-full px-2.5 py-1.5 text-base font-mono tabular-nums font-bold text-slate-900 bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
            />
            <div className="text-[11px] text-slate-500 mt-1">
              Régua usada para testar viabilidade dos pontos
            </div>
          </div>
        </section>

        {/* Add Store / Territory Form */}
        {showAddForm && (
          <form
            onSubmit={handleSubmitStore}
            className="bg-white border border-slate-200 rounded-xl p-5 space-y-4"
          >
            <h2 className="text-sm font-bold text-slate-900">
              Cadastrar {lensMode === 'varejo' ? 'Unidade Existente' : 'Território / Representante'}{' '}
              em {city.name}
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
              <div>
                <label className="block text-slate-600 mb-1">Nome da unidade / território</label>
                <input
                  required
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  placeholder="Ex.: Unidade Centro Sul"
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg"
                />
              </div>
              <div>
                <label className="block text-slate-600 mb-1">Bairro / Polo</label>
                <input
                  value={formNeighborhood}
                  onChange={(e) => setFormNeighborhood(e.target.value)}
                  placeholder="Ex.: Santa Fé"
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg"
                />
              </div>
              <div>
                <label className="block text-slate-600 mb-1">Responsável / Vendedor</label>
                <input
                  value={formSalesperson}
                  onChange={(e) => setFormSalesperson(e.target.value)}
                  placeholder="Nome do consultor"
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg"
                />
              </div>
              <div>
                <label className="block text-slate-600 mb-1">Faturamento mensal (R$)</label>
                <input
                  type="number"
                  value={formRevenue}
                  onChange={(e) => setFormRevenue(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg font-mono"
                />
              </div>
              <div>
                <label className="block text-slate-600 mb-1">Latitude</label>
                <input
                  value={formLat}
                  onChange={(e) => setFormLat(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg font-mono"
                />
              </div>
              <div>
                <label className="block text-slate-600 mb-1">Longitude</label>
                <input
                  value={formLng}
                  onChange={(e) => setFormLng(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg font-mono"
                />
              </div>
              <div>
                <label className="block text-slate-600 mb-1">Ticket médio (R$)</label>
                <input
                  type="number"
                  value={formTicket}
                  onChange={(e) => setFormTicket(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg font-mono"
                />
              </div>
              <div>
                <label className="block text-slate-600 mb-1">Raio de atuação (km)</label>
                <input
                  type="number"
                  step="0.1"
                  value={formRadius}
                  onChange={(e) => setFormRadius(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg font-mono"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowAddForm(false)}
                className="px-4 py-2 text-xs font-medium text-slate-600 hover:text-slate-900 cursor-pointer"
              >
                Cancelar
              </button>
              <button
                type="submit"
                className="px-4 py-2 text-xs font-semibold text-white bg-teal-700 hover:bg-teal-800 rounded-lg cursor-pointer"
              >
                Salvar na Base
              </button>
            </div>
          </form>
        )}

        {/* Comparador de Similaridade (Find Similar Territories to Best Store) */}
        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-teal-700" />
                Comparador de Similaridade — Onde há regiões parecidas com sua melhor unidade?
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Compara renda, PEA-Dia, população residente, POIs e acessibilidade da unidade-modelo
                contra todas as células H3 fora da cobertura atual (Áreas Brancas).
              </p>
            </div>

            {enrichedStores.length > 0 && (
              <select
                value={activeRefStore?.id ?? ''}
                onChange={(e) => setReferenceStoreId(e.target.value)}
                className="px-3 py-2 text-xs font-medium text-slate-900 bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
              >
                {enrichedStores.map((st) => (
                  <option key={st.id} value={st.id}>
                    Referência: {st.name} ({formatBRL(st.monthlyRevenue)}/mês)
                  </option>
                ))}
              </select>
            )}
          </div>

          {similarTerritories.length === 0 ? (
            <p className="text-xs text-slate-500">
              Cadastre ao menos uma unidade para calcular similaridade espacial na grade H3.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2.5 pr-3 font-semibold">Região / Célula H3</th>
                    <th className="py-2.5 px-3 font-semibold text-right">Similaridade</th>
                    <th className="py-2.5 px-3 font-semibold text-right">Score H3</th>
                    <th className="py-2.5 px-3 font-semibold text-right">PEA-Dia</th>
                    <th className="py-2.5 px-3 font-semibold text-right">Renda Média</th>
                    <th className="py-2.5 px-3 font-semibold">Cluster</th>
                    <th className="py-2.5 pl-3 font-semibold text-right">Ação</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {similarTerritories.map(({ cell, similarityPct }) => (
                    <tr key={cell.h3Index} className="hover:bg-slate-50">
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-slate-900">{cell.nearestDistrict}</div>
                        <div className="text-[10px] font-mono text-slate-400">
                          {cell.h3Index} · {cell.lat.toFixed(4)}, {cell.lng.toFixed(4)}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono tabular-nums font-bold text-teal-800">
                        {similarityPct}%
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono tabular-nums text-slate-900">
                        {cell.score}/100
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono tabular-nums text-slate-700">
                        {cell.peaDia.toLocaleString('pt-BR')}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono tabular-nums text-slate-700">
                        {formatBRL(cell.rendaMedia)}
                      </td>
                      <td className="py-2.5 px-3 text-slate-600">{cell.clusterName}</td>
                      <td className="py-2.5 pl-3 text-right">
                        <div className="inline-flex items-center gap-2">
                          <a
                            href={buildStreetViewUrl(cell.lat, cell.lng)}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="p-1.5 text-slate-500 hover:text-teal-700"
                            title="Abrir Street View"
                          >
                            <Eye className="w-3.5 h-3.5" />
                          </a>
                          <button
                            type="button"
                            onClick={() => onPromoteHexToCandidate(cell)}
                            className="px-2.5 py-1 text-[11px] font-semibold text-teal-800 bg-teal-50 hover:bg-teal-100 rounded-md cursor-pointer whitespace-nowrap"
                          >
                            + Avaliar Ponto
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Territory Overlap Matrix + Calibration Chart */}
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                Matriz de Sobreposição Territorial (Lojas & Vendedores)
              </h2>
              <p className="text-xs text-slate-500">
                Detecta automaticamente interseção geométrica entre raios de atendimento
              </p>
            </div>

            {overlaps.length === 0 ? (
              <div className="p-4 bg-emerald-50/70 border border-emerald-200 rounded-lg text-xs text-emerald-900 flex items-center gap-2">
                <Compass className="w-4 h-4 text-emerald-700 shrink-0" />
                Nenhuma sobreposição detectada entre as unidades ou vendedores nesta praça.
              </div>
            ) : (
              <div className="divide-y divide-slate-200 border border-slate-200 rounded-lg">
                {overlaps.map((ov) => (
                  <div key={ov.id} className="p-3.5 text-xs space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <div className="font-semibold text-slate-900 flex items-center gap-1.5">
                        <AlertTriangle
                          className={`w-3.5 h-3.5 ${
                            ov.severity === 'alta' ? 'text-red-600' : 'text-amber-600'
                          }`}
                        />
                        {ov.storeA.name} × {ov.storeB.name}
                      </div>
                      <span
                        className={`font-mono tabular-nums font-bold ${
                          ov.severity === 'alta' ? 'text-red-700' : 'text-amber-700'
                        }`}
                      >
                        {ov.maxOverlapPercent}% overlap
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-600 flex flex-wrap justify-between gap-2">
                      <span>
                        Responsáveis: {ov.storeA.salesperson} & {ov.storeB.salesperson}
                      </span>
                      <span className="font-mono tabular-nums">
                        Distância: {ov.distanceKm.toFixed(2)} km
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {ov.severity === 'alta'
                        ? 'Sobreposição crítica: reavalie divisão de carteira/vendedores ou redirecione mídia local para áreas brancas.'
                        : 'Interseção moderada: monitore canibalização de clientes na fronteira entre os raios.'}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5">
            <div className="mb-3">
              <h2 className="text-sm font-bold text-slate-900">
                Calibração: Score H3 vs. Faturamento Real (R$ mil)
              </h2>
              <p className="text-xs text-slate-500">
                Base usada pelo simulador para projetar o potencial de receita de novos pontos
              </p>
            </div>
            <div className="h-[240px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 8, right: 8, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#475569' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#475569' }} />
                  <Tooltip />
                  <Bar dataKey="Faturamento (R$ mil)" fill="#0f766e" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Score H3" fill="#64748b" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </section>

        {/* Existing Stores / Territories Table */}
        <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900">
              Base Interna —{' '}
              {lensMode === 'varejo'
                ? 'Unidades da Rede (Benchmarking)'
                : 'Carteira & Territórios de Representantes'}
            </h2>
            <span className="text-xs text-slate-500">
              CSV: nome,bairro,lat,lng,faturamento,raio_km,vendedor
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <th className="py-3 px-4 font-semibold">Unidade / Território</th>
                  <th className="py-3 px-3 font-semibold">Responsável</th>
                  <th className="py-3 px-3 font-semibold text-right">Faturamento/Mês</th>
                  <th className="py-3 px-3 font-semibold text-right">Ticket</th>
                  <th className="py-3 px-3 font-semibold text-right">Raio</th>
                  <th className="py-3 px-3 font-semibold text-right">Score H3 Local</th>
                  <th className="py-3 px-3 font-semibold text-right">PEA-Dia Local</th>
                  <th className="py-3 px-4 font-semibold text-right">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {enrichedStores.map((st) => (
                  <tr key={st.id} className="hover:bg-slate-50">
                    <td className="py-3 px-4">
                      <div className="font-semibold text-slate-900">{st.name}</div>
                      <div className="text-[11px] text-slate-500">
                        {st.neighborhood} · <span className="font-mono">{st.h3Index}</span>
                      </div>
                    </td>
                    <td className="py-3 px-3 text-slate-700">{st.salesperson}</td>
                    <td className="py-3 px-3 text-right font-mono tabular-nums font-semibold text-slate-900">
                      {formatBRL(st.monthlyRevenue)}
                    </td>
                    <td className="py-3 px-3 text-right font-mono tabular-nums text-slate-700">
                      {formatBRL(st.avgTicket)}
                    </td>
                    <td className="py-3 px-3 text-right font-mono tabular-nums text-slate-700">
                      {st.radiusKm.toFixed(1)} km
                    </td>
                    <td className="py-3 px-3 text-right font-mono tabular-nums font-bold text-teal-800">
                      {st.h3Score}/100
                    </td>
                    <td className="py-3 px-3 text-right font-mono tabular-nums text-slate-700">
                      {st.localPeaDia.toLocaleString('pt-BR')}
                    </td>
                    <td className="py-3 px-4 text-right">
                      <div className="inline-flex items-center gap-2">
                        <a
                          href={buildStreetViewUrl(st.lat, st.lng)}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="p-1.5 text-slate-500 hover:text-teal-700"
                          title="Abrir Street View"
                        >
                          <Eye className="w-3.5 h-3.5" />
                        </a>
                        <button
                          type="button"
                          onClick={() => onRemoveStore(st.id)}
                          className="p-1.5 text-slate-400 hover:text-red-600 cursor-pointer"
                          title="Remover"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}

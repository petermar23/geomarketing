import { useMemo } from 'react';
import {
  ArrowRight,
  Baby,
  Building2,
  CheckCircle2,
  Coffee,
  Dumbbell,
  ExternalLink,
  MapPin,
  Navigation,
  Pill,
  ShoppingBag,
  Users,
  Utensils,
  Wallet,
} from 'lucide-react';
import { BUSINESS_USE_CASES, BusinessUseCasePreset, CITY_PRESETS } from '../data/cities';
import {
  BusinessUseCaseId,
  CityPreset,
  EvaluatedCandidate,
  H3HexCell,
  StudyConfig,
} from '../types/geo';

interface BasicGuidedViewProps {
  city: CityPreset;
  config: StudyConfig;
  activeUseCaseId: BusinessUseCaseId;
  grid: H3HexCell[];
  candidates: EvaluatedCandidate[];
  whiteSpaceCount: number;
  onSelectCity: (cityId: string) => void;
  onSelectUseCase: (preset: BusinessUseCasePreset) => void;
  onPromoteHexAndOpenMap: (cell: H3HexCell) => void;
  onOpenCandidateOnMap: (candidateId: string) => void;
  onOpenMap: () => void;
  onOpenComparison: () => void;
}

function getUseCaseIcon(id: BusinessUseCaseId) {
  switch (id) {
    case 'creche':
      return Baby;
    case 'hotdog_lanchonete':
      return Utensils;
    case 'academia_bairro':
      return Dumbbell;
    case 'cafeteria_padaria':
      return Coffee;
    case 'farmacia':
      return Pill;
    case 'mercado_bairro':
      return ShoppingBag;
  }
}

function levelLabel(v: number): { text: string; tone: string } {
  if (v >= 0.75) return { text: 'Alto', tone: 'text-teal-800 font-semibold' };
  if (v >= 0.45) return { text: 'Médio', tone: 'text-slate-700 font-medium' };
  return { text: 'Baixo', tone: 'text-slate-500' };
}

function competitionLabel(v: number, preferConfront: boolean): { text: string; tone: string } {
  if (v >= 0.7) {
    return {
      text: 'Alta',
      tone: preferConfront ? 'text-teal-800 font-semibold' : 'text-amber-700 font-semibold',
    };
  }
  if (v >= 0.4) return { text: 'Média', tone: 'text-slate-700 font-medium' };
  return {
    text: 'Baixa',
    tone: preferConfront ? 'text-slate-500' : 'text-emerald-700 font-semibold',
  };
}

function buildPlainReason(cell: H3HexCell, useCase: BusinessUseCasePreset): string {
  const parts: string[] = [];

  if (useCase.demographicBase === 'residente') {
    parts.push(
      `concentra cerca de ${cell.populacaoResidente.toLocaleString('pt-BR')} moradores nesta microárea`
    );
  } else if (useCase.demographicBase === 'pea_dia') {
    parts.push(
      `reúne forte circulação diurna (~${cell.peaDia.toLocaleString('pt-BR')} pessoas/dia)`
    );
  } else {
    parts.push(
      `combina moradores (${cell.populacaoResidente.toLocaleString('pt-BR')}) e movimento diário (${cell.peaDia.toLocaleString('pt-BR')})`
    );
  }

  parts.push(`renda média estimada de R$ ${Math.round(cell.rendaMedia).toLocaleString('pt-BR')}`);

  if (useCase.competitionMode === 'evitar') {
    if (cell.concorrentes <= 2) {
      parts.push('pouquíssima concorrência próxima');
    } else {
      parts.push(`${cell.concorrentes} concorrentes no entorno`);
    }
  } else {
    parts.push(`${cell.poisCnefe} comércios/polos de fluxo por perto`);
  }

  return `Destaca-se porque ${parts.join(', ')}.`;
}

export function BasicGuidedView({
  city,
  config,
  activeUseCaseId,
  grid,
  candidates,
  whiteSpaceCount,
  onSelectCity,
  onSelectUseCase,
  onPromoteHexAndOpenMap,
  onOpenCandidateOnMap,
  onOpenMap,
  onOpenComparison,
}: BasicGuidedViewProps) {
  const activeUseCase =
    BUSINESS_USE_CASES.find((u) => u.id === activeUseCaseId) ?? BUSINESS_USE_CASES[0];

  const cityAvgIncome = useMemo(() => {
    if (grid.length === 0) return 0;
    const sum = grid.reduce((acc, c) => acc + c.rendaMedia, 0);
    return Math.round(sum / grid.length);
  }, [grid]);

  // Pick top 3 distinct regions (highest-scoring hex per nearestDistrict)
  const topRegions = useMemo(() => {
    const sorted = [...grid].sort((a, b) => b.score - a.score);
    const seen = new Set<string>();
    const picked: H3HexCell[] = [];
    for (const cell of sorted) {
      if (!seen.has(cell.nearestDistrict)) {
        seen.add(cell.nearestDistrict);
        picked.push(cell);
        if (picked.length === 3) break;
      }
    }
    return picked;
  }, [grid]);

  const bestCandidate = candidates[0] ?? null;

  return (
    <main className="flex-1 min-h-0 overflow-y-auto bg-slate-50">
      <div className="max-w-6xl mx-auto px-6 py-7 space-y-7">
        {/* Passo 1: Cidade + O que você quer abrir */}
        <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-5">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="space-y-1">
              <div className="text-xs font-semibold uppercase tracking-wide text-teal-800">
                Consulta Rápida · Dados Básicos (Censo 2022 & CNEFE)
              </div>
              <h1 className="font-display text-2xl font-bold text-slate-900 tracking-tight">
                Onde vale mais a pena abrir o seu negócio?
              </h1>
              <p className="text-sm text-slate-600 max-w-2xl">
                Escolha a cidade e o tipo de negócio. O sistema ajusta automaticamente os critérios
                do mapa e mostra as regiões mais fortes em linguagem simples.
              </p>
            </div>

            <div className="w-full md:w-72 shrink-0">
              <label
                htmlFor="basic-city-select"
                className="block text-xs font-semibold text-slate-700 mb-1.5"
              >
                1. Escolha a cidade (MS ou SP)
              </label>
              <select
                id="basic-city-select"
                value={city.id}
                onChange={(e) => onSelectCity(e.target.value)}
                className="w-full px-3 py-2.5 text-sm font-semibold text-slate-900 bg-slate-50 border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-700"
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
            </div>
          </div>

          <div className="space-y-2">
            <div className="text-xs font-semibold text-slate-700">
              2. O que você quer instalar em {city.name}?
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {BUSINESS_USE_CASES.map((item) => {
                const Icon = getUseCaseIcon(item.id);
                const isSelected = item.id === activeUseCase.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onSelectUseCase(item)}
                    className={`text-left p-3.5 rounded-xl border transition-all cursor-pointer flex items-start gap-3 ${
                      isSelected
                        ? 'border-teal-700 bg-teal-50/70 ring-1 ring-teal-700'
                        : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50'
                    }`}
                  >
                    <div
                      className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 ${
                        isSelected ? 'bg-teal-700 text-white' : 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-semibold text-slate-900 leading-snug">
                        {item.name}
                      </div>
                      <p className="text-xs text-slate-600 mt-0.5 leading-relaxed">
                        {item.subtitle}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Pergunta automática + resumo sem jargão */}
          <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div className="space-y-1">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Pergunta configurada para esta análise
              </div>
              <p className="text-sm font-semibold text-slate-900">
                “{activeUseCase.questionTemplate(`${city.name} (${city.state})`)}”
              </p>
              <p className="text-xs text-slate-600">{activeUseCase.plainSummary}</p>
            </div>
            <button
              type="button"
              onClick={onOpenMap}
              className="inline-flex items-center justify-center gap-2 px-4 py-2.5 text-xs font-semibold text-white bg-teal-700 hover:bg-teal-800 rounded-lg transition-colors whitespace-nowrap shrink-0 cursor-pointer"
            >
              Ver no Mapa Interativo
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </section>

        {/* Bloco A: Dados Básicos da Cidade (Censo 2022 & CNEFE) */}
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-lg font-bold text-slate-900">
              Dados Básicos de {city.name} ({city.state})
            </h2>
            <span className="text-xs font-mono text-slate-500">
              Código IBGE {city.ibgeCode} · Censo 2022 + CNEFE
            </span>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
                <Users className="w-4 h-4 text-teal-700" />
                População (Censo 2022)
              </div>
              <div className="font-display text-2xl font-bold text-slate-900 mt-1.5 tabular-nums">
                {city.population2022.toLocaleString('pt-BR')}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">habitantes no município</div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
                <Building2 className="w-4 h-4 text-teal-700" />
                Endereços (CNEFE 2022)
              </div>
              <div className="font-display text-2xl font-bold text-slate-900 mt-1.5 tabular-nums">
                {city.cnefeAddresses.toLocaleString('pt-BR')}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">casas, comércios e serviços</div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
                <Wallet className="w-4 h-4 text-teal-700" />
                Renda Média Estimada
              </div>
              <div className="font-display text-2xl font-bold text-slate-900 mt-1.5 tabular-nums">
                R$ {cityAvgIncome.toLocaleString('pt-BR')}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">média domiciliar das áreas</div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
                <MapPin className="w-4 h-4 text-teal-700" />
                Regiões Mapeadas
              </div>
              <div className="font-display text-2xl font-bold text-slate-900 mt-1.5 tabular-nums">
                {city.anchors.length} bairros-chave
              </div>
              <div className="text-xs text-slate-500 mt-0.5">
                {whiteSpaceCount} áreas livres de alto potencial
              </div>
            </div>
          </div>

          {/* Tabela simples de bairros */}
          <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                Panorama dos Principais Bairros e Regiões
              </h3>
              <span className="text-xs text-slate-500">
                Leitura direta sem médias enganosas da cidade inteira
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200 text-slate-600">
                    <th className="py-2.5 px-4 font-semibold">Bairro / Região</th>
                    <th className="py-2.5 px-4 font-semibold">Perfil do local</th>
                    <th className="py-2.5 px-4 font-semibold text-right">Renda Média</th>
                    <th className="py-2.5 px-4 font-semibold text-center">Moradores</th>
                    <th className="py-2.5 px-4 font-semibold text-center">Movimento de Dia</th>
                    <th className="py-2.5 px-4 font-semibold text-center">Concorrência</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {city.anchors.map((anchor) => {
                    const resLvl = levelLabel(anchor.resDensity);
                    const workLvl = levelLabel(anchor.daytimeWork);
                    const compLvl = competitionLabel(
                      anchor.competitorIntensity,
                      activeUseCase.competitionMode === 'confrontar'
                    );
                    return (
                      <tr key={anchor.id} className="hover:bg-slate-50/70">
                        <td className="py-2.5 px-4 font-semibold text-slate-900 whitespace-nowrap">
                          {anchor.name}
                        </td>
                        <td className="py-2.5 px-4 text-slate-600">{anchor.profileLabel}</td>
                        <td className="py-2.5 px-4 text-right font-mono tabular-nums font-medium text-slate-900 whitespace-nowrap">
                          R$ {anchor.avgIncome.toLocaleString('pt-BR')}
                        </td>
                        <td className={`py-2.5 px-4 text-center ${resLvl.tone}`}>{resLvl.text}</td>
                        <td className={`py-2.5 px-4 text-center ${workLvl.tone}`}>
                          {workLvl.text}
                        </td>
                        <td className={`py-2.5 px-4 text-center ${compLvl.tone}`}>
                          {compLvl.text}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </section>

        {/* Bloco B: Top 3 Melhores Regiões Sugeridas para o Negócio */}
        <section className="space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-lg font-bold text-slate-900">
                3 Melhores Regiões em {city.name} para {activeUseCase.name}
              </h2>
              <p className="text-xs text-slate-600">
                Sugestão automática cruzando moradores, movimento, renda e concorrência (alcance de{' '}
                {config.tradeAreaPrimaryMinutes} min).
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {topRegions.map((cell, idx) => {
              const streetViewUrl = `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${cell.lat},${cell.lng}`;
              return (
                <article
                  key={cell.h3Index}
                  className={`bg-white rounded-xl border p-5 flex flex-col justify-between gap-4 ${
                    idx === 0 ? 'border-teal-700 ring-1 ring-teal-700/20' : 'border-slate-200'
                  }`}
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="text-[11px] font-semibold uppercase tracking-wide text-teal-800">
                          {idx === 0 ? '1ª Melhor Opção' : `${idx + 1}ª Opção`}
                        </div>
                        <h3 className="text-base font-bold text-slate-900 mt-0.5 leading-snug">
                          {cell.nearestDistrict}
                        </h3>
                      </div>
                      <div className="text-right shrink-0">
                        <div className="font-mono text-xl font-bold text-teal-800 tabular-nums leading-none">
                          {cell.score.toFixed(0)}
                        </div>
                        <div className="text-[10px] text-slate-500 mt-0.5">de 100</div>
                      </div>
                    </div>

                    <p className="text-xs text-slate-600 leading-relaxed">
                      {buildPlainReason(cell, activeUseCase)}
                    </p>

                    <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-100 text-center">
                      <div className="bg-slate-50 rounded-lg p-2">
                        <div className="text-[10px] text-slate-500">Moradores</div>
                        <div className="text-xs font-mono font-bold text-slate-900 tabular-nums mt-0.5">
                          {cell.populacaoResidente.toLocaleString('pt-BR')}
                        </div>
                      </div>
                      <div className="bg-slate-50 rounded-lg p-2">
                        <div className="text-[10px] text-slate-500">Renda Média</div>
                        <div className="text-xs font-mono font-bold text-slate-900 tabular-nums mt-0.5">
                          R$ {(cell.rendaMedia / 1000).toFixed(1)}k
                        </div>
                      </div>
                      <div className="bg-slate-50 rounded-lg p-2">
                        <div className="text-[10px] text-slate-500">Rivais</div>
                        <div className="text-xs font-mono font-bold text-slate-900 tabular-nums mt-0.5">
                          {cell.concorrentes}
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => onPromoteHexAndOpenMap(cell)}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold text-white bg-slate-900 hover:bg-slate-800 rounded-lg transition-colors cursor-pointer"
                    >
                      <Navigation className="w-3.5 h-3.5" />
                      Testar no Mapa
                    </button>
                    <a
                      href={streetViewUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center justify-center gap-1 px-3 py-2 text-xs font-semibold text-slate-700 bg-white hover:bg-slate-50 border border-slate-200 rounded-lg transition-colors whitespace-nowrap"
                    >
                      Street View
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                </article>
              );
            })}
          </div>
        </section>

        {/* Bloco C: Veredito dos Pontos Candidatos Já Marcados */}
        {bestCandidate && (
          <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
              <div className="flex items-start gap-3">
                <CheckCircle2 className="w-5 h-5 text-teal-700 shrink-0 mt-0.5" />
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wide text-teal-800">
                    Comparação dos imóveis já marcados em {city.name}
                  </div>
                  <p className="text-sm font-semibold text-slate-900 mt-0.5">
                    Hoje o melhor ponto marcado é o {bestCandidate.label} ({bestCandidate.neighborhood}
                    ) — nota {bestCandidate.cell.score.toFixed(0)}/100, com{' '}
                    {bestCandidate.catchmentPopulation.toLocaleString('pt-BR')} moradores no alcance
                    e renda média de R${' '}
                    {Math.round(bestCandidate.avgCatchmentIncome).toLocaleString('pt-BR')}.
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => onOpenCandidateOnMap(bestCandidate.id)}
                  className="px-3.5 py-2 text-xs font-semibold text-teal-800 bg-teal-50 hover:bg-teal-100 border border-teal-200 rounded-lg transition-colors cursor-pointer whitespace-nowrap"
                >
                  Ver {bestCandidate.label} no Mapa
                </button>
                <button
                  type="button"
                  onClick={onOpenComparison}
                  className="px-3.5 py-2 text-xs font-semibold text-slate-700 bg-white hover:bg-slate-50 border border-slate-200 rounded-lg transition-colors cursor-pointer whitespace-nowrap"
                >
                  Comparar todos ({candidates.length})
                </button>
              </div>
            </div>
          </section>
        )}
      </div>
    </main>
  );
}

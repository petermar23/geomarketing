import { Download, Hexagon } from 'lucide-react';
import { AppView } from '../types/geo';

interface TopBarProps {
  activeView: AppView;
  onChangeView: (view: AppView) => void;
  candidateCount: number;
  overlapCount: number;
  onExportReport: () => void;
}

export function TopBar({
  activeView,
  onChangeView,
  candidateCount,
  overlapCount,
  onExportReport,
}: TopBarProps) {
  const navItems: { id: AppView; label: string }[] = [
    { id: 'inicio', label: 'Início · Dados Básicos' },
    { id: 'mapa', label: 'Mapa & Grade H3' },
    { id: 'comparativo', label: `Comparativo (${candidateCount})` },
    {
      id: 'lojas',
      label: overlapCount > 0 ? `Lojas & Sobreposição (${overlapCount})` : 'Lojas & Sobreposição',
    },
    { id: 'estrategia', label: 'Avançado · AHP / Huff' },
  ];

  return (
    <header className="no-print h-14 bg-white border-b border-slate-200 px-5 flex items-center justify-between gap-8 shrink-0 z-30">
      {/* Zone 1: Single-line brand wordmark */}
      <button
        type="button"
        onClick={() => onChangeView('inicio')}
        className="flex items-center gap-2.5 text-slate-900 whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-700 rounded-md"
      >
        <Hexagon className="w-5 h-5 text-teal-700 stroke-[2.2]" />
        <span className="font-display text-base font-bold tracking-tight">Território H3</span>
      </button>

      {/* Zone 2: Concise single-line navigation links */}
      <nav className="flex items-center gap-6 overflow-x-auto" aria-label="Navegação principal">
        {navItems.map((item) => {
          const active = activeView === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onChangeView(item.id)}
              className={`relative h-14 inline-flex items-center text-sm font-medium transition-colors whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:text-teal-700 ${
                active ? 'text-teal-800' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {item.label}
              {active && (
                <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-teal-700 rounded-t-full" />
              )}
            </button>
          );
        })}
      </nav>

      {/* Zone 3: Single primary CTA */}
      <div className="flex items-center shrink-0">
        <button
          type="button"
          onClick={onExportReport}
          className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold text-white bg-teal-700 hover:bg-teal-800 active:bg-teal-900 rounded-lg transition-colors whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-700 focus-visible:ring-offset-2"
        >
          <Download className="w-3.5 h-3.5" />
          Exportar Relatório
        </button>
      </div>
    </header>
  );
}

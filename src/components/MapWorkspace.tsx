import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { Crosshair, FileJson, Layers, LocateFixed } from 'lucide-react';
import {
  DIVERGING_PALETTE,
  formatBRL,
  getCellMetricValue,
  getClassifiedColor,
  getClusterColor,
  SEQUENTIAL_PALETTE,
} from '../engine/h3Engine';
import { TRADE_AREA_MODE_INFO, TradeAreaSummary, WhiteSpaceCell } from '../engine/tradeAreaEngine';
import {
  CityPreset,
  ClassificationResult,
  EvaluatedCandidate,
  ExistingStore,
  H3HexCell,
  MapMetricLayer,
  StudyConfig,
  TerritorialClusterSummary,
  TerritoryOverlap,
} from '../types/geo';

interface MapWorkspaceProps {
  city: CityPreset;
  config: StudyConfig;
  grid: H3HexCell[];
  clusters: TerritorialClusterSummary[];
  classification: ClassificationResult;
  candidates: EvaluatedCandidate[];
  stores: ExistingStore[];
  overlaps: TerritoryOverlap[];
  whiteSpaces: WhiteSpaceCell[];
  activeTradeArea: TradeAreaSummary | null;
  selectedCandidateId: string | null;
  selectedHexId: string | null;
  isAddPointMode: boolean;
  onSelectCandidate: (id: string) => void;
  onSelectHex: (h3Index: string) => void;
  onMapClickAddPoint: (lat: number, lng: number) => void;
  onExportGeoJSON: () => void;
  focusCandidateLabel?: string | null;
}

type BasemapStyle = 'positron' | 'osm' | 'satellite';

const BASEMAPS: Record<BasemapStyle, { label: string; url: string; attribution: string }> = {
  positron: {
    label: 'Claro (Carto)',
    url: 'https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png',
    attribution: '&copy; OpenStreetMap &copy; CARTO',
  },
  osm: {
    label: 'Ruas (OSM)',
    url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap contributors',
  },
  satellite: {
    label: 'Satélite (Esri)',
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: '&copy; Esri World Imagery',
  },
};

const LAYER_TITLES: Record<MapMetricLayer, string> = {
  score: 'Score Ponderado (0–100)',
  huff_probability: 'Probabilidade de Huff (%)',
  pea_dia: 'PEA-Dia (Fluxo Diurno)',
  populacao_residente: 'População Residente (Censo 22)',
  renda_media: 'Renda Média Mensal (R$)',
  pois_cnefe: 'POIs & Endereços (CNEFE/OSM)',
  concorrentes: 'Concorrentes por Célula',
  acessibilidade: 'Acessibilidade Viária (0–100)',
  segmento_cluster: 'Segmentação Territorial (K-Means)',
};

function formatLegendVal(val: number, layer: MapMetricLayer): string {
  if (layer === 'renda_media') return formatBRL(val);
  if (layer === 'huff_probability') return `${val.toLocaleString('pt-BR')}%`;
  return val.toLocaleString('pt-BR');
}

export function MapWorkspace({
  city,
  config,
  grid,
  clusters,
  classification,
  candidates,
  stores,
  overlaps,
  whiteSpaces,
  activeTradeArea,
  selectedCandidateId,
  selectedHexId,
  isAddPointMode,
  onSelectCandidate,
  onSelectHex,
  onMapClickAddPoint,
  onExportGeoJSON,
  focusCandidateLabel,
}: MapWorkspaceProps) {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const tileLayerRef = useRef<L.TileLayer | null>(null);
  const hexLayerRef = useRef<L.LayerGroup | null>(null);
  const tradeAreaLayerRef = useRef<L.LayerGroup | null>(null);
  const storeLayerRef = useRef<L.LayerGroup | null>(null);
  const candidateLayerRef = useRef<L.LayerGroup | null>(null);
  const addPointModeRef = useRef(isAddPointMode);
  const onMapClickRef = useRef(onMapClickAddPoint);
  const lastCityIdRef = useRef<string>(city.id);

  const [basemap, setBasemap] = useState<BasemapStyle>('positron');

  addPointModeRef.current = isAddPointMode;
  onMapClickRef.current = onMapClickAddPoint;

  // Initialize Leaflet map once
  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: city.center,
      zoom: city.defaultZoom,
      zoomControl: false,
      preferCanvas: true,
    });

    L.control.zoom({ position: 'bottomright' }).addTo(map);

    const tile = L.tileLayer(BASEMAPS.positron.url, {
      attribution: BASEMAPS.positron.attribution,
      maxZoom: 19,
    }).addTo(map);

    tileLayerRef.current = tile;
    hexLayerRef.current = L.layerGroup().addTo(map);
    tradeAreaLayerRef.current = L.layerGroup().addTo(map);
    storeLayerRef.current = L.layerGroup().addTo(map);
    candidateLayerRef.current = L.layerGroup().addTo(map);

    map.on('click', (e: L.LeafletMouseEvent) => {
      if (addPointModeRef.current) {
        onMapClickRef.current(e.latlng.lat, e.latlng.lng);
      }
    });

    mapRef.current = map;

    const resizeObserver = new ResizeObserver(() => {
      map.invalidateSize();
    });
    resizeObserver.observe(mapContainerRef.current);

    return () => {
      resizeObserver.disconnect();
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Recenter when city changes
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (lastCityIdRef.current !== city.id) {
      map.flyTo(city.center, city.defaultZoom, { duration: 0.7 });
      lastCityIdRef.current = city.id;
    }
  }, [city]);

  // Swap basemap tiles
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (tileLayerRef.current) {
      map.removeLayer(tileLayerRef.current);
    }
    const spec = BASEMAPS[basemap];
    tileLayerRef.current = L.tileLayer(spec.url, {
      attribution: spec.attribution,
      maxZoom: 19,
    }).addTo(map);
    tileLayerRef.current.bringToBack();
  }, [basemap]);

  // Cursor style when add-point mode is active
  useEffect(() => {
    const el = mapContainerRef.current;
    if (!el) return;
    el.style.cursor = isAddPointMode ? 'crosshair' : '';
  }, [isAddPointMode]);

  // Render H3 Hexagons + White Spaces
  useEffect(() => {
    const group = hexLayerRef.current;
    if (!group) return;
    group.clearLayers();

    if (!config.showHexGrid) return;

    const whiteSpaceSet = new Set(whiteSpaces.map((w) => w.cell.h3Index));
    const invertColors =
      config.activeLayer === 'concorrentes' && config.competitionMode === 'evitar';

    for (const cell of grid) {
      const val = getCellMetricValue(cell, config.activeLayer);
      const fillColor =
        config.activeLayer === 'segmento_cluster'
          ? getClusterColor(cell.clusterId)
          : getClassifiedColor(val, classification.breaks, config.paletteMode, invertColors);

      const isSelected = cell.h3Index === selectedHexId;
      const isWhiteSpace = config.showWhiteSpaces && whiteSpaceSet.has(cell.h3Index);

      const poly = L.polygon(cell.boundary, {
        color: isSelected ? '#0f172a' : isWhiteSpace ? '#0f766e' : '#ffffff',
        weight: isSelected ? 2.5 : isWhiteSpace ? 1.8 : 0.65,
        dashArray: isWhiteSpace && !isSelected ? '3 3' : undefined,
        fillColor,
        fillOpacity: isSelected ? 0.78 : 0.56,
      });

      const activeClass = config.criterion === 'abep' ? cell.classeAbep : cell.classeFgv;
      poly.bindTooltip(
        `<div style="min-width:190px;">
          <div style="font-weight:700;margin-bottom:4px;display:flex;justify-content:space-between;gap:12px;">
            <span>${cell.nearestDistrict}</span>
            <span style="color:#5eead4;font-family:monospace;">Score ${cell.score}</span>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px 10px;font-size:11px;color:#cbd5e1;">
            <span>PEA-Dia: <strong style="color:#fff;">${cell.peaDia.toLocaleString('pt-BR')}</strong></span>
            <span>Residente: <strong style="color:#fff;">${cell.populacaoResidente.toLocaleString('pt-BR')}</strong></span>
            <span>Renda: <strong style="color:#fff;">${formatBRL(cell.rendaMedia)}</strong></span>
            <span>Classe: <strong style="color:#fff;">${activeClass} (${cell.targetAlignmentPct}%)</strong></span>
            <span>POIs: <strong style="color:#fff;">${cell.poisCnefe}</strong></span>
            <span>Conc.: <strong style="color:#fff;">${cell.concorrentes}</strong></span>
            ${
              cell.huffProbabilityPct !== undefined
                ? `<span>Huff: <strong style="color:#5eead4;">${cell.huffProbabilityPct.toFixed(1)}%</strong></span>
                   <span>Est. Huff: <strong style="color:#fff;">${(cell.huffExpectedCustomers ?? 0).toLocaleString('pt-BR')}</strong></span>`
                : ''
            }
          </div>
          <div style="margin-top:5px;padding-top:4px;border-top:1px solid rgba(255,255,255,0.12);font-size:10px;color:#94a3b8;font-family:monospace;">
            ${cell.h3Index} · ${cell.clusterName}
          </div>
        </div>`,
        {
          sticky: true,
          direction: 'top',
          offset: [0, -8],
          className: 'h3-hex-tooltip',
        }
      );

      poly.on('click', (e: L.LeafletMouseEvent) => {
        if (addPointModeRef.current) return;
        L.DomEvent.stopPropagation(e);
        onSelectHex(cell.h3Index);
      });

      poly.addTo(group);
    }
  }, [
    grid,
    config.showHexGrid,
    config.activeLayer,
    config.paletteMode,
    config.competitionMode,
    config.criterion,
    config.showWhiteSpaces,
    classification.breaks,
    selectedHexId,
    whiteSpaces,
    onSelectHex,
  ]);

  // Render Active Trade Area (Primary / Secondary / Tertiary rings)
  useEffect(() => {
    const group = tradeAreaLayerRef.current;
    if (!group) return;
    group.clearLayers();

    if (!activeTradeArea) return;

    if (activeTradeArea.mode === 'agrupamento_h3') {
      // Highlight H3 cells belonging to Primary and Secondary rings
      const cellMap = new Map(grid.map((c) => [c.h3Index, c]));
      const primarySet = new Set(activeTradeArea.tiers[0].h3Indexes);
      const secondarySet = new Set(activeTradeArea.tiers[1].h3Indexes);

      for (const idx of secondarySet) {
        if (primarySet.has(idx)) continue;
        const c = cellMap.get(idx);
        if (!c) continue;
        L.polygon(c.boundary, {
          color: '#0284c7',
          weight: 1.5,
          fillOpacity: 0,
          dashArray: '4 3',
          interactive: false,
        }).addTo(group);
      }

      for (const idx of primarySet) {
        const c = cellMap.get(idx);
        if (!c) continue;
        L.polygon(c.boundary, {
          color: '#0f766e',
          weight: 2.2,
          fillOpacity: 0,
          interactive: false,
        }).addTo(group);
      }
    } else {
      // Draw from tertiary -> secondary -> primary so inner rings sit cleanly above
      const reversed = [...activeTradeArea.tiers].reverse();
      for (const tier of reversed) {
        if (tier.polygon.length === 0) continue;
        L.polygon(tier.polygon, {
          color: tier.color,
          weight: tier.tier === 'primaria' ? 2.2 : 1.4,
          dashArray: tier.tier === 'terciaria' ? '5 4' : tier.tier === 'secundaria' ? '3 3' : undefined,
          fillColor: tier.color,
          fillOpacity: tier.fillOpacity * 0.45,
          interactive: false,
        }).addTo(group);
      }
    }
  }, [activeTradeArea, grid]);

  // Render Existing Stores, Trade Radii & Territory Overlaps
  useEffect(() => {
    const group = storeLayerRef.current;
    if (!group) return;
    group.clearLayers();

    if (config.showStores) {
      for (const st of stores) {
        // Trade radius circle
        L.circle([st.lat, st.lng], {
          radius: st.radiusKm * 1000,
          color: '#1e293b',
          weight: 1.2,
          dashArray: '4 4',
          fillColor: '#334155',
          fillOpacity: 0.06,
          interactive: false,
        }).addTo(group);

        // Store marker
        const icon = L.divIcon({
          className: '',
          html: `<div style="width:24px;height:24px;border-radius:6px;background:#0f172a;border:2px solid #ffffff;color:#ffffff;font-weight:700;font-size:10px;display:flex;align-items:center;justify-content:center;box-shadow:0 3px 10px rgba(15,23,42,0.35);">L</div>`,
          iconSize: [24, 24],
          iconAnchor: [12, 12],
        });

        L.marker([st.lat, st.lng], { icon })
          .bindTooltip(
            `<div style="font-size:12px;">
              <strong>${st.name}</strong><br/>
              Faturamento: <strong>${formatBRL(st.monthlyRevenue)}/mês</strong><br/>
              Responsável: ${st.salesperson} · Raio ${st.radiusKm} km
            </div>`,
            { direction: 'top', offset: [0, -10], className: 'h3-hex-tooltip' }
          )
          .addTo(group);
      }
    }

    if (config.showOverlapZones && overlaps.length > 0) {
      for (const ov of overlaps) {
        const lineColor = ov.severity === 'alta' ? '#dc2626' : '#d97706';
        L.polyline(
          [
            [ov.storeA.lat, ov.storeA.lng],
            [ov.storeB.lat, ov.storeB.lng],
          ],
          {
            color: lineColor,
            weight: 2.5,
            dashArray: '6 5',
            interactive: false,
          }
        ).addTo(group);

        const midLat = (ov.storeA.lat + ov.storeB.lat) / 2;
        const midLng = (ov.storeA.lng + ov.storeB.lng) / 2;
        const badgeIcon = L.divIcon({
          className: '',
          html: `<div style="background:${lineColor};color:#fff;font-family:JetBrains Mono,monospace;font-size:10px;font-weight:700;padding:2px 6px;border-radius:4px;white-space:nowrap;box-shadow:0 2px 6px rgba(0,0,0,0.25);">${ov.maxOverlapPercent}% overlap</div>`,
          iconSize: [78, 20],
          iconAnchor: [39, 10],
        });
        L.marker([midLat, midLng], { icon: badgeIcon, interactive: false }).addTo(group);
      }
    }
  }, [stores, overlaps, config.showStores, config.showOverlapZones]);

  // Render Candidate Markers
  useEffect(() => {
    const group = candidateLayerRef.current;
    if (!group) return;
    group.clearLayers();

    if (!config.showCandidates) return;

    for (const cand of candidates) {
      const isSelected = cand.id === selectedCandidateId;
      const bg = isSelected ? '#0f766e' : '#ffffff';
      const fg = isSelected ? '#ffffff' : '#0f172a';
      const border = isSelected ? '#ffffff' : '#0f766e';

      const icon = L.divIcon({
        className: '',
        html: `<div style="width:30px;height:30px;border-radius:999px;background:${bg};color:${fg};border:2.5px solid ${border};font-family:JetBrains Mono,monospace;font-weight:700;font-size:12px;display:flex;align-items:center;justify-content:center;box-shadow:0 4px 12px rgba(15,23,42,0.3);transition:transform 150ms;">#${cand.rank}</div>`,
        iconSize: [30, 30],
        iconAnchor: [15, 15],
      });

      const marker = L.marker([cand.lat, cand.lng], { icon, zIndexOffset: isSelected ? 600 : 300 });
      marker.bindTooltip(
        `<div style="font-size:12px;">
          <strong>#${cand.rank} ${cand.label} — ${cand.neighborhood}</strong><br/>
          Score H3: <strong>${cand.cell.score}/100</strong> · Potencial: <strong>${formatBRL(cand.estimatedMonthlyRevenue)}/mês</strong>
        </div>`,
        { direction: 'top', offset: [0, -14], className: 'h3-hex-tooltip' }
      );

      marker.on('click', (e: L.LeafletMouseEvent) => {
        L.DomEvent.stopPropagation(e);
        onSelectCandidate(cand.id);
      });

      marker.addTo(group);
    }
  }, [candidates, config.showCandidates, selectedCandidateId, onSelectCandidate]);

  const handleFitBounds = () => {
    const map = mapRef.current;
    if (!map) return;
    map.flyTo(city.center, city.defaultZoom, { duration: 0.6 });
  };

  const palette = config.paletteMode === 'sequential' ? SEQUENTIAL_PALETTE : DIVERGING_PALETTE;
  const invertColors =
    config.activeLayer === 'concorrentes' && config.competitionMode === 'evitar';
  const displayPalette = invertColors ? [...palette].reverse() : [...palette];

  // Contrast stats (demonstrates Aula 2.2: city average vs micro H3 extremes!)
  const incomeValues = grid.map((c) => c.rendaMedia);
  const cityAvgIncome =
    incomeValues.length > 0
      ? Math.round(incomeValues.reduce((s, v) => s + v, 0) / incomeValues.length)
      : 0;
  const minIncome = incomeValues.length > 0 ? Math.min(...incomeValues) : 0;
  const maxIncome = incomeValues.length > 0 ? Math.max(...incomeValues) : 0;

  return (
    <div className="relative flex-1 min-w-0 h-full bg-slate-100">
      <div ref={mapContainerRef} className="w-full h-full z-0" />

      {/* Add-point active banner */}
      {isAddPointMode && (
        <div className="absolute top-3 left-1/2 -translate-x-1/2 z-[400] bg-slate-900 text-white px-4 py-2 rounded-lg shadow-lg text-xs font-medium flex items-center gap-2">
          <Crosshair className="w-3.5 h-3.5 text-teal-400" />
          Clique em qualquer ponto do mapa para adicionar um endereço candidato
        </div>
      )}

      {/* Top-right compact cartographic controls */}
      <div className="no-print absolute top-3 right-3 z-[400] flex items-center gap-2">
        <div className="flex items-center bg-white border border-slate-200 rounded-lg shadow-sm p-0.5">
          <Layers className="w-3.5 h-3.5 text-slate-400 mx-2" />
          {(Object.keys(BASEMAPS) as BasemapStyle[]).map((style) => (
            <button
              key={style}
              type="button"
              onClick={() => setBasemap(style)}
              className={`px-2.5 py-1 text-[11px] font-medium rounded-md transition-colors cursor-pointer whitespace-nowrap ${
                basemap === style
                  ? 'bg-slate-900 text-white'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {BASEMAPS[style].label}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={handleFitBounds}
          title="Centralizar na praça"
          className="h-8 w-8 flex items-center justify-center bg-white border border-slate-200 rounded-lg shadow-sm text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <LocateFixed className="w-4 h-4" />
        </button>

        <button
          type="button"
          onClick={onExportGeoJSON}
          className="h-8 px-3 inline-flex items-center gap-1.5 bg-white border border-slate-200 rounded-lg shadow-sm text-xs font-semibold text-slate-800 hover:bg-slate-50 cursor-pointer whitespace-nowrap"
        >
          <FileJson className="w-3.5 h-3.5 text-teal-700" />
          GeoJSON p/ QGIS
        </button>
      </div>

      {/* Bottom-left Cartographic Legend (Exact Breaks + Class Counts + Scale Contrast) */}
      <div className="no-print absolute bottom-4 left-4 z-[400] bg-white/95 backdrop-blur-sm border border-slate-200 rounded-xl shadow-md p-3.5 w-[290px]">
        <div className="flex items-center justify-between gap-2 mb-2">
          <div className="text-xs font-semibold text-slate-900 truncate">
            {LAYER_TITLES[config.activeLayer]}
          </div>
          <span className="text-[11px] font-mono text-slate-500 tabular-nums shrink-0">
            {grid.length} hex
          </span>
        </div>

        {config.activeLayer === 'segmento_cluster' ? (
          <div className="space-y-1.5">
            {clusters.map((cl) => (
              <div key={cl.id} className="flex items-center justify-between text-[11px]">
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    className="w-3 h-3 rounded-sm shrink-0"
                    style={{ backgroundColor: cl.color }}
                  />
                  <span className="text-slate-700 truncate">{cl.shortName}</span>
                </div>
                <span className="font-mono tabular-nums text-slate-500 shrink-0">
                  {cl.cellCount} ({cl.sharePct}%)
                </span>
              </div>
            ))}
          </div>
        ) : (
          <div className="space-y-1.5">
            {[0, 1, 2, 3, 4].map((idx) => {
              const low = idx === 0 ? classification.min : classification.breaks[idx - 1];
              const high = idx === 4 ? classification.max : classification.breaks[idx];
              return (
                <div key={idx} className="flex items-center justify-between text-[11px]">
                  <div className="flex items-center gap-2">
                    <span
                      className="w-3 h-3 rounded-sm shrink-0 border border-black/10"
                      style={{ backgroundColor: displayPalette[idx] }}
                    />
                    <span className="font-mono tabular-nums text-slate-700">
                      {formatLegendVal(low, config.activeLayer)} –{' '}
                      {formatLegendVal(high, config.activeLayer)}
                    </span>
                  </div>
                  <span className="font-mono tabular-nums text-slate-400">
                    {classification.counts[idx]} cél.
                  </span>
                </div>
              );
            })}
          </div>
        )}

        <div className="mt-2.5 pt-2 border-t border-slate-100 text-[11px] text-slate-500 space-y-1">
          <div className="flex justify-between">
            <span>Contraste intraurbano (renda):</span>
            <span className="font-mono tabular-nums text-slate-700 font-medium">
              {formatBRL(minIncome)}–{formatBRL(maxIncome)}
            </span>
          </div>
          <div className="flex justify-between">
            <span>Média municipal oculta variação:</span>
            <span className="font-mono tabular-nums text-slate-700">{formatBRL(cityAvgIncome)}</span>
          </div>
          {config.activeLayer === 'huff_probability' && focusCandidateLabel && (
            <div className="pt-1 text-[10px] text-teal-800 font-semibold">
              Superfície Huff (β={config.huffBeta.toFixed(1)}): {focusCandidateLabel}
            </div>
          )}
          {activeTradeArea && (
            <div className="pt-1 text-[10px] text-teal-800 font-medium">
              Área ativa: {TRADE_AREA_MODE_INFO[activeTradeArea.mode].label} · Anéis 50–70% / 20–30% / 10–20%
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

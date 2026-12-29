import { ABEP_CLASS_INFO, BUSINESS_AREAS, FGV_CLASS_INFO, TERRITORIAL_STRATEGIES } from '../data/cities';
import { formatBRL, GEOCODING_PRECISION_META } from '../engine/h3Engine';
import { TRADE_AREA_MODE_INFO } from '../engine/tradeAreaEngine';
import {
  AhpResult,
  CityPreset,
  EvaluatedCandidate,
  ExistingStore,
  PcaResult,
  StudyConfig,
  TerritorialClusterSummary,
  TerritoryOverlap,
} from '../types/geo';

function escapeHtml(str: string): string {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

export function generateExecutiveReportHtml(params: {
  city: CityPreset;
  config: StudyConfig;
  candidates: EvaluatedCandidate[];
  stores: ExistingStore[];
  overlaps: TerritoryOverlap[];
  clusters: TerritorialClusterSummary[];
  whiteSpaceCount: number;
  ahpResult?: AhpResult;
  pcaResult?: PcaResult;
}): string {
  const { city, config, candidates, stores, overlaps, clusters, whiteSpaceCount, ahpResult, pcaResult } = params;
  const weightMethodLabel =
    config.weightMethod === 'ahp'
      ? `AHP Pareado (CR = ${ahpResult ? ahpResult.cr.toFixed(3) : '—'})`
      : config.weightMethod === 'pca'
        ? `PCA Objetivo (PC1 = ${pcaResult ? pcaResult.explainedVariancePct.toFixed(1) : '—'}%)`
        : 'Manual (Sliders)';
  const strategyObj = TERRITORIAL_STRATEGIES.find((s) => s.id === config.strategy);
  const areaObj = BUSINESS_AREAS.find((a) => a.id === config.businessArea);
  const targetLabel =
    config.criterion === 'abep'
      ? `ABEP Critério Brasil — Classe ${config.targetClassAbep} (${ABEP_CLASS_INFO[config.targetClassAbep].pointsRange})`
      : `FGV Social 2024 — Classe ${config.targetClassFgv} (${FGV_CLASS_INFO[config.targetClassFgv].incomeRange})`;

  const demoBaseLabel =
    config.demographicBase === 'pea_dia'
      ? 'PEA-Dia (Trabalhadores + Residentes Inativos)'
      : config.demographicBase === 'residente'
        ? 'População Residente (Censo IBGE 2022)'
        : 'Base Híbrida (50% PEA-Dia + 50% Residente)';

  const classMethodLabel: Record<string, string> = {
    jenks: 'Quebra Natural (Jenks)',
    quantile: 'Quantidades Iguais (Quintis)',
    equal_interval: 'Intervalos Iguais',
    std_dev: 'Desvio Padrão',
    manual: 'Cortes Manuais (Meta)',
  };

  const resLabel =
    config.resolution === 10
      ? 'H3 Resolução 10 (~66–75 m · Quarteirão)'
      : config.resolution === 9
        ? 'H3 Resolução 9 (~174 m · Setor Censitário)'
        : 'H3 Resolução 8 (~460 m · Escala Bairro)';

  const generatedAt = new Date().toLocaleString('pt-BR');

  const candidateRows = candidates
    .map((c) => {
      const activeClass = config.criterion === 'abep' ? c.cell.classeAbep : c.cell.classeFgv;
      const viabilityOk = c.estimatedMonthlyRevenue >= config.minViableRevenue;
      return `
      <tr>
        <td style="font-weight:700;color:#0f766e;">#${c.rank}</td>
        <td>
          <div style="font-weight:600;color:#0f172a;">${escapeHtml(c.label)} — ${escapeHtml(c.neighborhood)}</div>
          <div style="font-size:12px;color:#475569;">${escapeHtml(c.address)}</div>
          <div style="font-size:11px;color:#64748b;font-family:monospace;">H3: ${c.h3Index} · Precisão: ${escapeHtml(GEOCODING_PRECISION_META[c.geocodingPrecision].label)}</div>
        </td>
        <td style="text-align:right;font-family:monospace;font-weight:700;font-size:15px;">${c.cell.score}/100</td>
        <td style="text-align:right;font-family:monospace;">${c.catchmentPeaDia.toLocaleString('pt-BR')}</td>
        <td style="text-align:right;font-family:monospace;">${c.catchmentPopulation.toLocaleString('pt-BR')}</td>
        <td style="text-align:right;font-family:monospace;">${formatBRL(c.avgCatchmentIncome)}<br/><span style="font-size:11px;color:#64748b;">Classe ${activeClass} (${c.cell.targetAlignmentPct}% alvo)</span></td>
        <td style="text-align:right;font-family:monospace;">${c.catchmentPois} / ${c.catchmentCompetitors}</td>
        <td style="text-align:right;font-family:monospace;">
          <strong>${formatBRL(c.estimatedMonthlyRevenue)}</strong><br/>
          <span style="font-size:11px;color:${viabilityOk ? '#15803d' : '#b91c1c'};">${viabilityOk ? 'Acima do mínimo' : 'Abaixo da meta mínima'}</span>
        </td>
        <td style="text-align:right;font-family:monospace;">${c.cannibalizationRiskPct}%</td>
        <td style="text-align:right;font-family:monospace;">
          ${
            c.huff
              ? `<strong>${c.huff.marketSharePct.toFixed(1)}%</strong><br/><span style="font-size:11px;color:#15803d;">+${c.huff.netNetworkGain.toLocaleString('pt-BR')} líq.</span><br/><span style="font-size:10px;color:#64748b;">Canib. ${c.huff.cannibalizationPct.toFixed(1)}%</span>`
              : '—'
          }
        </td>
        <td>
          <a href="${c.streetViewUrl}" target="_blank" rel="noopener noreferrer" style="display:inline-block;padding:5px 10px;background:#0f766e;color:#ffffff;text-decoration:none;border-radius:6px;font-size:12px;font-weight:600;">Abrir Street View</a>
          <div style="margin-top:4px;font-size:11px;"><a href="${c.googleMapsUrl}" target="_blank" rel="noopener noreferrer" style="color:#475569;">Google Maps</a> · <a href="${c.osmUrl}" target="_blank" rel="noopener noreferrer" style="color:#475569;">OSM</a></div>
        </td>
      </tr>`;
    })
    .join('');

  const diagnosisCards = candidates
    .map(
      (c) => `
      <div style="border:1px solid #e2e8f0;border-radius:10px;padding:16px;margin-bottom:14px;break-inside:avoid;">
        <div style="display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid #f1f5f9;padding-bottom:8px;margin-bottom:10px;">
          <div>
            <strong style="font-size:15px;color:#0f172a;">#${c.rank} · ${escapeHtml(c.label)} (${escapeHtml(c.neighborhood)})</strong>
            <span style="font-size:12px;color:#64748b;margin-left:8px;">Cluster: ${escapeHtml(c.cell.clusterName)}</span>
          </div>
          <a href="${c.streetViewUrl}" target="_blank" rel="noopener noreferrer" style="font-size:12px;color:#0f766e;font-weight:600;">Street View Direto →</a>
        </div>
        ${
          c.trap1Warning
            ? `<div style="background:#fef2f2;border:1px solid #fecaca;color:#991b1b;padding:8px 10px;border-radius:6px;font-size:12px;margin-bottom:8px;"><strong>Auditoria Armadilha 1:</strong> ${escapeHtml(c.trap1Warning)}</div>`
            : ''
        }
        ${
          c.fourPs.preco.mismatchAlert
            ? `<div style="background:#fffbeb;border:1px solid #fde68a;color:#92400e;padding:8px 10px;border-radius:6px;font-size:12px;margin-bottom:8px;"><strong>Alerta de Preço (4 Ps):</strong> ${escapeHtml(c.fourPs.preco.mismatchAlert)}</div>`
            : ''
        }
        ${
          c.geocodingWarning
            ? `<div style="background:#f8fafc;border:1px solid #cbd5e1;color:#334155;padding:8px 10px;border-radius:6px;font-size:12px;margin-bottom:8px;"><strong>Precisão de Geocodificação:</strong> ${escapeHtml(c.geocodingWarning)}</div>`
            : ''
        }
        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px;font-size:12px;">
          <div><div style="font-weight:700;color:#0f172a;margin-bottom:2px;">Praça</div><div style="color:#475569;">${escapeHtml(c.fourPs.praca.summary)}</div></div>
          <div><div style="font-weight:700;color:#0f172a;margin-bottom:2px;">Produto</div><div style="color:#475569;">${escapeHtml(c.fourPs.produto.summary)}</div></div>
          <div><div style="font-weight:700;color:#0f172a;margin-bottom:2px;">Preço</div><div style="color:#475569;">${escapeHtml(c.fourPs.preco.summary)}</div></div>
          <div><div style="font-weight:700;color:#0f172a;margin-bottom:2px;">Propaganda</div><div style="color:#475569;">${escapeHtml(c.fourPs.propaganda.summary)}</div></div>
        </div>
        <div style="margin-top:8px;padding-top:8px;border-top:1px solid #f1f5f9;font-size:11px;color:#64748b;">
          <strong>Comparativo Metodológico (Armadilha 2):</strong> ${escapeHtml(c.trap2Comparison)}
          ${
            c.huff
              ? `<br/><strong>Simulação de Huff (1963) &amp; MaxCap (β=${config.huffBeta.toFixed(1)}, Sⱼ=${config.huffCandidateAttr}):</strong> Demanda capturada ${c.huff.capturedDemand.toLocaleString('pt-BR')} (${c.huff.marketSharePct.toFixed(1)}% da cidade) · Ganho líquido rede +${c.huff.netNetworkGain.toLocaleString('pt-BR')} · Canibalização Huff ${c.huff.cannibalizationPct.toFixed(1)}% · Share Rede ${c.huff.networkShareBeforePct.toFixed(1)}% → ${c.huff.networkShareAfterPct.toFixed(1)}% · MaxCap ${c.huff.maxcapDemand.toLocaleString('pt-BR')}.`
              : ''
          }
        </div>
      </div>`
    )
    .join('');

  const overlapRows =
    overlaps.length === 0
      ? '<p style="font-size:13px;color:#475569;">Nenhuma sobreposição geométrica crítica detectada entre as unidades cadastradas nesta praça.</p>'
      : `<table style="width:100%;border-collapse:collapse;font-size:12px;">
          <thead>
            <tr style="border-bottom:2px solid #e2e8f0;text-align:left;color:#475569;">
              <th style="padding:8px;">Unidade A (Vendedor)</th>
              <th style="padding:8px;">Unidade B (Vendedor)</th>
              <th style="padding:8px;text-align:right;">Distância</th>
              <th style="padding:8px;text-align:right;">Sobreposição Máx.</th>
              <th style="padding:8px;">Severidade</th>
            </tr>
          </thead>
          <tbody>
            ${overlaps
              .map(
                (o) => `<tr style="border-bottom:1px solid #f1f5f9;">
                  <td style="padding:8px;"><strong>${escapeHtml(o.storeA.name)}</strong> (${escapeHtml(o.storeA.salesperson)})</td>
                  <td style="padding:8px;"><strong>${escapeHtml(o.storeB.name)}</strong> (${escapeHtml(o.storeB.salesperson)})</td>
                  <td style="padding:8px;text-align:right;font-family:monospace;">${o.distanceKm.toFixed(2)} km</td>
                  <td style="padding:8px;text-align:right;font-family:monospace;font-weight:700;">${o.maxOverlapPercent}%</td>
                  <td style="padding:8px;color:${o.severity === 'alta' ? '#b91c1c' : o.severity === 'media' ? '#b45309' : '#15803d'};font-weight:600;">${o.severity.toUpperCase()}</td>
                </tr>`
              )
              .join('')}
          </tbody>
        </table>`;

  const clusterRows = clusters
    .map(
      (cl) => `<tr style="border-bottom:1px solid #f1f5f9;">
        <td style="padding:8px;font-weight:600;color:#0f172a;"><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:${cl.color};margin-right:6px;"></span>${escapeHtml(cl.name)}</td>
        <td style="padding:8px;text-align:right;font-family:monospace;">${cl.cellCount} (${cl.sharePct}%)</td>
        <td style="padding:8px;text-align:right;font-family:monospace;">${cl.avgScore}/100</td>
        <td style="padding:8px;text-align:right;font-family:monospace;">${formatBRL(cl.avgIncome)}</td>
        <td style="padding:8px;text-align:right;font-family:monospace;">${cl.avgPeaDia.toLocaleString('pt-BR')}</td>
        <td style="padding:8px;font-size:12px;color:#475569;">${escapeHtml(cl.recommendedAction)}</td>
      </tr>`
    )
    .join('');

  return `<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <title>Resumo Executivo de Geomarketing — ${escapeHtml(city.name)} (${city.state})</title>
  <style>
    body { font-family: 'Segoe UI', system-ui, -apple-system, sans-serif; color: #0f172a; margin: 0; padding: 32px; background: #ffffff; line-height: 1.5; }
    .container { max-width: 1120px; margin: 0 auto; }
    h1 { font-size: 24px; margin: 0 0 6px 0; }
    h2 { font-size: 16px; margin: 28px 0 12px 0; padding-bottom: 6px; border-bottom: 1px solid #e2e8f0; color: #0f172a; }
    .meta-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px; margin: 16px 0; font-size: 12px; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; }
    th { text-align: left; padding: 10px 8px; border-bottom: 2px solid #cbd5e1; color: #475569; font-weight: 600; }
    td { padding: 10px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }
    @media print { body { padding: 12px; } .no-print { display: none; } }
  </style>
</head>
<body>
  <div class="container">
    <div style="display:flex;justify-content:space-between;align-items:flex-start;border-bottom:2px solid #0f766e;padding-bottom:14px;">
      <div>
        <div style="font-size:12px;font-weight:700;color:#0f766e;letter-spacing:0.04em;">TERRITÓRIO H3 · RESUMO EXECUTIVO DE GEOMARKETING</div>
        <h1>Estudo de Localização — ${escapeHtml(city.name)} (${city.state})</h1>
        <div style="font-size:13px;color:#475569;">${escapeHtml(config.studyObjective)}</div>
      </div>
      <div style="text-align:right;font-size:12px;color:#64748b;">
        <div>Gerado em: ${escapeHtml(generatedAt)}</div>
        <div>IBGE: ${city.ibgeCode} · Censo 2022: ${city.population2022.toLocaleString('pt-BR')} hab.</div>
        <div>Base CNEFE: ${city.cnefeAddresses.toLocaleString('pt-BR')} endereços</div>
      </div>
    </div>

    <div class="meta-grid">
      <div><strong>Estratégia Territorial:</strong><br/>${escapeHtml(strategyObj?.title ?? config.strategy)} (${escapeHtml(strategyObj?.subtitle ?? '')})</div>
      <div><strong>Área de Aplicação:</strong><br/>${escapeHtml(areaObj?.label ?? config.businessArea)}</div>
      <div><strong>Escala & Grade Espacial:</strong><br/>${escapeHtml(resLabel)}</div>
      <div><strong>Critério Socioeconômico Único:</strong><br/>${escapeHtml(targetLabel)}</div>
      <div><strong>Base Demográfica:</strong><br/>${escapeHtml(demoBaseLabel)}</div>
      <div><strong>Desenho de Área & Classificação:</strong><br/>${escapeHtml(TRADE_AREA_MODE_INFO[config.tradeAreaMode].label)} · ${escapeHtml(classMethodLabel[config.classificationMethod])}</div>
      <div><strong>Pesos do Score (${escapeHtml(weightMethodLabel)}):</strong><br/>Demo ${config.weights.demografia}% · Renda ${config.weights.renda}% · POIs ${config.weights.pois}% · Conc. ${config.weights.concorrencia}% (${config.competitionMode}) · Acesso ${config.weights.acessibilidade}%</div>
      <div><strong>Modelo de Huff (1963) &amp; Meta Mínima:</strong><br/>β = ${config.huffBeta.toFixed(1)} · Sⱼ = ${config.huffCandidateAttr} · Meta ${formatBRL(config.minViableRevenue)}/mês</div>
      <div><strong>Rede &amp; Áreas Brancas:</strong><br/>${stores.length} unidades ativas · ${whiteSpaceCount} células H3 em áreas brancas de alto potencial</div>
    </div>

    <h2>1. Comparativo Executivo de Endereços Candidatos (${candidates.length} pontos)</h2>
    <table>
      <thead>
        <tr>
          <th>Rank</th>
          <th>Endereço &amp; Índice H3</th>
          <th style="text-align:right;">Score</th>
          <th style="text-align:right;">PEA-Dia (Raio)</th>
          <th style="text-align:right;">Residente</th>
          <th style="text-align:right;">Renda / Classe</th>
          <th style="text-align:right;">POIs / Conc.</th>
          <th style="text-align:right;">Potencial Mês</th>
          <th style="text-align:right;">Overlap</th>
          <th style="text-align:right;">Huff Share / Líq.</th>
          <th>Vistoria Virtual</th>
        </tr>
      </thead>
      <tbody>
        ${candidateRows}
      </tbody>
    </table>

    <h2>2. Diagnóstico dos 4 Ps Geográficos & Auditoria de Dados por Ponto</h2>
    ${diagnosisCards}

    <h2>3. Segmentação Territorial Multiatributos (Clusters H3)</h2>
    <table>
      <thead>
        <tr>
          <th>Segmento Territorial</th>
          <th style="text-align:right;">Células H3</th>
          <th style="text-align:right;">Score Médio</th>
          <th style="text-align:right;">Renda Média</th>
          <th style="text-align:right;">PEA-Dia Médio</th>
          <th>Ação Recomendada</th>
        </tr>
      </thead>
      <tbody>
        ${clusterRows}
      </tbody>
    </table>

    <h2>4. Análise de Sobreposição Territorial da Rede Atual (${stores.length} lojas)</h2>
    ${overlapRows}

    <div style="margin-top:24px;padding:12px 14px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;font-size:11px;color:#475569;line-height:1.55;">
      <strong style="color:#0f172a;">Higiene de Dados, LGPD &amp; Referências Científicas Validadas:</strong>
      Este estudo utiliza exclusivamente dados espaciais agregados em células H3, sem identificação pessoal ou rastreamento individual de consumidores (em conformidade com a LGPD e as diretrizes de <em>Data Hygiene</em> de Banerjee, 2019).
      Modelagem baseada em: <em>Huff (1963)</em> [interação espacial probabilística], <em>Goodchild (1984) &amp; ReVelle (1986)</em> [captura máxima MaxCap], <em>Roig-Tierno et al. (2013)</em> [AHP + SIG], <em>Baviera-Puig et al. (2016)</em> [Huff + isócronas], <em>Montejano &amp; Cruz Bello (2018)</em> [modelos de localização em SIG], <em>Salgado et al. (2019)</em> [arquitetura WebGIS em 2 estágios] e <em>Dantas (2021)</em> [ponderação objetiva via PCA].
    </div>

    <div style="margin-top:16px;padding-top:12px;border-top:1px solid #e2e8f0;font-size:11px;color:#64748b;display:flex;justify-content:space-between;">
      <span>Relatório autônomo gerado pelo Território H3 · Compatível com impressão direta em PDF (Ctrl+P).</span>
      <span>Critério documentado e consistente aplicado a todas as células H3 e benchmarks.</span>
    </div>
  </div>
</body>
</html>`;
}

export function downloadTextFile(filename: string, content: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

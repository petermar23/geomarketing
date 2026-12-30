# -*- coding: utf-8 -*-
"""
Gerador de Relatório Executivo HTML/PDF autônomo + Links Google Street View +
Diagnóstico dos 4 Ps Geográficos + Auditoria dos 3 Erros Clássicos + Higiene LGPD.
"""

from datetime import datetime
import html
from typing import Dict, List


def build_street_view_url(lat: float, lng: float) -> str:
    """Link direto de validação em campo no Google Street View (sem exigir API Key)."""
    return f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat:.6f},{lng:.6f}"


def build_google_maps_url(lat: float, lng: float) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={lat:.6f},{lng:.6f}"


def format_int_br(value: float) -> str:
    """Formata número inteiro no padrão PT-BR (1.234)."""
    return f"{int(round(float(value))):,}".replace(",", ".")


def format_float_br(value: float, decimals: int = 1) -> str:
    """Formata número decimal no padrão PT-BR (1.234,5)."""
    return f"{float(value):,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def format_brl(value: float) -> str:
    """Formata valor em Real brasileiro (R$ 1.234)."""
    return f"R$ {format_int_br(value)}"


def diagnose_four_ps(row: Dict[str, object], ticket_medio: float) -> Dict[str, str]:
    """Gera o diagnóstico dos 4 Ps Geográficos a partir dos indicadores do ponto."""
    score = float(row.get("score_h3") or 0.0)
    renda_raw = row.get("renda_media")
    renda = float(renda_raw) if renda_raw is not None else None
    pea_dia = float(row.get("pea_dia") or 0.0)
    pop_res = float(row.get("pop_res") or 0.0)
    conc = int(row.get("concorrentes") or 0)
    overlap = float(row.get("canibalizacao_pct") or 0.0)
    classe = str(row.get("classe_socio") or "SD")

    praca = (
        f"Score {format_float_br(score, 1)}/100 com {conc} concorrente(s) na área de influência e "
        f"{format_float_br(overlap, 1)}% de canibalização estimada sobre a rede própria."
    )
    if pea_dia > pop_res * 1.15:
        produto = (
            f"Predomínio de PEA-Dia ({format_int_br(pea_dia)} vs. {format_int_br(pop_res)} residentes): "
            "priorizar conveniência rápida, ticket de trajeto casa-trabalho e giro diurno."
        )
    else:
        produto = (
            f"Predomínio residencial ({format_int_br(pop_res)} moradores): "
            "priorizar recorrência semanal, fidelização de vizinhança e abastecimento doméstico."
        )

    if renda is None or renda <= 0:
        preco = (
            "Renda por setor indisponível (sigilo IBGE / SD — sem imputação). "
            "Validar poder de compra local antes de fixar o ticket médio."
        )
    elif ticket_medio > 0 and (ticket_medio / renda) > 0.025:
        preco = (
            f"Alerta de aderência: renda média {format_brl(renda)} (Classe {classe}) "
            f"pode pressionar o ticket médio de {format_brl(ticket_medio)}. Avaliar linha de entrada."
        )
    else:
        preco = (
            f"Renda média {format_brl(renda)} (Classe {classe}) compatível com ticket de "
            f"{format_brl(ticket_medio)}; margem preservada sem guerra de descontos."
        )

    propaganda = (
        "Ativar mídia geolocalizada por raio de isócrona/grade H3 (anéis primário e secundário), "
        "combinando fachada de alta visibilidade com campanhas segmentadas no cluster dominante."
    )
    return {"praca": praca, "produto": produto, "preco": preco, "propaganda": propaganda}


def build_executive_html_report(
    study_title: str,
    business_question: str,
    socio_criterion: str,
    demographic_base: str,
    weight_method: str,
    trade_area_mode: str,
    ticket_medio: float,
    candidates: List[Dict[str, object]],
) -> str:
    """Constrói documento HTML5 autônomo pronto para impressão ou exportação em PDF."""
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
    sorted_cands = sorted(
        candidates,
        key=lambda c: (
            float(c.get("ganho_liquido", c.get("huff_demanda", 0.0))),
            float(c.get("huff_demanda", 0.0)),
            float(c.get("score_h3", 0.0)),
        ),
        reverse=True,
    )

    top = sorted_cands[0] if sorted_cands else None
    if top:
        recommendation = (
            f"O ponto prioritário é <strong>{html.escape(str(top.get('nome', 'Candidato #1')))}</strong> "
            f"(Score H3 {format_float_br(float(top.get('score_h3', 0)), 1)}/100, Classe {html.escape(str(top.get('classe_socio', '-')))}, "
            f"ganho líquido estimado de <strong>{format_int_br(float(top.get('ganho_liquido', top.get('huff_demanda', 0))))}</strong>, "
            f"demanda Huff total de <strong>{format_int_br(float(top.get('huff_demanda', 0)))}</strong> "
            f"e <strong>{format_float_br(float(top.get('canibalizacao_pct', 0)), 1)}%</strong> de canibalização)."
        )
    else:
        recommendation = "Nenhum ponto candidato encontrado na camada de entrada."

    rows_html = []
    cards_html = []
    for idx_rank, cand in enumerate(sorted_cands, start=1):
        rank_val = int(cand.get("rank", 0) or 0)
        rank = rank_val if rank_val > 0 else idx_rank
        lat = float(cand.get("lat", 0.0))
        lng = float(cand.get("lng", 0.0))
        sv_url = build_street_view_url(lat, lng)
        gm_url = build_google_maps_url(lat, lng)
        four_ps = diagnose_four_ps(cand, ticket_medio)

        rows_html.append(
            f"""
            <tr>
              <td><strong>#{rank}</strong> {html.escape(str(cand.get('nome', f'Ponto {rank}')))}<br>
                  <span class="muted">{lat:.5f}, {lng:.5f}</span></td>
              <td class="num"><strong>{format_float_br(float(cand.get('score_h3', 0)), 1)}</strong></td>
              <td class="num">{format_int_br(float(cand.get('pea_dia', 0)))}</td>
              <td class="num">{format_int_br(float(cand.get('pop_res', 0)))}</td>
              <td class="num">{format_brl(float(cand['renda_media'])) if cand.get('renda_media') is not None else 'Sem dado'}<br>
                  <span class="muted">Classe {html.escape(str(cand.get('classe_socio', 'SD')))}</span></td>
              <td class="num">{format_int_br(float(cand.get('huff_demanda', 0)))}<br>
                  <span class="muted">{format_float_br(float(cand.get('huff_share_pct', 0)), 1)}% share · +{format_int_br(float(cand.get('ganho_liquido', cand.get('huff_demanda', 0))))} líq.</span></td>
              <td class="num">{format_float_br(float(cand.get('canibalizacao_pct', 0)), 1)}%</td>
              <td class="num">{format_float_br(float(cand.get('similaridade', 0)), 1)}</td>
              <td>
                <a class="btn" href="{sv_url}" target="_blank" rel="noopener">Street View</a>
                <a class="link" href="{gm_url}" target="_blank" rel="noopener">Maps</a>
              </td>
            </tr>
            """
        )

        cards_html.append(
            f"""
            <div class="card">
              <div class="card-head">
                <div><strong>#{rank} · {html.escape(str(cand.get('nome', f'Ponto {rank}')))}</strong>
                <span class="muted"> · Cluster {html.escape(str(cand.get('cluster_nome', 'Territorial')))}</span></div>
                <a class="btn" href="{sv_url}" target="_blank" rel="noopener">Validar fachada no Street View ↗</a>
              </div>
              <div class="grid4">
                <div><h4>Praça</h4><p>{html.escape(four_ps['praca'])}</p></div>
                <div><h4>Produto</h4><p>{html.escape(four_ps['produto'])}</p></div>
                <div><h4>Preço</h4><p>{html.escape(four_ps['preco'])}</p></div>
                <div><h4>Propaganda</h4><p>{html.escape(four_ps['propaganda'])}</p></div>
              </div>
            </div>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(study_title)} — Relatório Executivo de Geomarketing</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #0f172a; background: #f8fafc; margin: 0; padding: 28px; line-height: 1.5; }}
    .wrap {{ max-width: 1120px; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 32px; }}
    h1 {{ margin: 0 0 6px; font-size: 24px; color: #0f172a; }}
    h2 {{ margin: 28px 0 12px; font-size: 16px; color: #0f766e; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; }}
    h4 {{ margin: 0 0 4px; font-size: 12px; color: #0f172a; text-transform: uppercase; letter-spacing: .04em; }}
    .meta {{ font-size: 12px; color: #64748b; margin-bottom: 18px; }}
    .rec {{ background: #f0fdfa; border: 1px solid #99f6e4; border-radius: 8px; padding: 16px; font-size: 14px; margin: 16px 0; }}
    .grid3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-top: 12px; }}
    .grid4 {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-top: 10px; }}
    .box {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; font-size: 12px; background: #f8fafc; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 10px; }}
    th, td {{ border-bottom: 1px solid #e2e8f0; padding: 10px 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f1f5f9; font-weight: 600; color: #334155; }}
    td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .muted {{ color: #64748b; font-size: 11px; }}
    .btn {{ display: inline-block; background: #0f766e; color: #fff; text-decoration: none; padding: 5px 10px; border-radius: 6px; font-size: 11px; font-weight: 600; }}
    .link {{ color: #0f766e; text-decoration: none; font-size: 11px; margin-left: 6px; }}
    .card {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; margin-bottom: 12px; }}
    .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; border-bottom: 1px solid #f1f5f9; padding-bottom: 8px; }}
    .card p {{ margin: 0; font-size: 12px; color: #334155; }}
    .footer {{ margin-top: 28px; padding-top: 14px; border-top: 1px solid #e2e8f0; font-size: 11px; color: #64748b; }}
    @media print {{ body {{ background: #fff; padding: 0; }} .wrap {{ border: none; padding: 0; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="meta">Gerado pelo Plugin QGIS Território H3 em {now_str} · Critério Único: {html.escape(socio_criterion)} · Base: {html.escape(demographic_base)} · Pesos: {html.escape(weight_method)} · Área: {html.escape(trade_area_mode)}</div>
    <h1>{html.escape(study_title)}</h1>
    <p style="margin:4px 0 0;font-size:13px;color:#334155;"><strong>Etapa 1 — Pergunta de Negócio:</strong> {html.escape(business_question)}</p>

    <div class="rec">
      <div style="font-size:11px;font-weight:700;color:#0f766e;text-transform:uppercase;margin-bottom:4px;">Etapa 4 — Recomendação Executiva em 1 Frase</div>
      {recommendation}
    </div>

    <h2>Auditoria dos 3 Erros Clássicos de Geomarketing</h2>
    <div class="grid3">
      <div class="box"><strong>1. Raio fixo sem validação</strong><br>Desenho configurado em <em>{html.escape(trade_area_mode)}</em>. Sempre validar barreiras físicas (avenidas, rios, ferrovias) no mapa e no Street View.</div>
      <div class="box"><strong>2. Densidade vs. Potencial</strong><br>Demanda qualificada por aderência à renda-alvo sob critério único ({html.escape(socio_criterion)}), evitando mistura metodológica (Armadilha 2).</div>
      <div class="box"><strong>3. Deslocamento de passagem vs. destino</strong><br>Base demográfica explícita ({html.escape(demographic_base)}) alinhada ao modelo de compra do negócio (Armadilha 1).</div>
    </div>

    <h2>Matriz Comparativa Lado a Lado ({len(sorted_cands)} Endereços)</h2>
    <table>
      <thead>
        <tr>
          <th>Rank / Ponto</th>
          <th class="num">Score H3</th>
          <th class="num">PEA-Dia</th>
          <th class="num">Residente</th>
          <th class="num">Renda / Classe</th>
          <th class="num">Captura Huff</th>
          <th class="num">Canibalização</th>
          <th class="num">Similaridade</th>
          <th>Validação em Campo</th>
        </tr>
      </thead>
      <tbody>
        {''.join(rows_html)}
      </tbody>
    </table>

    <h2>Diagnóstico dos 4 Ps Geográficos por Candidato</h2>
    {''.join(cards_html)}

    <div class="footer">
      <strong>Nota de Higiene de Dados & LGPD (Banerjee, 2019):</strong> Este relatório utiliza exclusivamente indicadores agregados em malha hexagonal/censitária, sem exposição de dados pessoais identificáveis (PII) de clientes individuais.<br>
      <strong>Referências Metodológicas:</strong> Montejano & Cruz Bello (2018); Huff (1963); Roig-Tierno et al. (2013); Baviera-Puig et al. (2016); Efentakis et al. (2013); Dantas (2021); Salgado/Libório et al. (2019).
    </div>
  </div>
</body>
</html>
"""

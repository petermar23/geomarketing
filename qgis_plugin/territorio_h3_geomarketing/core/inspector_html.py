# -*- coding: utf-8 -*-
"""
Renderizador leve de Relatório Ao Vivo lateral para Qt QTextBrowser (HTML4 / CSS 2.1).

Reproduz a experiência executiva do RightInspector do WebApp Território H3
(Score/100 em destaque, Decomposição do Score em barras, Auditoria IBGE 2022,
ABEP vs. FGV 2024, Alertas, Área de Influência 3 Anéis, Huff/MaxCap e 4 Ps
Geográficos) sem Chromium/WebEngine (< 4 GB RAM, compatível Qt5/Qt6).

Todos os textos dinâmicos passam por `html.escape`, URLs de ação usam
`urllib.parse.urlencode` e a paleta respeita a Regra Absoluta do Azul
(verde-floresta/esmeralda e ardósia — zero azul/ciano em métricas terrestres).
"""

import html
from typing import Dict, List, Optional
from urllib.parse import urlencode

from .report_builder import diagnose_four_ps, format_brl, format_float_br, format_int_br


# Paleta executiva sem azul (compatível com a Regra Absoluta do Azul Geo-Peter)
_C_ACCENT = "#15803d"
_C_ACCENT_DARK = "#166534"
_C_ACCENT_SOFT = "#f0fdf4"
_C_ACCENT_BORDER = "#bbf7d0"
_C_TEXT = "#0f172a"
_C_MUTED = "#475569"
_C_LIGHT = "#64748b"
_C_BG = "#f8fafc"
_C_BORDER = "#e2e8f0"
_C_WARN_BG = "#fffbeb"
_C_WARN_BORDER = "#fcd34d"
_C_WARN_TEXT = "#92400e"
_C_ERR_BG = "#fef2f2"
_C_ERR_BORDER = "#fca5a5"
_C_ERR_TEXT = "#991b1b"


def _action_url(name: str, params: Optional[Dict[str, object]] = None) -> str:
    if not params:
        return f"action://{name}"
    return f"action://{name}?{urlencode(params)}"


def _safe_href(url: str) -> str:
    """Escapa aspas e delimitadores sem transformar '&' em '&amp;' (Qt QTextBrowser não decodifica &amp; em href)."""
    return (
        str(url)
        .replace("'", "%27")
        .replace('"', "%22")
        .replace("<", "%3C")
        .replace(">", "%3E")
    )


def _fmt_income(value: Optional[float], with_suffix: str = "") -> str:
    if value is None or float(value) <= 0:
        return "Sem dado (sigilo IBGE)"
    return f"{format_brl(float(value))}{with_suffix}"


def _fmt_massa_renda(value: Optional[float]) -> str:
    if value is None or float(value) <= 0:
        return "Sem dado (sigilo IBGE)"
    v = float(value)
    if v >= 1_000_000.0:
        return f"R$ {format_float_br(v / 1_000_000.0, 2)} mi/mês"
    return f"{format_brl(v)}/mês"


def _render_badges_row(data: Dict[str, object], is_candidate: bool = False) -> str:
    badges = []
    pctil = data.get("score_pctil")
    if pctil is not None:
        top_x = max(1, int(round(100.0 - float(pctil))))
        badges.append((f"Top {top_x}% da cidade (P{int(round(float(pctil)))})", _C_ACCENT_SOFT, _C_ACCENT_BORDER, _C_ACCENT_DARK))
    perfil = str(data.get("perfil_dom") or "")
    if perfil:
        badges.append((f"Perfil: {perfil}", _C_BG, _C_BORDER, _C_TEXT))
    if is_candidate and data.get("similaridade") is not None:
        fit = int(round(float(data.get("similaridade") or 0.0)))
        badges.append((f"Fit {fit}%", _C_ACCENT_SOFT, _C_ACCENT_BORDER, _C_ACCENT_DARK))
    if not badges:
        return ""
    tds = "".join(
        f"<td bgcolor='{bg}' align='center' style='border:1px solid {bd};padding:2px 4px;"
        f"font-size:9px;font-weight:bold;color:{fg};'>{html.escape(txt)}</td>"
        for txt, bg, bd, fg in badges
    )
    return f"<table width='100%' cellpadding='0' cellspacing='2' style='margin-top:3px;'><tr>{tds}</tr></table>"


def _render_surroundings_card(surroundings: Optional[Dict[str, object]]) -> str:
    if not surroundings:
        return ""
    radius_m = int(round(float(surroundings.get("radius_m") or 0)))
    lbl_r = f"{radius_m} m" if radius_m < 1000 else f"{format_float_br(radius_m / 1000.0, 0)} km"
    pop = float(surroundings.get("pop_res") or 0.0)
    pea = float(surroundings.get("pea_dia") or 0.0)
    dens = float(surroundings.get("dens_hab_ha") or 0.0)
    massa = surroundings.get("massa_renda_mes")
    pois = int(surroundings.get("pois_cnt") or 0)
    conc = int(surroundings.get("conc_cnt") or 0)
    cells_inc = int(surroundings.get("cells_with_income") or 0)
    cells_tot = int(surroundings.get("cells_count") or 0)
    return (
        _section_title(f"Entorno Rápido (raio {lbl_r})", f"{cells_tot} células ({cells_inc} c/ renda)")
        + f"<table width='100%' cellpadding='4' cellspacing='2' style='font-size:10px;'>"
        f"<tr>"
        f"<td width='33%' bgcolor='{_C_ACCENT_SOFT}' style='border:1px solid {_C_ACCENT_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Habitantes</span><br>"
        f"<b>{format_int_br(pop)}</b><br><span style='font-size:9px;color:{_C_MUTED};'>{format_float_br(dens, 1)} hab/ha</span></td>"
        f"<td width='33%' bgcolor='{_C_ACCENT_SOFT}' style='border:1px solid {_C_ACCENT_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>PEA-Dia</span><br>"
        f"<b>{format_int_br(pea)}</b><br><span style='font-size:9px;color:{_C_MUTED};'>{pois} POIs · {conc} conc.</span></td>"
        f"<td width='34%' bgcolor='{_C_ACCENT_SOFT}' style='border:1px solid {_C_ACCENT_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Massa Renda</span><br>"
        f"<b>{html.escape(_fmt_massa_renda(massa))}</b><br><span style='font-size:9px;color:{_C_MUTED};'>soma setores c/ dado</span></td>"
        f"</tr></table>"
    )


def _wrap_doc(body_html: str) -> str:
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'></head>"
        f"<body style='font-family:Segoe UI,Arial,sans-serif;color:{_C_TEXT};"
        "font-size:11px;margin:2px;background-color:#ffffff;'>"
        f"{body_html}</body></html>"
    )


def _section_title(title: str, right_text: str = "") -> str:
    right_cell = (
        f"<td align='right' style='font-size:10px;color:{_C_LIGHT};'>{html.escape(right_text)}</td>"
        if right_text
        else ""
    )
    return (
        f"<table width='100%' cellpadding='0' cellspacing='0' style='margin-top:10px;margin-bottom:4px;'>"
        f"<tr><td style='font-size:11px;font-weight:bold;color:{_C_ACCENT_DARK};"
        f"border-bottom:1px solid {_C_BORDER};padding-bottom:2px;'>{html.escape(title)}</td>"
        f"{right_cell}</tr></table>"
    )


def _alert_box(text: str, severe: bool = False) -> str:
    bg = _C_ERR_BG if severe else _C_WARN_BG
    bd = _C_ERR_BORDER if severe else _C_WARN_BORDER
    fg = _C_ERR_TEXT if severe else _C_WARN_TEXT
    icon = "&#9888;" if not severe else "&#10006;"
    return (
        f"<table width='100%' cellpadding='5' cellspacing='0' "
        f"style='background-color:{bg};border:1px solid {bd};margin-top:5px;'>"
        f"<tr><td style='font-size:10px;color:{fg};'>"
        f"<b>{icon}</b> {html.escape(text)}</td></tr></table>"
    )


def _progress_bar(label: str, value: float) -> str:
    pct = max(0, min(100, int(round(float(value or 0.0)))))
    bar_color = _C_ACCENT if pct >= 65 else ("#d97706" if pct >= 35 else "#94a3b8")
    if pct <= 0:
        bar_cells = f"<td width='100%' bgcolor='#e2e8f0' height='6'></td>"
    elif pct >= 100:
        bar_cells = f"<td width='100%' bgcolor='{bar_color}' height='6'></td>"
    else:
        bar_cells = (
            f"<td width='{pct}%' bgcolor='{bar_color}' height='6'></td>"
            f"<td width='{100 - pct}%' bgcolor='#e2e8f0' height='6'></td>"
        )
    return (
        f"<table width='100%' cellpadding='0' cellspacing='0' style='margin-top:3px;'>"
        f"<tr><td style='font-size:10px;color:{_C_MUTED};'>{html.escape(label)}</td>"
        f"<td align='right' style='font-size:10px;font-weight:bold;color:{_C_TEXT};'>"
        f"{pct}/100</td></tr></table>"
        f"<table width='100%' cellpadding='0' cellspacing='0' style='margin-top:1px;margin-bottom:2px;'>"
        f"<tr>{bar_cells}</tr></table>"
    )


def _render_breakdown(data: Dict[str, object], comp_mode_idx: int) -> str:
    comp_lbl = "Concorrência (Confronto)" if comp_mode_idx == 1 else "Concorrência (Folga)"
    bars = [
        ("Demografia & Público-Alvo", float(data.get("sc_demog") or 0.0)),
        ("Renda & Aderência Classe", float(data.get("sc_renda") or 0.0)),
        ("POIs & Endereços (CNEFE)", float(data.get("sc_pois") or 0.0)),
        (comp_lbl, float(data.get("sc_comp") or 0.0)),
    ]
    sc_acess = data.get("sc_acess")
    if sc_acess is not None:
        dist_v = data.get("dist_via_m")
        ac_lbl = (
            f"Acessibilidade Viária ({format_int_br(float(dist_v))} m da via)"
            if dist_v is not None
            else "Acessibilidade Viária"
        )
        bars.append((ac_lbl, float(sc_acess)))
    return _section_title("Decomposição do Score") + "".join(_progress_bar(lbl, val) for lbl, val in bars)


def _render_demography_block(data: Dict[str, object], stage1_ctx: Dict[str, object], is_cell: bool = False) -> str:
    pea = float(data.get("pea_dia") or 0.0)
    pop = float(data.get("pop_res") or 0.0)
    dens_raw = data.get("dens_hab_ha")
    dens_txt = f"{format_float_br(float(dens_raw), 1)} hab/ha" if dens_raw is not None else "—"
    massa_raw = data.get("massa_renda_mes")
    aderencia = float(data.get("aderencia_pct") or 0.0)
    pois = int(data.get("pois_cnt") or 0)
    conc = int(data.get("concorrentes") if data.get("concorrentes") is not None else (data.get("conc_cnt") or 0))
    cl_abep = html.escape(str(data.get("classe_abep") or data.get("classe_socio") or "SD"))
    cl_fgv = html.escape(str(data.get("classe_fgv") or "SD"))
    renda_raw = data.get("renda_media")
    renda_val = float(renda_raw) if renda_raw is not None else None
    mediana_raw = data.get("renda_mediana")
    mediana_val = float(mediana_raw) if mediana_raw is not None else None
    razao_raw = data.get("razao_med_mediana")
    razao_txt = f"{format_float_br(float(razao_raw), 2)}×" if razao_raw is not None else "Sem dado"
    cluster = html.escape(str(data.get("cluster_nome") or "-"))

    bm = (stage1_ctx or {}).get("benchmark_renda_mun") or {}
    bm_uf = (stage1_ctx or {}).get("benchmark_renda_uf") or {}
    uf_lbl = html.escape(str((stage1_ctx or {}).get("uf") or "UF"))
    bm_mun_val = _fmt_income(bm.get("renda_media")) if bm else "Sem dado"
    bm_uf_val = _fmt_income(bm_uf.get("renda_media")) if bm_uf else "Sem dado"

    mor_raw = data.get("moradores_dom")
    mor_txt = f"{format_float_br(float(mor_raw), 2)}" if mor_raw is not None else "—"
    d_ocup = data.get("dom_ocup")
    d_temp = data.get("dom_temp")
    d_vagos = data.get("dom_vagos")
    dom_line = (
        f"Ocup.: {format_int_br(float(d_ocup or 0))} · Temp.: {format_int_br(float(d_temp or 0))} · "
        f"Vagos: {format_int_br(float(d_vagos or 0))}"
        if (d_ocup is not None or d_temp is not None or d_vagos is not None)
        else "Sem dado granular"
    )

    p014 = data.get("pop_0_14")
    p1559 = data.get("pop_15_59")
    p60 = data.get("pop_60_mais")
    ind_env = data.get("ind_envelhec")
    age_total = max(1.0, float(p014 or 0) + float(p1559 or 0) + float(p60 or 0))
    if p014 is not None or p1559 is not None or p60 is not None:
        age_html = (
            f"0–14: <b>{format_int_br(float(p014 or 0))}</b> ({format_float_br(float(p014 or 0)/age_total*100, 0)}%) · "
            f"15–59: <b>{format_int_br(float(p1559 or 0))}</b> ({format_float_br(float(p1559 or 0)/age_total*100, 0)}%) · "
            f"60+: <b>{format_int_br(float(p60 or 0))}</b> ({format_float_br(float(p60 or 0)/age_total*100, 0)}%)"
        )
    else:
        age_html = "Sem dado etário"
    env_txt = f"{format_float_br(float(ind_env), 1)}" if ind_env is not None else "—"

    ws_line = ""
    if is_cell and int(data.get("area_branca") or 0) == 1:
        ws_line = (
            f"<tr><td style='color:{_C_LIGHT};padding:2px 0;'>Status Expansão:</td>"
            f"<td align='right' style='color:{_C_ACCENT_DARK};font-weight:bold;padding:2px 0;'>"
            f"Área Branca (oportunidade)</td></tr>"
        )

    return (
        _section_title("Demografia Real & Auditoria IBGE 2022")
        + f"<table width='100%' cellpadding='5' cellspacing='2'>"
        f"<tr>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>PEA-Dia (fluxo)</span><br>"
        f"<b style='font-size:13px;color:{_C_TEXT};'>{format_int_br(pea)}</b><br>"
        f"<span style='font-size:9px;color:{_C_MUTED};'>{pois} POIs CNEFE · {conc} conc.</span>"
        f"</td>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Residente (Censo 22)</span><br>"
        f"<b style='font-size:13px;color:{_C_TEXT};'>{format_int_br(pop)}</b><br>"
        f"<span style='font-size:9px;color:{_C_MUTED};'>{html.escape(dens_txt)} · Aderência <b>{format_float_br(aderencia, 0)}%</b></span>"
        f"</td>"
        f"</tr><tr>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Massa de Renda / Mês</span><br>"
        f"<b style='font-size:11px;color:{_C_ACCENT_DARK};'>{html.escape(_fmt_massa_renda(massa_raw))}</b>"
        f"</td>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Desigualdade (Méd./Med.)</span><br>"
        f"<b style='font-size:11px;color:{_C_TEXT};'>{html.escape(razao_txt)}</b>"
        f"</td>"
        f"</tr></table>"
        f"<table width='100%' cellpadding='1' cellspacing='0' style='font-size:10px;margin-top:4px;'>"
        f"<tr><td style='color:{_C_LIGHT};padding:2px 0;'>ABEP Critério Brasil:</td>"
        f"<td align='right' style='font-weight:bold;color:{_C_TEXT};padding:2px 0;'>Classe {cl_abep}</td></tr>"
        f"<tr><td style='color:{_C_LIGHT};padding:2px 0;'>FGV Social (2024):</td>"
        f"<td align='right' style='font-weight:bold;color:{_C_TEXT};padding:2px 0;'>Classe {cl_fgv} · "
        f"{html.escape(_fmt_income(renda_val, '/mês'))}</td></tr>"
        f"<tr><td style='color:{_C_LIGHT};padding:2px 0;'>Renda Mediana (V06006):</td>"
        f"<td align='right' style='color:{_C_TEXT};padding:2px 0;'>{html.escape(_fmt_income(mediana_val, '/mês'))}</td></tr>"
        f"<tr><td style='color:{_C_LIGHT};padding:2px 0;'>Cluster Territorial:</td>"
        f"<td align='right' style='color:{_C_TEXT};padding:2px 0;'>{cluster}</td></tr>"
        f"{ws_line}"
        f"</table>"
        + _section_title("Moradia, Faixas Etárias & Benchmark Triplo")
        + f"<table width='100%' cellpadding='1' cellspacing='0' style='font-size:10px;'>"
        f"<tr><td style='color:{_C_LIGHT};padding:2px 0;'>Moradores / domicílio:</td>"
        f"<td align='right' style='color:{_C_TEXT};font-weight:bold;padding:2px 0;'>{html.escape(mor_txt)}</td></tr>"
        f"<tr><td style='color:{_C_LIGHT};padding:2px 0;'>Domicílios (IBGE):</td>"
        f"<td align='right' style='color:{_C_MUTED};padding:2px 0;'>{html.escape(dom_line)}</td></tr>"
        f"<tr><td colspan='2' style='color:{_C_MUTED};padding:2px 0;'>{age_html} · Índ. Envelhec.: <b>{html.escape(env_txt)}</b></td></tr>"
        f"</table>"
        f"<table width='100%' cellpadding='3' cellspacing='2' style='font-size:9px;margin-top:3px;'>"
        f"<tr>"
        f"<td width='33%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};' align='center'>"
        f"<span style='color:{_C_LIGHT};'>Célula</span><br><b>{html.escape(_fmt_income(renda_val))}</b></td>"
        f"<td width='33%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};' align='center'>"
        f"<span style='color:{_C_LIGHT};'>Município</span><br><b>{html.escape(bm_mun_val)}</b></td>"
        f"<td width='34%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};' align='center'>"
        f"<span style='color:{_C_LIGHT};'>Estado ({uf_lbl})</span><br><b>{html.escape(bm_uf_val)}</b></td>"
        f"</tr></table>"
    )


def _render_four_ps(data: Dict[str, object], ticket_medio: float) -> str:
    four_ps = diagnose_four_ps(data, ticket_medio)
    return (
        _section_title("Diagnóstico dos 4 Ps Geográficos")
        + f"<table width='100%' cellpadding='4' cellspacing='2' style='font-size:10px;'>"
        f"<tr>"
        f"<td width='50%' valign='top' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<b style='color:{_C_ACCENT_DARK};'>PRAÇA</b><br>"
        f"<span style='color:{_C_MUTED};'>{html.escape(four_ps['praca'])}</span></td>"
        f"<td width='50%' valign='top' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<b style='color:{_C_ACCENT_DARK};'>PRODUTO</b><br>"
        f"<span style='color:{_C_MUTED};'>{html.escape(four_ps['produto'])}</span></td>"
        f"</tr><tr>"
        f"<td width='50%' valign='top' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<b style='color:{_C_ACCENT_DARK};'>PREÇO</b><br>"
        f"<span style='color:{_C_MUTED};'>{html.escape(four_ps['preco'])}</span></td>"
        f"<td width='50%' valign='top' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<b style='color:{_C_ACCENT_DARK};'>PROPAGANDA</b><br>"
        f"<span style='color:{_C_MUTED};'>{html.escape(four_ps['propaganda'])}</span></td>"
        f"</tr></table>"
    )


def _render_alerts(data: Dict[str, object], ticket_medio: float, include_cannibalization: bool = False) -> str:
    out = []
    trap1 = str(data.get("alerta_armadilha1") or "OK")
    if trap1 and trap1.upper() != "OK":
        out.append(_alert_box(trap1, severe=True))

    renda_raw = data.get("renda_media")
    renda_val = float(renda_raw) if renda_raw is not None else None
    if renda_val is not None and renda_val > 0 and ticket_medio > 0 and (ticket_medio / renda_val) > 0.025:
        out.append(
            _alert_box(
                f"Alerta de preço: ticket {format_brl(ticket_medio)} acima de 2,5% da renda média "
                f"({format_brl(renda_val)}). Avaliar mix de entrada.",
                severe=False,
            )
        )

    if include_cannibalization:
        if int(data.get("conflito_excl") or 0) == 1:
            loja = str(data.get("loja_conflito") or "Loja própria")
            dist_p = data.get("dist_loja_prox_m")
            raio_e = data.get("exclusivity_radius_m")
            d_txt = f"{format_int_br(float(dist_p))} m" if dist_p is not None else "—"
            r_txt = f"{format_int_br(float(raio_e))} m" if raio_e else "contratual"
            out.append(
                _alert_box(
                    f"Conflito de Exclusividade: ponto a {d_txt} de '{loja}' (dentro do raio {r_txt}).",
                    severe=True,
                )
            )
        canib = float(data.get("canibalizacao_pct") or 0.0)
        if canib >= 30.0:
            out.append(
                _alert_box(
                    f"Canibalização elevada ({format_float_br(canib, 1)}%) sobre lojas próprias existentes.",
                    severe=True,
                )
            )
        elif canib >= 15.0:
            out.append(
                _alert_box(
                    f"Canibalização moderada ({format_float_br(canib, 1)}%) — conferir sobreposição dos 3 anéis.",
                    severe=False,
                )
            )

    if int(data.get("restricao_flag") or 0) == 1:
        rdesc = str(data.get("restricao_desc") or "Área com restrição territorial")
        out.append(_alert_box(f"Restrição territorial / legal detectada: {rdesc}.", severe=True))

    ensino = int(data.get("ensino_cnt") or 0)
    saude = int(data.get("saude_cnt") or 0)
    if ensino > 0 or saude > 0:
        out.append(
            _alert_box(
                f"Equipamentos sensíveis na célula: {ensino} ensino, {saude} saúde — conferir restrições de vizinhança.",
                severe=False,
            )
        )
    return "".join(out)


def _render_header_badge(
    eyebrow: str,
    title: str,
    subtitle: str,
    score: float,
) -> str:
    return (
        f"<table width='100%' cellpadding='4' cellspacing='0' "
        f"style='background-color:{_C_ACCENT_SOFT};border:1px solid {_C_ACCENT_BORDER};'>"
        f"<tr>"
        f"<td valign='top'>"
        f"<span style='font-size:9px;color:{_C_ACCENT_DARK};font-weight:bold;'>{html.escape(eyebrow)}</span><br>"
        f"<b style='font-size:13px;color:{_C_TEXT};'>{html.escape(title)}</b><br>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>{html.escape(subtitle)}</span>"
        f"</td>"
        f"<td width='74' align='right' valign='middle'>"
        f"<span style='font-size:20px;font-weight:bold;color:{_C_ACCENT_DARK};'>{format_float_br(score, 1)}</span><br>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Score / 100</span>"
        f"</td>"
        f"</tr></table>"
    )


def _render_action_buttons(buttons: List[tuple]) -> str:
    cells = []
    w_pct = int(100 / max(1, len(buttons)))
    for label, href, primary in buttons:
        bg = _C_ACCENT if primary else "#f1f5f9"
        fg = "#ffffff" if primary else _C_TEXT
        bd = _C_ACCENT_DARK if primary else "#cbd5e1"
        cells.append(
            f"<td width='{w_pct}%' align='center' bgcolor='{bg}' style='border:1px solid {bd};padding:5px 4px;'>"
            f"<a href='{_safe_href(href)}' style='color:{fg};text-decoration:none;font-size:10px;font-weight:bold;'>"
            f"{html.escape(label)}</a></td>"
        )
    return (
        "<table width='100%' cellpadding='0' cellspacing='3' style='margin-top:4px;'>"
        f"<tr>{''.join(cells)}</tr></table>"
    )


def render_municipality_overview_html(stage1_ctx: Dict[str, object]) -> str:
    """Visão executiva imediata após o Estágio 1 com Benchmark IBGE e Top 3 microáreas."""
    nome_mun = str(stage1_ctx.get("nome_municipio") or "")
    uf = str(stage1_ctx.get("uf") or "")
    zona = str(stage1_ctx.get("zona_utm") or "")
    epsg = stage1_ctx.get("epsg_utm") or ""
    metodo = str(stage1_ctx.get("metodo_pesos") or "-")
    criterio = str(stage1_ctx.get("criterio_ativo") or "-")
    bm = stage1_ctx.get("benchmark_renda_mun") or {}

    header = _render_header_badge(
        eyebrow=f"{zona} · EPSG:{epsg} · Critério {criterio}",
        title=f"{nome_mun} / {uf}",
        subtitle=f"Método: {metodo} · {'Mancha Urbana' if stage1_ctx.get('apenas_urbana') else 'Município Total'}",
        score=float(stage1_ctx.get("top_score") or 0.0),
    )

    bm_html = ""
    if bm:
        bm_html = (
            f"<table width='100%' cellpadding='5' cellspacing='0' "
            f"style='background-color:{_C_BG};border:1px solid {_C_BORDER};margin-top:6px;font-size:10px;'>"
            f"<tr><td><b>Benchmark Oficial IBGE 2022:</b> "
            f"Média <b>{html.escape(_fmt_income(bm.get('renda_media')))}</b> · "
            f"Mediana <b>{html.escape(_fmt_income(bm.get('renda_mediana')))}</b></td></tr></table>"
        )

    kpis = (
        f"<table width='100%' cellpadding='5' cellspacing='2' style='margin-top:6px;'>"
        f"<tr>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Células na Grade</span><br>"
        f"<b style='font-size:13px;'>{format_int_br(float(stage1_ctx.get('cells_count') or 0))}</b></td>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Áreas Brancas</span><br>"
        f"<b style='font-size:13px;color:{_C_ACCENT_DARK};'>{format_int_br(float(stage1_ctx.get('white_space_count') or 0))}</b></td>"
        f"</tr><tr>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Células c/ Renda Real</span><br>"
        f"<b style='font-size:13px;'>{format_int_br(float(stage1_ctx.get('valid_income_cells') or 0))}</b></td>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>POIs CNEFE 2022</span><br>"
        f"<b style='font-size:13px;'>{format_int_br(float(stage1_ctx.get('pois_count') or 0))}</b></td>"
        f"</tr></table>"
    )

    top_cells = stage1_ctx.get("top_cells") or []
    top_html_parts = []
    if top_cells:
        top_html_parts.append(_section_title("Top 3 Melhores Microáreas"))
        for idx, tc in enumerate(top_cells, start=1):
            hid = str(tc.get("h3_id") or "")
            lat = float(tc.get("lat") or 0.0)
            lng = float(tc.get("lng") or 0.0)
            renda_txt = _fmt_income(tc.get("renda_media"))
            zoom_url = _action_url("zoom_cell", {"id": hid})
            prom_url = _action_url("promote", {"lat": f"{lat:.6f}", "lng": f"{lng:.6f}", "cell_id": hid})
            top_html_parts.append(
                f"<table width='100%' cellpadding='5' cellspacing='0' "
                f"style='border:1px solid {_C_BORDER};margin-bottom:4px;font-size:10px;'>"
                f"<tr><td valign='top'>"
                f"<b>#{idx} · H3 {html.escape(hid)}</b><br>"
                f"<span style='color:{_C_MUTED};'>{html.escape(str(tc.get('cluster_nome') or '-'))}</span><br>"
                f"<span style='color:{_C_LIGHT};'>PEA-Dia {format_int_br(float(tc.get('pea_dia') or 0))} · "
                f"Res. {format_int_br(float(tc.get('pop_res') or 0))} · "
                f"{html.escape(renda_txt)} ({html.escape(str(tc.get('classe_socio') or 'SD'))})</span><br>"
                f"<a href='{_safe_href(zoom_url)}' style='color:{_C_ACCENT_DARK};font-weight:bold;text-decoration:none;'>Ver no mapa</a>"
                f" &nbsp;|&nbsp; "
                f"<a href='{_safe_href(prom_url)}' style='color:{_C_ACCENT};font-weight:bold;text-decoration:none;'>+ Avaliar Ponto</a>"
                f"</td>"
                f"<td width='48' align='right' valign='middle'>"
                f"<b style='font-size:14px;color:{_C_ACCENT_DARK};'>{format_float_br(float(tc.get('score_h3') or 0), 1)}</b>"
                f"</td></tr></table>"
            )

    tip = (
        f"<table width='100%' cellpadding='6' cellspacing='0' "
        f"style='background-color:{_C_ACCENT_SOFT};border:1px solid {_C_ACCENT_BORDER};margin-top:8px;font-size:10px;'>"
        f"<tr><td style='color:{_C_ACCENT_DARK};'>"
        "<b>Dica:</b> clique em <b>Inspecionar Célula</b> acima e depois em qualquer hexágono do mapa "
        "para abrir aqui o diagnóstico completo ao vivo (decomposição, ABEP/FGV, 4 Ps e Street View)."
        "</td></tr></table>"
    )

    return _wrap_doc(header + bm_html + kpis + "".join(top_html_parts) + tip)


def render_cell_inspector_html(
    cell_data: Dict[str, object],
    stage1_ctx: Dict[str, object],
    comp_mode_idx: int = 0,
    ticket_medio: float = 45.0,
    surroundings: Optional[Dict[str, object]] = None,
) -> str:
    """Relatório ao vivo para qualquer célula hexagonal clicada no mapa."""
    hid = str(cell_data.get("h3_id") or "")
    lat = float(cell_data.get("lat") or 0.0)
    lng = float(cell_data.get("lng") or 0.0)
    score = float(cell_data.get("score_h3") or 0.0)
    mun = f"{stage1_ctx.get('nome_municipio', '')}/{stage1_ctx.get('uf', '')}".strip("/")

    header = _render_header_badge(
        eyebrow=f"Célula Hexagonal · {mun}",
        title=f"H3 {hid}" if hid else "Célula da Grade",
        subtitle=f"{lat:.5f}, {lng:.5f} · {cell_data.get('cluster_nome', '-')}",
        score=score,
    )
    badges = _render_badges_row(cell_data, is_candidate=False)
    actions = _render_action_buttons(
        [
            ("Street View", _action_url("streetview", {"lat": f"{lat:.6f}", "lng": f"{lng:.6f}"}), True),
            ("Google Maps", _action_url("gmaps", {"lat": f"{lat:.6f}", "lng": f"{lng:.6f}"}), False),
            ("+ Avaliar Ponto", _action_url("promote", {"lat": f"{lat:.6f}", "lng": f"{lng:.6f}", "cell_id": hid}), False),
        ]
    )
    surr_html = _render_surroundings_card(surroundings)
    alerts = _render_alerts(cell_data, ticket_medio, include_cannibalization=False)
    breakdown = _render_breakdown(cell_data, comp_mode_idx)
    demog = _render_demography_block(cell_data, stage1_ctx, is_cell=True)
    four_ps = _render_four_ps(cell_data, ticket_medio)

    return _wrap_doc(header + badges + actions + surr_html + alerts + breakdown + demog + four_ps)


def render_candidate_inspector_html(
    cand: Dict[str, object],
    stage1_ctx: Dict[str, object],
    comp_mode_idx: int = 0,
    ticket_medio: float = 45.0,
    surroundings: Optional[Dict[str, object]] = None,
) -> str:
    """Relatório ao vivo completo para um ponto candidato avaliado no Estágio 2."""
    rank = int(cand.get("rank") or 0)
    nome = str(cand.get("nome") or f"Candidato #{rank}")
    hid = str(cand.get("h3_id") or "")
    lat = float(cand.get("lat") or 0.0)
    lng = float(cand.get("lng") or 0.0)
    score = float(cand.get("score_h3") or 0.0)
    eff_ticket = float(cand.get("ticket_medio") or ticket_medio or 45.0)
    beta = float(cand.get("huff_beta") or 2.0)

    sub_parts = []
    if hid:
        sub_parts.append(f"H3 {hid}")
    sub_parts.append(f"{lat:.5f}, {lng:.5f}")

    header = _render_header_badge(
        eyebrow=f"Candidato #{rank} · {stage1_ctx.get('nome_municipio', '')}/{stage1_ctx.get('uf', '')}",
        title=nome,
        subtitle=" · ".join(sub_parts),
        score=score,
    )
    badges = _render_badges_row(cand, is_candidate=True)
    actions = _render_action_buttons(
        [
            ("Street View", _action_url("streetview", {"lat": f"{lat:.6f}", "lng": f"{lng:.6f}"}), True),
            ("Google Maps", _action_url("gmaps", {"lat": f"{lat:.6f}", "lng": f"{lng:.6f}"}), False),
            ("Prob. Huff no Mapa", _action_url("show_huff"), False),
        ]
    )
    surr_html = _render_surroundings_card(surroundings)
    alerts = _render_alerts(cand, eff_ticket, include_cannibalization=True)
    breakdown = _render_breakdown(cand, comp_mode_idx)
    demog = _render_demography_block(cand, stage1_ctx, is_cell=False)

    # Área de Influência (3 Anéis)
    rings = cand.get("rings") or []
    rings_html = ""
    if rings:
        mode_lbl = str(cand.get("trade_area_mode") or (rings[0].get("modo") if rings else ""))
        rows = []
        for rg in rings:
            anel = html.escape(str(rg.get("anel") or ""))
            peso = int(round(float(rg.get("peso_demanda") or 0.0) * 100))
            alc_m = format_int_br(float(rg.get("alcance_m") or 0.0))
            area = format_float_br(float(rg.get("area_km2") or 0.0), 2)
            rows.append(
                f"<tr><td style='padding:2px 3px;border-bottom:1px solid {_C_BORDER};'><b>{anel}</b> ({peso}%)</td>"
                f"<td align='right' style='padding:2px 3px;border-bottom:1px solid {_C_BORDER};'>{alc_m} m</td>"
                f"<td align='right' style='padding:2px 3px;border-bottom:1px solid {_C_BORDER};'>{area} km²</td></tr>"
            )
        rings_html = (
            _section_title("Área de Influência (3 Anéis)", mode_lbl)
            + f"<table width='100%' cellpadding='0' cellspacing='0' style='font-size:10px;'>"
            f"<tr bgcolor='{_C_BG}'><th align='left' style='padding:2px 3px;'>Anel</th>"
            f"<th align='right' style='padding:2px 3px;'>Alcance</th>"
            f"<th align='right' style='padding:2px 3px;'>Área</th></tr>"
            f"{''.join(rows)}</table>"
        )

    # Huff (1963) & MaxCap
    canib = float(cand.get("canibalizacao_pct") or 0.0)
    canib_color = _C_ERR_TEXT if canib >= 30.0 else (_C_WARN_TEXT if canib >= 15.0 else _C_ACCENT_DARK)
    huff_html = (
        _section_title("Modelo de Huff (1963) & MaxCap", f"β = {format_float_br(beta, 1)}")
        + f"<table width='100%' cellpadding='5' cellspacing='2' style='font-size:10px;'>"
        f"<tr>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Demanda Capturada</span><br>"
        f"<b style='font-size:12px;'>{format_int_br(float(cand.get('huff_demanda') or 0))}</b><br>"
        f"<span style='font-size:9px;color:{_C_ACCENT_DARK};'>{format_float_br(float(cand.get('huff_share_pct') or 0), 1)}% share</span>"
        f"</td>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Ganho Líquido Rede</span><br>"
        f"<b style='font-size:12px;color:{_C_ACCENT_DARK};'>+{format_int_br(float(cand.get('ganho_liquido') or 0))}</b><br>"
        f"<span style='font-size:9px;color:{_C_MUTED};'>MaxCap: {format_int_br(float(cand.get('maxcap_demanda') or 0))}</span>"
        f"</td>"
        f"</tr><tr>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Canibalização Huff</span><br>"
        f"<b style='font-size:12px;color:{canib_color};'>{format_float_br(canib, 1)}%</b><br>"
        f"<span style='font-size:9px;color:{_C_MUTED};'>sobre lojas próprias</span>"
        f"</td>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Receita Est. / Mês</span><br>"
        f"<b style='font-size:12px;'>{format_brl(float(cand.get('receita_est_mes') or 0))}</b><br>"
        f"<span style='font-size:9px;color:{_C_MUTED};'>Similaridade: {format_float_br(float(cand.get('similaridade') or 0), 1)}</span>"
        f"</td>"
        f"</tr></table>"
    )

    four_ps = _render_four_ps(cand, eff_ticket)
    return _wrap_doc(header + badges + actions + surr_html + alerts + breakdown + demog + rings_html + huff_html + four_ps)


def render_polygon_analysis_html(
    poly_stats: Dict[str, object],
    stage1_ctx: Dict[str, object],
) -> str:
    """Relatório executivo instantâneo para um Polígono Livre desenhado no mapa."""
    mun = f"{stage1_ctx.get('nome_municipio', '')}/{stage1_ctx.get('uf', '')}".strip("/")
    area_ha = float(poly_stats.get("area_ha") or 0.0)
    area_km2 = float(poly_stats.get("area_km2") or 0.0)
    cells = int(poly_stats.get("cells_count") or 0)
    cells_inc = int(poly_stats.get("cells_with_income") or 0)
    pop = float(poly_stats.get("pop_res") or 0.0)
    pea = float(poly_stats.get("pea_dia") or 0.0)
    dens = float(poly_stats.get("dens_hab_ha") or 0.0)
    renda_raw = poly_stats.get("renda_media")
    massa_raw = poly_stats.get("massa_renda_mes")
    pois = int(poly_stats.get("pois_cnt") or 0)
    conc = int(poly_stats.get("conc_cnt") or 0)
    ensino = int(poly_stats.get("ensino_cnt") or 0)
    saude = int(poly_stats.get("saude_cnt") or 0)
    restricoes = poly_stats.get("restricoes") or []

    header = _render_header_badge(
        eyebrow=f"Polígono Livre · {mun}",
        title=f"Área Analisada: {format_float_br(area_ha, 1)} ha",
        subtitle=f"{format_float_br(area_km2, 2)} km² · {cells} células ({cells_inc} c/ renda real)",
        score=float(poly_stats.get("score_medio") or 0.0),
    )

    alerts = ""
    if restricoes:
        alerts += _alert_box(
            f"Restrições interceptadas no polígono: {', '.join(str(r) for r in restricoes)}.",
            severe=True,
        )
    if ensino > 0 or saude > 0:
        alerts += _alert_box(
            f"Equipamentos sensíveis na área: {ensino} ensino · {saude} saúde.",
            severe=False,
        )

    kpis = (
        _section_title("Resumo Agregado (ponderado por área)")
        + f"<table width='100%' cellpadding='5' cellspacing='2' style='font-size:10px;'>"
        f"<tr>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Pop. Residente</span><br>"
        f"<b style='font-size:13px;'>{format_int_br(pop)}</b><br>"
        f"<span style='font-size:9px;color:{_C_MUTED};'>{format_float_br(dens, 1)} hab/ha</span></td>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>PEA-Dia (fluxo)</span><br>"
        f"<b style='font-size:13px;'>{format_int_br(pea)}</b><br>"
        f"<span style='font-size:9px;color:{_C_MUTED};'>{pois} POIs · {conc} conc.</span></td>"
        f"</tr><tr>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Massa de Renda / Mês</span><br>"
        f"<b style='font-size:11px;color:{_C_ACCENT_DARK};'>{html.escape(_fmt_massa_renda(massa_raw))}</b></td>"
        f"<td width='50%' bgcolor='{_C_BG}' style='border:1px solid {_C_BORDER};'>"
        f"<span style='font-size:9px;color:{_C_LIGHT};'>Renda Média Pond.</span><br>"
        f"<b style='font-size:11px;'>{html.escape(_fmt_income(renda_raw, '/mês'))}</b></td>"
        f"</tr></table>"
    )

    p014 = float(poly_stats.get("pop_0_14") or 0.0)
    p1559 = float(poly_stats.get("pop_15_59") or 0.0)
    p60 = float(poly_stats.get("pop_60_mais") or 0.0)
    d_ocup = float(poly_stats.get("dom_ocup") or 0.0)
    d_temp = float(poly_stats.get("dom_temp") or 0.0)
    d_vagos = float(poly_stats.get("dom_vagos") or 0.0)
    detail = (
        _section_title("Perfil Etário & Domicílios na Área")
        + f"<table width='100%' cellpadding='2' cellspacing='0' style='font-size:10px;'>"
        f"<tr><td style='color:{_C_LIGHT};'>Faixas etárias:</td>"
        f"<td align='right'>0–14: <b>{format_int_br(p014)}</b> · 15–59: <b>{format_int_br(p1559)}</b> · 60+: <b>{format_int_br(p60)}</b></td></tr>"
        f"<tr><td style='color:{_C_LIGHT};'>Domicílios:</td>"
        f"<td align='right'>Ocup.: <b>{format_int_br(d_ocup)}</b> · Temp.: <b>{format_int_br(d_temp)}</b> · Vagos: <b>{format_int_br(d_vagos)}</b></td></tr>"
        f"</table>"
    )

    return _wrap_doc(header + alerts + kpis + detail)

# -*- coding: utf-8 -*-
"""
Simbologia QGIS-Nativa automática, estilos nomeados alternáveis e Ações de 1 clique
(Google Street View / Google Maps) para o plugin Território H3 (Qt5/Qt6).

Respeita estritamente a Regra Absoluta do Azul: nenhuma paleta terrestre usa azul ou ciano.
"""

from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsAction,
    QgsCategorizedSymbolRenderer,
    QgsClassificationJenks,
    QgsFillSymbol,
    QgsGraduatedSymbolRenderer,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsRendererCategory,
    QgsRendererRange,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayerSimpleLabeling,
)


# Paletas terrestres oficiais (zero azul / ciano)
SCORE_COLORS = ["#f7f4e9", "#fed976", "#fd8d3c", "#e34a33", "#990000"]
HUFF_COLORS = ["#fff7ec", "#fdd49e", "#fc8d59", "#d7301f", "#7f0000"]
INCOME_COLORS = ["#f6f5eb", "#d9e3b8", "#9ec482", "#4d9254", "#1b5e36"]
MASSA_RENDA_COLORS = ["#fffbeb", "#fde68a", "#f59e0b", "#b45309", "#78350f"]
CLUSTER_COLORS = {
    "Cluster 1 · Polo de Alto Potencial": "#990000",
    "Cluster 2 · Eixo Residencial Qualificado": "#2ca25f",
    "Cluster 3 · Fluxo Comercial Popular": "#d95f02",
    "Cluster 4 · Expansão / Baixa Densidade": "#969696",
}
FALLBACK_CLUSTER_PALETTE = ["#990000", "#2ca25f", "#d95f02", "#969696", "#7a0177", "#8c6d31"]

STYLE_SCORE = "1 · Score H3 (Fisher-Jenks)"
STYLE_CLUSTERS = "2 · Clusters K-Means"
STYLE_WHITESPACES = "3 · Áreas Brancas"
STYLE_INCOME = "4 · Renda Média IBGE (R$)"
STYLE_MASSA_RENDA = "5 · Massa de Renda IBGE (R$/mês)"


def _make_fill(fill_hex: str, alpha: int, outline_hex: str, outline_width: float = 0.2, outline_style: str = "solid", brush_style: str = "solid") -> QgsFillSymbol:
    c_fill = QColor(fill_hex)
    c_fill.setAlpha(alpha)
    c_out = QColor(outline_hex)
    return QgsFillSymbol.createSimple(
        {
            "color": f"{c_fill.red()},{c_fill.green()},{c_fill.blue()},{c_fill.alpha()}",
            "outline_color": f"{c_out.red()},{c_out.green()},{c_out.blue()},255",
            "outline_width": str(outline_width),
            "outline_width_unit": "MM",
            "outline_style": outline_style,
            "style": brush_style,
        }
    )


def _fmt_num_pt(value: float, decimals: int = 1) -> str:
    return f"{float(value):,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_brl_exact(value: float) -> str:
    return f"R$ {int(round(float(value))):,}".replace(",", ".")


def _fmt_brl_compact(value: float) -> str:
    v = float(value)
    if v >= 1_000_000.0:
        return f"R$ {_fmt_num_pt(v / 1_000_000.0, 2)} mi"
    if v >= 1_000.0:
        return f"R$ {int(round(v / 1_000.0))} mil"
    return _fmt_brl_exact(v)


def _apply_jenks_graduated(
    layer,
    field_name: str,
    colors: list,
    alpha: int = 185,
    outline_hex: str = "#6b7280",
    label_formatter=None,
) -> bool:
    if layer is None or not layer.isValid() or layer.fields().indexFromName(field_name) == -1:
        return False

    renderer = QgsGraduatedSymbolRenderer(field_name)
    method = QgsClassificationJenks()
    renderer.setClassificationMethod(method)
    renderer.updateClasses(layer, len(colors))

    ranges = renderer.ranges()
    if not ranges:
        # Camada com todos valores iguais ou vazios: fallback seguro de 1 faixa
        sym = _make_fill(colors[len(colors) // 2], alpha, outline_hex, 0.2)
        renderer.addClassRange(QgsRendererRange(0.0, 100.0, sym, "Sem variação"))
    else:
        for idx, rng in enumerate(ranges):
            color_hex = colors[min(idx, len(colors) - 1)]
            sym = _make_fill(color_hex, alpha, outline_hex, 0.2)
            renderer.updateRangeSymbol(idx, sym)
            if label_formatter is not None:
                renderer.updateRangeLabel(idx, label_formatter(rng.lowerValue(), rng.upperValue()))

    layer.setRenderer(renderer)
    layer.triggerRepaint()
    return True


def apply_score_renderer(layer, field_name: str = "score_h3") -> bool:
    """Aplica rampa graduada quente (Fisher-Jenks, 5 classes, zero azul)."""
    return _apply_jenks_graduated(
        layer,
        field_name,
        SCORE_COLORS,
        alpha=184,
        outline_hex="#6b7280",
        label_formatter=lambda lo, hi: f"{_fmt_num_pt(lo, 1)} – {_fmt_num_pt(hi, 1)} pts",
    )


def apply_huff_renderer(layer, field_name: str = "huff_prob_pct") -> bool:
    """Aplica rampa graduada de probabilidade de captura Huff (Fisher-Jenks, 5 classes)."""
    return _apply_jenks_graduated(
        layer,
        field_name,
        HUFF_COLORS,
        alpha=190,
        outline_hex="#7c2d12",
        label_formatter=lambda lo, hi: f"{_fmt_num_pt(lo, 1)}% – {_fmt_num_pt(hi, 1)}%",
    )


def apply_income_renderer(layer, field_name: str = "renda_media") -> bool:
    """Aplica rampa graduada verde/oliva para Renda Média IBGE (zero azul)."""
    return _apply_jenks_graduated(
        layer,
        field_name,
        INCOME_COLORS,
        alpha=184,
        outline_hex="#6b7280",
        label_formatter=lambda lo, hi: f"{_fmt_brl_exact(lo)} – {_fmt_brl_exact(hi)} /mês",
    )


def apply_massa_renda_renderer(layer, field_name: str = "massa_renda_mes") -> bool:
    """Aplica rampa graduada âmbar->marrom para Massa de Renda Total IBGE (zero azul)."""
    return _apply_jenks_graduated(
        layer,
        field_name,
        MASSA_RENDA_COLORS,
        alpha=188,
        outline_hex="#78350f",
        label_formatter=lambda lo, hi: f"{_fmt_brl_compact(lo)} – {_fmt_brl_compact(hi)} /mês",
    )


def apply_clusters_renderer(layer, field_name: str = "cluster_nome") -> bool:
    """Aplica simbologia categorizada para os 4 arquétipos K-Means."""
    if layer is None or not layer.isValid():
        return False
    fidx = layer.fields().indexFromName(field_name)
    if fidx == -1:
        return False

    unique_vals = sorted(str(v) for v in layer.uniqueValues(fidx) if v is not None and str(v) != "")
    cats = []
    for i, val in enumerate(unique_vals):
        hex_c = CLUSTER_COLORS.get(val, FALLBACK_CLUSTER_PALETTE[i % len(FALLBACK_CLUSTER_PALETTE)])
        sym = _make_fill(hex_c, 175, "#3f3f46", 0.2)
        cats.append(QgsRendererCategory(val, sym, val))

    if not cats:
        return False
    layer.setRenderer(QgsCategorizedSymbolRenderer(field_name, cats))
    layer.triggerRepaint()
    return True


def apply_whitespaces_renderer(layer, field_name: str = "area_branca") -> bool:
    """Destaca Áreas Brancas (oportunidades fora do raio atual) sem usar azul."""
    if layer is None or not layer.isValid() or layer.fields().indexFromName(field_name) == -1:
        return False

    cats = [
        QgsRendererCategory(1, _make_fill("#1b9e77", 195, "#005a32", 0.55), "Área Branca (Oportunidade)"),
        QgsRendererCategory(0, _make_fill("#d9d9d9", 55, "#9ca3af", 0.15), "Área Atendida / Baixo Score"),
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer(field_name, cats))
    layer.triggerRepaint()
    return True


def register_grade_named_styles(layer) -> None:
    """
    Registra 4 estilos nativos alternáveis no menu de contexto da camada da Grade
    (botão direito -> Estilos) ou pelos botões rápidos da Aba Início Guiado,
    sem duplicar camadas nem consumir RAM extra.
    """
    if layer is None or not layer.isValid():
        return
    sm = layer.styleManager()
    default_name = sm.currentStyle()

    if apply_score_renderer(layer, "score_h3"):
        sm.addStyleFromLayer(STYLE_SCORE)
    if apply_clusters_renderer(layer, "cluster_nome"):
        sm.addStyleFromLayer(STYLE_CLUSTERS)
    if apply_whitespaces_renderer(layer, "area_branca"):
        sm.addStyleFromLayer(STYLE_WHITESPACES)
    if apply_income_renderer(layer, "renda_media"):
        sm.addStyleFromLayer(STYLE_INCOME)
    if apply_massa_renda_renderer(layer, "massa_renda_mes"):
        sm.addStyleFromLayer(STYLE_MASSA_RENDA)

    if STYLE_SCORE in sm.styles():
        sm.setCurrentStyle(STYLE_SCORE)
    elif default_name in sm.styles():
        sm.setCurrentStyle(default_name)

    # Remove o estilo inicial vazio se os customizados foram registrados
    if default_name not in (STYLE_SCORE, STYLE_CLUSTERS, STYLE_WHITESPACES, STYLE_INCOME, STYLE_MASSA_RENDA) and STYLE_SCORE in sm.styles():
        sm.removeStyle(default_name)
    layer.triggerRepaint()


def switch_layer_style(layer, style_name: str) -> bool:
    """Alterna o estilo nomeado ativo de uma camada já carregada no QGIS."""
    if layer is None or not layer.isValid():
        return False
    sm = layer.styleManager()
    if style_name not in sm.styles():
        return False
    ok = sm.setCurrentStyle(style_name)
    layer.triggerRepaint()
    return bool(ok)


def apply_rings_renderer(layer, field_name: str = "anel") -> bool:
    """Estiliza os 3 anéis de influência (Primária 60%, Secundária 25%, Terciária 15%)."""
    if layer is None or not layer.isValid() or layer.fields().indexFromName(field_name) == -1:
        return False

    cats = [
        QgsRendererCategory("Primária", _make_fill("#e34a33", 56, "#b30000", 0.70, "solid"), "Primária (60%)"),
        QgsRendererCategory("Secundária", _make_fill("#fe9929", 36, "#d95f0e", 0.50, "solid"), "Secundária (25%)"),
        QgsRendererCategory("Terciária", _make_fill("#fed976", 20, "#8c6d31", 0.40, "dash"), "Terciária (15%)"),
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer(field_name, cats))
    layer.triggerRepaint()
    return True


def apply_overlaps_renderer(layer, field_name: str = "risco_canib") -> bool:
    """Estiliza sobreposições territoriais com hachura diagonal por risco de canibalização."""
    if layer is None or not layer.isValid() or layer.fields().indexFromName(field_name) == -1:
        return False

    cats = [
        QgsRendererCategory("ALTO", _make_fill("#bd0026", 170, "#800026", 0.60, "solid", "b_diagonal"), "ALTO (≥35%)"),
        QgsRendererCategory("MODERADO", _make_fill("#f03b20", 150, "#b30000", 0.50, "solid", "b_diagonal"), "MODERADO (15–35%)"),
        QgsRendererCategory("BAIXO", _make_fill("#fecc5c", 130, "#996600", 0.40, "solid", "b_diagonal"), "BAIXO (<15%)"),
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer(field_name, cats))
    layer.triggerRepaint()
    return True


def apply_candidates_renderer_and_actions(layer) -> bool:
    """
    Estiliza os candidatos ranqueados (#1 em destaque dourado), ativa rótulos nativos
    e registra 2 ações de 1 clique (Google Street View e Google Maps).
    """
    if layer is None or not layer.isValid():
        return False

    sym_top = QgsMarkerSymbol.createSimple(
        {
            "name": "star",
            "color": "245,158,11,255",
            "outline_color": "124,45,18,255",
            "outline_width": "0.55",
            "size": "4.8",
            "size_unit": "MM",
        }
    )
    sym_other = QgsMarkerSymbol.createSimple(
        {
            "name": "circle",
            "color": "180,83,9,240",
            "outline_color": "69,26,3,255",
            "outline_width": "0.45",
            "size": "3.4",
            "size_unit": "MM",
        }
    )
    if layer.fields().indexFromName("rank") != -1:
        cats = [
            QgsRendererCategory(1, sym_top, "#1 Prioritário"),
            QgsRendererCategory("", sym_other, "Demais Candidatos"),
        ]
        layer.setRenderer(QgsCategorizedSymbolRenderer("rank", cats))

    # Rótulos legíveis com halo branco
    pal = QgsPalLayerSettings()
    pal.fieldName = "concat('#', \"rank\", ' · ', \"nome\")"
    pal.isExpression = True
    pal.enabled = True
    pal.dist = 1.8
    fmt = QgsTextFormat()
    fmt.setSize(8.5)
    fmt.setColor(QColor("#1f2937"))
    buf = QgsTextBufferSettings()
    buf.setEnabled(True)
    buf.setSize(0.9)
    buf.setColor(QColor("#ffffff"))
    fmt.setBuffer(buf)
    pal.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)

    # Ações nativas de 1 clique (Street View e Google Maps)
    actions = layer.actions()
    existing_names = {a.name() for a in actions.actions()}
    scopes = {"Feature", "Canvas", "Field"}

    if "Abrir Google Street View" not in existing_names:
        act_sv = QgsAction(
            QgsAction.OpenUrl,
            "Abrir Google Street View",
            '[% "street_view_url" %]',
            "",
            False,
            "Abre a fachada do ponto candidato diretamente no Google Street View",
            scopes,
        )
        actions.addAction(act_sv)

    if "Abrir no Google Maps" not in existing_names:
        act_gm = QgsAction(
            QgsAction.OpenUrl,
            "Abrir no Google Maps",
            'https://www.google.com/maps/search/?api=1&query=[% "lat" %],[% "lng" %]',
            "",
            False,
            "Abre a localização exata do ponto candidato no Google Maps",
            scopes,
        )
        actions.addAction(act_gm)

    layer.triggerRepaint()
    return True


def apply_working_candidates_renderer(layer) -> bool:
    """Estilo leve para a camada editável de clique 'Candidatos_<slug>'."""
    if layer is None or not layer.isValid():
        return False
    sym = QgsMarkerSymbol.createSimple(
        {
            "name": "diamond",
            "color": "217,119,6,230",
            "outline_color": "69,26,3,255",
            "outline_width": "0.5",
            "size": "3.8",
            "size_unit": "MM",
        }
    )
    from qgis.core import QgsSingleSymbolRenderer

    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    if layer.fields().indexFromName("nome") != -1:
        pal = QgsPalLayerSettings()
        pal.fieldName = "nome"
        pal.enabled = True
        pal.dist = 1.5
        fmt = QgsTextFormat()
        fmt.setSize(8.5)
        fmt.setColor(QColor("#78350f"))
        buf = QgsTextBufferSettings()
        buf.setEnabled(True)
        buf.setSize(0.8)
        buf.setColor(QColor("#ffffff"))
        fmt.setBuffer(buf)
        pal.setFormat(fmt)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
        layer.setLabelsEnabled(True)
    layer.triggerRepaint()
    return True


def apply_exclusivity_renderer(layer) -> bool:
    """Estilo tracejado vermelho-vinho para Zonas de Exclusividade de Franquia (zero azul)."""
    if layer is None or not layer.isValid():
        return False
    from qgis.core import QgsSingleSymbolRenderer

    sym = _make_fill("#991b1b", 28, "#991b1b", outline_width=0.65, outline_style="dash")
    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    if layer.fields().indexFromName("loja_nome") != -1:
        pal = QgsPalLayerSettings()
        pal.fieldName = "concat('Exclusividade: ', \"loja_nome\")"
        pal.isExpression = True
        pal.enabled = True
        fmt = QgsTextFormat()
        fmt.setSize(8.0)
        fmt.setColor(QColor("#7f1d1d"))
        buf = QgsTextBufferSettings()
        buf.setEnabled(True)
        buf.setSize(0.8)
        buf.setColor(QColor("#ffffff"))
        fmt.setBuffer(buf)
        pal.setFormat(fmt)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
        layer.setLabelsEnabled(True)
    layer.triggerRepaint()
    return True

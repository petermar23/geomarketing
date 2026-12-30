# -*- coding: utf-8 -*-
"""
DockWidget QGIS-Nativo de 3 abas — Território H3 Geomarketing v2.1.0 (MS e SP).

Equilíbrio entre clareza do WebApp e leveza nativa do QGIS (< 4 GB RAM):
- Aba 1 · Início Guiado: linguagem simples, card explicativo por negócio, 4 botões de
  troca instantânea de estilo na grade, clique no mapa ou colar `lat, lon`.
- Aba 2 · Avançado: ABEP/FGV 2024, faixa de renda, projeção pós-2022/IPCA, AHP 4×4
  (4 presets + validador CR < 0,10), PCA, OLS, Manual, modos 2A (Isócrona/Viária/Isocota),
  Huff β, MaxCap, ticket médio e campos das camadas de lojas/concorrentes.
- Aba 3 · Resultados: benchmark oficial IBGE, recomendação #1, tabela comparativa
  clicável (zoom no mapa), Street View / Maps / HTML / Pasta e log técnico.

Workers em QThread recebem apenas caminhos de arquivo (.gpkg/.sqlite); carregamento na
árvore de camadas, simbologia e zoom acontecem exclusivamente na main thread.
"""

from datetime import datetime
import html as _html
import json
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import parse_qs
import webbrowser

from qgis.PyQt.QtCore import Qt, QThread, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QColor, QDesktopServices
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDockWidget,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsMapLayerProxyModel,
    QgsPointXY,
    QgsProcessingFeedback,
    QgsProject,
    QgsRectangle,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.gui import QgsFieldComboBox, QgsMapLayerComboBox, QgsMapTool, QgsMapToolEmitPoint, QgsRubberBand

from ..core.inspector_html import (
    render_candidate_inspector_html,
    render_cell_inspector_html,
    render_municipality_overview_html,
    render_polygon_analysis_html,
)
from ..core.math_models import calculate_ahp_weights
from ..core.qgis_compat import T_STR, make_field, safe_float, safe_int, safe_str
from ..core.report_builder import build_google_maps_url, build_street_view_url
from ..core.study_runner import (
    aggregate_polygon_on_grade,
    export_field_itinerary,
    load_results_into_project,
    run_stage1_macro,
    run_stage2_micro,
)
from ..core.styles_qml import (
    STYLE_CLUSTERS,
    STYLE_INCOME,
    STYLE_MASSA_RENDA,
    STYLE_SCORE,
    STYLE_WHITESPACES,
    apply_working_candidates_renderer,
    switch_layer_style,
)
from ..infrastructure.geopeter_connector import GeoPeterConnector
from ..processing.alg_01_grade_geodemanda import CRITERION_OPTIONS, H3_RES_OPTIONS
from ..processing.alg_02_pesos_score import (
    BUSINESS_PRESETS,
    BUSINESS_PRESET_CONFIGS,
    COMP_POLARITY,
    DEMOG_BASES,
    NORM_MODES,
    WEIGHT_MODES,
)
from ..processing.alg_03_areas_influencia import MODE_OPTIONS as TRADE_AREA_MODES


# Shims seguros Qt5 / Qt6
_CASE_INSENSITIVE = getattr(getattr(Qt, "CaseSensitivity", Qt), "CaseInsensitive", Qt.CaseInsensitive)
_MATCH_CONTAINS = getattr(getattr(Qt, "MatchFlag", Qt), "MatchContains", Qt.MatchContains)
_POPUP_COMPLETION = getattr(getattr(QCompleter, "CompletionMode", QCompleter), "PopupCompletion", QCompleter.PopupCompletion)
_NO_SCROLLBAR_X = getattr(getattr(Qt, "ScrollBarPolicy", Qt), "ScrollBarAlwaysOff", Qt.ScrollBarAlwaysOff)
_SELECT_ROWS = getattr(getattr(QAbstractItemView, "SelectionBehavior", QAbstractItemView), "SelectRows", QAbstractItemView.SelectRows)
_SINGLE_SELECT = getattr(getattr(QAbstractItemView, "SelectionMode", QAbstractItemView), "SingleSelection", QAbstractItemView.SingleSelection)
_NO_EDIT = getattr(getattr(QAbstractItemView, "EditTrigger", QAbstractItemView), "NoEditTriggers", QAbstractItemView.NoEditTriggers)
_HEADER_STRETCH = getattr(getattr(QHeaderView, "ResizeMode", QHeaderView), "Stretch", QHeaderView.Stretch)
_HEADER_RESIZE_CONTENTS = getattr(getattr(QHeaderView, "ResizeMode", QHeaderView), "ResizeToContents", QHeaderView.ResizeToContents)
_LEFT_BTN = getattr(getattr(Qt, "MouseButton", Qt), "LeftButton", Qt.LeftButton)
_RIGHT_BTN = getattr(getattr(Qt, "MouseButton", Qt), "RightButton", Qt.RightButton)
_KEY_ESC = getattr(getattr(Qt, "Key", Qt), "Key_Escape", Qt.Key_Escape)


class _PolygonDrawMapTool(QgsMapTool):
    """Ferramenta leve de Polígono Livre (esq. adiciona vértice, dir. fecha e calcula, Esc limpa)."""

    polygonFinished = pyqtSignal(object, object)

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self._points: List[QgsPointXY] = []
        self._rb = QgsRubberBand(canvas, QgsWkbTypes.PolygonGeometry)
        self._rb.setColor(QColor(21, 128, 61, 55))
        self._rb.setStrokeColor(QColor(21, 128, 61, 220))
        self._rb.setWidth(2)

    def canvasReleaseEvent(self, event):
        if event.button() == _LEFT_BTN:
            pt = self.toMapCoordinates(event.pos())
            self._points.append(pt)
            self._rb.addPoint(pt, True)
            self._rb.show()
        elif event.button() == _RIGHT_BTN:
            if len(self._points) >= 3:
                ring = list(self._points) + [self._points[0]]
                geom = QgsGeometry.fromPolygonXY([ring])
                crs = self.canvas.mapSettings().destinationCrs()
                self.reset()
                self.polygonFinished.emit(geom, crs)
            else:
                self.reset()

    def keyPressEvent(self, event):
        if event.key() == _KEY_ESC:
            self.reset()

    def reset(self):
        self._points.clear()
        self._rb.reset(QgsWkbTypes.PolygonGeometry)

    def deactivate(self):
        self.reset()
        super().deactivate()


# Textos em linguagem simples e parâmetros sugeridos por perfil de negócio (alinhado ao WebApp)
# Chave = índice em BUSINESS_PRESETS -> dict(summary, question, min_inc, max_inc, res_idx, reach_min, beta, ticket, draw_mode)
BUSINESS_PROFILE_INFO: Dict[int, Dict[str, object]] = {
    0: {
        "summary": "Modo livre: configure critério ABEP/FGV, base demográfica, AHP/PCA/OLS/Manual e rede viária na aba Avançado.",
        "question": "Qual ponto candidato oferece o melhor equilíbrio entre demanda qualificada e menor canibalização em {mun}?",
        "min_inc": 3500.0, "max_inc": 25000.0, "res_idx": 1, "reach_min": 10.0, "beta": 2.0, "ticket": 45.0, "draw_mode": 2,
    },
    1: {
        "summary": "Prioriza bairros onde moram mais famílias, fácil acesso diário (até 10 min) e poucas creches/escolas próximas.",
        "question": "Em {mun}, quais bairros concentram mais moradores e famílias a até 10 minutos, com menor concorrência para instalar uma Creche?",
        "min_inc": 2500.0, "max_inc": 15000.0, "res_idx": 1, "reach_min": 10.0, "beta": 2.3, "ticket": 950.0, "draw_mode": 2,
    },
    2: {
        "summary": "Prioriza ruas movimentadas perto de comércios, escolas e serviços onde as pessoas já circulam — mesmo com concorrentes por perto.",
        "question": "Em {mun}, onde há maior circulação de pessoas e comércios para abrir uma Lanchonete / Hot Dog?",
        "min_inc": 1800.0, "max_inc": 12000.0, "res_idx": 2, "reach_min": 6.0, "beta": 2.5, "ticket": 28.0, "draw_mode": 2,
    },
    3: {
        "summary": "Prioriza moradores recorrentes a até 10 min a pé, com renda compatível e sem saturação de academias.",
        "question": "Em {mun}, qual ponto concentra mais moradores com renda compatível a até 10 min a pé para uma Academia de Bairro?",
        "min_inc": 3200.0, "max_inc": 20000.0, "res_idx": 1, "reach_min": 10.0, "beta": 2.4, "ticket": 120.0, "draw_mode": 2,
    },
    4: {
        "summary": "Prioriza movimento diurno de trabalho, turismo e serviços, aliado a maior poder de compra.",
        "question": "Em {mun}, onde circula mais público durante o dia com poder de compra compatível para uma Cafeteria / Padaria?",
        "min_inc": 3500.0, "max_inc": 25000.0, "res_idx": 1, "reach_min": 6.0, "beta": 2.2, "ticket": 35.0, "draw_mode": 2,
    },
    5: {
        "summary": "Prioriza fluxo intenso de passagem, polos comerciais e grande volume populacional ao redor (estratégia de aglomeração).",
        "question": "Em {mun}, quais eixos combinam alto movimento diário e acesso rápido para instalar uma Farmácia?",
        "min_inc": 2500.0, "max_inc": 25000.0, "res_idx": 1, "reach_min": 8.0, "beta": 2.0, "ticket": 65.0, "draw_mode": 2,
    },
    6: {
        "summary": "Prioriza bairros populosos para compras frequentes perto de casa com baixa oferta de mercados próximos.",
        "question": "Em {mun}, quais bairros têm grande volume de moradores e baixa oferta próxima para um Mercado / Conveniência?",
        "min_inc": 2000.0, "max_inc": 15000.0, "res_idx": 1, "reach_min": 8.0, "beta": 2.3, "ticket": 75.0, "draw_mode": 2,
    },
}

# 4 Presets AHP 4x4 consistentes (CR < 0,01) — ordem [Demografia, Renda, POIs, Concorrência]
AHP_PRESETS_4X4: List[tuple] = [
    (
        "Varejo Geral Equilibrado (CR < 0,01)",
        [[1, 1.5, 2, 3], [0.6667, 1, 1.5, 2], [0.5, 0.6667, 1, 1.5], [0.3333, 0.5, 0.6667, 1]],
    ),
    (
        "Fluxo Diurno / Conveniência (CR < 0,01)",
        [[1, 2, 1, 3], [0.5, 1, 0.5, 2], [1, 2, 1, 3], [0.3333, 0.5, 0.3333, 1]],
    ),
    (
        "Renda Alta / Premium (CR < 0,01)",
        [[1, 0.5, 2, 2], [2, 1, 3, 4], [0.5, 0.3333, 1, 1.5], [0.5, 0.25, 0.6667, 1]],
    ),
    (
        "Expansão / Baixa Concorrência (CR < 0,01)",
        [[1, 2, 3, 1], [0.5, 1, 2, 0.5], [0.3333, 0.5, 1, 0.3333], [1, 2, 3, 1]],
    ),
]


def _fmt_brl(val: Optional[float]) -> str:
    if val is None:
        return "Sem dado"
    return f"R$ {int(round(float(val))):,}".replace(",", ".")


def _snapshot_layer_to_gpkg(layer: Optional[QgsVectorLayer], out_path: Path) -> Optional[str]:
    """Salva snapshot GPKG na main thread para nunca passar QgsVectorLayer a um QThread."""
    if layer is None or not layer.isValid() or layer.featureCount() == 0:
        return None
    out_path.parent.mkdir(parents=True, exist_ok=True)
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
    tctx = QgsProject.instance().transformContext()
    err = QgsVectorFileWriter.writeAsVectorFormatV3(layer, str(out_path), tctx, opts)
    code = err[0] if isinstance(err, tuple) else err
    if code == QgsVectorFileWriter.NoError:
        return str(out_path)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    alt_path = out_path.parent / f"{out_path.stem}_{stamp}{out_path.suffix}"
    counter = 2
    while alt_path.exists():
        alt_path = out_path.parent / f"{out_path.stem}_{stamp}_v{counter}{out_path.suffix}"
        counter += 1
    err_alt = QgsVectorFileWriter.writeAsVectorFormatV3(layer, str(alt_path), tctx, opts)
    code_alt = err_alt[0] if isinstance(err_alt, tuple) else err_alt
    return str(alt_path) if code_alt == QgsVectorFileWriter.NoError else None


class _SignalFeedback(QgsProcessingFeedback):
    """Encaminha mensagens de progresso do Processing para o log do DockWidget."""

    def __init__(self, log_fn):
        super().__init__()
        self._log_fn = log_fn

    def pushInfo(self, info: str):
        self._log_fn(str(info))

    def pushWarning(self, warning: str):
        self._log_fn(f"⚠ {warning}")

    def reportError(self, error: str, fatalError: bool = False):
        self._log_fn(f"✖ {error}")


class _Stage1Worker(QThread):
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, kwargs: dict):
        super().__init__()
        self.kwargs = kwargs

    def run(self):
        fb = _SignalFeedback(self.log.emit)
        try:
            self.finished_ok.emit(run_stage1_macro(feedback=fb, **self.kwargs))
        except Exception as exc:
            self.failed.emit(str(exc))


class _Stage2Worker(QThread):
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, kwargs: dict):
        super().__init__()
        self.kwargs = kwargs

    def run(self):
        fb = _SignalFeedback(self.log.emit)
        try:
            self.finished_ok.emit(run_stage2_micro(feedback=fb, **self.kwargs))
        except Exception as exc:
            self.failed.emit(str(exc))


class TerritorioH3DockWidget(QDockWidget):
    """Painel lateral QGIS-Nativo em 3 abas: Início Guiado, Avançado e Resultados."""

    def __init__(self, iface, parent=None):
        super().__init__("Território H3 — Geomarketing", parent or iface.mainWindow())
        self.setObjectName("TerritorioH3DockWidget")
        self.iface = iface
        self.connector = GeoPeterConnector()
        self._municipios_map: Dict[str, str] = {}
        self._stage1_ctx: Optional[dict] = None
        self._grade_layer_id: Optional[str] = None
        self._ranking_layer_id: Optional[str] = None
        self._huff_layer_id: Optional[str] = None
        self._ranking_rows: List[dict] = []
        self._inspected_coords: Optional[tuple] = None
        self._inspected_payload: Optional[tuple] = None
        self._last_report_path: Optional[str] = None
        self._last_dir_saida: Optional[str] = None
        self._cand_layer_id: Optional[str] = None
        self._cand_counter = 0
        self._map_tool = None
        self._inspect_tool = None
        self._poly_tool = None
        self._prev_map_tool = None
        self._syncing_tools = False
        self._worker = None

        self._build_ui()
        self._on_uf_changed(self.cb_uf.currentText())
        self._on_business_preset_changed(self.cb_preset.currentIndex())
        self._on_ahp_preset_changed(0)
        self._on_weight_mode_changed(self.cb_weight_mode.currentIndex())
        self._on_trade_mode_changed(self.cb_draw_mode.currentIndex())
        self._refresh_manual_sum()

    def _build_ui(self):
        wrapper = QWidget()
        main_lay = QVBoxLayout(wrapper)
        main_lay.setContentsMargins(6, 6, 6, 6)
        main_lay.setSpacing(6)

        # Cabeçalho fixo
        header = QLabel(
            "<b>Território H3 · Geomarketing (MS &amp; SP)</b><br>"
            "<small style='color:#475569;'>1. Mapeie áreas → 2. Marque pontos → 3. Compare e valide no Street View</small>"
        )
        header.setWordWrap(True)
        main_lay.addWidget(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_tab_guided(), "Início Guiado")
        self.tabs.addTab(self._build_tab_advanced(), "Avançado")
        self.tabs.addTab(self._build_tab_results(), "Relatório")
        main_lay.addWidget(self.tabs, 1)

        wrapper.setStyleSheet(
            """
            QPushButton#btnPrimary {
                background-color: #0f766e; color: white; font-weight: 600;
                padding: 7px 10px; border-radius: 5px; border: none;
            }
            QPushButton#btnPrimary:hover { background-color: #115e59; }
            QPushButton#btnPrimary:disabled { background-color: #94a3b8; }
            QFrame#infoCard {
                background-color: #f0fdfa; border: 1px solid #99f6e4;
                border-radius: 6px; padding: 6px;
            }
            QFrame#summaryCard {
                background-color: #f8fafc; border: 1px solid #cbd5e1;
                border-radius: 6px; padding: 6px;
            }
            """
        )

        self.setWidget(wrapper)
        self.setMinimumWidth(360)

    def _build_tab_guided(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(_NO_SCROLLBAR_X)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        # Bloco 1: Onde e qual negócio
        gb1 = QGroupBox("Passo 1 · Onde e qual negócio?")
        f1 = QFormLayout(gb1)

        self.cb_uf = QComboBox()
        self.cb_uf.addItems(["MS", "SP"])
        self.cb_uf.currentTextChanged.connect(self._on_uf_changed)
        f1.addRow("Estado:", self.cb_uf)

        self.cb_mun = QComboBox()
        self.cb_mun.setEditable(True)
        self.cb_mun.currentTextChanged.connect(lambda _t: self._update_profile_card())
        f1.addRow("Município:", self.cb_mun)

        self.chk_urbana = QCheckBox("Focar só na mancha urbana (recomendado)")
        self.chk_urbana.setChecked(True)
        f1.addRow("", self.chk_urbana)

        self.cb_preset = QComboBox()
        self.cb_preset.addItems(BUSINESS_PRESETS)
        self.cb_preset.setCurrentIndex(4)  # Cafeteria / Padaria
        self.cb_preset.currentIndexChanged.connect(self._on_business_preset_changed)
        f1.addRow("Negócio:", self.cb_preset)

        lay.addWidget(gb1)

        # Card explicativo dinâmico
        card = QFrame()
        card.setObjectName("infoCard")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(8, 8, 8, 8)
        card_lay.setSpacing(4)
        self.lbl_card_title = QLabel("<b>Como este perfil analisa a cidade:</b>")
        self.lbl_card_body = QLabel("")
        self.lbl_card_body.setWordWrap(True)
        self.lbl_card_meta = QLabel("")
        self.lbl_card_meta.setWordWrap(True)
        self.lbl_card_meta.setStyleSheet("color:#0f766e; font-size:11px;")
        card_lay.addWidget(self.lbl_card_title)
        card_lay.addWidget(self.lbl_card_body)
        card_lay.addWidget(self.lbl_card_meta)
        lay.addWidget(card)

        self.btn_stage1 = QPushButton("1 · Mapear Melhores Áreas no QGIS")
        self.btn_stage1.setObjectName("btnPrimary")
        self.btn_stage1.clicked.connect(self._start_stage1)
        lay.addWidget(self.btn_stage1)

        # Barra de visualização rápida (alterna estilos nomeados da grade em 1 clique)
        gb_vis = QGroupBox("Ver no mapa (troca instantânea da grade)")
        g_vis = QGridLayout(gb_vis)
        self.btn_vis_score = QPushButton("Score")
        self.btn_vis_clusters = QPushButton("Clusters")
        self.btn_vis_white = QPushButton("Áreas Brancas")
        self.btn_vis_income = QPushButton("Renda IBGE")
        self.btn_vis_massa = QPushButton("Massa Renda (R$/mês)")
        for b, style_name in (
            (self.btn_vis_score, STYLE_SCORE),
            (self.btn_vis_clusters, STYLE_CLUSTERS),
            (self.btn_vis_white, STYLE_WHITESPACES),
            (self.btn_vis_income, STYLE_INCOME),
            (self.btn_vis_massa, STYLE_MASSA_RENDA),
        ):
            b.setEnabled(False)
            b.clicked.connect(lambda _chk=False, sn=style_name: self._switch_grade_style(sn))
        g_vis.addWidget(self.btn_vis_score, 0, 0)
        g_vis.addWidget(self.btn_vis_clusters, 0, 1)
        g_vis.addWidget(self.btn_vis_white, 1, 0)
        g_vis.addWidget(self.btn_vis_income, 1, 1)
        g_vis.addWidget(self.btn_vis_massa, 2, 0, 1, 2)
        self.btn_inspect_guided = QPushButton("Inspecionar Célula no Mapa (Relatório ao Vivo)")
        self.btn_inspect_guided.setCheckable(True)
        self.btn_inspect_guided.setEnabled(False)
        self.btn_inspect_guided.toggled.connect(self._toggle_inspect_tool)
        g_vis.addWidget(self.btn_inspect_guided, 3, 0, 1, 2)
        lay.addWidget(gb_vis)

        # Bloco 2: Marcar e testar pontos candidatos
        gb2 = QGroupBox("Passo 2 · Testar Pontos Candidatos")
        v2 = QVBoxLayout(gb2)
        lbl_hint = QLabel(
            "<small>Marque 2 ou mais esquinas/imóveis direto no mapa do QGIS "
            "(ou cole coordenadas <i>lat, lon</i> do Google Maps).</small>"
        )
        lbl_hint.setWordWrap(True)
        v2.addWidget(lbl_hint)

        row_pick = QHBoxLayout()
        self.btn_pick = QPushButton("Marcar Ponto no Mapa")
        self.btn_pick.setCheckable(True)
        self.btn_pick.toggled.connect(self._toggle_pick_tool)
        row_pick.addWidget(self.btn_pick)

        self.btn_clear_cands = QPushButton("Limpar")
        self.btn_clear_cands.setMaximumWidth(64)
        self.btn_clear_cands.clicked.connect(self._clear_candidates)
        row_pick.addWidget(self.btn_clear_cands)
        v2.addLayout(row_pick)

        row_coord = QHBoxLayout()
        self.txt_coord = QLineEdit()
        self.txt_coord.setPlaceholderText("Ex.: -21.1265, -56.4832")
        self.txt_coord.returnPressed.connect(self._add_candidate_from_text)
        row_coord.addWidget(self.txt_coord)
        btn_add_coord = QPushButton("+")
        btn_add_coord.setMaximumWidth(32)
        btn_add_coord.setToolTip("Adicionar candidato por coordenadas lat, lon (EPSG:4326)")
        btn_add_coord.clicked.connect(self._add_candidate_from_text)
        row_coord.addWidget(btn_add_coord)
        v2.addLayout(row_coord)

        self.lbl_cands = QLabel("Candidatos marcados: 0")
        v2.addWidget(self.lbl_cands)

        self.btn_stage2 = QPushButton("2 · Comparar Pontos e Gerar Dossiê")
        self.btn_stage2.setObjectName("btnPrimary")
        self.btn_stage2.setEnabled(False)
        self.btn_stage2.clicked.connect(self._start_stage2)
        v2.addWidget(self.btn_stage2)
        lay.addWidget(gb2)

        lbl_adv_tip = QLabel(
            "<small style='color:#64748b;'>Quer ajustar ABEP/FGV, faixa de renda, IPCA, AHP (CR), "
            "PCA, OLS, Huff β, MaxCap ou usar suas próprias lojas? Abra a aba <b>Avançado</b>.</small>"
        )
        lbl_adv_tip.setWordWrap(True)
        lay.addWidget(lbl_adv_tip)
        lay.addStretch(1)

        scroll.setWidget(page)
        return scroll

    def _build_tab_advanced(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(_NO_SCROLLBAR_X)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        # Grupo A: Socioeconomia, renda-alvo e projeção pós-2022
        gb_a = QGroupBox("A · Critério Socioeconômico & Projeção Pós-2022")
        fa = QFormLayout(gb_a)
        self.cb_criterion = QComboBox()
        self.cb_criterion.addItems(CRITERION_OPTIONS)
        fa.addRow("Critério único:", self.cb_criterion)

        self.sp_min_inc = QDoubleSpinBox()
        self.sp_min_inc.setRange(0.0, 100000.0)
        self.sp_min_inc.setSingleStep(250.0)
        self.sp_min_inc.setPrefix("R$ ")
        self.sp_min_inc.setValue(3500.0)
        fa.addRow("Renda mín. alvo:", self.sp_min_inc)

        self.sp_max_inc = QDoubleSpinBox()
        self.sp_max_inc.setRange(500.0, 200000.0)
        self.sp_max_inc.setSingleStep(500.0)
        self.sp_max_inc.setPrefix("R$ ")
        self.sp_max_inc.setValue(25000.0)
        fa.addRow("Renda máx. alvo:", self.sp_max_inc)

        self.cb_res = QComboBox()
        self.cb_res.addItems([opt[0] for opt in H3_RES_OPTIONS])
        self.cb_res.setCurrentIndex(1)
        fa.addRow("Resolução grade:", self.cb_res)

        self.sp_cresc_pop = QDoubleSpinBox()
        self.sp_cresc_pop.setRange(-10.0, 20.0)
        self.sp_cresc_pop.setSingleStep(0.2)
        self.sp_cresc_pop.setSuffix(" % a.a.")
        fa.addRow("Cresc. pop. anual:", self.sp_cresc_pop)

        self.sp_anos_2022 = QSpinBox()
        self.sp_anos_2022.setRange(0, 20)
        fa.addRow("Anos pós-2022:", self.sp_anos_2022)

        self.sp_ipca = QDoubleSpinBox()
        self.sp_ipca.setRange(0.5, 5.0)
        self.sp_ipca.setSingleStep(0.05)
        self.sp_ipca.setValue(1.0)
        fa.addRow("Fator IPCA renda:", self.sp_ipca)
        lay.addWidget(gb_a)

        # Grupo B: Pesos científicos, base demográfica e Áreas Brancas
        gb_b = QGroupBox("B · Pesos Científicos (AHP / PCA / OLS / Manual)")
        vb = QVBoxLayout(gb_b)
        self.chk_use_preset_weights = QCheckBox("Usar pesos do Perfil Pronto da aba Início Guiado")
        self.chk_use_preset_weights.setChecked(True)
        vb.addWidget(self.chk_use_preset_weights)

        fb = QFormLayout()
        self.cb_demog = QComboBox()
        self.cb_demog.addItems(DEMOG_BASES)
        fb.addRow("Base demog.:", self.cb_demog)

        self.cb_comp_mode = QComboBox()
        self.cb_comp_mode.addItems(COMP_POLARITY)
        fb.addRow("Concorrência:", self.cb_comp_mode)

        self.cb_weight_mode = QComboBox()
        self.cb_weight_mode.addItems(WEIGHT_MODES)
        self.cb_weight_mode.currentIndexChanged.connect(self._on_weight_mode_changed)
        fb.addRow("Método pesos:", self.cb_weight_mode)

        self.cb_norm_mode = QComboBox()
        self.cb_norm_mode.addItems(NORM_MODES)
        self.cb_norm_mode.setCurrentIndex(0)
        fb.addRow("Normalização:", self.cb_norm_mode)
        vb.addLayout(fb)

        # Sub-painel AHP
        self.ahp_box = QWidget()
        ahp_lay = QVBoxLayout(self.ahp_box)
        ahp_lay.setContentsMargins(0, 4, 0, 0)
        self.cb_ahp_preset = QComboBox()
        self.cb_ahp_preset.addItems([p[0] for p in AHP_PRESETS_4X4])
        self.cb_ahp_preset.currentIndexChanged.connect(self._on_ahp_preset_changed)
        ahp_lay.addWidget(self.cb_ahp_preset)

        self.txt_ahp_json = QTextEdit()
        self.txt_ahp_json.setMaximumHeight(68)
        ahp_lay.addWidget(self.txt_ahp_json)

        row_ahp = QHBoxLayout()
        btn_val_ahp = QPushButton("Validar AHP (CR < 0,10)")
        btn_val_ahp.clicked.connect(self._validate_ahp_json)
        row_ahp.addWidget(btn_val_ahp)
        ahp_lay.addLayout(row_ahp)

        self.lbl_ahp_status = QLabel("CR ainda não validado.")
        self.lbl_ahp_status.setWordWrap(True)
        self.lbl_ahp_status.setStyleSheet("font-size:11px; color:#334155;")
        ahp_lay.addWidget(self.lbl_ahp_status)
        vb.addWidget(self.ahp_box)

        # Sub-painel Manual
        self.manual_box = QWidget()
        mf = QFormLayout(self.manual_box)
        mf.setContentsMargins(0, 4, 0, 0)
        self.sp_w_demog = QDoubleSpinBox()
        self.sp_w_inc = QDoubleSpinBox()
        self.sp_w_pois = QDoubleSpinBox()
        self.sp_w_comp = QDoubleSpinBox()
        for sp, defv, lbl in (
            (self.sp_w_demog, 35.0, "Demografia (%):"),
            (self.sp_w_inc, 30.0, "Renda (%):"),
            (self.sp_w_pois, 20.0, "POIs (%):"),
            (self.sp_w_comp, 15.0, "Concorrência (%):"),
        ):
            sp.setRange(0.0, 100.0)
            sp.setValue(defv)
            sp.valueChanged.connect(self._refresh_manual_sum)
            mf.addRow(lbl, sp)
        self.lbl_manual_sum = QLabel("")
        self.lbl_manual_sum.setStyleSheet("font-size:11px; color:#0f766e;")
        mf.addRow("Normalizado:", self.lbl_manual_sum)
        vb.addWidget(self.manual_box)

        # Áreas Brancas
        fb_ws = QFormLayout()
        self.sp_ws_radius = QDoubleSpinBox()
        self.sp_ws_radius.setRange(100.0, 20000.0)
        self.sp_ws_radius.setSingleStep(100.0)
        self.sp_ws_radius.setSuffix(" m")
        self.sp_ws_radius.setValue(1500.0)
        fb_ws.addRow("Raio Áreas Brancas:", self.sp_ws_radius)

        self.sp_ws_min = QDoubleSpinBox()
        self.sp_ws_min.setRange(0.0, 100.0)
        self.sp_ws_min.setValue(65.0)
        fb_ws.addRow("Score mín. Branca:", self.sp_ws_min)

        self.cb_roads = QgsMapLayerComboBox()
        self.cb_roads.setFilters(QgsMapLayerProxyModel.LineLayer)
        self.cb_roads.setAllowEmptyLayer(True)
        self.cb_roads.setToolTip("Opcional: automático em SP via OSM Silver; em MS use camada própria de vias/centralidade.")
        fb_ws.addRow("Vias/Centralidade:", self.cb_roads)

        self.sp_w_access = QDoubleSpinBox()
        self.sp_w_access.setRange(0.0, 50.0)
        self.sp_w_access.setSingleStep(1.0)
        self.sp_w_access.setSuffix(" %")
        self.sp_w_access.setValue(10.0)
        fb_ws.addRow("Peso Acessib.:", self.sp_w_access)

        self.cb_restrictions = QgsMapLayerComboBox()
        self.cb_restrictions.setFilters(QgsMapLayerProxyModel.PolygonLayer)
        self.cb_restrictions.setAllowEmptyLayer(True)
        self.cb_restrictions.setToolTip("Opcional: soma-se às restrições Silver tema_04 de MS/SP.")
        fb_ws.addRow("Restrição extra:", self.cb_restrictions)
        vb.addLayout(fb_ws)
        lay.addWidget(gb_b)

        # Grupo C: Lojas, Concorrentes & Área de Influência (2A)
        gb_c = QGroupBox("C · Lojas, Concorrentes & Área de Influência (2A)")
        fc = QFormLayout(gb_c)

        self.cb_stores = QgsMapLayerComboBox()
        self.cb_stores.setFilters(QgsMapLayerProxyModel.PointLayer)
        self.cb_stores.setAllowEmptyLayer(True)
        fc.addRow("Lojas próprias:", self.cb_stores)

        self.cb_store_attr = QgsFieldComboBox()
        self.cb_store_attr.setAllowEmptyFieldName(True)
        self.cb_stores.layerChanged.connect(self.cb_store_attr.setLayer)
        fc.addRow("Campo m² / atrat.:", self.cb_store_attr)

        self.cb_store_rev = QgsFieldComboBox()
        self.cb_store_rev.setAllowEmptyFieldName(True)
        self.cb_stores.layerChanged.connect(self.cb_store_rev.setLayer)
        fc.addRow("Campo fat. (OLS):", self.cb_store_rev)

        self.sp_exclusivity_m = QDoubleSpinBox()
        self.sp_exclusivity_m.setRange(0.0, 10000.0)
        self.sp_exclusivity_m.setSingleStep(100.0)
        self.sp_exclusivity_m.setSuffix(" m")
        self.sp_exclusivity_m.setValue(0.0)
        self.sp_exclusivity_m.setToolTip("Raio contratual de exclusividade de franquia sobre lojas próprias (0 = desativado).")
        fc.addRow("Exclusiv. Franquia:", self.sp_exclusivity_m)

        self.cb_comps = QgsMapLayerComboBox()
        self.cb_comps.setFilters(QgsMapLayerProxyModel.PointLayer)
        self.cb_comps.setAllowEmptyLayer(True)
        fc.addRow("Concorrentes:", self.cb_comps)

        self.cb_comp_attr = QgsFieldComboBox()
        self.cb_comp_attr.setAllowEmptyFieldName(True)
        self.cb_comps.layerChanged.connect(self.cb_comp_attr.setLayer)
        fc.addRow("Campo atrat. conc.:", self.cb_comp_attr)

        self.cb_draw_mode = QComboBox()
        self.cb_draw_mode.addItems(TRADE_AREA_MODES)
        self.cb_draw_mode.setCurrentIndex(2)  # Isócrona na rede OSM
        self.cb_draw_mode.currentIndexChanged.connect(self._on_trade_mode_changed)
        fc.addRow("Modo 3 anéis:", self.cb_draw_mode)

        self.sp_reach = QDoubleSpinBox()
        self.sp_reach.setRange(1.0, 20000.0)
        self.sp_reach.setValue(10.0)
        fc.addRow("Alcance primário:", self.sp_reach)

        row_spd = QHBoxLayout()
        self.sp_speed = QDoubleSpinBox()
        self.sp_speed.setRange(1.0, 120.0)
        self.sp_speed.setValue(4.5)
        self.sp_speed.setSuffix(" km/h")
        row_spd.addWidget(self.sp_speed)
        fc.addRow("Velocidade:", row_spd)

        row_presets_del = QHBoxLayout()
        btn_onu = QPushButton("400m ONU")
        btn_onu.setToolTip("Padrão ONU-Hábitat de caminhabilidade (400 m a pé)")
        btn_onu.clicked.connect(self._apply_onu_400m_preset)
        btn_walk = QPushButton("A pé")
        btn_walk.clicked.connect(lambda: self.sp_speed.setValue(4.5))
        btn_bike = QPushButton("Bike")
        btn_bike.setToolTip("Delivery bicicleta (14 km/h)")
        btn_bike.clicked.connect(lambda: self.sp_speed.setValue(14.0))
        btn_car = QPushButton("Carro")
        btn_car.clicked.connect(lambda: self.sp_speed.setValue(25.0))
        btn_moto = QPushButton("Moto")
        btn_moto.setToolTip("Delivery moto (32 km/h)")
        btn_moto.clicked.connect(lambda: self.sp_speed.setValue(32.0))
        for bp in (btn_onu, btn_walk, btn_bike, btn_car, btn_moto):
            row_presets_del.addWidget(bp)
        fc.addRow("Presets:", row_presets_del)
        lay.addWidget(gb_c)

        # Grupo D: Huff, MaxCap & Relatório
        gb_d = QGroupBox("D · Modelo de Huff, MaxCap & Relatório (2B/2C)")
        fd = QFormLayout(gb_d)
        self.sp_cand_attr = QDoubleSpinBox()
        self.sp_cand_attr.setRange(1.0, 50000.0)
        self.sp_cand_attr.setValue(120.0)
        self.sp_cand_attr.setSuffix(" m²")
        fd.addRow("Atrativ. candidato:", self.sp_cand_attr)

        self.sp_beta = QDoubleSpinBox()
        self.sp_beta.setRange(0.5, 4.0)
        self.sp_beta.setSingleStep(0.1)
        self.sp_beta.setValue(2.0)
        fd.addRow("Huff β (fricção):", self.sp_beta)

        self.sp_maxcap = QDoubleSpinBox()
        self.sp_maxcap.setRange(100.0, 20000.0)
        self.sp_maxcap.setSingleStep(100.0)
        self.sp_maxcap.setSuffix(" m")
        self.sp_maxcap.setValue(1500.0)
        fd.addRow("Raio MaxCap:", self.sp_maxcap)

        self.sp_ticket = QDoubleSpinBox()
        self.sp_ticket.setRange(1.0, 50000.0)
        self.sp_ticket.setPrefix("R$ ")
        self.sp_ticket.setValue(45.0)
        fd.addRow("Ticket médio:", self.sp_ticket)

        self.txt_title = QLineEdit()
        self.txt_title.setPlaceholderText("Automático pelo município")
        fd.addRow("Título dossiê:", self.txt_title)

        self.txt_question = QLineEdit()
        self.txt_question.setPlaceholderText("Automática pelo perfil escolhido")
        fd.addRow("Pergunta:", self.txt_question)
        lay.addWidget(gb_d)

        self.btn_adv_run1 = QPushButton("Aplicar e Rodar Estágio 1 (Grade + Score)")
        self.btn_adv_run1.setObjectName("btnPrimary")
        self.btn_adv_run1.clicked.connect(self._start_stage1)
        lay.addWidget(self.btn_adv_run1)
        lay.addStretch(1)

        scroll.setWidget(page)
        return scroll

    def _build_tab_results(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        row_top = QHBoxLayout()
        self.btn_inspect_tab3 = QPushButton("Inspecionar Célula")
        self.btn_inspect_tab3.setCheckable(True)
        self.btn_inspect_tab3.setEnabled(False)
        self.btn_inspect_tab3.toggled.connect(self._toggle_inspect_tool)
        row_top.addWidget(self.btn_inspect_tab3)

        self.btn_overview = QPushButton("Resumo")
        self.btn_overview.setEnabled(False)
        self.btn_overview.clicked.connect(self._show_municipality_overview)
        row_top.addWidget(self.btn_overview)

        self.btn_poly_tool = QPushButton("Polígono Livre")
        self.btn_poly_tool.setCheckable(True)
        self.btn_poly_tool.setEnabled(False)
        self.btn_poly_tool.setToolTip("Clique esq. adiciona vértices no mapa; clique dir. fecha e calcula a área.")
        self.btn_poly_tool.toggled.connect(self._toggle_poly_tool)
        row_top.addWidget(self.btn_poly_tool)

        self.btn_open_html = QPushButton("HTML")
        self.btn_open_html.setToolTip("Abrir relatório executivo completo no navegador")
        self.btn_open_html.setEnabled(False)
        self.btn_open_html.clicked.connect(self._open_report)
        row_top.addWidget(self.btn_open_html)

        self.btn_open_dir = QPushButton("Pasta")
        self.btn_open_dir.setEnabled(False)
        self.btn_open_dir.clicked.connect(self._open_output_dir)
        row_top.addWidget(self.btn_open_dir)
        lay.addLayout(row_top)

        self.tbl_rank = QTableWidget(0, 5)
        self.tbl_rank.setHorizontalHeaderLabels(["#", "Ponto", "Score", "Ganho", "Canib.%"])
        self.tbl_rank.setSelectionBehavior(_SELECT_ROWS)
        self.tbl_rank.setSelectionMode(_SINGLE_SELECT)
        self.tbl_rank.setEditTriggers(_NO_EDIT)
        self.tbl_rank.setMaximumHeight(125)
        self.tbl_rank.setVisible(False)
        hdr = self.tbl_rank.horizontalHeader()
        hdr.setSectionResizeMode(0, _HEADER_RESIZE_CONTENTS)
        hdr.setSectionResizeMode(1, _HEADER_STRETCH)
        for col_i in (2, 3, 4):
            hdr.setSectionResizeMode(col_i, _HEADER_RESIZE_CONTENTS)
        self.tbl_rank.itemSelectionChanged.connect(self._on_rank_row_selected)
        lay.addWidget(self.tbl_rank)

        row_live = QHBoxLayout()
        self.btn_live_sv = QPushButton("Abrir Street View")
        self.btn_live_sv.setEnabled(False)
        self.btn_live_sv.clicked.connect(self._open_inspected_street_view)
        row_live.addWidget(self.btn_live_sv)

        self.btn_live_gm = QPushButton("Google Maps")
        self.btn_live_gm.setEnabled(False)
        self.btn_live_gm.clicked.connect(self._open_inspected_gmaps)
        row_live.addWidget(self.btn_live_gm)

        self.btn_live_promote = QPushButton("+ Avaliar Ponto")
        self.btn_live_promote.setEnabled(False)
        self.btn_live_promote.clicked.connect(self._promote_inspected_cell)
        row_live.addWidget(self.btn_live_promote)

        self.btn_export_field = QPushButton("Roteiro CSV/KML")
        self.btn_export_field.setToolTip("Exportar Roteiro de Campo (CSV + KML com links Street View/Maps)")
        self.btn_export_field.setEnabled(False)
        self.btn_export_field.clicked.connect(self._export_field_itinerary)
        row_live.addWidget(self.btn_export_field)
        lay.addLayout(row_live)

        row_surr = QHBoxLayout()
        row_surr.addWidget(QLabel("<small><b>Entorno rápido:</b></small>"))
        self.btn_surr_500 = QPushButton("500 m")
        self.btn_surr_1k = QPushButton("1 km")
        self.btn_surr_2k = QPushButton("2 km")
        for b_s, r_m in ((self.btn_surr_500, 500.0), (self.btn_surr_1k, 1000.0), (self.btn_surr_2k, 2000.0)):
            b_s.setEnabled(False)
            b_s.clicked.connect(lambda _chk=False, rm=r_m: self._apply_surroundings_radius(rm))
            row_surr.addWidget(b_s)
        row_surr.addStretch(1)
        lay.addLayout(row_surr)

        self.browser_report = QTextBrowser()
        self.browser_report.setOpenLinks(False)
        self.browser_report.setOpenExternalLinks(False)
        self.browser_report.anchorClicked.connect(self._on_inspector_link)
        self.browser_report.setHtml(
            "<html><body style='font-family:Segoe UI,Arial,sans-serif;color:#475569;font-size:11px;padding:10px;'>"
            "<b style='color:#166534;'>Relatório Ao Vivo (Inspetor Territorial)</b><br><br>"
            "1. Execute o <b>Passo 1</b> na aba <i>Início Guiado</i> para gerar a grade e ver o "
            "<b>Resumo do Município</b> + Top 3 microáreas aqui.<br><br>"
            "2. Clique em <b>Inspecionar Célula</b> e clique em qualquer hexágono do mapa para "
            "abrir decomposição do score, ABEP/FGV 2024, Benchmark IBGE, 4 Ps Geográficos e Street View.<br><br>"
            "3. Após marcar e comparar candidatos, clique em qualquer ponto do ranking para ver "
            "os 3 anéis de influência, Modelo de Huff e MaxCap."
            "</body></html>"
        )
        lay.addWidget(self.browser_report, 1)

        row_log = QHBoxLayout()
        self.btn_toggle_log = QPushButton("Mostrar Log Técnico")
        self.btn_toggle_log.setCheckable(True)
        self.btn_toggle_log.toggled.connect(self._on_toggle_log)
        row_log.addWidget(self.btn_toggle_log)
        row_log.addStretch(1)
        lay.addLayout(row_log)

        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumHeight(110)
        self.txt_log.setVisible(False)
        self.txt_log.setPlaceholderText("Acompanhamento técnico aparecerá aqui...")
        lay.addWidget(self.txt_log)
        return page

    # ---------- Interações e Sincronização ----------
    def _log(self, msg: str):
        self.txt_log.append(str(msg))

    def _set_busy(self, busy: bool):
        self.btn_stage1.setEnabled(not busy)
        self.btn_adv_run1.setEnabled(not busy)
        self.btn_stage2.setEnabled((not busy) and self._stage1_ctx is not None)

    def _on_uf_changed(self, uf: str):
        self._municipios_map.clear()
        self.cb_mun.clear()
        itens = self.connector.listar_municipios(uf)
        nomes = []
        for nome, cd in itens:
            self._municipios_map[nome] = cd
            nomes.append(nome)
        self.cb_mun.addItems(nomes)
        completer = QCompleter(nomes, self.cb_mun)
        completer.setCaseSensitivity(_CASE_INSENSITIVE)
        completer.setFilterMode(_MATCH_CONTAINS)
        completer.setCompletionMode(_POPUP_COMPLETION)
        self.cb_mun.setCompleter(completer)
        if uf == "MS" and "Bonito" in self._municipios_map:
            self.cb_mun.setCurrentText("Bonito")
        elif uf == "SP" and "Águas de São Pedro" in self._municipios_map:
            self.cb_mun.setCurrentText("Águas de São Pedro")
        self._update_profile_card()

    def _on_business_preset_changed(self, idx: int):
        info = BUSINESS_PROFILE_INFO.get(idx, BUSINESS_PROFILE_INFO[0])
        self.sp_min_inc.setValue(float(info["min_inc"]))
        self.sp_max_inc.setValue(float(info["max_inc"]))
        self.cb_res.setCurrentIndex(int(info["res_idx"]))
        self.cb_draw_mode.setCurrentIndex(int(info["draw_mode"]))
        self.sp_reach.setValue(float(info["reach_min"]))
        self.sp_beta.setValue(float(info["beta"]))
        self.sp_ticket.setValue(float(info["ticket"]))

        if idx in BUSINESS_PRESET_CONFIGS:
            demog_i, comp_i, weights, _ = BUSINESS_PRESET_CONFIGS[idx]
            self.cb_demog.setCurrentIndex(demog_i)
            self.cb_comp_mode.setCurrentIndex(comp_i)
            self.sp_w_demog.setValue(round(weights[0] * 100.0, 1))
            self.sp_w_inc.setValue(round(weights[1] * 100.0, 1))
            self.sp_w_pois.setValue(round(weights[2] * 100.0, 1))
            self.sp_w_comp.setValue(round(weights[3] * 100.0, 1))
            self.chk_use_preset_weights.setChecked(True)
        else:
            self.chk_use_preset_weights.setChecked(False)
        self._update_profile_card()

    def _update_profile_card(self):
        idx = self.cb_preset.currentIndex()
        info = BUSINESS_PROFILE_INFO.get(idx, BUSINESS_PROFILE_INFO[0])
        mun = self.cb_mun.currentText().strip() or "a cidade"
        res_lbl = H3_RES_OPTIONS[self.cb_res.currentIndex()][0].split("—")[0].strip()
        base_lbl = DEMOG_BASES[self.cb_demog.currentIndex()].split("(")[0].strip()
        self.lbl_card_body.setText(str(info["summary"]))
        self.lbl_card_meta.setText(
            f"Base: {base_lbl} · {res_lbl} · Faixa sugerida: {_fmt_brl(info['min_inc'])}–{_fmt_brl(info['max_inc'])}\n"
            f"Pergunta: {str(info['question']).format(mun=mun)}"
        )

    def _on_weight_mode_changed(self, idx: int):
        self.ahp_box.setVisible(idx == 0)
        self.manual_box.setVisible(idx == 3)

    def _on_ahp_preset_changed(self, idx: int):
        if 0 <= idx < len(AHP_PRESETS_4X4):
            self.txt_ahp_json.setPlainText(json.dumps(AHP_PRESETS_4X4[idx][1]))
            self._validate_ahp_json()

    def _validate_ahp_json(self):
        try:
            mat = json.loads(self.txt_ahp_json.toPlainText().strip())
            res = calculate_ahp_weights(mat)
            pcts = [round(w * 100.0, 1) for w in res["weights"]]
            status = "CONSISTENTE" if res["is_consistent"] else "INCONSISTENTE — revise!"
            cor = "#0f766e" if res["is_consistent"] else "#b91c1c"
            self.lbl_ahp_status.setStyleSheet(f"font-size:11px; color:{cor}; font-weight:600;")
            self.lbl_ahp_status.setText(
                f"CR={res['cr']:.4f} ({status}) · λmax={res['lambda_max']}\n"
                f"Pesos: Dem={pcts[0]}% | Renda={pcts[1]}% | POIs={pcts[2]}% | Conc={pcts[3]}%"
            )
        except Exception as exc:
            self.lbl_ahp_status.setStyleSheet("font-size:11px; color:#b91c1c;")
            self.lbl_ahp_status.setText(f"JSON AHP inválido: {exc}")

    def _refresh_manual_sum(self):
        vals = [self.sp_w_demog.value(), self.sp_w_inc.value(), self.sp_w_pois.value(), self.sp_w_comp.value()]
        s = sum(vals)
        if s <= 0:
            self.lbl_manual_sum.setText("25% / 25% / 25% / 25% (soma=0)")
            return
        pcts = [round(v / s * 100.0, 1) for v in vals]
        self.lbl_manual_sum.setText(f"{pcts[0]}% / {pcts[1]}% / {pcts[2]}% / {pcts[3]}%")

    def _on_trade_mode_changed(self, idx: int):
        if idx == 2:
            self.sp_reach.setSuffix(" min")
            if self.sp_reach.value() > 60:
                self.sp_reach.setValue(10.0)
        else:
            self.sp_reach.setSuffix(" m")
            if self.sp_reach.value() <= 60:
                self.sp_reach.setValue(800.0)

    def _switch_grade_style(self, style_name: str):
        if not self._grade_layer_id:
            return
        vl = QgsProject.instance().mapLayer(self._grade_layer_id)
        if vl is not None and switch_layer_style(vl, style_name):
            self._log(f"Estilo da grade alterado para: {style_name}")

    # ---------- Gestão de Candidatos ----------
    def _current_group_name(self) -> str:
        if self._stage1_ctx:
            return f"Geomarketing — {self._stage1_ctx['nome_municipio']} ({self._stage1_ctx['uf']})"
        return "Geomarketing — Estudo"

    def _get_or_create_candidates_layer(self) -> QgsVectorLayer:
        proj = QgsProject.instance()
        if self._cand_layer_id:
            existing = proj.mapLayer(self._cand_layer_id)
            if existing is not None:
                return existing

        epsg = int(self._stage1_ctx["epsg_utm"]) if self._stage1_ctx else 4674
        slug = str(self._stage1_ctx["slug"]) if self._stage1_ctx else "estudo"
        vl = QgsVectorLayer(f"Point?crs=EPSG:{epsg}", f"Candidatos_{slug}", "memory")
        pr = vl.dataProvider()
        pr.addAttributes([make_field("nome", T_STR)])
        vl.updateFields()
        apply_working_candidates_renderer(vl)

        root = proj.layerTreeRoot()
        grp = root.findGroup(self._current_group_name()) or root.insertGroup(0, self._current_group_name())
        proj.addMapLayer(vl, False)
        grp.insertLayer(0, vl)
        self._cand_layer_id = vl.id()
        return vl

    def _append_candidate_point(self, pt: QgsPointXY, src_crs: QgsCoordinateReferenceSystem):
        vl = self._get_or_create_candidates_layer()
        dst_crs = vl.crs()
        pt_dst = QgsPointXY(pt)
        if src_crs.isValid() and dst_crs.isValid() and src_crs != dst_crs:
            pt_dst = QgsCoordinateTransform(src_crs, dst_crs, QgsProject.instance().transformContext()).transform(pt_dst)

        self._cand_counter += 1
        nome = f"Candidato_{self._cand_counter}"
        feat = QgsFeature(vl.fields())
        feat.setGeometry(QgsGeometry.fromPointXY(pt_dst))
        feat.setAttributes([nome])
        vl.dataProvider().addFeatures([feat])
        vl.updateExtents()
        vl.triggerRepaint()
        self.lbl_cands.setText(f"Candidatos marcados: {vl.featureCount()}")
        self._log(f"  + {nome} adicionado.")

    def _toggle_pick_tool(self, checked: bool):
        if self._syncing_tools:
            return
        canvas = self.iface.mapCanvas()
        if checked:
            self._syncing_tools = True
            try:
                self.btn_inspect_guided.setChecked(False)
                self.btn_inspect_tab3.setChecked(False)
                self.btn_poly_tool.setChecked(False)
            finally:
                self._syncing_tools = False
            self._inspect_tool = None
            if self._poly_tool is not None:
                self._poly_tool.reset()
                self._poly_tool = None
            if self._prev_map_tool is None:
                cur_tool = canvas.mapTool()
                if cur_tool is not self._map_tool:
                    self._prev_map_tool = cur_tool
            self._get_or_create_candidates_layer()
            self._map_tool = QgsMapToolEmitPoint(canvas)
            self._map_tool.canvasClicked.connect(
                lambda pt, _btn: self._append_candidate_point(pt, canvas.mapSettings().destinationCrs())
            )
            canvas.setMapTool(self._map_tool)
            self._log("Clique no mapa do QGIS para marcar pontos candidatos.")
        else:
            if self._prev_map_tool is not None and not self.btn_inspect_tab3.isChecked() and not self.btn_poly_tool.isChecked():
                canvas.setMapTool(self._prev_map_tool)
                self._prev_map_tool = None
            self._map_tool = None

    def _toggle_inspect_tool(self, checked: bool):
        if self._syncing_tools:
            return
        if checked and not self._grade_layer_id:
            self._syncing_tools = True
            try:
                self.btn_inspect_guided.setChecked(False)
                self.btn_inspect_tab3.setChecked(False)
            finally:
                self._syncing_tools = False
            return

        self._syncing_tools = True
        try:
            self.btn_inspect_guided.setChecked(checked)
            self.btn_inspect_tab3.setChecked(checked)
            if checked:
                if self.btn_pick.isChecked():
                    self.btn_pick.setChecked(False)
                if self.btn_poly_tool.isChecked():
                    self.btn_poly_tool.setChecked(False)
        finally:
            self._syncing_tools = False

        canvas = self.iface.mapCanvas()
        if checked:
            self._map_tool = None
            if self._poly_tool is not None:
                self._poly_tool.reset()
                self._poly_tool = None
            if self._prev_map_tool is None:
                cur_tool = canvas.mapTool()
                if cur_tool is not self._inspect_tool:
                    self._prev_map_tool = cur_tool
            self._inspect_tool = QgsMapToolEmitPoint(canvas)
            self._inspect_tool.canvasClicked.connect(
                lambda pt, _btn: self._inspect_point_on_grade(pt, canvas.mapSettings().destinationCrs())
            )
            canvas.setMapTool(self._inspect_tool)
            self._log("Modo Inspetor ativo: clique em qualquer hexágono do mapa.")
        else:
            if self._prev_map_tool is not None and not self.btn_pick.isChecked() and not self.btn_poly_tool.isChecked():
                canvas.setMapTool(self._prev_map_tool)
                self._prev_map_tool = None
            self._inspect_tool = None

    def _toggle_poly_tool(self, checked: bool):
        if self._syncing_tools:
            return
        if checked and not self._grade_layer_id:
            self._syncing_tools = True
            try:
                self.btn_poly_tool.setChecked(False)
            finally:
                self._syncing_tools = False
            return

        canvas = self.iface.mapCanvas()
        if checked:
            self._syncing_tools = True
            try:
                if self.btn_pick.isChecked():
                    self.btn_pick.setChecked(False)
                self.btn_inspect_guided.setChecked(False)
                self.btn_inspect_tab3.setChecked(False)
            finally:
                self._syncing_tools = False
            self._map_tool = None
            self._inspect_tool = None
            if self._prev_map_tool is None:
                cur_tool = canvas.mapTool()
                if cur_tool is not self._poly_tool:
                    self._prev_map_tool = cur_tool
            self._poly_tool = _PolygonDrawMapTool(canvas)
            self._poly_tool.polygonFinished.connect(self._on_polygon_drawn)
            canvas.setMapTool(self._poly_tool)
            self._log("Polígono Livre ativo: clique esq. para vértices, clique dir. para calcular.")
        else:
            if self._poly_tool is not None:
                self._poly_tool.reset()
                self._poly_tool = None
            if self._prev_map_tool is not None and not self.btn_pick.isChecked() and not self.btn_inspect_tab3.isChecked():
                canvas.setMapTool(self._prev_map_tool)
                self._prev_map_tool = None

    def _on_polygon_drawn(self, geom: QgsGeometry, src_crs: QgsCoordinateReferenceSystem):
        if not self._grade_layer_id or not self._stage1_ctx:
            return
        vl = QgsProject.instance().mapLayer(self._grade_layer_id)
        if vl is None or not vl.isValid():
            return
        stats = aggregate_polygon_on_grade(
            grade_layer=vl,
            poly_geom=geom,
            poly_crs=src_crs,
            epsg_utm=int(self._stage1_ctx.get("epsg_utm") or 31981),
            transform_context=QgsProject.instance().transformContext(),
        )
        self._clear_inspected_coords()
        self.browser_report.setHtml(render_polygon_analysis_html(stats, self._stage1_ctx))
        self.tabs.setCurrentIndex(2)
        self._log(
            f"Polígono Livre analisado: {stats['area_ha']:.1f} ha | "
            f"{stats['pop_res']:.0f} hab | {stats['cells_count']} células."
        )

    def _on_toggle_log(self, checked: bool):
        self.txt_log.setVisible(checked)
        self.btn_toggle_log.setText("Ocultar Log Técnico" if checked else "Mostrar Log Técnico")

    def _extract_cell_dict(self, feat: QgsFeature, vl: QgsVectorLayer) -> dict:
        fnames = set(vl.fields().names())
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        pt_ll = QgsPointXY(0.0, 0.0)
        if feat.hasGeometry():
            g = QgsGeometry(feat.geometry()).centroid()
            if vl.crs().isValid() and vl.crs() != wgs84:
                g.transform(QgsCoordinateTransform(vl.crs(), wgs84, QgsProject.instance().transformContext()))
            pt_ll = g.asPoint()
        return {
            "h3_id": safe_str(feat["h3_id"], "") if "h3_id" in fnames else "",
            "score_h3": (safe_float(feat["score_h3"]) or 0.0) if "score_h3" in fnames else 0.0,
            "score_pctil": safe_float(feat["score_pctil"]) if "score_pctil" in fnames else None,
            "perfil_dom": safe_str(feat["perfil_dom"], "Misto") if "perfil_dom" in fnames else "Misto",
            "sc_demog": (safe_float(feat["sc_demog"]) or 0.0) if "sc_demog" in fnames else 0.0,
            "sc_renda": (safe_float(feat["sc_renda"]) or 0.0) if "sc_renda" in fnames else 0.0,
            "sc_pois": (safe_float(feat["sc_pois"]) or 0.0) if "sc_pois" in fnames else 0.0,
            "sc_comp": (safe_float(feat["sc_comp"]) or 0.0) if "sc_comp" in fnames else 0.0,
            "sc_acess": safe_float(feat["sc_acess"]) if "sc_acess" in fnames else None,
            "dist_via_m": safe_float(feat["dist_via_m"]) if "dist_via_m" in fnames else None,
            "ensino_cnt": safe_int(feat["ensino_cnt"], 0) if "ensino_cnt" in fnames else 0,
            "saude_cnt": safe_int(feat["saude_cnt"], 0) if "saude_cnt" in fnames else 0,
            "restricao_flag": safe_int(feat["restricao_flag"], 0) if "restricao_flag" in fnames else 0,
            "restricao_desc": safe_str(feat["restricao_desc"], "OK") if "restricao_desc" in fnames else "OK",
            "pop_res": (safe_float(feat["pop_res"]) or 0.0) if "pop_res" in fnames else 0.0,
            "pea_dia": (safe_float(feat["pea_dia"]) or 0.0) if "pea_dia" in fnames else 0.0,
            "dens_hab_ha": safe_float(feat["dens_hab_ha"]) if "dens_hab_ha" in fnames else None,
            "renda_media": safe_float(feat["renda_media"]) if "renda_media" in fnames else None,
            "renda_mediana": safe_float(feat["renda_mediana"]) if "renda_mediana" in fnames else None,
            "massa_renda_mes": safe_float(feat["massa_renda_mes"]) if "massa_renda_mes" in fnames else None,
            "razao_med_mediana": safe_float(feat["razao_med_mediana"]) if "razao_med_mediana" in fnames else None,
            "moradores_dom": safe_float(feat["moradores_dom"]) if "moradores_dom" in fnames else None,
            "dom_ocup": safe_float(feat["dom_ocup"]) if "dom_ocup" in fnames else None,
            "dom_temp": safe_float(feat["dom_temp"]) if "dom_temp" in fnames else None,
            "dom_vagos": safe_float(feat["dom_vagos"]) if "dom_vagos" in fnames else None,
            "pop_0_14": safe_float(feat["pop_0_14"]) if "pop_0_14" in fnames else None,
            "pop_15_59": safe_float(feat["pop_15_59"]) if "pop_15_59" in fnames else None,
            "pop_60_mais": safe_float(feat["pop_60_mais"]) if "pop_60_mais" in fnames else None,
            "ind_envelhec": safe_float(feat["ind_envelhec"]) if "ind_envelhec" in fnames else None,
            "pois_cnt": safe_int(feat["pois_cnt"], 0) if "pois_cnt" in fnames else 0,
            "conc_cnt": safe_int(feat["conc_cnt"], 0) if "conc_cnt" in fnames else 0,
            "classe_socio": safe_str(feat["classe_socio"], "SD") if "classe_socio" in fnames else "SD",
            "classe_abep": safe_str(feat["classe_abep"], "SD") if "classe_abep" in fnames else "SD",
            "classe_fgv": safe_str(feat["classe_fgv"], "SD") if "classe_fgv" in fnames else "SD",
            "aderencia_pct": (safe_float(feat["aderencia_pct"]) or 0.0) if "aderencia_pct" in fnames else 0.0,
            "alerta_armadilha1": safe_str(feat["alerta_armadilha1"], "OK") if "alerta_armadilha1" in fnames else "OK",
            "cluster_nome": safe_str(feat["cluster_nome"], "-") if "cluster_nome" in fnames else "-",
            "area_branca": safe_int(feat["area_branca"], 0) if "area_branca" in fnames else 0,
            "lat": round(pt_ll.y(), 6),
            "lng": round(pt_ll.x(), 6),
        }

    def _inspect_point_on_grade(self, pt: QgsPointXY, src_crs: QgsCoordinateReferenceSystem):
        if not self._grade_layer_id or not self._stage1_ctx:
            return
        vl = QgsProject.instance().mapLayer(self._grade_layer_id)
        if vl is None or not vl.isValid():
            return
        dst_crs = vl.crs()
        pt_dst = QgsPointXY(pt)
        if src_crs.isValid() and dst_crs.isValid() and src_crs != dst_crs:
            pt_dst = QgsCoordinateTransform(src_crs, dst_crs, QgsProject.instance().transformContext()).transform(pt_dst)

        tol = 0.002 if dst_crs.isGeographic() else 180.0
        rect = QgsRectangle(pt_dst.x() - tol, pt_dst.y() - tol, pt_dst.x() + tol, pt_dst.y() + tol)
        pt_geom = QgsGeometry.fromPointXY(pt_dst)
        chosen = None
        best_dist = float("inf")
        for ft in vl.getFeatures(QgsFeatureRequest().setFilterRect(rect)):
            if not ft.hasGeometry():
                continue
            g = ft.geometry()
            if g.intersects(pt_geom):
                chosen = ft
                break
            d = g.distance(pt_geom)
            if d < best_dist:
                best_dist = d
                chosen = ft

        if chosen is None:
            self._log("Nenhuma célula hexagonal encontrada neste clique.")
            return
        vl.selectByIds([chosen.id()])
        cell_data = self._extract_cell_dict(chosen, vl)
        self._inspected_payload = ("cell", cell_data)
        self._set_inspected_coords(cell_data["lat"], cell_data["lng"], cell_data["h3_id"], is_candidate=False)
        self.browser_report.setHtml(
            render_cell_inspector_html(
                cell_data=cell_data,
                stage1_ctx=self._stage1_ctx,
                comp_mode_idx=self.cb_comp_mode.currentIndex(),
                ticket_medio=self.sp_ticket.value(),
            )
        )
        self.tabs.setCurrentIndex(2)

    def _apply_onu_400m_preset(self):
        self.cb_draw_mode.setCurrentIndex(1)
        self.sp_reach.setValue(400.0)
        self.sp_speed.setValue(4.5)
        self._log("Preset ONU-Hábitat aplicado: Distância Viária 400 m (a pé 4,5 km/h).")

    def _set_inspected_coords(self, lat: float, lng: float, h3_id: str = "", is_candidate: bool = False):
        self._inspected_coords = (float(lat), float(lng), str(h3_id), bool(is_candidate))
        self.btn_live_sv.setEnabled(True)
        self.btn_live_gm.setEnabled(True)
        self.btn_live_promote.setEnabled(not is_candidate)
        for b_s in (self.btn_surr_500, self.btn_surr_1k, self.btn_surr_2k):
            b_s.setEnabled(self._grade_layer_id is not None)

    def _clear_inspected_coords(self):
        self._inspected_coords = None
        self._inspected_payload = None
        self.btn_live_sv.setEnabled(False)
        self.btn_live_gm.setEnabled(False)
        self.btn_live_promote.setEnabled(False)
        for b_s in (self.btn_surr_500, self.btn_surr_1k, self.btn_surr_2k):
            b_s.setEnabled(False)

    def _compute_surroundings(self, lat: float, lng: float, radius_m: float) -> Optional[dict]:
        """Soma instantaneamente indicadores da grade em CRS métrico SIRGAS 2000 UTM."""
        if not self._grade_layer_id or not self._stage1_ctx:
            return None
        vl = QgsProject.instance().mapLayer(self._grade_layer_id)
        if vl is None or not vl.isValid():
            return None
        epsg_utm = int(self._stage1_ctx.get("epsg_utm") or 31981)
        utm_crs = QgsCoordinateReferenceSystem(f"EPSG:{epsg_utm}")
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        tctx = QgsProject.instance().transformContext()
        center_utm = QgsCoordinateTransform(wgs84, utm_crs, tctx).transform(QgsPointXY(lng, lat))
        vl_crs = vl.crs()
        to_utm = QgsCoordinateTransform(vl_crs, utm_crs, tctx) if vl_crs != utm_crs else None
        bbox_utm = QgsRectangle(
            center_utm.x() - radius_m,
            center_utm.y() - radius_m,
            center_utm.x() + radius_m,
            center_utm.y() + radius_m,
        )
        bbox_vl = (
            QgsCoordinateTransform(utm_crs, vl_crs, tctx).transformBoundingBox(bbox_utm)
            if vl_crs != utm_crs
            else bbox_utm
        )
        fnames = set(vl.fields().names())
        pop_sum = 0.0
        pea_sum = 0.0
        pois_sum = 0
        conc_sum = 0
        massa_sum = 0.0
        area_ha_sum = 0.0
        cells_tot = 0
        cells_inc = 0
        for ft in vl.getFeatures(QgsFeatureRequest().setFilterRect(bbox_vl)):
            if not ft.hasGeometry():
                continue
            g = QgsGeometry(ft.geometry())
            if to_utm is not None:
                g.transform(to_utm)
            c_pt = g.centroid().asPoint()
            dx = c_pt.x() - center_utm.x()
            dy = c_pt.y() - center_utm.y()
            if (dx * dx + dy * dy) > (radius_m * radius_m):
                continue
            cells_tot += 1
            area_ha_sum += max(g.area() / 10000.0, 0.0)
            pop_sum += (safe_float(ft["pop_res"]) or 0.0) if "pop_res" in fnames else 0.0
            pea_sum += (safe_float(ft["pea_dia"]) or 0.0) if "pea_dia" in fnames else 0.0
            pois_sum += safe_int(ft["pois_cnt"], 0) if "pois_cnt" in fnames else 0
            conc_sum += safe_int(ft["conc_cnt"], 0) if "conc_cnt" in fnames else 0
            mv = safe_float(ft["massa_renda_mes"]) if "massa_renda_mes" in fnames else None
            if mv is not None and mv > 0:
                massa_sum += mv
                cells_inc += 1
        return {
            "radius_m": float(radius_m),
            "pop_res": round(pop_sum, 1),
            "pea_dia": round(pea_sum, 1),
            "dens_hab_ha": round(pop_sum / max(area_ha_sum, 1e-6), 1),
            "massa_renda_mes": round(massa_sum, 2) if cells_inc > 0 else None,
            "pois_cnt": pois_sum,
            "conc_cnt": conc_sum,
            "cells_count": cells_tot,
            "cells_with_income": cells_inc,
        }

    def _apply_surroundings_radius(self, radius_m: float):
        if self._inspected_coords is None or self._inspected_payload is None or not self._stage1_ctx:
            return
        lat, lng, _, _ = self._inspected_coords
        surr = self._compute_surroundings(lat, lng, radius_m)
        kind, payload = self._inspected_payload
        if kind == "cand":
            html_doc = render_candidate_inspector_html(
                cand=payload,
                stage1_ctx=self._stage1_ctx,
                comp_mode_idx=self.cb_comp_mode.currentIndex(),
                ticket_medio=self.sp_ticket.value(),
                surroundings=surr,
            )
        else:
            html_doc = render_cell_inspector_html(
                cell_data=payload,
                stage1_ctx=self._stage1_ctx,
                comp_mode_idx=self.cb_comp_mode.currentIndex(),
                ticket_medio=self.sp_ticket.value(),
                surroundings=surr,
            )
        self.browser_report.setHtml(html_doc)
        self._log(f"Entorno rápido calculado ({int(radius_m)} m): {surr['cells_count']} células.")

    def _export_field_itinerary(self):
        if not self._stage1_ctx:
            return
        rows = self._ranking_rows or self._stage1_ctx.get("top_cells") or []
        if not rows:
            QMessageBox.information(self, "Sem pontos", "Execute o Passo 1 ou Passo 2 antes de exportar o roteiro.")
            return
        try:
            paths = export_field_itinerary(
                rows=rows,
                dir_saida=str(self._stage1_ctx["dir_saida"]),
                slug=str(self._stage1_ctx["slug"]),
                nome_municipio=str(self._stage1_ctx["nome_municipio"]),
                uf=str(self._stage1_ctx["uf"]),
            )
            self._log(f"✔ Roteiro exportado: {paths['csv_path']} | {paths['kml_path']}")
            QMessageBox.information(
                self,
                "Roteiro de Campo exportado",
                f"Arquivos gerados:\n• {Path(paths['csv_path']).name}\n• {Path(paths['kml_path']).name}",
            )
        except Exception as exc:
            self._log(f"✖ Erro ao exportar roteiro: {exc}")
            QMessageBox.warning(self, "Falha na exportação", str(exc))

    def _open_external_url(self, url: str, label: str):
        self._log(f"Abrindo {label}: {url}")
        ok = QDesktopServices.openUrl(QUrl(url))
        if not ok:
            try:
                webbrowser.open(url)
            except Exception as exc:
                self._log(f"⚠ Não foi possível abrir {label}: {exc}")

    def _open_inspected_street_view(self):
        if self._inspected_coords is None:
            return
        lat, lng, _, _ = self._inspected_coords
        self._open_external_url(build_street_view_url(lat, lng), "Google Street View")

    def _open_inspected_gmaps(self):
        if self._inspected_coords is None:
            return
        lat, lng, _, _ = self._inspected_coords
        self._open_external_url(build_google_maps_url(lat, lng), "Google Maps")

    def _promote_inspected_cell(self):
        if self._inspected_coords is None:
            return
        lat, lng, _, is_cand = self._inspected_coords
        if is_cand:
            return
        self._append_candidate_point(QgsPointXY(lng, lat), QgsCoordinateReferenceSystem("EPSG:4326"))
        self.btn_stage2.setEnabled(self._stage1_ctx is not None)
        self._log("Célula promovida a ponto candidato (pronto para comparar no Passo 2).")

    def _show_municipality_overview(self):
        if self._stage1_ctx:
            self.tbl_rank.clearSelection()
            self._clear_inspected_coords()
            self.browser_report.setHtml(render_municipality_overview_html(self._stage1_ctx))
            self.tabs.setCurrentIndex(2)

    def _show_candidate_report(self, row: dict):
        if not self._stage1_ctx:
            return
        self._inspected_payload = ("cand", row)
        self._set_inspected_coords(
            float(row.get("lat") or 0.0),
            float(row.get("lng") or 0.0),
            str(row.get("h3_id") or ""),
            is_candidate=True,
        )
        self.browser_report.setHtml(
            render_candidate_inspector_html(
                cand=row,
                stage1_ctx=self._stage1_ctx,
                comp_mode_idx=self.cb_comp_mode.currentIndex(),
                ticket_medio=self.sp_ticket.value(),
            )
        )

    def _zoom_to_cell_id(self, h3_id: str):
        if not self._grade_layer_id or not h3_id or not self._stage1_ctx:
            return
        vl = QgsProject.instance().mapLayer(self._grade_layer_id)
        if vl is None or not vl.isValid():
            return
        found = None
        for ft in vl.getFeatures():
            if safe_str(ft["h3_id"], "") == h3_id:
                found = ft
                break
        if found is None:
            self._log(f"Célula {h3_id} não localizada na grade.")
            return
        vl.selectByIds([found.id()])
        canvas = self.iface.mapCanvas()
        bbox = found.geometry().boundingBox()
        dst_crs = canvas.mapSettings().destinationCrs()
        if vl.crs().isValid() and dst_crs.isValid() and vl.crs() != dst_crs:
            bbox = QgsCoordinateTransform(vl.crs(), dst_crs, QgsProject.instance().transformContext()).transformBoundingBox(bbox)
        bbox.scale(2.5)
        canvas.setExtent(bbox)
        canvas.refresh()
        cell_data = self._extract_cell_dict(found, vl)
        self._inspected_payload = ("cell", cell_data)
        self._set_inspected_coords(cell_data["lat"], cell_data["lng"], cell_data["h3_id"], is_candidate=False)
        self.browser_report.setHtml(
            render_cell_inspector_html(
                cell_data=cell_data,
                stage1_ctx=self._stage1_ctx,
                comp_mode_idx=self.cb_comp_mode.currentIndex(),
                ticket_medio=self.sp_ticket.value(),
            )
        )

    def _on_inspector_link(self, qurl: QUrl):
        if qurl.scheme() != "action":
            self._open_external_url(qurl.toString(), "link externo")
            return
        action = qurl.host()
        raw_query = _html.unescape(qurl.query())
        qs = parse_qs(raw_query)

        if action in ("streetview", "gmaps"):
            try:
                lat = float(qs["lat"][0])
                lng = float(qs["lng"][0])
            except (KeyError, IndexError, ValueError):
                self._log(f"⚠ Coordenadas ausentes no link {action}: {raw_query}")
                return
            if action == "streetview":
                self._open_external_url(build_street_view_url(lat, lng), "Google Street View")
            else:
                self._open_external_url(build_google_maps_url(lat, lng), "Google Maps")
        elif action == "promote":
            try:
                lat = float(qs["lat"][0])
                lng = float(qs["lng"][0])
            except (KeyError, IndexError, ValueError):
                self._log(f"⚠ Coordenadas ausentes ao promover célula: {raw_query}")
                return
            self._append_candidate_point(QgsPointXY(lng, lat), QgsCoordinateReferenceSystem("EPSG:4326"))
            self.btn_stage2.setEnabled(self._stage1_ctx is not None)
            self._log("Célula promovida a ponto candidato (pronto para comparar no Passo 2).")
        elif action == "zoom_cell":
            hid = qs.get("id", [""])[0]
            self._zoom_to_cell_id(hid)
        elif action == "show_huff":
            if self._huff_layer_id:
                node = QgsProject.instance().layerTreeRoot().findLayer(self._huff_layer_id)
                if node is not None:
                    node.setItemVisibilityChecked(True)
                    vl = node.layer()
                    if vl is not None:
                        vl.triggerRepaint()
                    self._log("Superfície de Probabilidade Huff (#1) destacada no mapa.")

    def _add_candidate_from_text(self):
        raw = self.txt_coord.text().strip()
        if not raw or "," not in raw:
            QMessageBox.information(self, "Formato esperado", "Informe latitude, longitude (ex.: -21.1265, -56.4832).")
            return
        try:
            lat_s, lng_s = [p.strip() for p in raw.split(",", 1)]
            lat, lng = float(lat_s), float(lng_s)
        except ValueError:
            QMessageBox.warning(self, "Coordenadas inválidas", "Use números com ponto decimal separados por vírgula.")
            return
        self._append_candidate_point(QgsPointXY(lng, lat), QgsCoordinateReferenceSystem("EPSG:4326"))
        self.txt_coord.clear()

    def _clear_candidates(self):
        if not self._cand_layer_id:
            return
        vl = QgsProject.instance().mapLayer(self._cand_layer_id)
        if vl is not None:
            ids = [f.id() for f in vl.getFeatures()]
            if ids:
                vl.dataProvider().deleteFeatures(ids)
                vl.updateExtents()
                vl.triggerRepaint()
        self._cand_counter = 0
        self.lbl_cands.setText("Candidatos marcados: 0")
        self._log("Candidatos limpos.")

    # ---------- Execução Estágios 1 e 2 ----------
    def _start_stage1(self):
        uf = self.cb_uf.currentText().strip().upper()
        mun = self.cb_mun.currentText().strip()
        cd_ibge = self._municipios_map.get(mun)
        if not cd_ibge:
            QMessageBox.warning(self, "Município inválido", f"Selecione um município válido de {uf}.")
            return

        tmp_dir = Path(self.connector.dir_dados) / uf / "dados_processados" / "geomarketing" / "_tmp_inputs"
        stores_path = _snapshot_layer_to_gpkg(self.cb_stores.currentLayer(), tmp_dir / "lojas_snapshot.gpkg")
        comp_path = _snapshot_layer_to_gpkg(self.cb_comps.currentLayer(), tmp_dir / "conc_snapshot.gpkg")
        roads_path = _snapshot_layer_to_gpkg(self.cb_roads.currentLayer(), tmp_dir / "vias_snapshot.gpkg")
        restr_path = _snapshot_layer_to_gpkg(self.cb_restrictions.currentLayer(), tmp_dir / "restr_snapshot.gpkg")

        preset_idx = self.cb_preset.currentIndex() if self.chk_use_preset_weights.isChecked() else 0

        self.txt_log.clear()
        self._set_busy(True)
        kwargs = {
            "uf": uf,
            "nome_municipio": mun,
            "codigo_ibge": cd_ibge,
            "preset_idx": preset_idx,
            "res_idx": self.cb_res.currentIndex(),
            "apenas_urbana": self.chk_urbana.isChecked(),
            "stores_source": stores_path,
            "comp_source": comp_path,
            "criterion_idx": self.cb_criterion.currentIndex(),
            "target_min_income": self.sp_min_inc.value(),
            "target_max_income": self.sp_max_inc.value(),
            "taxa_cresc_pop": self.sp_cresc_pop.value(),
            "anos_pos_2022": self.sp_anos_2022.value(),
            "fator_ipca": self.sp_ipca.value(),
            "demog_idx": self.cb_demog.currentIndex(),
            "weight_idx": self.cb_weight_mode.currentIndex(),
            "norm_idx": self.cb_norm_mode.currentIndex(),
            "comp_idx": self.cb_comp_mode.currentIndex(),
            "ahp_matrix_json": self.txt_ahp_json.toPlainText().strip(),
            "manual_weights": (
                self.sp_w_demog.value(),
                self.sp_w_inc.value(),
                self.sp_w_pois.value(),
                self.sp_w_comp.value(),
            ),
            "w_access": self.sp_w_access.value(),
            "roads_source": roads_path,
            "restrictions_source": restr_path,
            "field_store_revenue": self.cb_store_rev.currentField() if stores_path else "",
            "ws_radius_m": self.sp_ws_radius.value(),
            "ws_min_score": self.sp_ws_min.value(),
        }
        self._worker = _Stage1Worker(kwargs)
        self._worker.log.connect(self._log)
        self._worker.finished_ok.connect(self._on_stage1_done)
        self._worker.failed.connect(self._on_worker_error)
        self._worker.start()

    def _on_stage1_done(self, res: dict):
        self._stage1_ctx = res
        self._last_dir_saida = res.get("dir_saida")
        self._cand_layer_id = None
        self._huff_layer_id = None
        self._ranking_rows = []
        self._cand_counter = 0
        self.lbl_cands.setText("Candidatos marcados: 0")
        self.tbl_rank.setRowCount(0)
        self.tbl_rank.setVisible(False)
        self._clear_inspected_coords()
        self.btn_open_dir.setEnabled(bool(self._last_dir_saida))
        self.btn_overview.setEnabled(True)
        self.btn_inspect_guided.setEnabled(True)
        self.btn_inspect_tab3.setEnabled(True)
        self.btn_poly_tool.setEnabled(True)
        self.btn_export_field.setEnabled(bool(res.get("top_cells")))

        loaded = load_results_into_project(
            QgsProject.instance(),
            self._current_group_name(),
            {"score_1b_path": res["score_1b_path"]},
        )
        if "score" in loaded:
            self._grade_layer_id = loaded["score"].id()
            self.iface.mapCanvas().setExtent(loaded["score"].extent())
            self.iface.mapCanvas().refresh()
            for b in (self.btn_vis_score, self.btn_vis_clusters, self.btn_vis_white, self.btn_vis_income, self.btn_vis_massa):
                b.setEnabled(True)

        self.browser_report.setHtml(render_municipality_overview_html(res))
        self._log(f"✔ Estágio 1 concluído ({res['cells_count']} células em {res['zona_utm']}).")
        self._set_busy(False)
        self._worker = None

    def _start_stage2(self):
        if self._stage1_ctx is None:
            return
        cand_vl = QgsProject.instance().mapLayer(self._cand_layer_id) if self._cand_layer_id else None
        if cand_vl is None or cand_vl.featureCount() == 0:
            QMessageBox.information(
                self,
                "Sem candidatos",
                "Clique em 'Marcar Ponto no Mapa' (ou cole lat, lon) para adicionar ao menos 1 ponto.",
            )
            return

        if self.btn_pick.isChecked():
            self.btn_pick.setChecked(False)

        dir_saida = Path(self._stage1_ctx["dir_saida"])
        cand_path = _snapshot_layer_to_gpkg(cand_vl, dir_saida / "_candidatos_trabalho.gpkg")
        stores_path = _snapshot_layer_to_gpkg(self.cb_stores.currentLayer(), dir_saida / "_lojas_trabalho.gpkg")
        comp_path = _snapshot_layer_to_gpkg(self.cb_comps.currentLayer(), dir_saida / "_conc_trabalho.gpkg")

        self._set_busy(True)
        kwargs = {
            "stage1_ctx": self._stage1_ctx,
            "candidates_source": cand_path,
            "stores_source": stores_path,
            "comp_source": comp_path,
            "draw_mode": self.cb_draw_mode.currentIndex(),
            "primary_val": self.sp_reach.value(),
            "speed_kmh": self.sp_speed.value(),
            "candidate_attr": self.sp_cand_attr.value(),
            "field_own_attr": self.cb_store_attr.currentField() if stores_path else "",
            "field_comp_attr": self.cb_comp_attr.currentField() if comp_path else "",
            "huff_beta": self.sp_beta.value(),
            "maxcap_radius_m": self.sp_maxcap.value(),
            "exclusivity_radius_m": self.sp_exclusivity_m.value(),
            "ticket_medio": self.sp_ticket.value(),
            "study_title": self.txt_title.text().strip(),
            "business_question": self.txt_question.text().strip(),
            "preset_label": self.cb_preset.currentText().split("(")[0].strip(),
            "demographic_base_label": DEMOG_BASES[self.cb_demog.currentIndex()].split("(")[0].strip(),
        }
        self._worker = _Stage2Worker(kwargs)
        self._worker.log.connect(self._log)
        self._worker.finished_ok.connect(self._on_stage2_done)
        self._worker.failed.connect(self._on_worker_error)
        self._worker.start()

    def _on_stage2_done(self, res: dict):
        self._last_report_path = res.get("report_html_path")
        self._ranking_rows = res.get("ranking_rows") or []
        self.btn_open_html.setEnabled(bool(self._last_report_path))

        loaded = load_results_into_project(
            QgsProject.instance(),
            self._current_group_name(),
            res,
        )
        if "ranking" in loaded:
            self._ranking_layer_id = loaded["ranking"].id()
        if "huff" in loaded:
            self._huff_layer_id = loaded["huff"].id()

        self._populate_results_table(self._ranking_rows)
        self.tbl_rank.setVisible(bool(self._ranking_rows))
        if self._ranking_rows:
            self.tbl_rank.selectRow(0)

        self._log(f"✔ Estágio 2 concluído ({res['trade_area_mode']} | demanda: {res['field_demand']}).")
        self.tabs.setCurrentIndex(2)  # Vai direto para a aba Relatório
        self._set_busy(False)
        self._worker = None

    def _populate_results_table(self, rows: List[dict]):
        self.tbl_rank.setRowCount(len(rows))
        for i, r in enumerate(rows):
            self.tbl_rank.setItem(i, 0, QTableWidgetItem(f"#{r['rank']}"))
            self.tbl_rank.setItem(i, 1, QTableWidgetItem(str(r["nome"])))
            self.tbl_rank.setItem(i, 2, QTableWidgetItem(f"{r['score_h3']:.1f}"))
            self.tbl_rank.setItem(i, 3, QTableWidgetItem(f"{r['ganho_liquido']:.0f}"))
            self.tbl_rank.setItem(i, 4, QTableWidgetItem(f"{r['canibalizacao_pct']:.1f}%"))

    def _selected_rank_row(self) -> Optional[dict]:
        sel = self.tbl_rank.currentRow()
        if 0 <= sel < len(self._ranking_rows):
            return self._ranking_rows[sel]
        return None

    def _on_rank_row_selected(self):
        row = self._selected_rank_row()
        if row is None:
            return
        self._show_candidate_report(row)
        # Dá zoom suave no candidato selecionado no canvas do QGIS
        canvas = self.iface.mapCanvas()
        dst_crs = canvas.mapSettings().destinationCrs()
        wgs = QgsCoordinateReferenceSystem("EPSG:4326")
        pt = QgsPointXY(float(row["lng"]), float(row["lat"]))
        if dst_crs.isValid() and dst_crs != wgs:
            pt = QgsCoordinateTransform(wgs, dst_crs, QgsProject.instance().transformContext()).transform(pt)
        half = 0.004 if dst_crs.isGeographic() else 450.0
        canvas.setExtent(QgsRectangle(pt.x() - half, pt.y() - half, pt.x() + half, pt.y() + half))
        canvas.refresh()

    def _on_worker_error(self, err_msg: str):
        self._log(f"✖ Erro: {err_msg}")
        self.btn_toggle_log.setChecked(True)
        QMessageBox.critical(self, "Erro no processamento", err_msg)
        self._set_busy(False)
        self._worker = None

    def _open_report(self):
        if self._last_report_path and Path(self._last_report_path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_report_path)))

    def _open_output_dir(self):
        if self._last_dir_saida and Path(self._last_dir_saida).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_dir_saida)))

    def cleanup(self):
        if self.btn_pick.isChecked():
            self.btn_pick.setChecked(False)
        if self.btn_inspect_guided.isChecked() or self.btn_inspect_tab3.isChecked():
            self.btn_inspect_tab3.setChecked(False)
        if self.btn_poly_tool.isChecked():
            self.btn_poly_tool.setChecked(False)
        if self._poly_tool is not None:
            self._poly_tool.reset()
            self._poly_tool = None
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(1500)

# -*- coding: utf-8 -*-
"""
Território H3 — Plugin principal QGIS-Nativo para QGIS 3.28+ / 4.x (Qt5/Qt6).
Registra o Provedor de Processamento, o DockWidget lateral de 3 passos e a Toolbar.
"""

import importlib
import os
import sys
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction
from qgis.core import QgsApplication
import processing

_RELOAD_ORDER = (
    "core.qgis_compat",
    "core.math_models",
    "core.report_builder",
    "core.inspector_html",
    "core.styles_qml",
    "infrastructure.geopeter_connector",
    "processing.alg_01_grade_geodemanda",
    "processing.alg_02_pesos_score",
    "processing.alg_03_areas_influencia",
    "processing.alg_04_huff_maxcap",
    "processing.alg_05_relatorio_executivo",
    "processing.provider",
    "core.study_runner",
    "ui.dock_geomarketing",
)


def _reload_plugin_submodules():
    """Recarrega submódulos já em sys.modules em ordem de dependência (hot-reload seguro)."""
    pkg = __package__
    if not pkg:
        return
    for rel in _RELOAD_ORDER:
        full_name = f"{pkg}.{rel}"
        mod = sys.modules.get(full_name)
        if mod is not None:
            importlib.reload(mod)


_RIGHT_DOCK = getattr(
    getattr(Qt, "DockWidgetArea", Qt),
    "RightDockWidgetArea",
    Qt.RightDockWidgetArea,
)


class TerritorioH3Plugin:
    """Classe gerenciadora do ciclo de vida do plugin no QGIS."""

    MENU_NAME = "&Território H3 — Geomarketing"

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.provider = None
        self.actions = []
        self.toolbar = None
        self.dock = None

    def initProcessing(self):
        """Registra o provedor de algoritmos na Caixa de Processamento."""
        _reload_plugin_submodules()
        from .processing.provider import TerritorioH3Provider

        self.provider = TerritorioH3Provider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def _open_dock(self):
        """Abre/foca o DockWidget QGIS-nativo de 3 passos (com suporte a hot-reload completo)."""
        if self.dock is None:
            _reload_plugin_submodules()
            from .ui import dock_geomarketing

            self.dock = dock_geomarketing.TerritorioH3DockWidget(self.iface, self.iface.mainWindow())
            self.iface.addDockWidget(_RIGHT_DOCK, self.dock)
        self.dock.show()
        self.dock.raise_()

    def initGui(self):
        """Registra toolbar, painel lateral QGIS-nativo e atalhos dos 5 algoritmos."""
        self.initProcessing()
        icon_path = os.path.join(self.plugin_dir, "icon.svg")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

        self.toolbar = self.iface.addToolBar("Território H3 — Geomarketing")
        self.toolbar.setObjectName("TerritorioH3Toolbar")
        self.toolbar.setVisible(True)

        act_dock = QAction(icon, "Painel Guiado (QGIS-Nativo · 3 Passos)", self.iface.mainWindow())
        act_dock.setToolTip("Abrir painel lateral leve de Geomarketing (MS & SP)")
        act_dock.triggered.connect(self._open_dock)
        self.iface.addPluginToMenu(self.MENU_NAME, act_dock)
        self.toolbar.addAction(act_dock)
        self.actions.append(act_dock)

        shortcuts = [
            ("1A · Grade H3 / Hexagonal (Geodemanda & Geocompetição)", "territorio_h3:grade_geodemanda"),
            ("1B · Score Multicritério (AHP / PCA / OLS) & K-Means", "territorio_h3:pesos_score"),
            ("2A · Áreas de Influência (3 Anéis / Rede OSM) & Sobreposição", "territorio_h3:areas_influencia"),
            ("2B · Modelo de Huff, MaxCap & Similaridade", "territorio_h3:huff_maxcap"),
            ("2C · Relatório Executivo HTML + Street View", "territorio_h3:relatorio_executivo"),
        ]

        for label, alg_id in shortcuts:
            action = QAction(icon, label, self.iface.mainWindow())
            action.triggered.connect(lambda _checked=False, aid=alg_id: processing.execAlgorithmDialog(aid, {}))
            self.iface.addPluginToMenu(self.MENU_NAME, action)
            self.actions.append(action)

    def unload(self):
        """Remove menus, toolbar, DockWidget e Provedor de Processamento."""
        if self.dock is not None:
            self.dock.cleanup()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None

        for action in self.actions:
            self.iface.removePluginMenu(self.MENU_NAME, action)
        self.actions.clear()

        if self.toolbar is not None:
            self.toolbar.deleteLater()
            self.toolbar = None

        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

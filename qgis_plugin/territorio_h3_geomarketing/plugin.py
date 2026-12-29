# -*- coding: utf-8 -*-
"""
Território H3 — Plugin principal para QGIS 3.28+ / 4.x (Qt5/Qt6).
Registra o Provedor de Processamento e atalhos rápidos no menu Complementos.
"""

import os
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction
from qgis.core import QgsApplication
import processing

from .processing.provider import TerritorioH3Provider


class TerritorioH3Plugin:
    """Classe gerenciadora do ciclo de vida do plugin no QGIS."""

    MENU_NAME = "&Território H3 — Geomarketing"

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.provider = None
        self.actions = []

    def initProcessing(self):
        """Registra o provedor de algoritmos na Caixa de Processamento."""
        self.provider = TerritorioH3Provider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        """Cria atalhos de menu para abrir diretamente cada etapa do fluxo."""
        self.initProcessing()
        icon_path = os.path.join(self.plugin_dir, "icon.svg")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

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
        """Remove menus e desregistra o Provedor de Processamento ao desativar o plugin."""
        for action in self.actions:
            self.iface.removePluginMenu(self.MENU_NAME, action)
        self.actions.clear()

        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

# -*- coding: utf-8 -*-
"""
Provedor de Processamento (QgsProcessingProvider) — Território H3.
Expõe os 5 algoritmos organizados em Estágio 1 (Macro) e Estágio 2 (Micro).
"""

import os
from qgis.PyQt.QtGui import QIcon
from qgis.core import QgsProcessingProvider

from .alg_01_grade_geodemanda import GradeGeodemandaAlgorithm
from .alg_02_pesos_score import PesosScoreMulticriterioAlgorithm
from .alg_03_areas_influencia import AreasInfluenciaAlgorithm
from .alg_04_huff_maxcap import HuffMaxCapAlgorithm
from .alg_05_relatorio_executivo import RelatorioExecutivoAlgorithm


class TerritorioH3Provider(QgsProcessingProvider):
    """Registra a suíte Território H3 na Caixa de Ferramentas de Processamento do QGIS."""

    def loadAlgorithms(self):
        self.addAlgorithm(GradeGeodemandaAlgorithm())
        self.addAlgorithm(PesosScoreMulticriterioAlgorithm())
        self.addAlgorithm(AreasInfluenciaAlgorithm())
        self.addAlgorithm(HuffMaxCapAlgorithm())
        self.addAlgorithm(RelatorioExecutivoAlgorithm())

    def id(self):
        return "territorio_h3"

    def name(self):
        return "Território H3 — Geomarketing"

    def longName(self):
        return "Território H3 — Simulador de Localizações & Geomarketing (2 Estágios)"

    def icon(self):
        icon_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "icon.svg")
        return QIcon(icon_path) if os.path.exists(icon_path) else super().icon()

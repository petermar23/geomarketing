# -*- coding: utf-8 -*-
"""
Território H3 — Geomarketing & Localização (QGIS Plugin)
Ponto de entrada padrão exigido pelo QGIS (classFactory).
"""


def classFactory(iface):
    """Instancia o plugin principal ao carregar no QGIS."""
    from .plugin import TerritorioH3Plugin

    return TerritorioH3Plugin(iface)

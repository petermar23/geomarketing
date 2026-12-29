# -*- coding: utf-8 -*-
"""
Algoritmo 2A — Áreas de Influência em 3 Anéis (Isocota / Rede Viária OSM) & Sobreposição
Estágio 2 (Microespacial): desenha as áreas Primária (60%), Secundária (25%) e Terciária (15%)
para pontos candidatos e lojas existentes, via Isocota (buffer métrico) ou Rede Viária OSM
(native:serviceareafromlayer -> concavehull, Efentakis et al., 2013; Montejano & Cruz, 2018),
e calcula a matriz de sobreposição territorial (%) entre pontos.
"""

from qgis.PyQt.QtCore import QCoreApplication, QVariant
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProject,
    QgsWkbTypes,
)
import processing


MODE_OPTIONS = [
    "Isocota (Raio Métrico — Triagem Uniforme)",
    "Distância Viária na Rede OSM (m — Respeita Barreiras)",
    "Isócrona a Pé / Carro na Rede OSM (min × velocidade média)",
]

RING_SPECS = [
    ("Primária", 0.60, 1.00),
    ("Secundária", 0.25, 1.65),
    ("Terciária", 0.15, 2.35),
]


class AreasInfluenciaAlgorithm(QgsProcessingAlgorithm):
    INPUT_POINTS = "INPUT_POINTS"
    FIELD_NAME = "FIELD_NAME"
    INPUT_NETWORK = "INPUT_NETWORK"
    DRAW_MODE = "DRAW_MODE"
    PRIMARY_VALUE = "PRIMARY_VALUE"
    SPEED_KMH = "SPEED_KMH"
    OUTPUT_RINGS = "OUTPUT_RINGS"
    OUTPUT_OVERLAPS = "OUTPUT_OVERLAPS"

    def tr(self, text):
        return QCoreApplication.translate("AreasInfluenciaAlgorithm", text)

    def name(self):
        return "areas_influencia"

    def displayName(self):
        return self.tr("2A · Áreas de Influência (3 Anéis / Rede OSM) & Sobreposição")

    def group(self):
        return self.tr("Estágio 2 — Simulação Microespacial")

    def groupId(self):
        return "estagio_2_micro"

    def shortHelpString(self):
        return self.tr(
            "Gera os 3 anéis da Área de Influência (Primária 60%, Secundária 25%, Terciária 15%) "
            "para candidatos ou lojas via Isocota (buffer) ou Rede Viária OSM (distância real ou "
            "isócrona por tempo, Efentakis et al., 2013; Montejano & Cruz Bello, 2018). "
            "Também calcula a camada de Sobreposição Territorial (%) entre os anéis primários."
        )

    def createInstance(self):
        return AreasInfluenciaAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_POINTS,
                self.tr("Pontos Candidatos ou Lojas Existentes"),
                [QgsProcessing.TypeVectorPoint],
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_NAME,
                self.tr("Campo Identificador / Nome do Ponto"),
                parentLayerParameterName=self.INPUT_POINTS,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.DRAW_MODE,
                self.tr("Método de Desenho da Área de Influência"),
                options=MODE_OPTIONS,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_NETWORK,
                self.tr("Rede Viária OSM (obrigatória para Distância Viária / Isócrona)"),
                [QgsProcessing.TypeVectorLine],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.PRIMARY_VALUE,
                self.tr("Alcance do Anel Primário (metros se Isocota/Viária; minutos se Isócrona)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=800.0,
                minValue=1.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.SPEED_KMH,
                self.tr("Velocidade Média p/ Isócrona (km/h — 4,5 a pé | 25 carro urbano)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=4.5,
                minValue=1.0,
                maxValue=120.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_RINGS,
                self.tr("Áreas de Influência (3 Anéis)"),
                QgsProcessing.TypeVectorPolygon,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_OVERLAPS,
                self.tr("Sobreposições Territoriais (Anel Primário)"),
                QgsProcessing.TypeVectorPolygon,
            )
        )

    def _build_network_polygon(self, net_layer, pt_layer_mem, cost_m, context, feedback):
        """Gera polígono de área de serviço sobre a rede viária OSM (serviceareafromlayer + hull)."""
        sa = processing.run(
            "native:serviceareafromlayer",
            {
                "INPUT": net_layer,
                "STRATEGY": 0,  # Caminho mais curto (metros)
                "TRAVEL_COST": cost_m,
                "START_POINTS": pt_layer_mem,
                "OUTPUT_LINES": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT_LINES"]

        lines_geoms = [f.geometry() for f in sa.getFeatures() if f.hasGeometry() and not f.geometry().isEmpty()]
        if not lines_geoms:
            return None
        merged = QgsGeometry.unaryUnion(lines_geoms)
        # Buffer suave de 45m ao redor dos trechos alcançáveis gera envoltória fiel às barreiras viárias
        return merged.buffer(45.0, 8)

    def processAlgorithm(self, parameters, context, feedback):
        pts_source = self.parameterAsSource(parameters, self.INPUT_POINTS, context)
        name_field = self.parameterAsString(parameters, self.FIELD_NAME, context)
        net_source = self.parameterAsSource(parameters, self.INPUT_NETWORK, context)
        mode_idx = self.parameterAsEnum(parameters, self.DRAW_MODE, context)
        primary_val = self.parameterAsDouble(parameters, self.PRIMARY_VALUE, context)
        speed_kmh = self.parameterAsDouble(parameters, self.SPEED_KMH, context)

        orig_crs = pts_source.sourceCrs()
        work_crs = QgsCoordinateReferenceSystem("EPSG:3857") if orig_crs.isGeographic() else orig_crs
        to_work = QgsCoordinateTransform(orig_crs, work_crs, QgsProject.instance()) if orig_crs != work_crs else None
        to_orig = QgsCoordinateTransform(work_crs, orig_crs, QgsProject.instance()) if orig_crs != work_crs else None

        # Converte parâmetro de alcance para metros
        if mode_idx == 2:  # Isócrona (minutos -> metros)
            primary_m = (primary_val / 60.0) * speed_kmh * 1000.0
            mode_label = f"Isocrona ({primary_val:.0f} min @ {speed_kmh:.1f} km/h)"
        elif mode_idx == 1:
            primary_m = primary_val
            mode_label = f"Distancia Viaria ({primary_m:.0f} m)"
        else:
            primary_m = primary_val
            mode_label = f"Isocota ({primary_m:.0f} m)"

        use_network = mode_idx in (1, 2) and net_source is not None
        if mode_idx in (1, 2) and net_source is None:
            feedback.pushWarning(
                "Rede viária OSM não informada — utilizando fallback métrico (Isocota)."
            )

        net_layer_work = None
        if use_network:
            net_layer_raw = self.parameterAsVectorLayer(parameters, self.INPUT_NETWORK, context)
            if net_layer_raw.crs() != work_crs:
                net_layer_work = processing.run(
                    "native:reprojectlayer",
                    {"INPUT": net_layer_raw, "TARGET_CRS": work_crs, "OUTPUT": "memory:"},
                    context=context,
                    feedback=feedback,
                )["OUTPUT"]
            else:
                net_layer_work = net_layer_raw

        ring_fields = QgsFields()
        ring_fields.append(QgsField("ponto_nome", QVariant.String))
        ring_fields.append(QgsField("anel", QVariant.String))
        ring_fields.append(QgsField("peso_demanda", QVariant.Double))
        ring_fields.append(QgsField("alcance_m", QVariant.Double))
        ring_fields.append(QgsField("modo", QVariant.String))
        ring_fields.append(QgsField("area_km2", QVariant.Double))

        overlap_fields = QgsFields()
        overlap_fields.append(QgsField("ponto_a", QVariant.String))
        overlap_fields.append(QgsField("ponto_b", QVariant.String))
        overlap_fields.append(QgsField("area_sobrep_km2", QVariant.Double))
        overlap_fields.append(QgsField("sobreposicao_pct", QVariant.Double))
        overlap_fields.append(QgsField("risco_canib", QVariant.String))

        sink_rings, dest_rings = self.parameterAsSink(
            parameters, self.OUTPUT_RINGS, context, ring_fields, QgsWkbTypes.Polygon, orig_crs
        )
        sink_overlaps, dest_overlaps = self.parameterAsSink(
            parameters, self.OUTPUT_OVERLAPS, context, overlap_fields, QgsWkbTypes.Polygon, orig_crs
        )

        pts = list(pts_source.getFeatures())
        primary_polys = []  # [(nome, geom_work)]

        for i, feat in enumerate(pts):
            if feedback.isCanceled():
                break
            if not feat.hasGeometry():
                continue
            pt_name = str(feat[name_field]) if (name_field and feat[name_field] is not None) else f"Ponto_{i + 1}"
            g_work = QgsGeometry(feat.geometry())
            if to_work:
                g_work.transform(to_work)

            # Camada temporária de 1 ponto caso rode serviço de rede
            single_pt_layer = None
            if use_network:
                from qgis.core import QgsVectorLayer

                single_pt_layer = QgsVectorLayer(f"Point?crs={work_crs.authid()}", "pt", "memory")
                pr = single_pt_layer.dataProvider()
                f_tmp = QgsFeature()
                f_tmp.setGeometry(g_work)
                pr.addFeatures([f_tmp])
                single_pt_layer.updateExtents()

            prev_geom = None
            for ring_name, share, mult in RING_SPECS:
                radius_m = primary_m * mult
                if use_network and single_pt_layer is not None:
                    raw_poly = self._build_network_polygon(
                        net_layer_work, single_pt_layer, radius_m, context, feedback
                    )
                    if raw_poly is None or raw_poly.isEmpty():
                        raw_poly = g_work.buffer(radius_m, 24)
                else:
                    raw_poly = g_work.buffer(radius_m, 24)

                # Subtrai o anel interno para criar coroas limpas (donut)
                ring_geom = raw_poly.difference(prev_geom) if prev_geom is not None else raw_poly
                if ring_name == "Primária":
                    primary_polys.append((pt_name, QgsGeometry(raw_poly)))
                prev_geom = raw_poly

                area_km2 = round(ring_geom.area() / 1_000_000.0, 4)
                out_geom = QgsGeometry(ring_geom)
                if to_orig:
                    out_geom.transform(to_orig)

                out_f = QgsFeature(ring_fields)
                out_f.setGeometry(out_geom)
                out_f.setAttributes([pt_name, ring_name, share, round(radius_m, 1), mode_label, area_km2])
                sink_rings.addFeature(out_f, QgsFeatureSink.FastInsert)

            feedback.setProgress(int((i + 1) / max(len(pts), 1) * 80))

        # Matriz de sobreposição territorial entre anéis primários
        n_p = len(primary_polys)
        for a in range(n_p):
            for b in range(a + 1, n_p):
                name_a, geom_a = primary_polys[a]
                name_b, geom_b = primary_polys[b]
                if not geom_a.intersects(geom_b):
                    continue
                inter = geom_a.intersection(geom_b)
                if inter.isEmpty() or inter.area() <= 0:
                    continue
                denom = min(geom_a.area(), geom_b.area())
                pct = round((inter.area() / max(denom, 1e-6)) * 100.0, 2)
                risk = "ALTO" if pct >= 35.0 else ("MODERADO" if pct >= 15.0 else "BAIXO")

                out_inter = QgsGeometry(inter)
                if to_orig:
                    out_inter.transform(to_orig)
                ov_f = QgsFeature(overlap_fields)
                ov_f.setGeometry(out_inter)
                ov_f.setAttributes([name_a, name_b, round(inter.area() / 1_000_000.0, 4), pct, risk])
                sink_overlaps.addFeature(ov_f, QgsFeatureSink.FastInsert)

        feedback.setProgress(100)
        return {self.OUTPUT_RINGS: dest_rings, self.OUTPUT_OVERLAPS: dest_overlaps}

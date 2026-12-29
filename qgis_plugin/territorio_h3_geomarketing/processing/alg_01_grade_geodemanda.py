# -*- coding: utf-8 -*-
"""
Algoritmo 1A — Grade H3 / Hexagonal (Geodemanda, Geocompetição, PEA-Dia & ABEP/FGV)
Estágio 1 (Macroterritorial): cria malha hexagonal sobre o município (usando h3 nativo
se disponível ou fallback automático via native:creategrid em CRS métrico), agrega
setores censitários IBGE 2022, POIs (CNEFE/OSM) e concorrentes.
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
    QgsPointXY,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProject,
    QgsSpatialIndex,
    QgsWkbTypes,
)
import processing

from ..core.math_models import classify_abep, classify_fgv, compute_pea_dia, compute_target_alignment_pct


# Diâmetro aproximado em metros equivalente às resoluções H3 8, 9 e 10
H3_RES_OPTIONS = [
    ("Resolução 8 (~920m — Triagem Municipal)", 8, 920.0),
    ("Resolução 9 (~348m — Análise de Bairro / Padrão)", 9, 348.0),
    ("Resolução 10 (~132m — Microescala / Fachada)", 10, 132.0),
]

CRITERION_OPTIONS = [
    "ABEP Critério Brasil (6 grupos: A, B1, B2, C1, C2, DE)",
    "FGV Social 2024 (5 faixas de renda: A, B, C, D, E)",
]


class GradeGeodemandaAlgorithm(QgsProcessingAlgorithm):
    INPUT_STUDY_AREA = "INPUT_STUDY_AREA"
    INPUT_CENSUS = "INPUT_CENSUS"
    FIELD_POP = "FIELD_POP"
    FIELD_INCOME = "FIELD_INCOME"
    INPUT_POIS = "INPUT_POIS"
    INPUT_COMPETITORS = "INPUT_COMPETITORS"
    H3_RESOLUTION = "H3_RESOLUTION"
    SOCIO_CRITERION = "SOCIO_CRITERION"
    TARGET_MIN_INCOME = "TARGET_MIN_INCOME"
    TARGET_MAX_INCOME = "TARGET_MAX_INCOME"
    OUTPUT = "OUTPUT"

    def tr(self, text):
        return QCoreApplication.translate("GradeGeodemandaAlgorithm", text)

    def name(self):
        return "grade_geodemanda"

    def displayName(self):
        return self.tr("1A · Grade H3 / Hexagonal (Geodemanda & Geocompetição)")

    def group(self):
        return self.tr("Estágio 1 — Triagem Macroterritorial")

    def groupId(self):
        return "estagio_1_macro"

    def shortHelpString(self):
        return self.tr(
            "Constrói a malha hexagonal do território (Uber H3 se instalado, ou fallback nativo "
            "hexagonal métrico), agrega Censo IBGE 2022 (População Residente e Renda), estima "
            "PEA-Dia a partir de POIs (CNEFE/OSM), contabiliza concorrentes (Geocompetição) e "
            "aplica um critério socioeconômico único documentado (ABEP ou FGV Social 2024)."
        )

    def createInstance(self):
        return GradeGeodemandaAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_STUDY_AREA,
                self.tr("Polígono da Área de Estudo / Município"),
                [QgsProcessing.TypeVectorPolygon],
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_CENSUS,
                self.tr("Setores Censitários (IBGE 2022)"),
                [QgsProcessing.TypeVectorPolygon],
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_POP,
                self.tr("Campo de População Residente (IBGE)"),
                parentLayerParameterName=self.INPUT_CENSUS,
                type=QgsProcessingParameterField.Numeric,
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_INCOME,
                self.tr("Campo de Renda Média Domiciliar Mensal R$ (IBGE)"),
                parentLayerParameterName=self.INPUT_CENSUS,
                type=QgsProcessingParameterField.Numeric,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_POIS,
                self.tr("Pontos de Interesse / Polos Geradores — Geodemanda (CNEFE/OSM)"),
                [QgsProcessing.TypeVectorPoint],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_COMPETITORS,
                self.tr("Concorrentes — Geocompetição (CNEFE/OSM/Cadastro)"),
                [QgsProcessing.TypeVectorPoint],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.H3_RESOLUTION,
                self.tr("Resolução da Grade Hexagonal"),
                options=[opt[0] for opt in H3_RES_OPTIONS],
                defaultValue=1,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.SOCIO_CRITERION,
                self.tr("Critério Socioeconômico Único (Evita Armadilha 2)"),
                options=CRITERION_OPTIONS,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.TARGET_MIN_INCOME,
                self.tr("Renda Mínima do Público-Alvo (R$/mês)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=3500.0,
                minValue=0.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.TARGET_MAX_INCOME,
                self.tr("Renda Máxima do Público-Alvo (R$/mês)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=25000.0,
                minValue=500.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                self.tr("Grade Hexagonal — Geodemanda & Geocompetição"),
                QgsProcessing.TypeVectorPolygon,
            )
        )

    def _build_hex_geometries(self, study_source, res_idx, context, feedback):
        """Gera hexágonos usando h3 (se instalado) ou fallback nativo QGIS (native:creategrid)."""
        _, h3_res, hex_spacing_m = H3_RES_OPTIONS[res_idx]
        crs = study_source.sourceCrs()
        study_geoms = [f.geometry() for f in study_source.getFeatures() if f.hasGeometry()]
        union_geom = QgsGeometry.unaryUnion(study_geoms)

        # Tenta usar biblioteca Uber H3 se instalada no Python do QGIS
        try:
            import h3  # type: ignore

            wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
            to_wgs = QgsCoordinateTransform(crs, wgs84, QgsProject.instance())
            from_wgs = QgsCoordinateTransform(wgs84, crs, QgsProject.instance())

            wgs_geom = QgsGeometry(union_geom)
            if crs != wgs84:
                wgs_geom.transform(to_wgs)

            polys = wgs_geom.asMultiPolygon() if wgs_geom.isMultipart() else [wgs_geom.asPolygon()]
            h3_cells = set()
            for poly in polys:
                if not poly or not poly[0]:
                    continue
                outer = [(pt.y(), pt.x()) for pt in poly[0]]
                if hasattr(h3, "LatLngPoly") and hasattr(h3, "polygon_to_cells"):
                    h3_cells.update(h3.polygon_to_cells(h3.LatLngPoly(outer), h3_res))
                elif hasattr(h3, "polyfill"):
                    geojson_poly = {"type": "Polygon", "coordinates": [[(pt.x(), pt.y()) for pt in poly[0]]]}
                    h3_cells.update(h3.polyfill(geojson_poly, h3_res, geo_json_conformant=True))

            if h3_cells:
                feedback.pushInfo(f"Biblioteca Uber H3 ativa: {len(h3_cells)} células geradas (Res {h3_res}).")
                results = []
                for idx_h3 in sorted(h3_cells):
                    if hasattr(h3, "cell_to_boundary"):
                        boundary = h3.cell_to_boundary(idx_h3)
                        ring = [QgsPointXY(lng, lat) for lat, lng in boundary]
                    else:
                        boundary = h3.h3_to_geo_boundary(idx_h3, geo_json=True)
                        ring = [QgsPointXY(lng, lat) for lng, lat in boundary]
                    ring.append(ring[0])
                    geom = QgsGeometry.fromPolygonXY([ring])
                    if crs != wgs84:
                        geom.transform(from_wgs)
                    results.append((str(idx_h3), geom))
                return results
        except Exception:
            feedback.pushInfo(
                "Pacote Python 'h3' não detectado no OSGeo4W. Acionando fallback nativo "
                f"QGIS (grade hexagonal métrica ~{int(hex_spacing_m)} m)."
            )

        # Fallback robusto: native:creategrid (TYPE=4 Hexágonos) + clip pela área de estudo
        work_crs = crs
        if crs.isGeographic():
            # Projeta temporariamente para Pseudo-Mercator métrico caso a entrada esteja em graus
            work_crs = QgsCoordinateReferenceSystem("EPSG:3857")
            reproj_study = processing.run(
                "native:reprojectlayer",
                {"INPUT": study_source.materialize(self._all_request()), "TARGET_CRS": work_crs, "OUTPUT": "memory:"},
                context=context,
                feedback=feedback,
            )["OUTPUT"]
            extent_str = reproj_study.extent()
        else:
            extent_str = study_source.sourceExtent()

        grid_res = processing.run(
            "native:creategrid",
            {
                "TYPE": 4,  # Hexágono
                "EXTENT": extent_str,
                "HSPACING": hex_spacing_m,
                "VSPACING": hex_spacing_m,
                "HOVERLAY": 0,
                "VOVERLAY": 0,
                "CRS": work_crs,
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]

        if work_crs != crs:
            grid_res = processing.run(
                "native:reprojectlayer",
                {"INPUT": grid_res, "TARGET_CRS": crs, "OUTPUT": "memory:"},
                context=context,
                feedback=feedback,
            )["OUTPUT"]

        results = []
        for idx, feat in enumerate(grid_res.getFeatures(), start=1):
            geom = feat.geometry()
            if geom.intersects(union_geom):
                results.append((f"HEX_{h3_res}_{idx:05d}", geom))
        return results

    @staticmethod
    def _all_request():
        from qgis.core import QgsFeatureRequest

        return QgsFeatureRequest()

    def processAlgorithm(self, parameters, context, feedback):
        study_source = self.parameterAsSource(parameters, self.INPUT_STUDY_AREA, context)
        census_source = self.parameterAsSource(parameters, self.INPUT_CENSUS, context)
        pop_field = self.parameterAsString(parameters, self.FIELD_POP, context)
        income_field = self.parameterAsString(parameters, self.FIELD_INCOME, context)
        pois_source = self.parameterAsSource(parameters, self.INPUT_POIS, context)
        comp_source = self.parameterAsSource(parameters, self.INPUT_COMPETITORS, context)
        res_idx = self.parameterAsEnum(parameters, self.H3_RESOLUTION, context)
        criterion_idx = self.parameterAsEnum(parameters, self.SOCIO_CRITERION, context)
        min_inc = self.parameterAsDouble(parameters, self.TARGET_MIN_INCOME, context)
        max_inc = self.parameterAsDouble(parameters, self.TARGET_MAX_INCOME, context)

        crs = study_source.sourceCrs()
        criterion_code = "ABEP" if criterion_idx == 0 else "FGV_2024"

        hex_cells = self._build_hex_geometries(study_source, res_idx, context, feedback)
        if not hex_cells:
            feedback.reportError("Nenhuma célula hexagonal foi gerada sobre a área de estudo.")
            return {}

        # Indexa setores censitários (transformando CRS se necessário)
        census_feats = {}
        census_idx = QgsSpatialIndex()
        to_study_census = (
            QgsCoordinateTransform(census_source.sourceCrs(), crs, QgsProject.instance())
            if census_source.sourceCrs() != crs
            else None
        )
        for feat in census_source.getFeatures():
            if not feat.hasGeometry():
                continue
            g = QgsGeometry(feat.geometry())
            if to_study_census:
                g.transform(to_study_census)
            area = max(g.area(), 1e-9)
            pop_val = float(feat[pop_field] or 0.0)
            inc_val = float(feat[income_field] or 0.0)
            f_clone = QgsFeature(feat.id())
            f_clone.setGeometry(g)
            census_idx.addFeature(f_clone)
            census_feats[feat.id()] = (g, area, pop_val, inc_val)

        # Indexa POIs e Concorrentes
        def _index_points(src):
            if src is None:
                return None, {}
            idx = QgsSpatialIndex()
            pts = {}
            xform = (
                QgsCoordinateTransform(src.sourceCrs(), crs, QgsProject.instance())
                if src.sourceCrs() != crs
                else None
            )
            for feat in src.getFeatures():
                if not feat.hasGeometry():
                    continue
                g = QgsGeometry(feat.geometry())
                if xform:
                    g.transform(xform)
                f_clone = QgsFeature(feat.id())
                f_clone.setGeometry(g)
                idx.addFeature(f_clone)
                pts[feat.id()] = g
            return idx, pts

        pois_idx, pois_geoms = _index_points(pois_source)
        comp_idx, comp_geoms = _index_points(comp_source)

        fields = QgsFields()
        fields.append(QgsField("h3_id", QVariant.String))
        fields.append(QgsField("pop_res", QVariant.Double))
        fields.append(QgsField("pea_dia", QVariant.Double))
        fields.append(QgsField("renda_media", QVariant.Double))
        fields.append(QgsField("pois_cnt", QVariant.Int))
        fields.append(QgsField("conc_cnt", QVariant.Int))
        fields.append(QgsField("classe_abep", QVariant.String))
        fields.append(QgsField("classe_fgv", QVariant.String))
        fields.append(QgsField("criterio_ativo", QVariant.String))
        fields.append(QgsField("classe_socio", QVariant.String))
        fields.append(QgsField("aderencia_pct", QVariant.Double))
        fields.append(QgsField("pub_alvo_est", QVariant.Double))
        fields.append(QgsField("alerta_armadilha1", QVariant.String))

        sink, dest_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields, QgsWkbTypes.Polygon, crs
        )

        total = len(hex_cells)
        for i, (cell_id, hex_geom) in enumerate(hex_cells):
            if feedback.isCanceled():
                break

            bbox = hex_geom.boundingBox()
            pop_sum = 0.0
            weighted_inc_num = 0.0
            weighted_inc_den = 0.0

            for cid in census_idx.intersects(bbox):
                c_geom, c_area, c_pop, c_inc = census_feats[cid]
                if not hex_geom.intersects(c_geom):
                    continue
                inter = hex_geom.intersection(c_geom)
                inter_area = inter.area()
                if inter_area <= 0:
                    continue
                frac = min(1.0, inter_area / c_area)
                contrib_pop = c_pop * frac
                pop_sum += contrib_pop
                weight = contrib_pop if contrib_pop > 0 else inter_area
                weighted_inc_num += c_inc * weight
                weighted_inc_den += weight

            avg_income = (weighted_inc_num / weighted_inc_den) if weighted_inc_den > 0 else 0.0

            pois_cnt = 0
            if pois_idx is not None:
                for pid in pois_idx.intersects(bbox):
                    if hex_geom.intersects(pois_geoms[pid]):
                        pois_cnt += 1

            conc_cnt = 0
            if comp_idx is not None:
                for pid in comp_idx.intersects(bbox):
                    if hex_geom.intersects(comp_geoms[pid]):
                        conc_cnt += 1

            pea_dia = compute_pea_dia(pop_sum, pois_cnt)
            cl_abep = classify_abep(avg_income)
            cl_fgv = classify_fgv(avg_income)
            cl_active = cl_abep if criterion_idx == 0 else cl_fgv
            align_pct = compute_target_alignment_pct(avg_income, min_inc, max_inc)
            target_est = round(max(pop_sum, pea_dia) * (align_pct / 100.0), 1)
            trap1 = (
                "ALERTA: Alta densidade com baixa aderencia a classe-alvo"
                if (max(pop_sum, pea_dia) >= 600 and align_pct < 45.0)
                else "OK"
            )

            out_feat = QgsFeature(fields)
            out_feat.setGeometry(hex_geom)
            out_feat.setAttributes(
                [
                    cell_id,
                    round(pop_sum, 1),
                    pea_dia,
                    round(avg_income, 2),
                    pois_cnt,
                    conc_cnt,
                    cl_abep,
                    cl_fgv,
                    criterion_code,
                    cl_active,
                    align_pct,
                    target_est,
                    trap1,
                ]
            )
            sink.addFeature(out_feat, QgsFeatureSink.FastInsert)
            feedback.setProgress(int((i + 1) / total * 100))

        feedback.pushInfo(
            f"Grade concluída ({total} células) sob critério único {criterion_code}."
        )
        return {self.OUTPUT: dest_id}

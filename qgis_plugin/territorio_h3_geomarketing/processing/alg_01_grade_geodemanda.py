# -*- coding: utf-8 -*-
"""
Algoritmo 1A — Grade H3 / Hexagonal (Geodemanda, Geocompetição, PEA-Dia & ABEP/FGV)
Estágio 1 (Macroterritorial): cria malha hexagonal sobre o município (usando h3 nativo
se disponível ou fallback automático via native:creategrid em CRS métrico), agrega
setores censitários IBGE 2022, POIs (CNEFE/OSM) e concorrentes.
"""

from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureRequest,
    QgsFeatureSink,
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
    QgsSpatialIndex,
    QgsWkbTypes,
)
import processing

from ..core.math_models import classify_abep, classify_fgv, compute_pea_dia, compute_target_alignment_pct
from ..core.qgis_compat import T_DBL, T_INT, T_STR, make_field, resolve_sirgas_utm_crs, safe_float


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
    INPUT_ROADS = "INPUT_ROADS"
    INPUT_RESTRICTIONS = "INPUT_RESTRICTIONS"
    H3_RESOLUTION = "H3_RESOLUTION"
    SOCIO_CRITERION = "SOCIO_CRITERION"
    TARGET_MIN_INCOME = "TARGET_MIN_INCOME"
    TARGET_MAX_INCOME = "TARGET_MAX_INCOME"
    TAXA_CRESC_POP_ANUAL = "TAXA_CRESC_POP_ANUAL"
    ANOS_POS_2022 = "ANOS_POS_2022"
    FATOR_IPCA_RENDA = "FATOR_IPCA_RENDA"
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
                self.tr("Campo de Renda Média Domiciliar Mensal R$ (IBGE, opcional)"),
                parentLayerParameterName=self.INPUT_CENSUS,
                type=QgsProcessingParameterField.Numeric,
                optional=True,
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
            QgsProcessingParameterFeatureSource(
                self.INPUT_ROADS,
                self.tr("Vias Arteriais / Centralidade OSM (5º critério Acessibilidade, opcional)"),
                [QgsProcessing.TypeVectorLine],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_RESTRICTIONS,
                self.tr("Restrições Territoriais / Fatores Bloqueantes (opcional)"),
                [QgsProcessing.TypeVectorPolygon],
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
            QgsProcessingParameterNumber(
                self.TAXA_CRESC_POP_ANUAL,
                self.tr("Taxa de Crescimento Populacional Anual pós-2022 (% a.a., opcional)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=0.0,
                minValue=-10.0,
                maxValue=20.0,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.ANOS_POS_2022,
                self.tr("Anos decorridos desde o Censo 2022 (p/ projeção populacional)"),
                type=QgsProcessingParameterNumber.Integer,
                defaultValue=0,
                minValue=0,
                maxValue=20,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.FATOR_IPCA_RENDA,
                self.tr("Fator Acumulado IPCA sobre Renda pós-2022 (1,0 = sem ajuste)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=1.0,
                minValue=0.5,
                maxValue=5.0,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                self.tr("Grade Hexagonal — Geodemanda & Geocompetição"),
                QgsProcessing.TypeVectorPolygon,
            )
        )

    def _build_hex_geometries(self, study_source, res_idx, work_crs, context, feedback):
        """Gera hexágonos em work_crs métrico (SIRGAS 2000 UTM dinâmico) usando h3 ou fallback nativo QGIS."""
        _, h3_res, hex_spacing_m = H3_RES_OPTIONS[res_idx]
        tctx = context.transformContext()
        orig_crs = study_source.sourceCrs()
        to_work = QgsCoordinateTransform(orig_crs, work_crs, tctx) if orig_crs != work_crs else None

        study_geoms_work = []
        for f in study_source.getFeatures():
            if not f.hasGeometry():
                continue
            g = QgsGeometry(f.geometry())
            if to_work is not None:
                g.transform(to_work)
            g = g.makeValid()
            if not g.isEmpty():
                study_geoms_work.append(g)

        if not study_geoms_work:
            return []

        union_geom_work = QgsGeometry.unaryUnion(study_geoms_work).makeValid()
        if union_geom_work.isEmpty():
            return []

        # Tenta usar biblioteca Uber H3 se instalada no Python do QGIS
        try:
            import h3  # type: ignore
        except ImportError:
            h3 = None
            feedback.pushInfo(
                "Pacote Python 'h3' não detectado no OSGeo4W. Acionando fallback nativo "
                f"QGIS (grade hexagonal métrica ~{int(hex_spacing_m)} m em {work_crs.authid()})."
            )

        if h3 is not None:
            try:
                wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
                to_wgs = QgsCoordinateTransform(work_crs, wgs84, tctx)
                from_wgs = QgsCoordinateTransform(wgs84, work_crs, tctx)

                wgs_geom = QgsGeometry(union_geom_work)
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
                    feedback.pushInfo(
                        f"Biblioteca Uber H3 ativa: {len(h3_cells)} células geradas (Res {h3_res}, métricas em {work_crs.authid()})."
                    )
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
                        geom.transform(from_wgs)
                        results.append((str(idx_h3), geom))
                    return results
            except Exception as exc:
                feedback.pushWarning(
                    f"Falha ao gerar grade via biblioteca 'h3' ({exc}). Acionando fallback nativo QGIS em {work_crs.authid()}."
                )

        # Fallback robusto em SIRGAS 2000 UTM dinâmico (nunca Pseudo-Mercator)
        # Expande a extensão em 1 célula para garantir 100% de cobertura nas bordas do polígono
        extent_work = union_geom_work.boundingBox()
        extent_work.grow(hex_spacing_m)
        grid_res = processing.run(
            "native:creategrid",
            {
                "TYPE": 4,  # Hexágono
                "EXTENT": extent_work,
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

        results = []
        for idx, feat in enumerate(grid_res.getFeatures(), start=1):
            geom = feat.geometry()
            if geom.intersects(union_geom_work):
                results.append((f"HEX_{h3_res}_{idx:05d}", geom))
        return results

    def processAlgorithm(self, parameters, context, feedback):
        study_source = self.parameterAsSource(parameters, self.INPUT_STUDY_AREA, context)
        census_source = self.parameterAsSource(parameters, self.INPUT_CENSUS, context)
        pop_field = self.parameterAsString(parameters, self.FIELD_POP, context)
        income_field = self.parameterAsString(parameters, self.FIELD_INCOME, context)
        pois_source = self.parameterAsSource(parameters, self.INPUT_POIS, context)
        comp_source = self.parameterAsSource(parameters, self.INPUT_COMPETITORS, context)
        roads_source = self.parameterAsSource(parameters, self.INPUT_ROADS, context)
        restrictions_source = self.parameterAsSource(parameters, self.INPUT_RESTRICTIONS, context)
        res_idx = self.parameterAsEnum(parameters, self.H3_RESOLUTION, context)
        criterion_idx = self.parameterAsEnum(parameters, self.SOCIO_CRITERION, context)
        min_inc = self.parameterAsDouble(parameters, self.TARGET_MIN_INCOME, context)
        max_inc = self.parameterAsDouble(parameters, self.TARGET_MAX_INCOME, context)
        taxa_cresc = self.parameterAsDouble(parameters, self.TAXA_CRESC_POP_ANUAL, context)
        anos_pos = self.parameterAsInt(parameters, self.ANOS_POS_2022, context)
        fator_ipca = self.parameterAsDouble(parameters, self.FATOR_IPCA_RENDA, context)

        pop_fator = (1.0 + (taxa_cresc / 100.0)) ** max(0, anos_pos)
        renda_fator = fator_ipca if fator_ipca > 0 else 1.0

        tctx = context.transformContext()
        orig_crs = study_source.sourceCrs()
        work_crs = resolve_sirgas_utm_crs(study_source.sourceExtent(), orig_crs, tctx)
        to_orig = QgsCoordinateTransform(work_crs, orig_crs, tctx) if work_crs != orig_crs else None
        criterion_code = "ABEP" if criterion_idx == 0 else "FGV_2024"

        feedback.pushInfo(f"CRS métrico dinâmico selecionado: {work_crs.authid()} (saída em {orig_crs.authid()}).")

        hex_cells = self._build_hex_geometries(study_source, res_idx, work_crs, context, feedback)
        if not hex_cells:
            feedback.reportError("Nenhuma célula hexagonal foi gerada sobre a área de estudo.")
            return {}

        # Calcula bounding box da grade em work_crs para pré-filtrar entradas estaduais (4 GB RAM)
        study_bbox_work = hex_cells[0][1].boundingBox()
        for _, hg in hex_cells[1:]:
            study_bbox_work.combineExtentWith(hg.boundingBox())

        def _request_for_source(src):
            req = QgsFeatureRequest()
            src_crs = src.sourceCrs()
            if src_crs != work_crs:
                xform = QgsCoordinateTransform(work_crs, src_crs, tctx)
                bbox_src = xform.transformBoundingBox(study_bbox_work)
            else:
                bbox_src = study_bbox_work
            req.setFilterRect(bbox_src)
            return req

        # Indexa setores censitários em work_crs métrico (preservando NULL/sigilo IBGE sem imputar 0.0)
        census_feats = {}
        census_idx = QgsSpatialIndex()
        to_work_census = (
            QgsCoordinateTransform(census_source.sourceCrs(), work_crs, tctx)
            if census_source.sourceCrs() != work_crs
            else None
        )
        census_field_names = set(census_source.fields().names())
        has_income_field = bool(income_field and income_field in census_field_names)
        if not has_income_field:
            feedback.pushWarning(
                "Campo de renda não informado — renda_media e classes ABEP/FGV serão mantidas como NULL/'SD' (sem imputação)."
            )

        for feat in census_source.getFeatures(_request_for_source(census_source)):
            if not feat.hasGeometry():
                continue
            g = QgsGeometry(feat.geometry())
            if to_work_census:
                g.transform(to_work_census)
            area = max(g.area(), 1e-9)
            pop_raw = safe_float(feat[pop_field])
            pop_val = (pop_raw * pop_fator) if pop_raw is not None else 0.0
            inc_raw = safe_float(feat[income_field]) if has_income_field else None
            inc_val = (inc_raw * renda_fator) if (inc_raw is not None and inc_raw > 0) else None
            med_raw = safe_float(feat["renda_mediana"]) if "renda_mediana" in census_field_names else None
            med_val = (med_raw * renda_fator) if (med_raw is not None and med_raw > 0) else None

            def _opt_cnt(cname: str, fator: float = 1.0):
                if cname not in census_field_names:
                    return None
                v = safe_float(feat[cname])
                return (v * fator) if v is not None else None

            demog_extra = (
                _opt_cnt("dom_ocupados"),
                _opt_cnt("dom_temporada"),
                _opt_cnt("dom_vagos"),
                safe_float(feat["moradores_por_dom"]) if "moradores_por_dom" in census_field_names else None,
                _opt_cnt("pop_0_14", pop_fator),
                _opt_cnt("pop_15_59", pop_fator),
                _opt_cnt("pop_60_mais", pop_fator),
                _opt_cnt("total_responsaveis", pop_fator),
                med_val,
            )
            f_clone = QgsFeature(feat.id())
            f_clone.setGeometry(g)
            census_idx.addFeature(f_clone)
            census_feats[feat.id()] = (g, area, pop_val, inc_val, demog_extra)

        # Indexa POIs (lendo cod_especie quando existir p/ Ensino=4 e Saúde=5) e Concorrentes
        def _index_points(src, read_especie: bool = False):
            if src is None:
                return None, {}, {}
            idx = QgsSpatialIndex()
            pts = {}
            esp_map = {}
            src_cols = set(src.fields().names())
            has_esp = read_especie and ("cod_especie" in src_cols)
            xform = (
                QgsCoordinateTransform(src.sourceCrs(), work_crs, tctx)
                if src.sourceCrs() != work_crs
                else None
            )
            for feat in src.getFeatures(_request_for_source(src)):
                if not feat.hasGeometry():
                    continue
                g = QgsGeometry(feat.geometry())
                if xform:
                    g.transform(xform)
                f_clone = QgsFeature(feat.id())
                f_clone.setGeometry(g)
                idx.addFeature(f_clone)
                pts[feat.id()] = g
                if has_esp:
                    ev = safe_float(feat["cod_especie"])
                    esp_map[feat.id()] = int(round(ev)) if ev is not None else 0
            return idx, pts, esp_map

        pois_idx, pois_geoms, pois_especies = _index_points(pois_source, read_especie=True)
        comp_idx, comp_geoms, _ = _index_points(comp_source, read_especie=False)

        # Indexa Vias Arteriais / Centralidade (5º critério Acessibilidade — opcional, 4 GB RAM)
        roads_idx = None
        roads_geoms = {}
        if roads_source is not None:
            arterial_classes = {
                "motorway", "motorway_link",
                "trunk", "trunk_link",
                "primary", "primary_link",
                "secondary", "secondary_link",
                "tertiary", "tertiary_link",
            }
            r_cols = set(roads_source.fields().names())
            cls_col = "fclass" if "fclass" in r_cols else ("highway" if "highway" in r_cols else None)
            xform_r = (
                QgsCoordinateTransform(roads_source.sourceCrs(), work_crs, tctx)
                if roads_source.sourceCrs() != work_crs
                else None
            )
            raw_roads = []
            art_roads = []
            for rf in roads_source.getFeatures(_request_for_source(roads_source)):
                if not rf.hasGeometry():
                    continue
                rg = QgsGeometry(rf.geometry())
                if xform_r is not None:
                    rg.transform(xform_r)
                raw_roads.append((rf.id(), rg))
                if cls_col is not None:
                    cval = str(rf[cls_col] or "").strip().lower()
                    if cval in arterial_classes:
                        art_roads.append((rf.id(), rg))
            chosen_roads = art_roads if art_roads else raw_roads
            if chosen_roads:
                roads_idx = QgsSpatialIndex()
                for rid, rg in chosen_roads:
                    f_clone = QgsFeature(rid)
                    f_clone.setGeometry(rg)
                    roads_idx.addFeature(f_clone)
                    roads_geoms[rid] = rg
                feedback.pushInfo(
                    f"Acessibilidade viária ativa: {len(chosen_roads)} trechos indexados "
                    f"({'arteriais' if art_roads else 'todos'})."
                )

        # Indexa Restrições Ambientais / Fatores Bloqueantes (opcional)
        restr_idx = None
        restr_geoms = {}
        restr_labels = {}
        if restrictions_source is not None:
            res_cols = set(restrictions_source.fields().names())
            lbl_col = (
                "restricao_tipo" if "restricao_tipo" in res_cols
                else ("nome" if "nome" in res_cols else None)
            )
            xform_rs = (
                QgsCoordinateTransform(restrictions_source.sourceCrs(), work_crs, tctx)
                if restrictions_source.sourceCrs() != work_crs
                else None
            )
            r_idx_tmp = QgsSpatialIndex()
            for rf in restrictions_source.getFeatures(_request_for_source(restrictions_source)):
                if not rf.hasGeometry():
                    continue
                rg = QgsGeometry(rf.geometry())
                if xform_rs is not None:
                    rg.transform(xform_rs)
                if rg.isEmpty():
                    continue
                f_clone = QgsFeature(rf.id())
                f_clone.setGeometry(rg)
                r_idx_tmp.addFeature(f_clone)
                restr_geoms[rf.id()] = rg
                lbl_val = str(rf[lbl_col] or "").strip() if lbl_col is not None else ""
                restr_labels[rf.id()] = lbl_val if lbl_val else "Restrição Territorial"
            if restr_geoms:
                restr_idx = r_idx_tmp
                feedback.pushInfo(f"Restrições territoriais ativas: {len(restr_geoms)} polígonos indexados.")

        fields = QgsFields()
        fields.append(make_field("h3_id", T_STR))
        fields.append(make_field("pop_res", T_DBL))
        fields.append(make_field("pea_dia", T_DBL))
        fields.append(make_field("dens_hab_ha", T_DBL))
        fields.append(make_field("renda_media", T_DBL))
        fields.append(make_field("renda_mediana", T_DBL))
        fields.append(make_field("massa_renda_mes", T_DBL))
        fields.append(make_field("razao_med_mediana", T_DBL))
        fields.append(make_field("moradores_dom", T_DBL))
        fields.append(make_field("dom_ocup", T_DBL))
        fields.append(make_field("dom_temp", T_DBL))
        fields.append(make_field("dom_vagos", T_DBL))
        fields.append(make_field("pop_0_14", T_DBL))
        fields.append(make_field("pop_15_59", T_DBL))
        fields.append(make_field("pop_60_mais", T_DBL))
        fields.append(make_field("ind_envelhec", T_DBL))
        fields.append(make_field("perfil_dom", T_STR))
        fields.append(make_field("pois_cnt", T_INT))
        fields.append(make_field("conc_cnt", T_INT))
        fields.append(make_field("ensino_cnt", T_INT))
        fields.append(make_field("saude_cnt", T_INT))
        fields.append(make_field("dist_via_m", T_DBL))
        fields.append(make_field("restricao_flag", T_INT))
        fields.append(make_field("restricao_desc", T_STR))
        fields.append(make_field("classe_abep", T_STR))
        fields.append(make_field("classe_fgv", T_STR))
        fields.append(make_field("criterio_ativo", T_STR))
        fields.append(make_field("classe_socio", T_STR))
        fields.append(make_field("aderencia_pct", T_DBL))
        fields.append(make_field("pub_alvo_est", T_DBL))
        fields.append(make_field("alerta_armadilha1", T_STR))

        sink, dest_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields, QgsWkbTypes.Polygon, orig_crs
        )

        total = len(hex_cells)
        for i, (cell_id, hex_geom) in enumerate(hex_cells):
            if feedback.isCanceled():
                break

            bbox = hex_geom.boundingBox()
            pop_sum = 0.0
            weighted_inc_num = 0.0
            weighted_inc_den = 0.0
            weighted_med_num = 0.0
            weighted_med_den = 0.0
            w_mordom_num = 0.0
            w_mordom_den = 0.0
            dom_ocup_sum = 0.0
            dom_temp_sum = 0.0
            dom_vagos_sum = 0.0
            pop_0_14_sum = 0.0
            pop_15_59_sum = 0.0
            pop_60_sum = 0.0
            resp_sum = 0.0
            has_dom_ocup = False
            has_dom_temp = False
            has_dom_vagos = False
            has_0_14 = False
            has_15_59 = False
            has_60 = False
            has_resp = False

            for cid in census_idx.intersects(bbox):
                c_geom, c_area, c_pop, c_inc, d_extra = census_feats[cid]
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
                # Preserva sigilo IBGE: só pondera renda quando o setor possui renda válida (> 0)
                if c_inc is not None and c_inc > 0:
                    weighted_inc_num += c_inc * weight
                    weighted_inc_den += weight

                d_ocup, d_temp, d_vagos, m_dom, p014, p1559, p60, resp_v, c_med = d_extra
                if c_med is not None and c_med > 0:
                    weighted_med_num += c_med * weight
                    weighted_med_den += weight
                if m_dom is not None and m_dom > 0:
                    w_mordom_num += m_dom * weight
                    w_mordom_den += weight
                if d_ocup is not None:
                    dom_ocup_sum += d_ocup * frac
                    has_dom_ocup = True
                if d_temp is not None:
                    dom_temp_sum += d_temp * frac
                    has_dom_temp = True
                if d_vagos is not None:
                    dom_vagos_sum += d_vagos * frac
                    has_dom_vagos = True
                if p014 is not None:
                    pop_0_14_sum += p014 * frac
                    has_0_14 = True
                if p1559 is not None:
                    pop_15_59_sum += p1559 * frac
                    has_15_59 = True
                if p60 is not None:
                    pop_60_sum += p60 * frac
                    has_60 = True
                if resp_v is not None:
                    resp_sum += resp_v * frac
                    has_resp = True

            avg_income = (weighted_inc_num / weighted_inc_den) if weighted_inc_den > 0 else None
            avg_mediana = (weighted_med_num / weighted_med_den) if weighted_med_den > 0 else None

            pois_cnt = 0
            ensino_cnt = 0
            saude_cnt = 0
            if pois_idx is not None:
                for pid in pois_idx.intersects(bbox):
                    if hex_geom.intersects(pois_geoms[pid]):
                        pois_cnt += 1
                        esp = pois_especies.get(pid, 0)
                        if esp == 4:
                            ensino_cnt += 1
                        elif esp == 5:
                            saude_cnt += 1

            conc_cnt = 0
            if comp_idx is not None:
                for pid in comp_idx.intersects(bbox):
                    if hex_geom.intersects(comp_geoms[pid]):
                        conc_cnt += 1

            dist_via_m = None
            if roads_idx is not None:
                c_pt = hex_geom.centroid().asPoint()
                c_geom = QgsGeometry.fromPointXY(c_pt)
                nn_ids = roads_idx.nearestNeighbor(c_pt, 5)
                if nn_ids:
                    dist_via_m = round(min(c_geom.distance(roads_geoms[rid]) for rid in nn_ids), 1)

            restr_tipos = set()
            if restr_idx is not None:
                for rid in restr_idx.intersects(bbox):
                    if hex_geom.intersects(restr_geoms[rid]):
                        restr_tipos.add(restr_labels[rid])
            restr_flag = 1 if restr_tipos else 0
            restr_desc = ", ".join(sorted(restr_tipos)) if restr_tipos else "OK"

            pea_dia = compute_pea_dia(pop_sum, pois_cnt)
            area_hex_ha = max(hex_geom.area() / 10000.0, 1e-6)
            dens_hab_ha = round(pop_sum / area_hex_ha, 2)

            if pea_dia > pop_sum * 1.25:
                perfil_dom = "Polo Diurno"
            elif pop_sum > pea_dia * 1.25:
                perfil_dom = "Residencial"
            else:
                perfil_dom = "Misto"

            if avg_income is not None:
                cl_abep = classify_abep(avg_income)
                cl_fgv = classify_fgv(avg_income)
                cl_active = cl_abep if criterion_idx == 0 else cl_fgv
                align_pct = compute_target_alignment_pct(avg_income, min_inc, max_inc)
                renda_out = round(avg_income, 2)
                massa_renda_out = round(resp_sum * avg_income, 2) if (has_resp and resp_sum > 0) else None
            else:
                cl_abep = "SD"
                cl_fgv = "SD"
                cl_active = "SD"
                align_pct = 0.0
                renda_out = None
                massa_renda_out = None

            mediana_out = round(avg_mediana, 2) if avg_mediana is not None else None
            razao_mm_out = (
                round(avg_income / avg_mediana, 2)
                if (avg_income is not None and avg_mediana is not None and avg_mediana > 0)
                else None
            )
            mor_dom_out = (
                round(pop_sum / dom_ocup_sum, 2)
                if (has_dom_ocup and dom_ocup_sum > 0)
                else (round(w_mordom_num / w_mordom_den, 2) if w_mordom_den > 0 else None)
            )
            ind_env_out = (
                round((pop_60_sum / pop_0_14_sum) * 100.0, 1)
                if (has_60 and has_0_14 and pop_0_14_sum > 0)
                else None
            )

            target_est = (
                round(max(pop_sum, pea_dia) * (align_pct / 100.0), 1)
                if avg_income is not None
                else None
            )
            trap1 = (
                "ALERTA: Alta densidade com baixa aderencia a classe-alvo"
                if (max(pop_sum, pea_dia) >= 600 and align_pct < 45.0)
                else "OK"
            )

            out_geom = QgsGeometry(hex_geom)
            if to_orig is not None:
                out_geom.transform(to_orig)

            out_feat = QgsFeature(fields)
            out_feat.setGeometry(out_geom)
            out_feat.setAttribute("h3_id", cell_id)
            out_feat.setAttribute("pop_res", round(pop_sum, 1))
            out_feat.setAttribute("pea_dia", pea_dia)
            out_feat.setAttribute("dens_hab_ha", dens_hab_ha)
            out_feat.setAttribute("renda_media", renda_out)
            out_feat.setAttribute("renda_mediana", mediana_out)
            out_feat.setAttribute("massa_renda_mes", massa_renda_out)
            out_feat.setAttribute("razao_med_mediana", razao_mm_out)
            out_feat.setAttribute("moradores_dom", mor_dom_out)
            out_feat.setAttribute("dom_ocup", round(dom_ocup_sum, 1) if has_dom_ocup else None)
            out_feat.setAttribute("dom_temp", round(dom_temp_sum, 1) if has_dom_temp else None)
            out_feat.setAttribute("dom_vagos", round(dom_vagos_sum, 1) if has_dom_vagos else None)
            out_feat.setAttribute("pop_0_14", round(pop_0_14_sum, 1) if has_0_14 else None)
            out_feat.setAttribute("pop_15_59", round(pop_15_59_sum, 1) if has_15_59 else None)
            out_feat.setAttribute("pop_60_mais", round(pop_60_sum, 1) if has_60 else None)
            out_feat.setAttribute("ind_envelhec", ind_env_out)
            out_feat.setAttribute("perfil_dom", perfil_dom)
            out_feat.setAttribute("pois_cnt", pois_cnt)
            out_feat.setAttribute("conc_cnt", conc_cnt)
            out_feat.setAttribute("ensino_cnt", ensino_cnt)
            out_feat.setAttribute("saude_cnt", saude_cnt)
            out_feat.setAttribute("dist_via_m", dist_via_m)
            out_feat.setAttribute("restricao_flag", restr_flag)
            out_feat.setAttribute("restricao_desc", restr_desc)
            out_feat.setAttribute("classe_abep", cl_abep)
            out_feat.setAttribute("classe_fgv", cl_fgv)
            out_feat.setAttribute("criterio_ativo", criterion_code)
            out_feat.setAttribute("classe_socio", cl_active)
            out_feat.setAttribute("aderencia_pct", align_pct)
            out_feat.setAttribute("pub_alvo_est", target_est)
            out_feat.setAttribute("alerta_armadilha1", trap1)
            sink.addFeature(out_feat, QgsFeatureSink.FastInsert)
            feedback.setProgress(int((i + 1) / total * 100))

        feedback.pushInfo(
            f"Grade concluída ({total} células) sob critério único {criterion_code} (CRS métrico: {work_crs.authid()})."
        )
        return {self.OUTPUT: dest_id}

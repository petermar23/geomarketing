# -*- coding: utf-8 -*-
"""
Algoritmo 2B — Modelo Probabilístico de Huff (1963), MaxCap/ILACS & Similaridade
Estágio 2 (Microespacial): implementa as equações de Montejano & Cruz Bello (2018),
Huff (1963), Baviera-Puig et al. (2016) e Goodchild (1984)/ReVelle (1986), simulando
Antes vs. Depois da abertura de cada ponto candidato frente a lojas próprias e concorrentes.
"""

import numpy as np
from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsSpatialIndex,
    QgsWkbTypes,
)

from ..core.math_models import (
    evaluate_huff_candidate_impact,
    huff_probabilities,
    maxcap_competitive_capture,
    similarity_scores,
)
from ..core.qgis_compat import T_DBL, T_INT, T_STR, make_field, resolve_sirgas_utm_crs, safe_float, safe_int, safe_str


class HuffMaxCapAlgorithm(QgsProcessingAlgorithm):
    INPUT_DEMAND_GRID = "INPUT_DEMAND_GRID"
    FIELD_DEMAND = "FIELD_DEMAND"
    INPUT_OWN_STORES = "INPUT_OWN_STORES"
    FIELD_OWN_ATTR = "FIELD_OWN_ATTR"
    INPUT_COMPETITORS = "INPUT_COMPETITORS"
    FIELD_COMP_ATTR = "FIELD_COMP_ATTR"
    INPUT_CANDIDATES = "INPUT_CANDIDATES"
    FIELD_CAND_NAME = "FIELD_CAND_NAME"
    CANDIDATE_ATTR = "CANDIDATE_ATTR"
    HUFF_BETA = "HUFF_BETA"
    MAXCAP_RADIUS_M = "MAXCAP_RADIUS_M"
    TICKET_MEDIO = "TICKET_MEDIO"
    OUTPUT_CANDIDATES = "OUTPUT_CANDIDATES"
    OUTPUT_HUFF_SURFACE = "OUTPUT_HUFF_SURFACE"

    def tr(self, text):
        return QCoreApplication.translate("HuffMaxCapAlgorithm", text)

    def name(self):
        return "huff_maxcap"

    def displayName(self):
        return self.tr("2B · Modelo de Huff (1963), MaxCap & Similaridade")

    def group(self):
        return self.tr("Estágio 2 — Simulação Microespacial")

    def groupId(self):
        return "estagio_2_micro"

    def shortHelpString(self):
        return self.tr(
            "Simula cada ponto candidato no Modelo Gravitacional Probabilístico de Huff (1963) "
            "comparando o cenário Antes vs. Depois (Montejano & Cruz Bello, 2018; Baviera-Puig et al., 2016): "
            "calcula demanda capturada, market share, ganho líquido da rede, % de canibalização, "
            "Captura Máxima Competitiva (MaxCap/ILACS) e índice de Similaridade frente às lojas próprias. "
            "Gera também a superfície de probabilidade de Huff por célula para o melhor candidato (#1)."
        )

    def createInstance(self):
        return HuffMaxCapAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_DEMAND_GRID,
                self.tr("Grade Hexagonal com Score e Demanda (saída 1B)"),
                [QgsProcessing.TypeVectorPolygon],
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_DEMAND,
                self.tr("Campo de Demanda (ex.: pub_alvo_est, pea_dia ou pop_res)"),
                parentLayerParameterName=self.INPUT_DEMAND_GRID,
                defaultValue="pub_alvo_est",
                type=QgsProcessingParameterField.Numeric,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_CANDIDATES,
                self.tr("Pontos Candidatos a Simular"),
                [QgsProcessing.TypeVectorPoint],
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_CAND_NAME,
                self.tr("Campo Nome / Rótulo do Candidato"),
                parentLayerParameterName=self.INPUT_CANDIDATES,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_OWN_STORES,
                self.tr("Lojas Próprias Existentes (p/ Canibalização e Similaridade)"),
                [QgsProcessing.TypeVectorPoint],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_OWN_ATTR,
                self.tr("Campo Atratividade das Lojas Próprias (m² / nº funcionários)"),
                parentLayerParameterName=self.INPUT_OWN_STORES,
                type=QgsProcessingParameterField.Numeric,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_COMPETITORS,
                self.tr("Concorrentes Existentes"),
                [QgsProcessing.TypeVectorPoint],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_COMP_ATTR,
                self.tr("Campo Atratividade dos Concorrentes (opcional; padrão = 100)"),
                parentLayerParameterName=self.INPUT_COMPETITORS,
                type=QgsProcessingParameterField.Numeric,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.CANDIDATE_ATTR,
                self.tr("Atratividade S_j do Novo Ponto Candidato (ex.: área de venda m²)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=120.0,
                minValue=1.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.HUFF_BETA,
                self.tr("Expoente de Fricção Espacial β (Huff: 1,5 conveniência | 2,0 padrão | 2,5 bairro)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=2.0,
                minValue=0.5,
                maxValue=4.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.MAXCAP_RADIUS_M,
                self.tr("Raio Máximo de Captura p/ MaxCap / ILACS (m)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=1500.0,
                minValue=100.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.TICKET_MEDIO,
                self.tr("Ticket Médio Mensal por Consumidor Capturado (R$ — p/ projeção de receita)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=45.0,
                minValue=1.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_CANDIDATES,
                self.tr("Ranking de Candidatos (Huff + MaxCap + Similaridade)"),
                QgsProcessing.TypeVectorPoint,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_HUFF_SURFACE,
                self.tr("Superfície de Probabilidade Huff (Melhor Candidato #1)"),
                QgsProcessing.TypeVectorPolygon,
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        grid_src = self.parameterAsSource(parameters, self.INPUT_DEMAND_GRID, context)
        dem_field = self.parameterAsString(parameters, self.FIELD_DEMAND, context)
        cand_src = self.parameterAsSource(parameters, self.INPUT_CANDIDATES, context)
        cand_name_field = self.parameterAsString(parameters, self.FIELD_CAND_NAME, context)
        own_src = self.parameterAsSource(parameters, self.INPUT_OWN_STORES, context)
        own_attr_field = self.parameterAsString(parameters, self.FIELD_OWN_ATTR, context)
        comp_src = self.parameterAsSource(parameters, self.INPUT_COMPETITORS, context)
        comp_attr_field = self.parameterAsString(parameters, self.FIELD_COMP_ATTR, context)
        cand_attr = self.parameterAsDouble(parameters, self.CANDIDATE_ATTR, context)
        beta = self.parameterAsDouble(parameters, self.HUFF_BETA, context)
        maxcap_r = self.parameterAsDouble(parameters, self.MAXCAP_RADIUS_M, context)
        ticket = self.parameterAsDouble(parameters, self.TICKET_MEDIO, context)

        tctx = context.transformContext()
        orig_crs = grid_src.sourceCrs()
        work_crs = resolve_sirgas_utm_crs(grid_src.sourceExtent(), orig_crs, tctx)
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")

        def _to_work(src_crs):
            return QgsCoordinateTransform(src_crs, work_crs, tctx) if src_crs != work_crs else None

        x_grid = _to_work(orig_crs)
        x_cand = _to_work(cand_src.sourceCrs())
        x_cand_wgs = (
            QgsCoordinateTransform(cand_src.sourceCrs(), wgs84, tctx)
            if cand_src.sourceCrs() != wgs84
            else None
        )

        # Extrai células de demanda (centroides em metros SIRGAS 2000 UTM)
        grid_feats = [gf for gf in grid_src.getFeatures() if gf.hasGeometry()]
        if not grid_feats:
            feedback.reportError("A camada de grade de demanda está vazia ou sem geometrias válidas.")
            return {}

        grid_field_names = set(grid_src.fields().names())
        demand_coords = []
        demand_weights = []
        grid_work_geoms = []
        grid_attr_vectors = []
        grid_idx = QgsSpatialIndex()
        for gi, gf in enumerate(grid_feats):
            g = QgsGeometry(gf.geometry())
            if x_grid:
                g.transform(x_grid)
            f_clone = QgsFeature(gi)
            f_clone.setGeometry(g)
            grid_idx.addFeature(f_clone)

            c_pt = g.centroid().asPoint()
            demand_coords.append((c_pt.x(), c_pt.y()))
            demand_weights.append(max(0.0, safe_float(gf[dem_field]) or 0.0))
            grid_work_geoms.append(g)
            grid_attr_vectors.append(
                [
                    (safe_float(gf["pea_dia"]) or 0.0) if "pea_dia" in grid_field_names else 0.0,
                    (safe_float(gf["pop_res"]) or 0.0) if "pop_res" in grid_field_names else 0.0,
                    (safe_float(gf["renda_media"]) or 0.0) if "renda_media" in grid_field_names else 0.0,
                    (safe_float(gf["pois_cnt"]) or 0.0) if "pois_cnt" in grid_field_names else 0.0,
                    (safe_float(gf["conc_cnt"]) or 0.0) if "conc_cnt" in grid_field_names else 0.0,
                ]
            )

        def _extract_supply(src, attr_field, default_attr=100.0):
            coords, attrs = [], []
            if src is None:
                return coords, attrs
            xf = _to_work(src.sourceCrs())
            for sf in src.getFeatures():
                if not sf.hasGeometry():
                    continue
                sg = QgsGeometry(sf.geometry())
                if xf:
                    sg.transform(xf)
                pt = sg.centroid().asPoint()
                coords.append((pt.x(), pt.y()))
                val_raw = safe_float(sf[attr_field]) if attr_field else None
                val = val_raw if val_raw is not None else default_attr
                attrs.append(max(1.0, val))
            return coords, attrs

        own_coords, own_attrs = _extract_supply(own_src, own_attr_field, default_attr=110.0)
        comp_coords, comp_attrs = _extract_supply(comp_src, comp_attr_field, default_attr=100.0)

        # Extrai candidatos
        cand_feats = list(cand_src.getFeatures())
        cand_coords = []
        cand_meta = []
        for idx, cf in enumerate(cand_feats):
            if not cf.hasGeometry():
                continue
            g_w = QgsGeometry(cf.geometry())
            if x_cand:
                g_w.transform(x_cand)
            pt_w = g_w.centroid().asPoint()
            cand_coords.append((pt_w.x(), pt_w.y()))

            g_ll = QgsGeometry(cf.geometry())
            if x_cand_wgs:
                g_ll.transform(x_cand_wgs)
            pt_ll = g_ll.centroid().asPoint()

            # Associa célula da grade via QgsSpatialIndex (intersects -> fallback nearestNeighbor)
            best_cell_idx = None
            for gi in grid_idx.intersects(g_w.boundingBox()):
                if grid_work_geoms[gi].intersects(g_w):
                    best_cell_idx = gi
                    break
            if best_cell_idx is None:
                nn = grid_idx.nearestNeighbor(pt_w, 1)
                best_cell_idx = nn[0] if nn else 0

            cell_f = grid_feats[best_cell_idx]
            nome = safe_str(cf[cand_name_field], f"Candidato_{idx + 1}") if cand_name_field else f"Candidato_{idx + 1}"
            cand_meta.append(
                {
                    "feat": cf,
                    "nome": nome,
                    "lat": round(pt_ll.y(), 6),
                    "lng": round(pt_ll.x(), 6),
                    "cell_idx": best_cell_idx,
                    "score_h3": (safe_float(cell_f["score_h3"]) or 0.0) if "score_h3" in grid_field_names else 0.0,
                    "pea_dia": (safe_float(cell_f["pea_dia"]) or 0.0) if "pea_dia" in grid_field_names else 0.0,
                    "pop_res": (safe_float(cell_f["pop_res"]) or 0.0) if "pop_res" in grid_field_names else 0.0,
                    "renda_media": (safe_float(cell_f["renda_media"]) or 0.0) if "renda_media" in grid_field_names else 0.0,
                    "concorrentes": safe_int(cell_f["conc_cnt"], 0) if "conc_cnt" in grid_field_names else 0,
                    "classe_socio": safe_str(cell_f["classe_socio"], "-") if "classe_socio" in grid_field_names else "-",
                    "cluster_nome": safe_str(cell_f["cluster_nome"], "-") if "cluster_nome" in grid_field_names else "-",
                }
            )

        # MaxCap / ILACS
        all_existing = own_coords + comp_coords
        maxcap_res = maxcap_competitive_capture(
            demand_coords, demand_weights, all_existing, cand_coords, max_radius_m=maxcap_r
        )

        # Comparador de Similaridade (contra média das lojas próprias ou melhor célula)
        cand_vectors = [grid_attr_vectors[m["cell_idx"]] for m in cand_meta]
        if own_coords and grid_work_geoms:
            own_vecs = []
            for ox, oy in own_coords:
                nearest = min(
                    range(len(demand_coords)),
                    key=lambda gi: (demand_coords[gi][0] - ox) ** 2 + (demand_coords[gi][1] - oy) ** 2,
                )
                own_vecs.append(grid_attr_vectors[nearest])
            benchmark_vec = [sum(col) / len(own_vecs) for col in zip(*own_vecs)]
        elif grid_attr_vectors:
            top_cell = max(
                range(len(grid_feats)),
                key=lambda gi: float(grid_feats[gi]["score_h3"] or 0.0)
                if "score_h3" in grid_feats[gi].fields().names()
                else demand_weights[gi],
            )
            benchmark_vec = grid_attr_vectors[top_cell]
        else:
            benchmark_vec = [0.0, 0.0, 0.0, 0.0, 0.0]

        sim_vals = similarity_scores(cand_vectors, benchmark_vec) if cand_vectors else []

        # Campos de saída do Ranking de Candidatos
        out_c_fields = QgsFields()
        for fname, ftype in [
            ("rank", T_INT),
            ("nome", T_STR),
            ("lat", T_DBL),
            ("lng", T_DBL),
            ("score_h3", T_DBL),
            ("pea_dia", T_DBL),
            ("pop_res", T_DBL),
            ("renda_media", T_DBL),
            ("classe_socio", T_STR),
            ("cluster_nome", T_STR),
            ("concorrentes", T_INT),
            ("huff_demanda", T_DBL),
            ("huff_share_pct", T_DBL),
            ("ganho_liquido", T_DBL),
            ("canibalizacao_pct", T_DBL),
            ("receita_est_mes", T_DBL),
            ("maxcap_demanda", T_DBL),
            ("similaridade", T_DBL),
            ("street_view_url", T_STR),
        ]:
            out_c_fields.append(make_field(fname, ftype))

        # Pré-calcula cenário base Huff (own_before) uma única vez fora do loop (4 GB RAM / desempenho)
        base_coords = own_coords + comp_coords
        base_attrs = own_attrs + comp_attrs
        if base_coords and own_coords:
            dem_w_arr = np.asarray(demand_weights, dtype=np.float64)
            probs_before = huff_probabilities(demand_coords, base_coords, base_attrs, beta=beta)
            precomputed_own_before = float(np.sum(probs_before[:, : len(own_coords)] * dem_w_arr[:, None]))
        else:
            precomputed_own_before = 0.0

        evaluated = []
        for idx, meta in enumerate(cand_meta):
            if feedback.isCanceled():
                break
            impact = evaluate_huff_candidate_impact(
                demand_coords=demand_coords,
                demand_weights=demand_weights,
                existing_own_coords=own_coords,
                existing_own_attr=own_attrs,
                competitor_coords=comp_coords,
                competitor_attr=comp_attrs,
                candidate_coord=cand_coords[idx],
                candidate_attr=cand_attr,
                beta=beta,
                precomputed_own_before=precomputed_own_before,
            )
            evaluated.append(
                {
                    **meta,
                    "coord_work": cand_coords[idx],
                    "huff_demanda": impact["captured_demand"],
                    "huff_share_pct": impact["market_share_pct"],
                    "ganho_liquido": impact["net_network_gain"],
                    "canibalizacao_pct": impact["cannibalization_pct"],
                    "receita_est_mes": round(impact["captured_demand"] * ticket, 2),
                    "maxcap_demanda": maxcap_res[idx]["maxcap_demand"],
                    "similaridade": sim_vals[idx] if idx < len(sim_vals) else 0.0,
                    "street_view_url": f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={meta['lat']:.6f},{meta['lng']:.6f}",
                }
            )

        evaluated.sort(key=lambda r: (r["ganho_liquido"], r["huff_demanda"], r["score_h3"]), reverse=True)

        sink_cand, dest_cand = self.parameterAsSink(
            parameters, self.OUTPUT_CANDIDATES, context, out_c_fields, QgsWkbTypes.Point, cand_src.sourceCrs()
        )
        for rank_i, row in enumerate(evaluated, start=1):
            f_out = QgsFeature(out_c_fields)
            f_out.setGeometry(row["feat"].geometry())
            f_out.setAttributes(
                [
                    rank_i,
                    row["nome"],
                    row["lat"],
                    row["lng"],
                    row["score_h3"],
                    row["pea_dia"],
                    row["pop_res"],
                    row["renda_media"],
                    row["classe_socio"],
                    row["cluster_nome"],
                    row["concorrentes"],
                    row["huff_demanda"],
                    row["huff_share_pct"],
                    row["ganho_liquido"],
                    row["canibalizacao_pct"],
                    row["receita_est_mes"],
                    row["maxcap_demanda"],
                    row["similaridade"],
                    row["street_view_url"],
                ]
            )
            sink_cand.addFeature(f_out, QgsFeatureSink.FastInsert)

        # Superfície de Probabilidade de Huff para o candidato vencedor (#1)
        surf_fields = QgsFields(grid_src.fields())
        for fn, ft in [
            ("huff_prob_pct", T_DBL),
            ("huff_clientes_est", T_DBL),
            ("candidato_ref", T_STR),
        ]:
            if surf_fields.indexFromName(fn) == -1:
                surf_fields.append(make_field(fn, ft))

        sink_surf, dest_surf = self.parameterAsSink(
            parameters, self.OUTPUT_HUFF_SURFACE, context, surf_fields, grid_src.wkbType(), orig_crs
        )
        orig_grid_cols = grid_src.fields().names()
        if evaluated:
            winner = evaluated[0]
            sup_coords = own_coords + comp_coords + [winner["coord_work"]]
            sup_attrs = own_attrs + comp_attrs + [cand_attr]
            probs = huff_probabilities(demand_coords, sup_coords, sup_attrs, beta=beta)
            w_col = probs[:, -1]
            for gi, gf in enumerate(grid_feats):
                p_pct = round(float(w_col[gi]) * 100.0, 2)
                est_c = round(float(w_col[gi]) * demand_weights[gi], 2)
                sf_out = QgsFeature(surf_fields)
                sf_out.setGeometry(gf.geometry())
                for col in orig_grid_cols:
                    sf_out.setAttribute(col, gf[col])
                sf_out.setAttribute("huff_prob_pct", p_pct)
                sf_out.setAttribute("huff_clientes_est", est_c)
                sf_out.setAttribute("candidato_ref", winner["nome"])
                sink_surf.addFeature(sf_out, QgsFeatureSink.FastInsert)

            feedback.pushInfo(
                f"Candidato #1 (Huff β={beta}): {winner['nome']} | "
                f"Demanda capturada={winner['huff_demanda']} | "
                f"Ganho líquido={winner['ganho_liquido']} | "
                f"Canibalização={winner['canibalizacao_pct']}%"
            )

        return {self.OUTPUT_CANDIDATES: dest_cand, self.OUTPUT_HUFF_SURFACE: dest_surf}

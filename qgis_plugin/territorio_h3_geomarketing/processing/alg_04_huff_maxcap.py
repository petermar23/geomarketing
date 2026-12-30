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
    EXCLUSIVITY_RADIUS_M = "EXCLUSIVITY_RADIUS_M"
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
                self.EXCLUSIVITY_RADIUS_M,
                self.tr("Raio de Exclusividade Contratual das Lojas Próprias (m, 0 = off)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=0.0,
                minValue=0.0,
                optional=True,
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
        excl_r = self.parameterAsDouble(parameters, self.EXCLUSIVITY_RADIUS_M, context)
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

        if sum(demand_weights) <= 0.0:
            feedback.pushWarning(
                f"Demanda total zerada no campo '{dem_field}' (ex.: ausência de renda IBGE para 'pub_alvo_est'). "
                "Selecione 'pea_dia' ou 'pop_res' em FIELD_DEMAND."
            )

        def _extract_supply(src, attr_field, default_attr=100.0, prefix="Loja"):
            coords, attrs, names = [], [], []
            if src is None:
                return coords, attrs, names
            xf = _to_work(src.sourceCrs())
            s_cols = set(src.fields().names())
            nm_col = "nome" if "nome" in s_cols else ("name" if "name" in s_cols else None)
            for si, sf in enumerate(src.getFeatures(), start=1):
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
                nm = safe_str(sf[nm_col], "") if nm_col else ""
                names.append(nm if nm else f"{prefix}_{si}")
            return coords, attrs, names

        own_coords, own_attrs, own_names = _extract_supply(own_src, own_attr_field, default_attr=110.0, prefix="Loja")
        comp_coords, comp_attrs, _ = _extract_supply(comp_src, comp_attr_field, default_attr=100.0, prefix="Conc")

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
                    "h3_id": safe_str(cell_f["h3_id"], "") if "h3_id" in grid_field_names else "",
                    "score_h3": (safe_float(cell_f["score_h3"]) or 0.0) if "score_h3" in grid_field_names else 0.0,
                    "pea_dia": (safe_float(cell_f["pea_dia"]) or 0.0) if "pea_dia" in grid_field_names else 0.0,
                    "pop_res": (safe_float(cell_f["pop_res"]) or 0.0) if "pop_res" in grid_field_names else 0.0,
                    "renda_media": safe_float(cell_f["renda_media"]) if "renda_media" in grid_field_names else None,
                    "pois_cnt": safe_int(cell_f["pois_cnt"], 0) if "pois_cnt" in grid_field_names else 0,
                    "concorrentes": safe_int(cell_f["conc_cnt"], 0) if "conc_cnt" in grid_field_names else 0,
                    "classe_socio": safe_str(cell_f["classe_socio"], "SD") if "classe_socio" in grid_field_names else "SD",
                    "classe_abep": safe_str(cell_f["classe_abep"], "SD") if "classe_abep" in grid_field_names else "SD",
                    "classe_fgv": safe_str(cell_f["classe_fgv"], "SD") if "classe_fgv" in grid_field_names else "SD",
                    "aderencia_pct": (safe_float(cell_f["aderencia_pct"]) or 0.0) if "aderencia_pct" in grid_field_names else 0.0,
                    "alerta_armadilha1": safe_str(cell_f["alerta_armadilha1"], "OK") if "alerta_armadilha1" in grid_field_names else "OK",
                    "cluster_nome": safe_str(cell_f["cluster_nome"], "-") if "cluster_nome" in grid_field_names else "-",
                    "sc_demog": (safe_float(cell_f["sc_demog"]) or 0.0) if "sc_demog" in grid_field_names else 0.0,
                    "sc_renda": (safe_float(cell_f["sc_renda"]) or 0.0) if "sc_renda" in grid_field_names else 0.0,
                    "sc_pois": (safe_float(cell_f["sc_pois"]) or 0.0) if "sc_pois" in grid_field_names else 0.0,
                    "sc_comp": (safe_float(cell_f["sc_comp"]) or 0.0) if "sc_comp" in grid_field_names else 0.0,
                    "score_pctil": safe_float(cell_f["score_pctil"]) if "score_pctil" in grid_field_names else None,
                    "dens_hab_ha": safe_float(cell_f["dens_hab_ha"]) if "dens_hab_ha" in grid_field_names else None,
                    "massa_renda_mes": safe_float(cell_f["massa_renda_mes"]) if "massa_renda_mes" in grid_field_names else None,
                    "moradores_dom": safe_float(cell_f["moradores_dom"]) if "moradores_dom" in grid_field_names else None,
                    "dom_ocup": safe_float(cell_f["dom_ocup"]) if "dom_ocup" in grid_field_names else None,
                    "dom_temp": safe_float(cell_f["dom_temp"]) if "dom_temp" in grid_field_names else None,
                    "dom_vagos": safe_float(cell_f["dom_vagos"]) if "dom_vagos" in grid_field_names else None,
                    "pop_0_14": safe_float(cell_f["pop_0_14"]) if "pop_0_14" in grid_field_names else None,
                    "pop_15_59": safe_float(cell_f["pop_15_59"]) if "pop_15_59" in grid_field_names else None,
                    "pop_60_mais": safe_float(cell_f["pop_60_mais"]) if "pop_60_mais" in grid_field_names else None,
                    "ind_envelhec": safe_float(cell_f["ind_envelhec"]) if "ind_envelhec" in grid_field_names else None,
                    "renda_mediana": safe_float(cell_f["renda_mediana"]) if "renda_mediana" in grid_field_names else None,
                    "razao_med_mediana": safe_float(cell_f["razao_med_mediana"]) if "razao_med_mediana" in grid_field_names else None,
                    "perfil_dom": safe_str(cell_f["perfil_dom"], "Misto") if "perfil_dom" in grid_field_names else "Misto",
                    "dist_via_m": safe_float(cell_f["dist_via_m"]) if "dist_via_m" in grid_field_names else None,
                    "sc_acess": safe_float(cell_f["sc_acess"]) if "sc_acess" in grid_field_names else None,
                    "ensino_cnt": safe_int(cell_f["ensino_cnt"], 0) if "ensino_cnt" in grid_field_names else 0,
                    "saude_cnt": safe_int(cell_f["saude_cnt"], 0) if "saude_cnt" in grid_field_names else 0,
                    "restricao_flag": safe_int(cell_f["restricao_flag"], 0) if "restricao_flag" in grid_field_names else 0,
                    "restricao_desc": safe_str(cell_f["restricao_desc"], "OK") if "restricao_desc" in grid_field_names else "OK",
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
            ("h3_id", T_STR),
            ("score_h3", T_DBL),
            ("score_pctil", T_DBL),
            ("perfil_dom", T_STR),
            ("sc_demog", T_DBL),
            ("sc_renda", T_DBL),
            ("sc_pois", T_DBL),
            ("sc_comp", T_DBL),
            ("sc_acess", T_DBL),
            ("dist_via_m", T_DBL),
            ("ensino_cnt", T_INT),
            ("saude_cnt", T_INT),
            ("restricao_flag", T_INT),
            ("restricao_desc", T_STR),
            ("conflito_excl", T_INT),
            ("loja_conflito", T_STR),
            ("dist_loja_prox_m", T_DBL),
            ("pea_dia", T_DBL),
            ("pop_res", T_DBL),
            ("dens_hab_ha", T_DBL),
            ("renda_media", T_DBL),
            ("renda_mediana", T_DBL),
            ("massa_renda_mes", T_DBL),
            ("razao_med_mediana", T_DBL),
            ("moradores_dom", T_DBL),
            ("dom_ocup", T_DBL),
            ("dom_temp", T_DBL),
            ("dom_vagos", T_DBL),
            ("pop_0_14", T_DBL),
            ("pop_15_59", T_DBL),
            ("pop_60_mais", T_DBL),
            ("ind_envelhec", T_DBL),
            ("classe_socio", T_STR),
            ("classe_abep", T_STR),
            ("classe_fgv", T_STR),
            ("aderencia_pct", T_DBL),
            ("alerta_armadilha1", T_STR),
            ("cluster_nome", T_STR),
            ("pois_cnt", T_INT),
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
            dist_loja_prox = None
            conflito_excl = 0
            loja_conflito = ""
            if own_coords:
                cx, cy = cand_coords[idx]
                dists_own = [((cx - ox) ** 2 + (cy - oy) ** 2) ** 0.5 for ox, oy in own_coords]
                min_i = int(np.argmin(dists_own))
                dist_loja_prox = round(float(dists_own[min_i]), 1)
                if excl_r > 0 and dist_loja_prox <= excl_r:
                    conflito_excl = 1
                    loja_conflito = own_names[min_i]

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
                    "dist_loja_prox_m": dist_loja_prox,
                    "conflito_excl": conflito_excl,
                    "loja_conflito": loja_conflito,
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
            f_out.setAttribute("rank", rank_i)
            f_out.setAttribute("nome", row["nome"])
            f_out.setAttribute("lat", row["lat"])
            f_out.setAttribute("lng", row["lng"])
            f_out.setAttribute("h3_id", row["h3_id"])
            f_out.setAttribute("score_h3", row["score_h3"])
            f_out.setAttribute("score_pctil", row["score_pctil"])
            f_out.setAttribute("perfil_dom", row["perfil_dom"])
            f_out.setAttribute("sc_demog", row["sc_demog"])
            f_out.setAttribute("sc_renda", row["sc_renda"])
            f_out.setAttribute("sc_pois", row["sc_pois"])
            f_out.setAttribute("sc_comp", row["sc_comp"])
            f_out.setAttribute("sc_acess", row["sc_acess"])
            f_out.setAttribute("dist_via_m", row["dist_via_m"])
            f_out.setAttribute("ensino_cnt", row["ensino_cnt"])
            f_out.setAttribute("saude_cnt", row["saude_cnt"])
            f_out.setAttribute("restricao_flag", row["restricao_flag"])
            f_out.setAttribute("restricao_desc", row["restricao_desc"])
            f_out.setAttribute("conflito_excl", row["conflito_excl"])
            f_out.setAttribute("loja_conflito", row["loja_conflito"])
            f_out.setAttribute("dist_loja_prox_m", row["dist_loja_prox_m"])
            f_out.setAttribute("pea_dia", row["pea_dia"])
            f_out.setAttribute("pop_res", row["pop_res"])
            f_out.setAttribute("dens_hab_ha", row["dens_hab_ha"])
            f_out.setAttribute("renda_media", row["renda_media"])
            f_out.setAttribute("renda_mediana", row["renda_mediana"])
            f_out.setAttribute("massa_renda_mes", row["massa_renda_mes"])
            f_out.setAttribute("razao_med_mediana", row["razao_med_mediana"])
            f_out.setAttribute("moradores_dom", row["moradores_dom"])
            f_out.setAttribute("dom_ocup", row["dom_ocup"])
            f_out.setAttribute("dom_temp", row["dom_temp"])
            f_out.setAttribute("dom_vagos", row["dom_vagos"])
            f_out.setAttribute("pop_0_14", row["pop_0_14"])
            f_out.setAttribute("pop_15_59", row["pop_15_59"])
            f_out.setAttribute("pop_60_mais", row["pop_60_mais"])
            f_out.setAttribute("ind_envelhec", row["ind_envelhec"])
            f_out.setAttribute("classe_socio", row["classe_socio"])
            f_out.setAttribute("classe_abep", row["classe_abep"])
            f_out.setAttribute("classe_fgv", row["classe_fgv"])
            f_out.setAttribute("aderencia_pct", row["aderencia_pct"])
            f_out.setAttribute("alerta_armadilha1", row["alerta_armadilha1"])
            f_out.setAttribute("cluster_nome", row["cluster_nome"])
            f_out.setAttribute("pois_cnt", row["pois_cnt"])
            f_out.setAttribute("concorrentes", row["concorrentes"])
            f_out.setAttribute("huff_demanda", row["huff_demanda"])
            f_out.setAttribute("huff_share_pct", row["huff_share_pct"])
            f_out.setAttribute("ganho_liquido", row["ganho_liquido"])
            f_out.setAttribute("canibalizacao_pct", row["canibalizacao_pct"])
            f_out.setAttribute("receita_est_mes", row["receita_est_mes"])
            f_out.setAttribute("maxcap_demanda", row["maxcap_demanda"])
            f_out.setAttribute("similaridade", row["similaridade"])
            f_out.setAttribute("street_view_url", row["street_view_url"])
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

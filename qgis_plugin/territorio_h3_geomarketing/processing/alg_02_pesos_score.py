# -*- coding: utf-8 -*-
"""
Algoritmo 1B — Score Multicritério (AHP / PCA / OLS / Manual), K-Means & Áreas Brancas
Estágio 1 (Macroterritorial): calcula o índice de potencial 0–100 de cada célula da grade
com rastreabilidade científica dos pesos (Roig-Tierno et al., 2013; Dantas, 2021), segmenta
o território em 4 clusters K-Means e destaca Áreas Brancas fora do raio da rede atual.
"""

import json
import numpy as np
from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import (
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
    QgsSpatialIndex,
)

from ..core.math_models import (
    calculate_ahp_weights,
    calculate_ols_weights,
    calculate_pca_weights,
    deterministic_kmeans,
    fisher_jenks_breaks,
    minmax_normalize,
    percentile_normalize,
)
from ..core.qgis_compat import T_DBL, T_INT, T_STR, make_field, resolve_sirgas_utm_crs, safe_float


BUSINESS_PRESETS = [
    "Personalizado (usar parâmetros manuais / AHP / PCA / OLS abaixo)",
    "Creche / Escola Infantil (Residente · Famílias · Evitar concorrência)",
    "Lanchonete / Hot Dog (Híbrido · Alto fluxo & POIs · Confrontar)",
    "Academia de Bairro (Residente · Renda & Moradores · Evitar concorrência)",
    "Cafeteria / Padaria (PEA-Dia · Renda & Fluxo · Evitar concorrência)",
    "Farmácia / Drogaria (Híbrido · Fluxo & POIs · Confrontar)",
    "Mercado / Conveniência (Residente · Baixa concorrência · Evitar)",
]

# Mapeamento (demog_idx, comp_idx, [w_demog, w_income, w_pois, w_comp], rotulo)
# demog_idx: 0=PEA-Dia, 1=Residente, 2=Hibrido | comp_idx: 0=Evitar, 1=Confrontar
BUSINESS_PRESET_CONFIGS = {
    1: (1, 0, [0.47, 0.18, 0.12, 0.23], "Perfil: Creche / Escola Infantil"),
    2: (2, 1, [0.31, 0.13, 0.37, 0.19], "Perfil: Lanchonete / Hot Dog"),
    3: (1, 0, [0.39, 0.28, 0.11, 0.22], "Perfil: Academia de Bairro"),
    4: (0, 0, [0.28, 0.33, 0.28, 0.11], "Perfil: Cafeteria / Padaria"),
    5: (2, 1, [0.33, 0.20, 0.27, 0.20], "Perfil: Farmácia / Drogaria"),
    6: (1, 0, [0.41, 0.18, 0.18, 0.23], "Perfil: Mercado / Conveniência"),
}

WEIGHT_MODES = [
    "AHP — Matriz Par-a-Par (Saaty / Roig-Tierno et al., 2013)",
    "PCA — Componentes Principais Automático (Dantas, 2021)",
    "Regressão OLS — Calibrado em Lojas Existentes (Faturamento)",
    "Manual — Pesos Explícitos Informados",
]

DEMOG_BASES = [
    "PEA-Dia (Fluxo diurno / passagem — cafeterias, farmácias)",
    "População Residente (Vizinhança recorrente — academias, mercados)",
    "Híbrido (50% PEA-Dia + 50% Residente)",
]

COMP_POLARITY = [
    "Evitar saturação (menos concorrentes = maior score)",
    "Confrontar / Aglomerar (mais concorrentes = maior atração — Hotelling)",
]

NORM_MODES = [
    "Percentil OCDE/JRC (robusto a outliers)",
    "Min-Max Linear (0–100)",
]

CLUSTER_NAMES = [
    "Cluster 1 · Polo de Alto Potencial",
    "Cluster 2 · Eixo Residencial Qualificado",
    "Cluster 3 · Fluxo Comercial Popular",
    "Cluster 4 · Expansão / Baixa Densidade",
]

DEFAULT_AHP_JSON = json.dumps(
    [
        [1, 1.5, 2, 3],
        [0.6667, 1, 1.5, 2],
        [0.5, 0.6667, 1, 1.5],
        [0.3333, 0.5, 0.6667, 1],
    ]
)


class PesosScoreMulticriterioAlgorithm(QgsProcessingAlgorithm):
    INPUT_GRID = "INPUT_GRID"
    BUSINESS_PRESET = "BUSINESS_PRESET"
    INPUT_STORES = "INPUT_STORES"
    FIELD_STORE_REVENUE = "FIELD_STORE_REVENUE"
    DEMOG_BASE = "DEMOG_BASE"
    WEIGHT_MODE = "WEIGHT_MODE"
    NORM_MODE = "NORM_MODE"
    COMP_MODE = "COMP_MODE"
    AHP_MATRIX_JSON = "AHP_MATRIX_JSON"
    W_DEMOG = "W_DEMOG"
    W_INCOME = "W_INCOME"
    W_POIS = "W_POIS"
    W_COMP = "W_COMP"
    W_ACCESS = "W_ACCESS"
    WHITESPACE_RADIUS_M = "WHITESPACE_RADIUS_M"
    WHITESPACE_MIN_SCORE = "WHITESPACE_MIN_SCORE"
    OUTPUT = "OUTPUT"

    def tr(self, text):
        return QCoreApplication.translate("PesosScoreMulticriterioAlgorithm", text)

    def name(self):
        return "pesos_score"

    def displayName(self):
        return self.tr("1B · Score Multicritério (AHP / PCA / OLS) & K-Means")

    def group(self):
        return self.tr("Estágio 1 — Triagem Macroterritorial")

    def groupId(self):
        return "estagio_1_macro"

    def shortHelpString(self):
        return self.tr(
            "Calcula o Score Territorial (0–100) sobre a Grade Hexagonal gerada no passo 1A. "
            "Permite obter pesos via AHP (com validação automática da Razão de Consistência CR < 0,10), "
            "PCA (Dantas, 2021), Regressão OLS em lojas existentes ou Manual. Também executa "
            "segmentação K-Means (4 clusters), calcula classes Fisher-Jenks e sinaliza Áreas Brancas."
        )

    def createInstance(self):
        return PesosScoreMulticriterioAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_GRID,
                self.tr("Grade Hexagonal (saída do Algoritmo 1A)"),
                [QgsProcessing.TypeVectorPolygon],
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.BUSINESS_PRESET,
                self.tr("Perfil Pronto de Negócio (Opcional — facilita para iniciantes)"),
                options=BUSINESS_PRESETS,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.DEMOG_BASE,
                self.tr("Base Demográfica da Análise (Armadilha 1)"),
                options=DEMOG_BASES,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.WEIGHT_MODE,
                self.tr("Método Científico de Obtenção dos Pesos"),
                options=WEIGHT_MODES,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.COMP_MODE,
                self.tr("Polaridade da Concorrência"),
                options=COMP_POLARITY,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.NORM_MODE,
                self.tr("Método de Normalização dos Indicadores (OCDE/JRC)"),
                options=NORM_MODES,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.AHP_MATRIX_JSON,
                self.tr("Matriz AHP 4x4 JSON [Demografia, Renda, POIs, Concorrência]"),
                defaultValue=DEFAULT_AHP_JSON,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_STORES,
                self.tr("Lojas Próprias Existentes (para OLS e Áreas Brancas)"),
                [QgsProcessing.TypeVectorPoint],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.FIELD_STORE_REVENUE,
                self.tr("Campo de Faturamento Mensal das Lojas (para OLS)"),
                parentLayerParameterName=self.INPUT_STORES,
                type=QgsProcessingParameterField.Numeric,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.W_DEMOG,
                self.tr("Peso Manual — Demografia (%)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=35.0,
                minValue=0.0,
                maxValue=100.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.W_INCOME,
                self.tr("Peso Manual — Renda / Aderência (%)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=30.0,
                minValue=0.0,
                maxValue=100.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.W_POIS,
                self.tr("Peso Manual — POIs / Polos Geradores (%)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=20.0,
                minValue=0.0,
                maxValue=100.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.W_COMP,
                self.tr("Peso Manual — Concorrência (%)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=15.0,
                minValue=0.0,
                maxValue=100.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.W_ACCESS,
                self.tr("Peso Acessibilidade Viária — 5º critério (%, usado se houver vias)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=10.0,
                minValue=0.0,
                maxValue=50.0,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.WHITESPACE_RADIUS_M,
                self.tr("Raio de Cobertura das Lojas Atuais p/ Áreas Brancas (m)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=1500.0,
                minValue=100.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.WHITESPACE_MIN_SCORE,
                self.tr("Score Mínimo para classificar Área Branca (0–100)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=65.0,
                minValue=0.0,
                maxValue=100.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                self.tr("Grade Hexagonal — Score, Clusters K-Means & Áreas Brancas"),
                QgsProcessing.TypeVectorPolygon,
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        grid_source = self.parameterAsSource(parameters, self.INPUT_GRID, context)
        preset_idx = self.parameterAsEnum(parameters, self.BUSINESS_PRESET, context)
        stores_source = self.parameterAsSource(parameters, self.INPUT_STORES, context)
        rev_field = self.parameterAsString(parameters, self.FIELD_STORE_REVENUE, context)
        demog_idx = self.parameterAsEnum(parameters, self.DEMOG_BASE, context)
        weight_idx = self.parameterAsEnum(parameters, self.WEIGHT_MODE, context)
        norm_idx = self.parameterAsEnum(parameters, self.NORM_MODE, context)
        comp_idx = self.parameterAsEnum(parameters, self.COMP_MODE, context)
        ahp_raw = self.parameterAsString(parameters, self.AHP_MATRIX_JSON, context)
        w_access = self.parameterAsDouble(parameters, self.W_ACCESS, context)
        ws_radius = self.parameterAsDouble(parameters, self.WHITESPACE_RADIUS_M, context)
        ws_min_score = self.parameterAsDouble(parameters, self.WHITESPACE_MIN_SCORE, context)

        preset_weights = None
        preset_label = None
        if preset_idx in BUSINESS_PRESET_CONFIGS:
            demog_idx, comp_idx, preset_weights, preset_label = BUSINESS_PRESET_CONFIGS[preset_idx]
            feedback.pushInfo(
                f"Aplicando {preset_label} -> Base={DEMOG_BASES[demog_idx]} | "
                f"Concorrência={COMP_POLARITY[comp_idx]} | "
                f"Pesos={[round(w * 100, 1) for w in preset_weights]}%"
            )

        feats = list(grid_source.getFeatures())
        if not feats:
            feedback.reportError("A camada de grade de entrada está vazia.")
            return {}

        tctx = context.transformContext()
        orig_crs = grid_source.sourceCrs()
        work_crs = resolve_sirgas_utm_crs(grid_source.sourceExtent(), orig_crs, tctx)
        to_work_grid = QgsCoordinateTransform(orig_crs, work_crs, tctx) if orig_crs != work_crs else None

        in_field_names = set(grid_source.fields().names())
        demog_vals, inc_vals, pois_vals, comp_vals = [], [], [], []
        grid_work_geoms = []
        grid_idx = QgsSpatialIndex()
        for idx_f, f in enumerate(feats):
            g_w = QgsGeometry(f.geometry())
            if to_work_grid is not None:
                g_w.transform(to_work_grid)
            grid_work_geoms.append(g_w)
            f_clone = QgsFeature(idx_f)
            f_clone.setGeometry(g_w)
            grid_idx.addFeature(f_clone)

            pop = (safe_float(f["pop_res"]) or 0.0) if "pop_res" in in_field_names else 0.0
            pea = (safe_float(f["pea_dia"]) or 0.0) if "pea_dia" in in_field_names else pop
            if demog_idx == 0:
                demog_vals.append(pea)
            elif demog_idx == 1:
                demog_vals.append(pop)
            else:
                demog_vals.append(0.5 * pea + 0.5 * pop)

            inc_vals.append((safe_float(f["renda_media"]) or 0.0) if "renda_media" in in_field_names else 0.0)
            pois_vals.append((safe_float(f["pois_cnt"]) or 0.0) if "pois_cnt" in in_field_names else 0.0)
            comp_vals.append((safe_float(f["conc_cnt"]) or 0.0) if "conc_cnt" in in_field_names else 0.0)

        norm_fn = percentile_normalize if norm_idx == 0 else minmax_normalize
        norm_label = "Percentil OCDE/JRC" if norm_idx == 0 else "Min-Max"
        n_demog = norm_fn(demog_vals)
        n_inc = norm_fn(inc_vals)
        n_pois = norm_fn(pois_vals)
        n_comp = norm_fn(comp_vals, invert=(comp_idx == 0))

        feat_matrix = np.column_stack([n_demog, n_inc, n_pois, n_comp])

        # Cálculo de pesos conforme perfil pronto ou método científico selecionado
        method_label = ""
        if preset_weights is not None:
            weights = preset_weights
            method_label = preset_label or "Perfil de Negócio"
        elif weight_idx == 0:  # AHP
            try:
                matrix = json.loads(ahp_raw) if ahp_raw else json.loads(DEFAULT_AHP_JSON)
            except (ValueError, TypeError) as exc:
                raise QgsProcessingException(f"Matriz AHP JSON inválida: {exc}")
            ahp = calculate_ahp_weights(matrix)
            weights = ahp["weights"]
            method_label = f"AHP (CR={ahp['cr']:.3f})"
            feedback.pushInfo(
                f"AHP calculado: pesos={[round(w*100,1) for w in weights]}% | "
                f"lambda_max={ahp['lambda_max']} | CR={ahp['cr']}"
            )
            if not ahp["is_consistent"]:
                feedback.pushWarning(
                    f"Matriz AHP inconsistente (CR={ahp['cr']} >= 0.10) — revise os julgamentos par-a-par."
                )
        elif weight_idx == 1:  # PCA
            pca = calculate_pca_weights(feat_matrix)
            weights = pca["weights"]
            method_label = f"PCA (VarPC1={pca['explained_variance_ratio']*100:.1f}%)"
            feedback.pushInfo(
                f"PCA (Dantas, 2021): pesos={[round(w*100,1) for w in weights]}% | "
                f"variância explicada PC1={pca['explained_variance_ratio']*100:.1f}%"
            )
        elif weight_idx == 2 and stores_source is not None and rev_field:  # OLS
            xform = (
                QgsCoordinateTransform(stores_source.sourceCrs(), work_crs, tctx)
                if stores_source.sourceCrs() != work_crs
                else None
            )
            store_x, store_y = [], []
            for sf in stores_source.getFeatures():
                rev_val = safe_float(sf[rev_field])
                if not sf.hasGeometry() or rev_val is None:
                    continue
                sg = QgsGeometry(sf.geometry())
                if xform:
                    sg.transform(xform)
                for idx_f in grid_idx.intersects(sg.boundingBox()):
                    if grid_work_geoms[idx_f].intersects(sg):
                        store_x.append(feat_matrix[idx_f])
                        store_y.append(rev_val)
                        break
            ols = calculate_ols_weights(store_x, store_y)
            weights = ols["weights"]
            method_label = f"OLS (R2={ols['r2']:.2f})"
            feedback.pushInfo(f"Regressão OLS calibrada em {len(store_y)} lojas: R²={ols['r2']} | pesos={weights}")
            if ols.get("warning"):
                feedback.pushWarning(str(ols["warning"]))
        else:  # Manual
            raw_w = [
                self.parameterAsDouble(parameters, self.W_DEMOG, context),
                self.parameterAsDouble(parameters, self.W_INCOME, context),
                self.parameterAsDouble(parameters, self.W_POIS, context),
                self.parameterAsDouble(parameters, self.W_COMP, context),
            ]
            s = sum(raw_w)
            weights = [w / s for w in raw_w] if s > 0 else [0.25, 0.25, 0.25, 0.25]
            method_label = "Manual"
            feedback.pushInfo(f"Pesos manuais normalizados: {[round(w*100,1) for w in weights]}%")

        w_vec = np.asarray(weights, dtype=np.float64)
        scores_4 = np.clip(feat_matrix @ w_vec, 0.0, 100.0)

        # 5º Critério opcional — Acessibilidade Viária (zero imputação quando ausente)
        sc_acess_list: list = [None] * len(feats)
        has_access_data = False
        if "dist_via_m" in in_field_names and w_access > 0:
            valid_idx = []
            valid_dists = []
            for idx_f, f in enumerate(feats):
                dv = safe_float(f["dist_via_m"])
                if dv is not None and dv >= 0.0:
                    valid_idx.append(idx_f)
                    valid_dists.append(dv)
            if valid_idx:
                has_access_data = True
                norm_acess = norm_fn(valid_dists, invert=True)
                for pos, idx_f in enumerate(valid_idx):
                    sc_acess_list[idx_f] = round(float(norm_acess[pos]), 1)
                alpha = max(0.0, min(0.5, float(w_access) / 100.0))
                scores = np.array(scores_4, copy=True)
                for pos, idx_f in enumerate(valid_idx):
                    scores[idx_f] = (1.0 - alpha) * scores_4[idx_f] + alpha * float(norm_acess[pos])
                scores = np.clip(scores, 0.0, 100.0)
                method_label = f"{method_label} + Acessib. {w_access:.0f}%"
                feedback.pushInfo(
                    f"5º critério Acessibilidade Viária ativo ({len(valid_idx)} células, peso {w_access:.0f}%)."
                )
            else:
                scores = scores_4
        else:
            scores = scores_4

        score_pctils = percentile_normalize(scores.tolist())

        # Clusterização K-Means determinística (4 arquétipos)
        cluster_ids, _ = deterministic_kmeans(feat_matrix, k=4)

        # Quebras naturais Fisher-Jenks 1D (5 classes)
        jenks_breaks = fisher_jenks_breaks(scores.tolist(), n_classes=5)
        feedback.pushInfo(f"Quebras Naturais Fisher-Jenks (Score 0-100): {jenks_breaks}")

        # Coordenadas das lojas atuais em work_crs métrico (SIRGAS 2000 UTM) p/ Áreas Brancas
        store_geoms = []
        if stores_source is not None:
            xform = (
                QgsCoordinateTransform(stores_source.sourceCrs(), work_crs, tctx)
                if stores_source.sourceCrs() != work_crs
                else None
            )
            for sf in stores_source.getFeatures():
                if not sf.hasGeometry():
                    continue
                sg = QgsGeometry(sf.geometry())
                if xform:
                    sg.transform(xform)
                store_geoms.append(sg)

        out_fields = QgsFields(grid_source.fields())
        for name, qtype in [
            ("score_h3", T_DBL),
            ("score_pctil", T_DBL),
            ("norm_metodo", T_STR),
            ("sc_demog", T_DBL),
            ("sc_renda", T_DBL),
            ("sc_pois", T_DBL),
            ("sc_comp", T_DBL),
            ("sc_acess", T_DBL),
            ("classe_jenks", T_INT),
            ("cluster_id", T_INT),
            ("cluster_nome", T_STR),
            ("area_branca", T_INT),
            ("dist_loja_m", T_DBL),
            ("metodo_pesos", T_STR),
        ]:
            if out_fields.indexFromName(name) == -1:
                out_fields.append(make_field(name, qtype))

        sink, dest_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, out_fields, grid_source.wkbType(), orig_crs
        )

        orig_field_names = grid_source.fields().names()
        total = len(feats)
        for i, feat in enumerate(feats):
            if feedback.isCanceled():
                break

            sc = round(float(scores[i]), 2)
            j_class = 1
            for b_idx in range(1, len(jenks_breaks)):
                if sc >= jenks_breaks[b_idx - 1]:
                    j_class = b_idx
            c_id = int(cluster_ids[i])
            c_name = CLUSTER_NAMES[c_id] if c_id < len(CLUSTER_NAMES) else f"Cluster {c_id + 1}"

            centroid = grid_work_geoms[i].centroid()
            if store_geoms:
                min_d_m = min(centroid.distance(sg) for sg in store_geoms)
            else:
                min_d_m = 99999.0

            is_white_space = 1 if (sc >= ws_min_score and min_d_m >= ws_radius) else 0

            new_feat = QgsFeature(out_fields)
            new_feat.setGeometry(feat.geometry())
            for col in orig_field_names:
                new_feat.setAttribute(col, feat[col])
            new_feat.setAttribute("score_h3", sc)
            new_feat.setAttribute("score_pctil", round(float(score_pctils[i]), 1))
            new_feat.setAttribute("norm_metodo", norm_label)
            new_feat.setAttribute("sc_demog", round(float(n_demog[i]), 1))
            new_feat.setAttribute("sc_renda", round(float(n_inc[i]), 1))
            new_feat.setAttribute("sc_pois", round(float(n_pois[i]), 1))
            new_feat.setAttribute("sc_comp", round(float(n_comp[i]), 1))
            new_feat.setAttribute("sc_acess", sc_acess_list[i] if has_access_data else None)
            new_feat.setAttribute("classe_jenks", j_class)
            new_feat.setAttribute("cluster_id", c_id + 1)
            new_feat.setAttribute("cluster_nome", c_name)
            new_feat.setAttribute("area_branca", is_white_space)
            new_feat.setAttribute("dist_loja_m", round(min_d_m, 1))
            new_feat.setAttribute("metodo_pesos", method_label)
            sink.addFeature(new_feat, QgsFeatureSink.FastInsert)
            feedback.setProgress(int((i + 1) / total * 100))

        return {self.OUTPUT: dest_id}

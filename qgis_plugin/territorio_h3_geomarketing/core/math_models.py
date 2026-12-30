# -*- coding: utf-8 -*-
"""
Motor Matemático de Geomarketing (NumPy puro — sem dependência de scipy/sklearn).

Implementa modelos validados pela literatura científica:
- Critérios socioeconômicos brasileiros: ABEP (Critério Brasil) e FGV Social (2024)
- AHP (Saaty, 1980; Roig-Tierno et al., 2013) com autovetor principal e Razão de Consistência (CR)
- PCA (Dantas, 2021) via decomposição espectral da matriz de correlação
- Regressão OLS calibrada em lojas existentes
- Clusterização K-Means determinística multiatributos
- Modelo Probabilístico de Huff (1963) (Montejano & Cruz Bello, 2018; Baviera-Puig et al., 2016)
- Captura Máxima Competitiva — MaxCap / ILACS (Goodchild, 1984; ReVelle, 1986)
- Comparador de Similaridade (distância euclidiana padronizada)
- Quebras Naturais de Fisher-Jenks 1D
"""

from typing import Dict, List, Sequence, Tuple
import math
import numpy as np


# Índice Aleatório (RI) de Saaty para matrizes de ordem n = 1..10
SAATY_RI = {
    1: 0.00,
    2: 0.00,
    3: 0.58,
    4: 0.90,
    5: 1.12,
    6: 1.24,
    7: 1.32,
    8: 1.41,
    9: 1.45,
    10: 1.49,
}

# Faixas de renda média domiciliar mensal (R$) usadas como proxy para ABEP e FGV Social 2024
ABEP_THRESHOLDS = [
    ("A", 21826.0),
    ("B1", 10361.0),
    ("B2", 5755.0),
    ("C1", 3276.0),
    ("C2", 1965.0),
    ("DE", 0.0),
]

FGV_THRESHOLDS = [
    ("A", 22000.0),
    ("B", 7100.0),
    ("C", 2900.0),
    ("D", 1450.0),
    ("E", 0.0),
]


def classify_abep(avg_income_brl: float) -> str:
    """Classifica a renda média domiciliar (R$) na faixa equivalente ABEP (6 grupos)."""
    for label, threshold in ABEP_THRESHOLDS:
        if avg_income_brl >= threshold:
            return label
    return "DE"


def classify_fgv(avg_income_brl: float) -> str:
    """Classifica a renda média domiciliar (R$) no critério FGV Social 2024 (5 grupos)."""
    for label, threshold in FGV_THRESHOLDS:
        if avg_income_brl >= threshold:
            return label
    return "E"


def compute_pea_dia(
    resident_pop: float,
    pois_count: float,
    commercial_weight: float = 18.0,
    inactive_share: float = 0.42,
) -> float:
    """
    Estima a População Economicamente Ativa Diurna (PEA-Dia):
    trabalhadores atraídos por estabelecimentos/polos (CNEFE/OSM) + parcela residente
    que permanece no bairro durante o horário comercial.
    """
    workers = max(0.0, float(pois_count)) * commercial_weight
    daytime_residents = max(0.0, float(resident_pop)) * inactive_share
    return round(workers + daytime_residents, 1)


def compute_target_alignment_pct(
    avg_income_brl: float,
    target_min_income: float = 3500.0,
    target_max_income: float = 25000.0,
) -> float:
    """
    Calcula o percentual de aderência (0–100%) de uma célula à faixa de renda-alvo.
    Evita a Armadilha 1 (confundir densidade bruta com potencial aderente).
    """
    if avg_income_brl <= 0:
        return 0.0
    if target_min_income <= avg_income_brl <= target_max_income:
        return 92.0
    if avg_income_brl < target_min_income:
        ratio = avg_income_brl / max(target_min_income, 1.0)
        return round(max(8.0, min(88.0, ratio * 85.0)), 1)
    # Renda acima do teto do público-alvo (ex.: negócio popular em bairro de altíssima renda)
    ratio = target_max_income / max(avg_income_brl, 1.0)
    return round(max(15.0, min(88.0, ratio * 88.0)), 1)


def minmax_normalize(values: Sequence[float], invert: bool = False) -> np.ndarray:
    """Normaliza vetor numérico para a escala [0, 100]."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return arr
    vmin = float(np.nanmin(arr))
    vmax = float(np.nanmax(arr))
    if math.isclose(vmax, vmin):
        norm = np.full_like(arr, 50.0)
    else:
        norm = (arr - vmin) / (vmax - vmin) * 100.0
    norm = np.nan_to_num(norm, nan=0.0, posinf=100.0, neginf=0.0)
    return 100.0 - norm if invert else norm


def percentile_normalize(values: Sequence[float], invert: bool = False) -> np.ndarray:
    """
    Normalização por percentil (metodologia OCDE/JRC) em NumPy puro para escala [0, 100].
    Robusta a outliers extremos; usa ranking médio em empates.
    Vetor constante ou unitário retorna 50.0.
    """
    arr = np.asarray(values, dtype=np.float64)
    n = arr.size
    if n == 0:
        return arr
    clean = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    if n == 1 or math.isclose(float(np.max(clean)), float(np.min(clean))):
        return np.full_like(clean, 50.0)

    order = np.argsort(clean, kind="mergesort")
    ranks = np.empty(n, dtype=np.float64)
    i = 0
    while i < n:
        j = i
        val = clean[order[i]]
        while j + 1 < n and clean[order[j + 1]] == val:
            j += 1
        avg_rank = 0.5 * (i + j)
        ranks[order[i : j + 1]] = avg_rank
        i = j + 1

    pct = (ranks / float(n - 1)) * 100.0
    return 100.0 - pct if invert else pct


def calculate_ahp_weights(pairwise_matrix: Sequence[Sequence[float]]) -> Dict[str, object]:
    """
    Calcula pesos via Analytic Hierarchy Process (AHP — Saaty, 1980; Roig-Tierno et al., 2013).

    Parâmetros
    ----------
    pairwise_matrix : matriz quadrada n x n positiva recíproca (a_ij = 1 / a_ji).

    Retorno
    -------
    dict com:
      - weights: lista normalizada somando 1.0
      - lambda_max: maior autovalor
      - ci: Índice de Consistência
      - cr: Razão de Consistência (recomendado < 0.10)
      - is_consistent: bool (cr < 0.10)
    """
    mat = np.asarray(pairwise_matrix, dtype=np.float64)
    if mat.ndim != 2 or mat.shape[0] != mat.shape[1]:
        raise ValueError("A matriz AHP deve ser quadrada (n x n).")
    n = mat.shape[0]
    if n < 2:
        return {"weights": [1.0], "lambda_max": 1.0, "ci": 0.0, "cr": 0.0, "is_consistent": True}

    # Método da potência (robusto e sem valores complexos) para o autovetor principal
    w = np.ones(n, dtype=np.float64) / n
    for _ in range(200):
        w_next = mat @ w
        s = float(np.sum(w_next))
        if s <= 0:
            break
        w_next = w_next / s
        if np.max(np.abs(w_next - w)) < 1e-10:
            w = w_next
            break
        w = w_next

    aw = mat @ w
    lambda_max = float(np.mean(aw / np.maximum(w, 1e-12)))
    ci = max(0.0, (lambda_max - n) / (n - 1)) if n > 1 else 0.0
    ri = SAATY_RI.get(n, 1.49)
    cr = (ci / ri) if ri > 0 else 0.0

    return {
        "weights": [round(float(x), 6) for x in w],
        "lambda_max": round(lambda_max, 4),
        "ci": round(ci, 4),
        "cr": round(cr, 4),
        "is_consistent": bool(cr < 0.10),
    }


def calculate_pca_weights(feature_matrix: Sequence[Sequence[float]]) -> Dict[str, object]:
    """
    Extrai pesos objetivos a partir da Análise de Componentes Principais (PCA — Dantas, 2021).
    Usa decomposição espectral da matriz de correlação das variáveis padronizadas (z-score).
    """
    x = np.asarray(feature_matrix, dtype=np.float64)
    if x.ndim != 2 or x.shape[0] < 3:
        k = x.shape[1] if x.ndim == 2 and x.shape[1] > 0 else 1
        return {
            "weights": [round(1.0 / k, 6)] * k,
            "explained_variance_ratio": 1.0,
            "loadings_pc1": [round(1.0 / math.sqrt(k), 4)] * k,
        }

    means = np.mean(x, axis=0)
    stds = np.std(x, axis=0)
    stds_safe = np.where(stds < 1e-12, 1.0, stds)
    z = (x - means) / stds_safe

    corr = np.corrcoef(z, rowvar=False)
    corr = np.nan_to_num(corr, nan=0.0)
    np.fill_diagonal(corr, 1.0)

    eigvals, eigvecs = np.linalg.eigh(corr)
    order = np.argsort(eigvals)[::-1]
    eigvals = np.maximum(eigvals[order], 0.0)
    eigvecs = eigvecs[:, order]

    pc1 = np.abs(eigvecs[:, 0])
    total = float(np.sum(pc1))
    weights = (pc1 / total) if total > 0 else np.full(x.shape[1], 1.0 / x.shape[1])
    var_ratio = float(eigvals[0] / max(float(np.sum(eigvals)), 1e-12))

    return {
        "weights": [round(float(w), 6) for w in weights],
        "explained_variance_ratio": round(var_ratio, 4),
        "loadings_pc1": [round(float(v), 4) for v in eigvecs[:, 0]],
    }


def calculate_ols_weights(
    store_features: Sequence[Sequence[float]],
    store_revenues: Sequence[float],
) -> Dict[str, object]:
    """
    Calibra pesos empiricamente via Mínimos Quadrados Ordinários (OLS) sobre variáveis
    padronizadas (betas padronizados) das lojas existentes com faturamento conhecido.
    """
    x = np.asarray(store_features, dtype=np.float64)
    y = np.asarray(store_revenues, dtype=np.float64)
    n, k = x.shape if x.ndim == 2 else (0, 1)
    if n < max(3, k):
        return {
            "weights": [round(1.0 / k, 6)] * k,
            "r2": 0.0,
            "betas": [0.0] * k,
            "warning": f"Amostra insuficiente ({n} lojas); aplicando pesos uniformes.",
        }

    x_std = (x - np.mean(x, axis=0)) / np.where(np.std(x, axis=0) < 1e-12, 1.0, np.std(x, axis=0))
    y_std_denom = float(np.std(y))
    y_std = (y - np.mean(y)) / (y_std_denom if y_std_denom > 1e-12 else 1.0)

    design = np.column_stack([np.ones(n), x_std])
    coef, *_ = np.linalg.lstsq(design, y_std, rcond=None)
    betas = coef[1:]

    y_pred = design @ coef
    ss_res = float(np.sum((y_std - y_pred) ** 2))
    ss_tot = float(np.sum((y_std - np.mean(y_std)) ** 2))
    r2 = max(0.0, 1.0 - (ss_res / ss_tot)) if ss_tot > 1e-12 else 0.0

    abs_b = np.abs(betas)
    denom = float(np.sum(abs_b))
    weights = (abs_b / denom) if denom > 1e-12 else np.full(k, 1.0 / k)

    return {
        "weights": [round(float(w), 6) for w in weights],
        "r2": round(r2, 4),
        "betas": [round(float(b), 4) for b in betas],
        "warning": None,
    }


def deterministic_kmeans(
    feature_matrix: Sequence[Sequence[float]],
    k: int = 4,
    max_iter: int = 40,
) -> Tuple[List[int], np.ndarray]:
    """
    Clusterização K-Means determinística em NumPy puro (inicialização por quantis do
    índice composto), garantindo reprodutibilidade total em auditorias territoriais.
    """
    x = np.asarray(feature_matrix, dtype=np.float64)
    n = x.shape[0]
    if n == 0:
        return [], np.empty((0, 0))
    k = max(1, min(k, n))

    means = np.mean(x, axis=0)
    stds = np.std(x, axis=0)
    stds = np.where(stds < 1e-12, 1.0, stds)
    z = (x - means) / stds

    # Semente determinística baseada na ordenação pelo somatório padronizado
    composite = np.sum(z, axis=1)
    order = np.argsort(composite)
    seed_indices = [int(order[int((i + 0.5) * n / k)]) for i in range(k)]
    centroids = z[seed_indices].copy()

    labels = np.zeros(n, dtype=int)
    for _ in range(max_iter):
        dists = np.linalg.norm(z[:, None, :] - centroids[None, :, :], axis=2)
        new_labels = np.argmin(dists, axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for c in range(k):
            mask = labels == c
            if np.any(mask):
                centroids[c] = np.mean(z[mask], axis=0)

    # Reordena IDs de cluster do maior índice composto para o menor (0 = Top Tier)
    cluster_strength = [float(np.mean(composite[labels == c])) if np.any(labels == c) else -1e9 for c in range(k)]
    rank_order = np.argsort(cluster_strength)[::-1]
    remap = {int(old_id): int(new_id) for new_id, old_id in enumerate(rank_order)}
    ordered_labels = [remap[int(lbl)] for lbl in labels]
    ordered_centroids = centroids[rank_order]
    return ordered_labels, ordered_centroids


def huff_probabilities(
    demand_coords: Sequence[Tuple[float, float]],
    supply_coords: Sequence[Tuple[float, float]],
    supply_attractiveness: Sequence[float],
    beta: float = 2.0,
    min_distance_m: float = 80.0,
    distance_matrix_m: np.ndarray = None,
) -> np.ndarray:
    """
    Calcula a matriz de probabilidades do Modelo Gravitacional Probabilístico de Huff (1963):

        P_ij = (S_j / T_ij^beta) / sum_k (S_k / T_ik^beta)

    Referências: Huff (1963); Montejano & Cruz Bello (2018); Baviera-Puig et al. (2016).

    Parâmetros
    ----------
    demand_coords : lista de (x, y) em metros (CRS projetado, ex.: SIRGAS 2000 UTM)
    supply_coords : lista de (x, y) em metros dos pontos de oferta (existentes + concorrentes + candidato)
    supply_attractiveness : S_j (área de venda m², nº de funcionários ou índice de atratividade)
    beta : parâmetro empírico de fricção espacial (típico: 1.5 a 2.5; padrão 2.0)
    min_distance_m : piso de impedância para evitar divisão por zero
    distance_matrix_m : matriz opcional (n_demand x n_supply) pré-calculada em rede viária OSM

    Retorno
    -------
    np.ndarray (n_demand x n_supply) com P_ij em [0, 1], somando 1.0 por linha.
    """
    n_dem = len(demand_coords)
    n_sup = len(supply_coords)
    if n_dem == 0 or n_sup == 0:
        return np.zeros((n_dem, n_sup), dtype=np.float64)

    if distance_matrix_m is not None:
        dist = np.asarray(distance_matrix_m, dtype=np.float64)
    else:
        d_arr = np.asarray(demand_coords, dtype=np.float64)
        s_arr = np.asarray(supply_coords, dtype=np.float64)
        diff = d_arr[:, None, :] - s_arr[None, :, :]
        dist = np.sqrt(np.sum(diff ** 2, axis=2))

    dist = np.maximum(dist, float(min_distance_m))
    attr = np.maximum(np.asarray(supply_attractiveness, dtype=np.float64), 0.01)

    utility = attr[None, :] / np.power(dist, float(beta))
    row_sums = np.sum(utility, axis=1, keepdims=True)
    probs = np.divide(utility, np.where(row_sums > 0, row_sums, 1.0))
    return probs


def evaluate_huff_candidate_impact(
    demand_coords: Sequence[Tuple[float, float]],
    demand_weights: Sequence[float],
    existing_own_coords: Sequence[Tuple[float, float]],
    existing_own_attr: Sequence[float],
    competitor_coords: Sequence[Tuple[float, float]],
    competitor_attr: Sequence[float],
    candidate_coord: Tuple[float, float],
    candidate_attr: float,
    beta: float = 2.0,
    precomputed_own_before: float = None,
) -> Dict[str, float]:
    """
    Simula cenário Antes vs. Depois da entrada de um ponto candidato no Modelo de Huff,
    separando:
      - demanda total capturada pelo novo ponto;
      - ganho líquido de mercado (roubado dos concorrentes);
      - canibalização sobre lojas próprias existentes (% da captura do candidato).
    """
    dem_w = np.asarray(demand_weights, dtype=np.float64)
    total_market = float(np.sum(dem_w))
    if total_market <= 0:
        return {
            "captured_demand": 0.0,
            "market_share_pct": 0.0,
            "net_network_gain": 0.0,
            "cannibalized_demand": 0.0,
            "cannibalization_pct": 0.0,
            "network_share_before_pct": 0.0,
            "network_share_after_pct": 0.0,
        }

    n_own = len(existing_own_coords)
    base_coords = list(existing_own_coords) + list(competitor_coords)
    base_attr = list(existing_own_attr) + list(competitor_attr)

    if precomputed_own_before is not None:
        own_before = float(precomputed_own_before)
    elif base_coords:
        probs_before = huff_probabilities(demand_coords, base_coords, base_attr, beta=beta)
        own_before = float(np.sum(probs_before[:, :n_own] * dem_w[:, None])) if n_own > 0 else 0.0
    else:
        own_before = 0.0

    after_coords = base_coords + [candidate_coord]
    after_attr = base_attr + [candidate_attr]
    probs_after = huff_probabilities(demand_coords, after_coords, after_attr, beta=beta)

    cand_idx = len(after_coords) - 1
    cand_captured = float(np.sum(probs_after[:, cand_idx] * dem_w))
    own_existing_after = float(np.sum(probs_after[:, :n_own] * dem_w[:, None])) if n_own > 0 else 0.0
    own_total_after = own_existing_after + cand_captured

    cannibalized = max(0.0, own_before - own_existing_after)
    net_gain = max(0.0, own_total_after - own_before)
    cannib_pct = (cannibalized / cand_captured * 100.0) if cand_captured > 0 else 0.0

    return {
        "captured_demand": round(cand_captured, 1),
        "market_share_pct": round(cand_captured / total_market * 100.0, 2),
        "net_network_gain": round(net_gain, 1),
        "cannibalized_demand": round(cannibalized, 1),
        "cannibalization_pct": round(cannib_pct, 2),
        "network_share_before_pct": round(own_before / total_market * 100.0, 2),
        "network_share_after_pct": round(own_total_after / total_market * 100.0, 2),
    }


def maxcap_competitive_capture(
    demand_coords: Sequence[Tuple[float, float]],
    demand_weights: Sequence[float],
    existing_coords: Sequence[Tuple[float, float]],
    candidate_coords: Sequence[Tuple[float, float]],
    max_radius_m: float = 1500.0,
) -> List[Dict[str, float]]:
    """
    Modelo de Captura Máxima Competitiva — MaxCap / ILACS (Goodchild, 1984; ReVelle, 1986;
    Montejano & Cruz Bello, 2018). Avalia cada candidato quanto à demanda dentro do raio
    máximo onde o candidato se torna a instalação mais próxima frente à oferta preexistente.
    """
    d_arr = np.asarray(demand_coords, dtype=np.float64)
    w_arr = np.asarray(demand_weights, dtype=np.float64)

    if len(existing_coords) > 0:
        e_arr = np.asarray(existing_coords, dtype=np.float64)
        diff_e = d_arr[:, None, :] - e_arr[None, :, :]
        min_existing_dist = np.min(np.sqrt(np.sum(diff_e ** 2, axis=2)), axis=1)
    else:
        min_existing_dist = np.full(len(demand_coords), np.inf)

    results = []
    for idx, c_xy in enumerate(candidate_coords):
        c_vec = np.asarray(c_xy, dtype=np.float64)
        dist_c = np.sqrt(np.sum((d_arr - c_vec[None, :]) ** 2, axis=1))
        captured_mask = (dist_c <= max_radius_m) & (dist_c < min_existing_dist)
        covered_mask = dist_c <= max_radius_m
        results.append(
            {
                "candidate_index": idx,
                "maxcap_demand": round(float(np.sum(w_arr[captured_mask])), 1),
                "total_radius_demand": round(float(np.sum(w_arr[covered_mask])), 1),
                "avg_distance_m": round(float(np.mean(dist_c[captured_mask])), 1)
                if np.any(captured_mask)
                else 0.0,
            }
        )
    return results


def similarity_scores(
    feature_matrix: Sequence[Sequence[float]],
    benchmark_vector: Sequence[float],
) -> List[float]:
    """
    Comparador de Similaridade (análogos / Douard, 2006; Montejano & Cruz, 2018):
    mede similaridade (0–100) entre cada célula/candidato e uma unidade-modelo de sucesso
    via distância euclidiana sobre atributos padronizados (z-score).
    """
    x = np.asarray(feature_matrix, dtype=np.float64)
    b = np.asarray(benchmark_vector, dtype=np.float64)
    if x.size == 0:
        return []
    means = np.mean(x, axis=0)
    stds = np.std(x, axis=0)
    stds = np.where(stds < 1e-12, 1.0, stds)

    z = (x - means) / stds
    zb = (b - means) / stds
    dists = np.linalg.norm(z - zb[None, :], axis=1)
    # Converte distância em escala [0, 100] via decaimento exponencial suave
    sims = 100.0 * np.exp(-0.45 * dists)
    return [round(float(s), 1) for s in sims]


def fisher_jenks_breaks(values: Sequence[float], n_classes: int = 5) -> List[float]:
    """
    Calcula quebras naturais ótimas de Fisher-Jenks 1D (minimiza variância intraclasse).
    Retorna lista de (n_classes + 1) limites [min, b1, b2, ..., max].
    """
    arr = sorted(float(v) for v in values if v is not None and not math.isnan(float(v)))
    n = len(arr)
    if n == 0:
        return [0.0] * (n_classes + 1)
    k = max(1, min(n_classes, len(set(arr))))
    if k == 1:
        return [arr[0], arr[-1]]

    # Subamostragem determinística se houver mais de 400 células para manter O(k*n^2) instantâneo
    if n > 400:
        idx = np.linspace(0, n - 1, 400, dtype=int)
        arr = [arr[i] for i in idx]
        n = len(arr)

    lower_class_limits = np.zeros((n + 1, k + 1), dtype=int)
    variance_combinations = np.full((n + 1, k + 1), np.inf, dtype=np.float64)

    for j in range(1, k + 1):
        lower_class_limits[1][j] = 1
        variance_combinations[1][j] = 0.0

    for l in range(2, n + 1):
        s1 = 0.0
        s2 = 0.0
        w = 0.0
        for m in range(1, l + 1):
            i3 = l - m + 1
            val = arr[i3 - 1]
            s2 += val * val
            s1 += val
            w += 1.0
            variance = s2 - (s1 * s1) / w
            i4 = i3 - 1
            if i4 != 0:
                for j in range(2, k + 1):
                    if variance_combinations[l][j] >= (variance + variance_combinations[i4][j - 1]):
                        lower_class_limits[l][j] = i3
                        variance_combinations[l][j] = variance + variance_combinations[i4][j - 1]
        lower_class_limits[l][1] = 1
        variance_combinations[l][1] = variance

    breaks = [0.0] * (k + 1)
    breaks[k] = arr[-1]
    breaks[0] = arr[0]
    count_num = k
    k_idx = n
    while count_num >= 2:
        idx_val = int(lower_class_limits[k_idx][count_num]) - 2
        breaks[count_num - 1] = arr[max(0, idx_val)]
        k_idx = int(lower_class_limits[k_idx][count_num]) - 1
        count_num -= 1
    return [round(float(b), 2) for b in breaks]

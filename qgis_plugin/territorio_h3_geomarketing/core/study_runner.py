# -*- coding: utf-8 -*-
"""
Orquestrador QGIS-Nativo desacoplado da UI (100% testável em headless e seguro em QThread).

- Estágio 1 (`run_stage1_macro`): prepara contexto real MS/SP via GeoPeterConnector e gera
  grade hexagonal + score/clusters/áreas brancas em `dados_processados/geomarketing/<slug>/`.
- Estágio 2 (`run_stage2_micro`): gera anéis de influência (Isócrona OSM quando disponível),
  sobreposições, ranking Huff/MaxCap/Similaridade, superfície Huff e dossiê HTML executivo.
- `load_results_into_project`: carrega saídas em grupo limpo na árvore do QGIS (main thread)
  aplicando automaticamente `core/styles_qml.py`.
"""

import csv
from datetime import datetime
import html as _html
from pathlib import Path
from typing import Dict, List, Optional

import processing
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsVectorFileWriter,
    QgsVectorLayer,
)

from ..infrastructure.geopeter_connector import GeoPeterConnector
from .qgis_compat import T_DBL, T_STR, READONLY_DIR_NAMES, make_field, safe_float, safe_int, safe_str
from .report_builder import build_google_maps_url, build_street_view_url
from .styles_qml import (
    apply_candidates_renderer_and_actions,
    apply_exclusivity_renderer,
    apply_huff_renderer,
    apply_overlaps_renderer,
    apply_rings_renderer,
    register_grade_named_styles,
)


def _ensure_safe_output_file(path_obj: Path) -> str:
    """
    Valida que o arquivo de saída não toca dados_brutos/fundamentais, prepara a pasta
    e evita erro OGR 'already exists' ou lock .gpkg no Windows:
    - Se livre (sem -wal/-shm), arquiva a versão anterior em `_versoes/`.
    - Se aberto/em uso no QGIS, grava em nome alternativo com timestamp.
    """
    resolved = path_obj.resolve()
    blocked = {p.lower() for p in resolved.parts} & READONLY_DIR_NAMES
    if blocked:
        raise PermissionError(f"Escrita bloqueada em pasta somente leitura ({sorted(blocked)}): {resolved}")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    if not resolved.exists():
        return str(resolved)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    wal = Path(f"{resolved}-wal")
    shm = Path(f"{resolved}-shm")
    if not wal.exists() and not shm.exists():
        versions_dir = resolved.parent / "_versoes"
        versions_dir.mkdir(parents=True, exist_ok=True)
        archived = versions_dir / f"{resolved.stem}_{stamp}{resolved.suffix}"
        counter = 2
        while archived.exists():
            archived = versions_dir / f"{resolved.stem}_{stamp}_v{counter}{resolved.suffix}"
            counter += 1
        try:
            resolved.rename(archived)
            if not resolved.exists():
                return str(resolved)
        except OSError:
            pass

    alt = resolved.parent / f"{resolved.stem}_{stamp}{resolved.suffix}"
    counter = 2
    while alt.exists():
        alt = resolved.parent / f"{resolved.stem}_{stamp}_v{counter}{resolved.suffix}"
        counter += 1
    return str(alt)


def _make_context(feedback: Optional[QgsProcessingFeedback] = None) -> tuple:
    ctx = QgsProcessingContext()
    fb = feedback if feedback is not None else QgsProcessingFeedback()
    return ctx, fb


def _load_source_if_path(item):
    """Aceita caminho str/Path ou QgsVectorLayer já existente."""
    if item is None:
        return None
    if isinstance(item, (str, Path)):
        p = Path(item)
        if not p.exists():
            return None
        vl = QgsVectorLayer(str(p), p.stem, "ogr")
        return vl if vl.isValid() else None
    return item if getattr(item, "isValid", lambda: False)() else None


def run_stage1_macro(
    uf: str,
    nome_municipio: str,
    codigo_ibge: str,
    preset_idx: int = 4,
    res_idx: int = 1,
    apenas_urbana: bool = True,
    stores_source=None,
    comp_source=None,
    dir_saida_override: Optional[Path] = None,
    criterion_idx: int = 0,
    target_min_income: float = 3500.0,
    target_max_income: float = 25000.0,
    taxa_cresc_pop: float = 0.0,
    anos_pos_2022: int = 0,
    fator_ipca: float = 1.0,
    demog_idx: int = 0,
    weight_idx: int = 0,
    norm_idx: int = 0,
    comp_idx: int = 0,
    ahp_matrix_json: str = "",
    manual_weights: tuple = (35.0, 30.0, 20.0, 15.0),
    w_access: float = 10.0,
    roads_source=None,
    restrictions_source=None,
    field_store_revenue: str = "",
    ws_radius_m: float = 1500.0,
    ws_min_score: float = 65.0,
    feedback: Optional[QgsProcessingFeedback] = None,
) -> Dict[str, object]:
    """
    Executa Estágio 1 completo (1A + 1B) usando exclusivamente dados reais de C:\\DADOS.
    Seguro para execução em QThread (não manipula QgsProject.instance()).
    """
    ctx, fb = _make_context(feedback)
    conn = GeoPeterConnector()
    fb.pushInfo(f"[1/3] Resolvendo bases de {nome_municipio}/{uf} (IBGE {codigo_ibge})...")

    extra_restr_path = str(restrictions_source) if isinstance(restrictions_source, (str, Path)) else None
    mun_ctx = conn.preparar_contexto_municipio(
        uf=uf,
        nome_municipio=nome_municipio,
        codigo_ibge=codigo_ibge,
        apenas_urbana=apenas_urbana,
        transform_context=ctx.transformContext(),
        dir_saida_override=dir_saida_override,
        extra_restrictions_path=extra_restr_path,
    )
    benchmark_renda = conn.consultar_benchmark_renda_municipio(uf, codigo_ibge)
    benchmark_renda_uf = conn.consultar_benchmark_renda_estado(uf)
    slug = mun_ctx["slug"]
    dir_saida = Path(mun_ctx["dir_saida"])
    fb.pushInfo(
        f"  CRS dinâmico: {mun_ctx['zona_utm']} (EPSG:{mun_ctx['epsg_utm']}) | "
        f"Setores: {mun_ctx['setores_count']} ({'Urbana' if mun_ctx['apenas_urbana'] else 'Total'}) | "
        f"POIs CNEFE: {mun_ctx['pois_count']}"
    )

    out_1a = _ensure_safe_output_file(dir_saida / f"01_grade_geodemanda_{slug}.gpkg")
    out_1b = _ensure_safe_output_file(dir_saida / f"02_score_territorial_{slug}.gpkg")

    stores_lyr = _load_source_if_path(stores_source)
    comp_lyr = _load_source_if_path(comp_source)
    roads_lyr = _load_source_if_path(roads_source) or _load_source_if_path(mun_ctx.get("malha_viaria_path"))
    restr_lyr = mun_ctx.get("restricoes_layer")

    fb.pushInfo("[2/3] Gerando grade hexagonal (Algoritmo 1A)...")
    params_1a = {
        "INPUT_STUDY_AREA": mun_ctx["limite_layer"],
        "INPUT_CENSUS": mun_ctx["setores_layer"],
        "FIELD_POP": mun_ctx["campo_pop"],
        "FIELD_INCOME": mun_ctx["campo_renda"],
        "INPUT_POIS": mun_ctx["pois_layer"],
        "INPUT_COMPETITORS": comp_lyr,
        "INPUT_ROADS": roads_lyr,
        "INPUT_RESTRICTIONS": restr_lyr,
        "H3_RESOLUTION": int(res_idx),
        "SOCIO_CRITERION": int(criterion_idx),
        "TARGET_MIN_INCOME": float(target_min_income),
        "TARGET_MAX_INCOME": float(target_max_income),
        "TAXA_CRESC_POP_ANUAL": float(taxa_cresc_pop),
        "ANOS_POS_2022": int(anos_pos_2022),
        "FATOR_IPCA_RENDA": float(fator_ipca),
        "OUTPUT": out_1a,
    }
    res_1a_path = processing.run("territorio_h3:grade_geodemanda", params_1a, context=ctx, feedback=fb)["OUTPUT"]
    roads_lyr = None

    w_demog, w_inc, w_pois, w_comp = (float(x) for x in manual_weights[:4])
    fb.pushInfo("[3/3] Calculando score multicritério, K-Means e Áreas Brancas (Algoritmo 1B)...")
    params_1b = {
        "INPUT_GRID": res_1a_path,
        "BUSINESS_PRESET": int(preset_idx),
        "DEMOG_BASE": int(demog_idx),
        "WEIGHT_MODE": int(weight_idx),
        "NORM_MODE": int(norm_idx),
        "COMP_MODE": int(comp_idx),
        "AHP_MATRIX_JSON": str(ahp_matrix_json or ""),
        "W_DEMOG": w_demog,
        "W_INCOME": w_inc,
        "W_POIS": w_pois,
        "W_COMP": w_comp,
        "W_ACCESS": float(w_access),
        "INPUT_STORES": stores_lyr,
        "FIELD_STORE_REVENUE": str(field_store_revenue or ""),
        "WHITESPACE_RADIUS_M": float(ws_radius_m),
        "WHITESPACE_MIN_SCORE": float(ws_min_score),
        "OUTPUT": out_1b,
    }
    res_1b_path = processing.run("territorio_h3:pesos_score", params_1b, context=ctx, feedback=fb)["OUTPUT"]

    vl_1b = QgsVectorLayer(res_1b_path, "score_check", "ogr")
    cells_count = 0
    white_space_count = 0
    valid_income_cells = 0
    top_score = 0.0
    metodo_pesos = ""
    criterio_ativo = ""
    has_access_crit = False
    restrictions_cells = 0
    top_cells = []
    if vl_1b.isValid():
        cells_count = int(vl_1b.featureCount())
        fnames = set(vl_1b.fields().names())
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        to_wgs = (
            QgsCoordinateTransform(vl_1b.crs(), wgs84, ctx.transformContext())
            if vl_1b.crs().isValid() and vl_1b.crs() != wgs84
            else None
        )
        top_candidates = []
        for ft in vl_1b.getFeatures():
            if "area_branca" in fnames and safe_int(ft["area_branca"], 0) == 1:
                white_space_count += 1
            if "sc_acess" in fnames and safe_float(ft["sc_acess"]) is not None:
                has_access_crit = True
            if "restricao_flag" in fnames and safe_int(ft["restricao_flag"], 0) == 1:
                restrictions_cells += 1
            rv = safe_float(ft["renda_media"]) if "renda_media" in fnames else None
            if rv is not None and rv > 0:
                valid_income_cells += 1
            sv = (safe_float(ft["score_h3"]) or 0.0) if "score_h3" in fnames else 0.0
            if sv > top_score:
                top_score = sv
            if not metodo_pesos and "metodo_pesos" in fnames:
                metodo_pesos = safe_str(ft["metodo_pesos"], "")
            if not criterio_ativo and "criterio_ativo" in fnames:
                criterio_ativo = safe_str(ft["criterio_ativo"], "")

            if len(top_candidates) < 3 or sv > top_candidates[-1][0]:
                pt_ll = None
                if ft.hasGeometry():
                    g = QgsGeometry(ft.geometry()).centroid()
                    if to_wgs is not None:
                        g.transform(to_wgs)
                    pt_ll = g.asPoint()
                top_candidates.append(
                    (
                        sv,
                        {
                            "h3_id": safe_str(ft["h3_id"], "") if "h3_id" in fnames else "",
                            "score_h3": round(sv, 1),
                            "score_pctil": safe_float(ft["score_pctil"]) if "score_pctil" in fnames else None,
                            "dens_hab_ha": safe_float(ft["dens_hab_ha"]) if "dens_hab_ha" in fnames else None,
                            "massa_renda_mes": safe_float(ft["massa_renda_mes"]) if "massa_renda_mes" in fnames else None,
                            "perfil_dom": safe_str(ft["perfil_dom"], "Misto") if "perfil_dom" in fnames else "Misto",
                            "pop_res": safe_float(ft["pop_res"]) or 0.0 if "pop_res" in fnames else 0.0,
                            "pea_dia": safe_float(ft["pea_dia"]) or 0.0 if "pea_dia" in fnames else 0.0,
                            "renda_media": rv,
                            "classe_socio": safe_str(ft["classe_socio"], "SD") if "classe_socio" in fnames else "SD",
                            "cluster_nome": safe_str(ft["cluster_nome"], "-") if "cluster_nome" in fnames else "-",
                            "pois_cnt": safe_int(ft["pois_cnt"], 0) if "pois_cnt" in fnames else 0,
                            "conc_cnt": safe_int(ft["conc_cnt"], 0) if "conc_cnt" in fnames else 0,
                            "ensino_cnt": safe_int(ft["ensino_cnt"], 0) if "ensino_cnt" in fnames else 0,
                            "saude_cnt": safe_int(ft["saude_cnt"], 0) if "saude_cnt" in fnames else 0,
                            "dist_via_m": safe_float(ft["dist_via_m"]) if "dist_via_m" in fnames else None,
                            "sc_acess": safe_float(ft["sc_acess"]) if "sc_acess" in fnames else None,
                            "restricao_flag": safe_int(ft["restricao_flag"], 0) if "restricao_flag" in fnames else 0,
                            "restricao_desc": safe_str(ft["restricao_desc"], "OK") if "restricao_desc" in fnames else "OK",
                            "area_branca": safe_int(ft["area_branca"], 0) if "area_branca" in fnames else 0,
                            "lat": round(pt_ll.y(), 6) if pt_ll is not None else 0.0,
                            "lng": round(pt_ll.x(), 6) if pt_ll is not None else 0.0,
                        },
                    )
                )
                top_candidates.sort(key=lambda item: item[0], reverse=True)
                del top_candidates[3:]
        top_cells = [item[1] for item in top_candidates]
    vl_1b = None

    return {
        "uf": mun_ctx["uf"],
        "nome_municipio": mun_ctx["nome_municipio"],
        "codigo_ibge": mun_ctx["codigo_ibge"],
        "slug": slug,
        "zona_utm": mun_ctx["zona_utm"],
        "epsg_utm": mun_ctx["epsg_utm"],
        "apenas_urbana": mun_ctx["apenas_urbana"],
        "has_income": mun_ctx["has_income"],
        "malha_viaria_path": mun_ctx["malha_viaria_path"],
        "pois_count": mun_ctx["pois_count"],
        "setores_count": mun_ctx["setores_count"],
        "cells_count": cells_count,
        "white_space_count": white_space_count,
        "valid_income_cells": valid_income_cells,
        "has_access_criterion": has_access_crit,
        "restrictions_cells": restrictions_cells,
        "top_score": round(top_score, 1),
        "top_cells": top_cells,
        "metodo_pesos": metodo_pesos,
        "norm_mode": "Percentil OCDE/JRC" if int(norm_idx) == 0 else "Min-Max",
        "criterio_ativo": criterio_ativo,
        "benchmark_renda_mun": benchmark_renda,
        "benchmark_renda_uf": benchmark_renda_uf,
        "dir_saida": str(dir_saida),
        "grade_1a_path": res_1a_path,
        "score_1b_path": res_1b_path,
    }


def run_stage2_micro(
    stage1_ctx: Dict[str, object],
    candidates_source,
    stores_source=None,
    comp_source=None,
    use_network: bool = True,
    primary_val: float = 10.0,
    speed_kmh: float = 4.5,
    huff_beta: float = 2.0,
    ticket_medio: float = 45.0,
    preset_label: str = "Perfil selecionado",
    draw_mode: Optional[int] = None,
    candidate_attr: float = 120.0,
    field_own_attr: str = "",
    field_comp_attr: str = "",
    maxcap_radius_m: float = 1500.0,
    exclusivity_radius_m: float = 0.0,
    study_title: str = "",
    business_question: str = "",
    socio_criterion_label: str = "",
    demographic_base_label: str = "",
    feedback: Optional[QgsProcessingFeedback] = None,
) -> Dict[str, object]:
    """
    Executa Estágio 2 completo (2A + 2B + 2C) com fallback limpo para Isocota quando
    não houver malha viária disponível e escolha automática de `pea_dia` quando não houver renda.
    """
    ctx, fb = _make_context(feedback)
    slug = str(stage1_ctx["slug"])
    dir_saida = Path(str(stage1_ctx["dir_saida"]))
    nome_mun = str(stage1_ctx["nome_municipio"])
    uf = str(stage1_ctx["uf"])

    cand_lyr = _load_source_if_path(candidates_source)
    if cand_lyr is None or cand_lyr.featureCount() == 0:
        raise ValueError("Adicione pelo menos 1 ponto candidato antes de simular o Estágio 2.")

    stores_lyr = _load_source_if_path(stores_source)
    comp_lyr = _load_source_if_path(comp_source)
    score_1b_path = str(stage1_ctx["score_1b_path"])
    malha_path = stage1_ctx.get("malha_viaria_path")
    has_income = bool(stage1_ctx.get("has_income", False))

    field_demand = "pub_alvo_est" if has_income else "pea_dia"
    if not has_income:
        fb.pushInfo("  Sem renda IBGE por setor: utilizando 'pea_dia' como base de demanda no Modelo de Huff.")

    out_rings = _ensure_safe_output_file(dir_saida / f"03_aneis_influencia_{slug}.gpkg")
    out_overlaps = _ensure_safe_output_file(dir_saida / f"04_sobreposicoes_{slug}.gpkg")
    out_ranking = _ensure_safe_output_file(dir_saida / f"05_ranking_candidatos_{slug}.gpkg")
    out_huff = _ensure_safe_output_file(dir_saida / f"06_superficie_huff_{slug}.gpkg")
    out_html = _ensure_safe_output_file(dir_saida / f"07_relatorio_executivo_{slug}.html")

    requested_mode = draw_mode if draw_mode is not None else (2 if use_network else 0)
    use_net_flag = requested_mode in (1, 2) and bool(malha_path)
    net_lyr = _load_source_if_path(malha_path) if use_net_flag else None

    if requested_mode == 2 and net_lyr is not None:
        eff_mode = 2
        eff_primary = float(primary_val)
        mode_desc = f"Isócrona OSM ({eff_primary:.0f} min @ {speed_kmh:.1f} km/h)"
    elif requested_mode == 1 and net_lyr is not None:
        eff_mode = 1
        eff_primary = float(primary_val)
        mode_desc = f"Distância Viária OSM ({eff_primary:.0f} m)"
    else:
        eff_mode = 0  # Fallback Isocota métrica
        if requested_mode == 2 and float(primary_val) <= 60.0:
            eff_primary = max(100.0, (float(primary_val) / 60.0) * float(speed_kmh) * 1000.0)
        else:
            eff_primary = max(100.0, float(primary_val))
        mode_desc = f"Isocota Métrica ({eff_primary:.0f} m)"
        if requested_mode in (1, 2):
            fb.pushWarning(
                f"Malha viária OSM não encontrada para {nome_mun}/{uf} — usando fallback {mode_desc}."
            )

    cand_name_field = "nome" if cand_lyr.fields().indexFromName("nome") != -1 else ""

    fb.pushInfo(f"[1/3] Calculando Áreas de Influência ({mode_desc}) e sobreposições (2A)...")
    res_2a = processing.run(
        "territorio_h3:areas_influencia",
        {
            "INPUT_POINTS": cand_lyr,
            "FIELD_NAME": cand_name_field,
            "DRAW_MODE": eff_mode,
            "INPUT_NETWORK": net_lyr,
            "PRIMARY_VALUE": eff_primary,
            "SPEED_KMH": float(speed_kmh),
            "OUTPUT_RINGS": out_rings,
            "OUTPUT_OVERLAPS": out_overlaps,
        },
        context=ctx,
        feedback=fb,
    )

    fb.pushInfo(f"[2/3] Executando Modelo de Huff (β={huff_beta}), MaxCap e Similaridade (2B)...")
    res_2b = processing.run(
        "territorio_h3:huff_maxcap",
        {
            "INPUT_DEMAND_GRID": score_1b_path,
            "FIELD_DEMAND": field_demand,
            "INPUT_CANDIDATES": cand_lyr,
            "FIELD_CAND_NAME": cand_name_field,
            "INPUT_OWN_STORES": stores_lyr,
            "FIELD_OWN_ATTR": str(field_own_attr or ""),
            "INPUT_COMPETITORS": comp_lyr,
            "FIELD_COMP_ATTR": str(field_comp_attr or ""),
            "CANDIDATE_ATTR": float(candidate_attr),
            "HUFF_BETA": float(huff_beta),
            "MAXCAP_RADIUS_M": float(maxcap_radius_m),
            "EXCLUSIVITY_RADIUS_M": float(exclusivity_radius_m),
            "TICKET_MEDIO": float(ticket_medio),
            "OUTPUT_CANDIDATES": out_ranking,
            "OUTPUT_HUFF_SURFACE": out_huff,
        },
        context=ctx,
        feedback=fb,
    )

    # Zonas de Exclusividade Contratual de Franquia (buffers métricos em SIRGAS 2000 UTM)
    exclusivity_path: Optional[str] = None
    if float(exclusivity_radius_m) > 0 and stores_lyr is not None and stores_lyr.featureCount() > 0:
        epsg_utm = int(stage1_ctx.get("epsg_utm") or 31981)
        utm_crs = QgsCoordinateReferenceSystem(f"EPSG:{epsg_utm}")
        s_crs = stores_lyr.sourceCrs() if hasattr(stores_lyr, "sourceCrs") else stores_lyr.crs()
        to_utm_s = QgsCoordinateTransform(s_crs, utm_crs, ctx.transformContext()) if s_crs != utm_crs else None
        excl_vl = QgsVectorLayer(f"MultiPolygon?crs=EPSG:{epsg_utm}", "exclusividade", "memory")
        pr_e = excl_vl.dataProvider()
        pr_e.addAttributes([make_field("loja_nome", T_STR), make_field("raio_excl_m", T_DBL), make_field("area_km2", T_DBL)])
        excl_vl.updateFields()
        s_cols = set(stores_lyr.fields().names())
        nm_col = "nome" if "nome" in s_cols else ("name" if "name" in s_cols else None)
        feats_e = []
        for si, sf in enumerate(stores_lyr.getFeatures(), start=1):
            if not sf.hasGeometry():
                continue
            sg = QgsGeometry(sf.geometry())
            if to_utm_s is not None:
                sg.transform(to_utm_s)
            buf = sg.buffer(float(exclusivity_radius_m), 24)
            buf.convertToMultiType()
            nm = safe_str(sf[nm_col], "") if nm_col else ""
            ft_e = QgsFeature(excl_vl.fields())
            ft_e.setGeometry(buf)
            ft_e.setAttribute("loja_nome", nm if nm else f"Loja_{si}")
            ft_e.setAttribute("raio_excl_m", float(exclusivity_radius_m))
            ft_e.setAttribute("area_km2", round(buf.area() / 1_000_000.0, 2))
            feats_e.append(ft_e)
        if feats_e:
            pr_e.addFeatures(feats_e)
            excl_vl.updateExtents()
            out_excl = _ensure_safe_output_file(dir_saida / f"09_zonas_exclusividade_{slug}.gpkg")
            opts = QgsVectorFileWriter.SaveVectorOptions()
            opts.driverName = "GPKG"
            opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
            err_e = QgsVectorFileWriter.writeAsVectorFormatV3(excl_vl, out_excl, ctx.transformContext(), opts)
            code_e = err_e[0] if isinstance(err_e, tuple) else err_e
            if code_e == QgsVectorFileWriter.NoError:
                exclusivity_path = out_excl
                fb.pushInfo(f"  Zonas de Exclusividade geradas ({len(feats_e)} lojas, raio {exclusivity_radius_m:.0f} m).")
        excl_vl = None

    fb.pushInfo("[3/3] Gerando Relatório Executivo HTML + Street View (2C)...")
    criterio_ref = str(stage1_ctx.get("criterio_ativo") or "ABEP")
    socio_desc = socio_criterion_label or (
        f"{criterio_ref} (renda real IBGE 2022)" if has_income else "Sem renda por setor (SD — sem imputação)"
    )
    demog_desc = demographic_base_label or (
        "Público-Alvo Aderente" if has_income else "PEA-Dia (CNEFE 2022 + Censo 2022)"
    )
    titulo_final = study_title.strip() or f"Estudo de Geomarketing — {nome_mun}/{uf}"
    pergunta_final = business_question.strip() or (
        f"Qual ponto candidato maximiza captura de demanda em {nome_mun}/{uf} com menor canibalização?"
    )
    res_2c = processing.run(
        "territorio_h3:relatorio_executivo",
        {
            "INPUT_RANKED_CANDIDATES": res_2b["OUTPUT_CANDIDATES"],
            "STUDY_TITLE": titulo_final,
            "BUSINESS_QUESTION": pergunta_final,
            "SOCIO_CRITERION": socio_desc,
            "DEMOGRAPHIC_BASE": demog_desc,
            "WEIGHT_METHOD": f"{stage1_ctx.get('metodo_pesos') or preset_label} + Huff (β={huff_beta:.1f})",
            "TRADE_AREA_MODE": mode_desc,
            "TICKET_MEDIO": float(ticket_medio),
            "OUTPUT_HTML": out_html,
        },
        context=ctx,
        feedback=fb,
    )

    # Lê anéis de influência (2A) agrupados por ponto candidato
    rings_by_name: Dict[str, list] = {}
    ring_order = {"Primária": 0, "Secundária": 1, "Terciária": 2}
    rings_lyr = QgsVectorLayer(res_2a["OUTPUT_RINGS"], "rings_read", "ogr")
    if rings_lyr.isValid():
        r_fnames = set(rings_lyr.fields().names())
        for ft in rings_lyr.getFeatures():
            p_nome = safe_str(ft["ponto_nome"], "") if "ponto_nome" in r_fnames else ""
            if not p_nome:
                continue
            rings_by_name.setdefault(p_nome, []).append(
                {
                    "anel": safe_str(ft["anel"], "") if "anel" in r_fnames else "",
                    "peso_demanda": (safe_float(ft["peso_demanda"]) or 0.0) if "peso_demanda" in r_fnames else 0.0,
                    "alcance_m": (safe_float(ft["alcance_m"]) or 0.0) if "alcance_m" in r_fnames else 0.0,
                    "modo": safe_str(ft["modo"], mode_desc) if "modo" in r_fnames else mode_desc,
                    "area_km2": (safe_float(ft["area_km2"]) or 0.0) if "area_km2" in r_fnames else 0.0,
                }
            )
        for p_nome in rings_by_name:
            rings_by_name[p_nome].sort(key=lambda it: ring_order.get(it["anel"], 9))
    rings_lyr = None

    # Lê ranking estruturado completo para alimentar tabela e Inspetor Ao Vivo do DockWidget
    ranking_rows = []
    rk_lyr = QgsVectorLayer(res_2b["OUTPUT_CANDIDATES"], "rk_read", "ogr")
    if rk_lyr.isValid():
        fnames = set(rk_lyr.fields().names())
        for ft in rk_lyr.getFeatures():
            nome_val = safe_str(ft["nome"], "") if "nome" in fnames else ""
            ranking_rows.append(
                {
                    "rank": safe_int(ft["rank"], 0) if "rank" in fnames else 0,
                    "nome": nome_val,
                    "lat": (safe_float(ft["lat"]) or 0.0) if "lat" in fnames else 0.0,
                    "lng": (safe_float(ft["lng"]) or 0.0) if "lng" in fnames else 0.0,
                    "h3_id": safe_str(ft["h3_id"], "") if "h3_id" in fnames else "",
                    "score_h3": (safe_float(ft["score_h3"]) or 0.0) if "score_h3" in fnames else 0.0,
                    "score_pctil": safe_float(ft["score_pctil"]) if "score_pctil" in fnames else None,
                    "perfil_dom": safe_str(ft["perfil_dom"], "Misto") if "perfil_dom" in fnames else "Misto",
                    "pea_dia": (safe_float(ft["pea_dia"]) or 0.0) if "pea_dia" in fnames else 0.0,
                    "pop_res": (safe_float(ft["pop_res"]) or 0.0) if "pop_res" in fnames else 0.0,
                    "dens_hab_ha": safe_float(ft["dens_hab_ha"]) if "dens_hab_ha" in fnames else None,
                    "renda_media": safe_float(ft["renda_media"]) if "renda_media" in fnames else None,
                    "renda_mediana": safe_float(ft["renda_mediana"]) if "renda_mediana" in fnames else None,
                    "massa_renda_mes": safe_float(ft["massa_renda_mes"]) if "massa_renda_mes" in fnames else None,
                    "razao_med_mediana": safe_float(ft["razao_med_mediana"]) if "razao_med_mediana" in fnames else None,
                    "moradores_dom": safe_float(ft["moradores_dom"]) if "moradores_dom" in fnames else None,
                    "dom_ocup": safe_float(ft["dom_ocup"]) if "dom_ocup" in fnames else None,
                    "dom_temp": safe_float(ft["dom_temp"]) if "dom_temp" in fnames else None,
                    "dom_vagos": safe_float(ft["dom_vagos"]) if "dom_vagos" in fnames else None,
                    "pop_0_14": safe_float(ft["pop_0_14"]) if "pop_0_14" in fnames else None,
                    "pop_15_59": safe_float(ft["pop_15_59"]) if "pop_15_59" in fnames else None,
                    "pop_60_mais": safe_float(ft["pop_60_mais"]) if "pop_60_mais" in fnames else None,
                    "ind_envelhec": safe_float(ft["ind_envelhec"]) if "ind_envelhec" in fnames else None,
                    "classe_socio": safe_str(ft["classe_socio"], "SD") if "classe_socio" in fnames else "SD",
                    "classe_abep": safe_str(ft["classe_abep"], "SD") if "classe_abep" in fnames else "SD",
                    "classe_fgv": safe_str(ft["classe_fgv"], "SD") if "classe_fgv" in fnames else "SD",
                    "aderencia_pct": (safe_float(ft["aderencia_pct"]) or 0.0) if "aderencia_pct" in fnames else 0.0,
                    "alerta_armadilha1": safe_str(ft["alerta_armadilha1"], "OK") if "alerta_armadilha1" in fnames else "OK",
                    "cluster_nome": safe_str(ft["cluster_nome"], "-") if "cluster_nome" in fnames else "-",
                    "pois_cnt": safe_int(ft["pois_cnt"], 0) if "pois_cnt" in fnames else 0,
                    "concorrentes": safe_int(ft["concorrentes"], 0) if "concorrentes" in fnames else 0,
                    "sc_demog": (safe_float(ft["sc_demog"]) or 0.0) if "sc_demog" in fnames else 0.0,
                    "sc_renda": (safe_float(ft["sc_renda"]) or 0.0) if "sc_renda" in fnames else 0.0,
                    "sc_pois": (safe_float(ft["sc_pois"]) or 0.0) if "sc_pois" in fnames else 0.0,
                    "sc_comp": (safe_float(ft["sc_comp"]) or 0.0) if "sc_comp" in fnames else 0.0,
                    "sc_acess": safe_float(ft["sc_acess"]) if "sc_acess" in fnames else None,
                    "dist_via_m": safe_float(ft["dist_via_m"]) if "dist_via_m" in fnames else None,
                    "ensino_cnt": safe_int(ft["ensino_cnt"], 0) if "ensino_cnt" in fnames else 0,
                    "saude_cnt": safe_int(ft["saude_cnt"], 0) if "saude_cnt" in fnames else 0,
                    "restricao_flag": safe_int(ft["restricao_flag"], 0) if "restricao_flag" in fnames else 0,
                    "restricao_desc": safe_str(ft["restricao_desc"], "OK") if "restricao_desc" in fnames else "OK",
                    "conflito_excl": safe_int(ft["conflito_excl"], 0) if "conflito_excl" in fnames else 0,
                    "loja_conflito": safe_str(ft["loja_conflito"], "") if "loja_conflito" in fnames else "",
                    "dist_loja_prox_m": safe_float(ft["dist_loja_prox_m"]) if "dist_loja_prox_m" in fnames else None,
                    "exclusivity_radius_m": float(exclusivity_radius_m),
                    "huff_demanda": (safe_float(ft["huff_demanda"]) or 0.0) if "huff_demanda" in fnames else 0.0,
                    "huff_share_pct": (safe_float(ft["huff_share_pct"]) or 0.0) if "huff_share_pct" in fnames else 0.0,
                    "ganho_liquido": (safe_float(ft["ganho_liquido"]) or 0.0) if "ganho_liquido" in fnames else 0.0,
                    "canibalizacao_pct": (safe_float(ft["canibalizacao_pct"]) or 0.0) if "canibalizacao_pct" in fnames else 0.0,
                    "receita_est_mes": (safe_float(ft["receita_est_mes"]) or 0.0) if "receita_est_mes" in fnames else 0.0,
                    "maxcap_demanda": (safe_float(ft["maxcap_demanda"]) or 0.0) if "maxcap_demanda" in fnames else 0.0,
                    "similaridade": (safe_float(ft["similaridade"]) or 0.0) if "similaridade" in fnames else 0.0,
                    "street_view_url": safe_str(ft["street_view_url"], "") if "street_view_url" in fnames else "",
                    "rings": rings_by_name.get(nome_val, []),
                    "huff_beta": float(huff_beta),
                    "ticket_medio": float(ticket_medio),
                    "trade_area_mode": mode_desc,
                }
            )
        ranking_rows.sort(key=lambda r: r["rank"])
    rk_lyr = None

    # Libera referência local de camadas OGR temporárias
    net_lyr = None
    stores_lyr = None
    comp_lyr = None

    return {
        "field_demand": field_demand,
        "trade_area_mode": mode_desc,
        "rings_path": res_2a["OUTPUT_RINGS"],
        "overlaps_path": res_2a["OUTPUT_OVERLAPS"],
        "ranking_path": res_2b["OUTPUT_CANDIDATES"],
        "huff_surface_path": res_2b["OUTPUT_HUFF_SURFACE"],
        "exclusivity_path": exclusivity_path,
        "report_html_path": res_2c["OUTPUT_HTML"],
        "ranking_rows": ranking_rows,
    }


def load_results_into_project(
    project,
    group_name: str,
    stage_paths: Dict[str, Optional[str]],
    replace_existing: bool = True,
) -> Dict[str, QgsVectorLayer]:
    """
    Carrega camadas geradas em um grupo limpo na árvore do QGIS (executar na main thread!)
    e aplica automaticamente simbologia QGIS-nativa, estilos nomeados e Ações Street View.
    """
    root = project.layerTreeRoot()
    group = root.findGroup(group_name)
    if group is None:
        group = root.insertGroup(0, group_name)

    def _add_styled(key: str, path_str: Optional[str], display_name: str, style_fn=None) -> Optional[QgsVectorLayer]:
        if not path_str or not Path(path_str).exists():
            return None
        if replace_existing:
            for node in list(group.findLayers()):
                if node.name() == display_name:
                    project.removeMapLayer(node.layerId())
        vl = QgsVectorLayer(str(path_str), display_name, "ogr")
        if not vl.isValid():
            return None
        if style_fn is not None:
            style_fn(vl)
        project.addMapLayer(vl, False)
        group.addLayer(vl)
        return vl

    loaded: Dict[str, QgsVectorLayer] = {}
    # Ordem de desenho (topo -> base): candidatos, sobreposições, anéis, huff, grade/score
    specs = [
        ("ranking", stage_paths.get("ranking_path"), "Ranking Candidatos (Huff + Street View)", apply_candidates_renderer_and_actions),
        ("exclusivity", stage_paths.get("exclusivity_path"), "Zonas de Exclusividade (Franquia)", apply_exclusivity_renderer),
        ("overlaps", stage_paths.get("overlaps_path"), "Sobreposições (Canibalização)", apply_overlaps_renderer),
        ("rings", stage_paths.get("rings_path"), "Áreas de Influência (3 Anéis)", apply_rings_renderer),
        ("huff", stage_paths.get("huff_surface_path"), "Superfície de Probabilidade Huff (#1)", apply_huff_renderer),
        ("score", stage_paths.get("score_1b_path"), "Grade H3 — Potencial & Clusters", register_grade_named_styles),
    ]
    for key, pstr, dname, sfn in specs:
        vl = _add_styled(key, pstr, dname, sfn)
        if vl is not None:
            loaded[key] = vl
    return loaded


def export_field_itinerary(
    rows: List[dict],
    dir_saida: str,
    slug: str,
    nome_municipio: str,
    uf: str,
) -> Dict[str, str]:
    """
    Exporta Roteiro de Campo em CSV (UTF-8-SIG, ';') e KML (UTF-8 XML com CDATA)
    preservando campos nulos como vazio (sem imputação) e incluindo links Street View / Maps.
    """
    out_dir = Path(dir_saida)
    csv_path = Path(_ensure_safe_output_file(out_dir / f"08_roteiro_campo_{slug}.csv"))
    kml_path = Path(_ensure_safe_output_file(out_dir / f"08_roteiro_campo_{slug}.kml"))

    cols = [
        "rank",
        "nome",
        "lat",
        "lng",
        "score_h3",
        "score_pctil",
        "perfil_dom",
        "similaridade_fit",
        "renda_media",
        "massa_renda_mes",
        "classe_socio",
        "ganho_liquido",
        "canibalizacao_pct",
        "street_view_url",
        "google_maps_url",
    ]

    def _csv_val(v):
        return "" if v is None else v

    placemarks = []
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f_csv:
        writer = csv.writer(f_csv, delimiter=";")
        writer.writerow(cols)
        for idx, r in enumerate(rows, start=1):
            rank = int(r.get("rank") or idx)
            nome = str(r.get("nome") or r.get("h3_id") or f"Ponto_{rank}")
            lat = float(r.get("lat") or 0.0)
            lng = float(r.get("lng") or 0.0)
            sv_url = str(r.get("street_view_url") or build_street_view_url(lat, lng))
            gm_url = build_google_maps_url(lat, lng)
            writer.writerow(
                [
                    rank,
                    nome,
                    f"{lat:.6f}",
                    f"{lng:.6f}",
                    _csv_val(r.get("score_h3")),
                    _csv_val(r.get("score_pctil")),
                    _csv_val(r.get("perfil_dom")),
                    _csv_val(r.get("similaridade")),
                    _csv_val(r.get("renda_media")),
                    _csv_val(r.get("massa_renda_mes")),
                    _csv_val(r.get("classe_socio")),
                    _csv_val(r.get("ganho_liquido")),
                    _csv_val(r.get("canibalizacao_pct")),
                    sv_url,
                    gm_url,
                ]
            )

            renda_txt = (
                f"R$ {int(round(float(r['renda_media']))):,}".replace(",", ".")
                if r.get("renda_media") is not None
                else "Sem dado (sigilo IBGE)"
            )
            desc_html = (
                f"<b>#{rank} · {_html.escape(nome)}</b><br>"
                f"Score: {r.get('score_h3', '-')} | Perfil: {_html.escape(str(r.get('perfil_dom') or '-'))}<br>"
                f"Renda média: {_html.escape(renda_txt)} ({_html.escape(str(r.get('classe_socio') or 'SD'))})<br>"
                f"<a href=\"{sv_url}\">Abrir Google Street View</a> | "
                f"<a href=\"{gm_url}\">Abrir Google Maps</a>"
            )
            placemarks.append(
                "    <Placemark>\n"
                f"      <name>#{rank} - {_html.escape(nome)}</name>\n"
                f"      <description><![CDATA[{desc_html}]]></description>\n"
                f"      <Point><coordinates>{lng:.6f},{lat:.6f},0</coordinates></Point>\n"
                "    </Placemark>"
            )

    doc_name = _html.escape(f"Roteiro de Campo Geomarketing - {nome_municipio}/{uf}")
    kml_text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<kml xmlns="http://www.opengis.net/kml/2.2">\n'
        "  <Document>\n"
        f"    <name>{doc_name}</name>\n"
        + "\n".join(placemarks)
        + "\n  </Document>\n</kml>\n"
    )
    kml_path.write_text(kml_text, encoding="utf-8")
    return {"csv_path": str(csv_path), "kml_path": str(kml_path)}


def aggregate_polygon_on_grade(
    grade_layer: QgsVectorLayer,
    poly_geom: QgsGeometry,
    poly_crs: QgsCoordinateReferenceSystem,
    epsg_utm: int,
    transform_context=None,
) -> Dict[str, object]:
    """
    Agrega indicadores da grade hexagonal dentro de um Polígono Livre desenhado
    (ou selecionado), ponderando por fração de área em CRS métrico SIRGAS 2000 UTM
    e preservando NULL em renda quando não houver células válidas.
    """
    utm_crs = QgsCoordinateReferenceSystem(f"EPSG:{int(epsg_utm)}")
    tctx = transform_context
    if tctx is None:
        from qgis.core import QgsProject

        tctx = QgsProject.instance().transformContext()

    p_utm = QgsGeometry(poly_geom)
    if poly_crs.isValid() and poly_crs != utm_crs:
        p_utm.transform(QgsCoordinateTransform(poly_crs, utm_crs, tctx))
    p_utm = p_utm.makeValid()
    area_m2 = max(p_utm.area(), 0.0)
    area_ha = area_m2 / 10000.0
    area_km2 = area_m2 / 1_000_000.0

    vl_crs = grade_layer.crs()
    to_utm = QgsCoordinateTransform(vl_crs, utm_crs, tctx) if vl_crs != utm_crs else None
    bbox_vl = (
        QgsCoordinateTransform(utm_crs, vl_crs, tctx).transformBoundingBox(p_utm.boundingBox())
        if vl_crs != utm_crs
        else p_utm.boundingBox()
    )

    fnames = set(grade_layer.fields().names())
    pop_sum = 0.0
    pea_sum = 0.0
    massa_sum = 0.0
    w_inc_num = 0.0
    w_inc_den = 0.0
    w_score_num = 0.0
    w_score_den = 0.0
    pois_sum = 0.0
    conc_sum = 0.0
    ensino_sum = 0.0
    saude_sum = 0.0
    p014_sum = 0.0
    p1559_sum = 0.0
    p60_sum = 0.0
    docup_sum = 0.0
    dtemp_sum = 0.0
    dvag_sum = 0.0
    cells_cnt = 0
    cells_inc = 0
    restricoes = set()

    for ft in grade_layer.getFeatures(QgsFeatureRequest().setFilterRect(bbox_vl)):
        if not ft.hasGeometry():
            continue
        g = QgsGeometry(ft.geometry())
        if to_utm is not None:
            g.transform(to_utm)
        if not g.intersects(p_utm):
            continue
        inter = g.intersection(p_utm)
        inter_area = inter.area()
        if inter_area <= 0:
            continue
        cell_area = max(g.area(), 1e-6)
        frac = min(1.0, inter_area / cell_area)
        cells_cnt += 1

        c_pop = (safe_float(ft["pop_res"]) or 0.0) if "pop_res" in fnames else 0.0
        pop_sum += c_pop * frac
        pea_sum += ((safe_float(ft["pea_dia"]) or 0.0) if "pea_dia" in fnames else 0.0) * frac
        pois_sum += (safe_float(ft["pois_cnt"]) or 0.0 if "pois_cnt" in fnames else 0.0) * frac
        conc_sum += (safe_float(ft["conc_cnt"]) or 0.0 if "conc_cnt" in fnames else 0.0) * frac
        ensino_sum += (safe_float(ft["ensino_cnt"]) or 0.0 if "ensino_cnt" in fnames else 0.0) * frac
        saude_sum += (safe_float(ft["saude_cnt"]) or 0.0 if "saude_cnt" in fnames else 0.0) * frac
        p014_sum += (safe_float(ft["pop_0_14"]) or 0.0 if "pop_0_14" in fnames else 0.0) * frac
        p1559_sum += (safe_float(ft["pop_15_59"]) or 0.0 if "pop_15_59" in fnames else 0.0) * frac
        p60_sum += (safe_float(ft["pop_60_mais"]) or 0.0 if "pop_60_mais" in fnames else 0.0) * frac
        docup_sum += (safe_float(ft["dom_ocup"]) or 0.0 if "dom_ocup" in fnames else 0.0) * frac
        dtemp_sum += (safe_float(ft["dom_temp"]) or 0.0 if "dom_temp" in fnames else 0.0) * frac
        dvag_sum += (safe_float(ft["dom_vagos"]) or 0.0 if "dom_vagos" in fnames else 0.0) * frac

        sc_v = safe_float(ft["score_h3"]) if "score_h3" in fnames else None
        if sc_v is not None:
            w_score_num += sc_v * inter_area
            w_score_den += inter_area

        mv = safe_float(ft["massa_renda_mes"]) if "massa_renda_mes" in fnames else None
        if mv is not None and mv > 0:
            massa_sum += mv * frac
            cells_inc += 1

        rv = safe_float(ft["renda_media"]) if "renda_media" in fnames else None
        if rv is not None and rv > 0:
            wt = (c_pop * frac) if c_pop > 0 else inter_area
            w_inc_num += rv * wt
            w_inc_den += wt

        if "restricao_flag" in fnames and safe_int(ft["restricao_flag"], 0) == 1:
            rtxt = safe_str(ft["restricao_desc"], "") if "restricao_desc" in fnames else ""
            for tok in rtxt.split(","):
                tok_s = tok.strip()
                if tok_s and tok_s.upper() != "OK":
                    restricoes.add(tok_s)

    return {
        "area_ha": round(area_ha, 2),
        "area_km2": round(area_km2, 3),
        "cells_count": cells_cnt,
        "cells_with_income": cells_inc,
        "pop_res": round(pop_sum, 1),
        "pea_dia": round(pea_sum, 1),
        "dens_hab_ha": round(pop_sum / max(area_ha, 1e-6), 2),
        "score_medio": round(w_score_num / w_score_den, 1) if w_score_den > 0 else 0.0,
        "renda_media": round(w_inc_num / w_inc_den, 2) if w_inc_den > 0 else None,
        "massa_renda_mes": round(massa_sum, 2) if cells_inc > 0 else None,
        "pois_cnt": int(round(pois_sum)),
        "conc_cnt": int(round(conc_sum)),
        "ensino_cnt": int(round(ensino_sum)),
        "saude_cnt": int(round(saude_sum)),
        "pop_0_14": round(p014_sum, 1),
        "pop_15_59": round(p1559_sum, 1),
        "pop_60_mais": round(p60_sum, 1),
        "dom_ocup": round(docup_sum, 1),
        "dom_temp": round(dtemp_sum, 1),
        "dom_vagos": round(dvag_sum, 1),
        "restricoes": sorted(restricoes),
    }

# -*- coding: utf-8 -*-
r"""
Conector nativo somente leitura para o ecossistema Geo-Peter (C:\DADOS — MS e SP).

Integra o plugin satélite Território H3 com:
- Perfis declarativos (`_comum/perfis_uf/perfil_MS.json` e `perfil_SP.json`)
- Fusos UTM SIRGAS 2000 dinâmicos (MS: 20S/21S/22S | SP: 22S/23S)
- Cache SQLite indexado CNEFE 2022 em modo estritamente somente leitura (`?mode=ro`)
- Camadas Silver POQM (`tema_18_osm_roads_utm*.gpkg`) e saídas dos Temas 18–22
"""

from pathlib import Path
import re
import sqlite3
import sys
import unicodedata
from typing import Dict, List, Optional, Sequence, Tuple

DIR_DADOS_DEFAULT = Path(r"C:\DADOS")
if DIR_DADOS_DEFAULT.exists() and str(DIR_DADOS_DEFAULT) not in sys.path:
    sys.path.insert(0, str(DIR_DADOS_DEFAULT))

try:
    from _comum.engines.carregador_perfil import carregar_perfil
except Exception:  # pragma: no cover - fallback fora de C:\DADOS
    carregar_perfil = None

try:
    from _comum.modulo_comum import normalizar_slug as _normalizar_slug_comum
except Exception:  # pragma: no cover
    _normalizar_slug_comum = None


def _normalizar_slug(nome: str) -> str:
    if _normalizar_slug_comum is not None:
        return _normalizar_slug_comum(nome)
    txt = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode("ascii")
    txt = re.sub(r"[^a-zA-Z0-9]+", "_", txt.strip().lower()).strip("_")
    return txt


def _first_existing(candidates: Sequence[Path]) -> Optional[Path]:
    for cand in candidates:
        if cand is not None and cand.exists():
            return cand
    return None


class GeoPeterConnector:
    """Ponte somente leitura entre Território H3 e a infraestrutura C:\\DADOS."""

    def __init__(self, dir_dados: Optional[Path] = None):
        self.dir_dados = Path(dir_dados) if dir_dados is not None else DIR_DADOS_DEFAULT
        self._municipios_cache: Dict[str, List[Tuple[str, str]]] = {}

    @staticmethod
    def resolver_fuso_utm(uf: str, lon: float) -> Tuple[str, int]:
        """
        Retorna (zona_utm, epsg_sirgas2000) segundo as regras oficiais de MS e SP:
          - MS: < -60.0 -> 20S (31980) | -60.0..<-54.0 -> 21S (31981) | >= -54.0 -> 22S (31982)
          - SP: < -48.0 -> 22S (31982) | >= -48.0 -> 23S (31983)
        """
        uf_up = str(uf).strip().upper()
        lon_f = float(lon)
        if uf_up == "MS":
            if lon_f < -60.0:
                return "20S", 31980
            if lon_f < -54.0:
                return "21S", 31981
            return "22S", 31982
        if uf_up == "SP":
            if lon_f < -48.0:
                return "22S", 31982
            return "23S", 31983

        # Regra geodésica genérica SIRGAS 2000 Hemisfério Sul
        zone = max(1, min(60, int((lon_f + 180.0) // 6.0) + 1))
        return f"{zone}S", 31960 + zone

    def _carregar_perfil_uf(self, uf: str):
        if carregar_perfil is None:
            return None
        try:
            return carregar_perfil(str(uf).strip().upper())
        except Exception:
            return None

    def resolver_cnefe_sqlite(self, uf: str) -> Optional[Path]:
        """Localiza o cache SQLite indexado do CNEFE 2022 para MS ou SP."""
        uf_up = str(uf).strip().upper()
        uf_l = uf_up.lower()
        base_uf = self.dir_dados / uf_up
        candidatos = [
            base_uf / "dados_processados" / "inteligencia_urbana" / "_cache_sqlite" / f"cnefe_2022_{uf_l}_indexado.sqlite",
            base_uf / "dados_processados" / "inteligencia_urbana" / "_cache" / f"cnefe_2022_{uf_l}_indexado.sqlite",
            base_uf / "dados_brutos" / "demografia_e_socioeconomia" / f"cnefe_2022_{uf_l}" / f"cnefe_2022_{uf_l}_indexado.sqlite",
        ]
        return _first_existing(candidatos)

    def resolver_setores_estaduais(self, uf: str) -> Optional[Path]:
        """Localiza a malha estadual de setores censitários IBGE 2022 (MS ou SP)."""
        uf_up = str(uf).strip().upper()
        cand = self.dir_dados / uf_up / "dados_brutos" / "demografia_e_socioeconomia" / f"{uf_up}_setores_CD2022.gpkg"
        return cand if cand.exists() else None

    def resolver_censo_sqlite(self, uf: str) -> Optional[Path]:
        """Localiza o cache SQLite indexado do Censo IBGE 2022 (MS ou SP)."""
        uf_up = str(uf).strip().upper()
        cand = (
            self.dir_dados
            / uf_up
            / "dados_processados"
            / "socioeconomia"
            / "_cache_sqlite"
            / f"censo_2022_{uf_up.lower()}_indexado.sqlite"
        )
        return cand if cand.exists() else None

    def consultar_renda_municipio(
        self,
        uf: str,
        codigo_ibge: str,
    ) -> Dict[str, Tuple[Optional[float], Optional[float]]]:
        """
        Consulta renda_media (V06004) e renda_mediana (V06006) por setor em modo
        estritamente somente leitura (`?mode=ro`) no cache Censo 2022 da UF.
        Retorna {cd_setor: (renda_media, renda_mediana)}, preservando None (sigilo IBGE).
        """
        sqlite_path = self.resolver_censo_sqlite(uf)
        if sqlite_path is None:
            return {}
        uri = f"file:{sqlite_path.as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            cur = con.cursor()
            cols = {row[1] for row in cur.execute("PRAGMA table_info(censo_setores)")}
            if "renda_media" not in cols or "renda_mediana" not in cols:
                return {}
            cur.execute(
                "SELECT cd_setor, renda_media, renda_mediana FROM censo_setores WHERE cd_mun = ?",
                (str(codigo_ibge).strip(),),
            )
            return {
                str(r[0]).strip(): (
                    float(r[1]) if r[1] is not None else None,
                    float(r[2]) if r[2] is not None else None,
                )
                for r in cur.fetchall()
            }
        finally:
            con.close()

    def consultar_demografia_municipio(
        self,
        uf: str,
        codigo_ibge: str,
    ) -> Dict[str, Dict[str, Optional[float]]]:
        """
        Consulta indicadores demográficos e de renda verificados em `censo_setores`
        em modo estritamente somente leitura (`?mode=ro`), preservando None (zero imputação).
        Normaliza a chave cd_setor removendo sufixo 'P' eventual.
        """
        sqlite_path = self.resolver_censo_sqlite(uf)
        if sqlite_path is None:
            return {}
        target_cols = [
            "dom_ocupados",
            "dom_temporada",
            "dom_vagos",
            "moradores_por_dom",
            "pop_0_14",
            "pop_15_59",
            "pop_60_mais",
            "indice_envelhecimento",
            "renda_media",
            "renda_mediana",
            "total_responsaveis",
        ]
        uri = f"file:{sqlite_path.as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            cur = con.cursor()
            existing = {row[1] for row in cur.execute("PRAGMA table_info(censo_setores)")}
            sel_cols = [c for c in target_cols if c in existing]
            if not sel_cols or "cd_setor" not in existing or "cd_mun" not in existing:
                return {}
            sql = "SELECT cd_setor, " + ", ".join(sel_cols) + " FROM censo_setores WHERE cd_mun = ?"
            cur.execute(sql, (str(codigo_ibge).strip(),))
            out: Dict[str, Dict[str, Optional[float]]] = {}
            for row in cur.fetchall():
                key = str(row[0]).strip().rstrip("P")
                rec: Dict[str, Optional[float]] = {}
                for idx_c, col in enumerate(sel_cols, start=1):
                    val = row[idx_c]
                    rec[col] = float(val) if val is not None else None
                out[key] = rec
            return out
        finally:
            con.close()

    def consultar_benchmark_renda_estado(self, uf: str) -> Dict[str, Optional[float]]:
        """
        Consulta o benchmark estadual oficial (média ponderada por total_responsaveis
        e média das medianas municipais) na tabela `renda_municipios` via `?mode=ro`.
        """
        uf_up = str(uf).strip().upper()
        sqlite_path = self.resolver_censo_sqlite(uf_up)
        if sqlite_path is None:
            return {}
        uri = f"file:{sqlite_path.as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            cur = con.cursor()
            has_tbl = (
                cur.execute(
                    "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='renda_municipios'"
                ).fetchone()[0]
                > 0
            )
            if not has_tbl:
                return {}
            w_row = cur.execute(
                "SELECT SUM(renda_media * total_responsaveis), SUM(total_responsaveis), COUNT(*) "
                "FROM renda_municipios "
                "WHERE renda_media IS NOT NULL AND renda_media > 0 "
                "AND total_responsaveis IS NOT NULL AND total_responsaveis > 0"
            ).fetchone()
            med_row = cur.execute(
                "SELECT AVG(renda_mediana) FROM renda_municipios "
                "WHERE renda_mediana IS NOT NULL AND renda_mediana > 0"
            ).fetchone()
            total_resp = float(w_row[1]) if (w_row and w_row[1] is not None) else 0.0
            media_uf = (float(w_row[0]) / total_resp) if (w_row and w_row[0] is not None and total_resp > 0) else None
            mediana_uf = float(med_row[0]) if (med_row and med_row[0] is not None) else None
            mun_cnt = int(w_row[2]) if (w_row and w_row[2] is not None) else 0
            return {
                "uf": uf_up,
                "renda_media": round(media_uf, 2) if media_uf is not None else None,
                "renda_mediana": round(mediana_uf, 2) if mediana_uf is not None else None,
                "municipios_count": mun_cnt,
            }
        finally:
            con.close()

    def consultar_benchmark_renda_municipio(
        self,
        uf: str,
        codigo_ibge: str,
    ) -> Dict[str, Optional[float]]:
        """
        Consulta o benchmark oficial municipal exato (tabela renda_municipios) via `?mode=ro`.
        Retorna {'renda_media', 'renda_mediana', 'total_responsaveis'} ou {} se indisponível.
        """
        sqlite_path = self.resolver_censo_sqlite(uf)
        if sqlite_path is None:
            return {}
        uri = f"file:{sqlite_path.as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            cur = con.cursor()
            has_tbl = (
                cur.execute(
                    "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='renda_municipios'"
                ).fetchone()[0]
                > 0
            )
            if not has_tbl:
                return {}
            row = cur.execute(
                "SELECT renda_media, renda_mediana, total_responsaveis "
                "FROM renda_municipios WHERE cd_mun = ?",
                (str(codigo_ibge).strip(),),
            ).fetchone()
            if row is None:
                return {}
            return {
                "renda_media": float(row[0]) if row[0] is not None else None,
                "renda_mediana": float(row[1]) if row[1] is not None else None,
                "total_responsaveis": float(row[2]) if row[2] is not None else None,
            }
        finally:
            con.close()

    def _resolver_limites_municipais(self, uf: str) -> Optional[Path]:
        uf_up = str(uf).strip().upper()
        perfil = self._carregar_perfil_uf(uf_up)
        if perfil is not None:
            try:
                cand_lim = perfil.resolver_caminho_bruto("tema_01_limites")
                if cand_lim.exists():
                    return cand_lim
            except Exception:
                pass
        fallbacks = [
            self.dir_dados / uf_up / "dados_brutos" / "divisao_politica" / f"municipios_{uf_up.lower()}_ibge.gpkg",
            self.dir_dados / uf_up / "dados_brutos" / "limites_municipais" / f"municipios_{uf_up.lower()}_ibge.gpkg",
        ]
        return _first_existing(fallbacks)

    def listar_municipios(self, uf: str) -> List[Tuple[str, str]]:
        """
        Retorna lista ordenada de (nome_municipio, codigo_ibge) para MS (79) ou SP (645)
        via OGR em modo somente leitura, com cache em memória por UF.
        """
        uf_up = str(uf).strip().upper()
        if uf_up in self._municipios_cache:
            return list(self._municipios_cache[uf_up])

        lim_path = self._resolver_limites_municipais(uf_up)
        if lim_path is None:
            return []

        from osgeo import ogr

        ogr.UseExceptions()
        ds = ogr.Open(str(lim_path), 0)
        if ds is None:
            return []
        itens: List[Tuple[str, str]] = []
        try:
            lyr = ds.GetLayer(0)
            feat = lyr.GetNextFeature()
            while feat is not None:
                nome = str(feat.GetField("nome_municipio") or "").strip()
                cd = str(feat.GetField("codigo_ibge") or "").strip()
                if nome and cd:
                    itens.append((nome, cd))
                feat = None
                feat = lyr.GetNextFeature()
        finally:
            ds = None

        itens.sort(key=lambda pair: _normalizar_slug(pair[0]))
        self._municipios_cache[uf_up] = itens
        return list(itens)

    def carregar_camada_restricoes(
        self,
        uf: str,
        epsg_utm: int,
        bbox_utm,
        transform_context=None,
        extra_layer_path: Optional[str] = None,
    ):
        """
        Carrega em memória (EPSG:<epsg_utm>) as restrições Silver POQM `tema_04_restricoes_*`
        intersectando `bbox_utm` via `setFilterRect` (4 GB RAM), mais camada extra opcional.
        Retorna QgsVectorLayer MultiPolygon com campo `restricao_tipo` ou None se vazia.
        """
        from qgis.core import (
            QgsCoordinateReferenceSystem,
            QgsCoordinateTransform,
            QgsFeature,
            QgsFeatureRequest,
            QgsGeometry,
            QgsProject,
            QgsVectorLayer,
        )
        from ..core.qgis_compat import T_STR, make_field

        uf_up = str(uf).strip().upper()
        mapa_zona = {31980: "20s", 31981: "21s", 31982: "22s", 31983: "23s"}
        zona = mapa_zona.get(int(epsg_utm))
        prep_dir = self.dir_dados / uf_up / "dados_preparados" / "vetor"
        label_rules = [
            ("ucs_protecao_integral", "UC Proteção Integral"),
            ("ucs_uso_sustentavel", "UC Uso Sustentável"),
            ("ucs_mosaico", "UC Mosaico"),
            ("terras_indigenas", "Terra Indígena"),
            ("banhados_protegidos", "Banhado Protegido"),
            ("uso_restrito_pantanal", "Uso Restrito Pantanal"),
            ("quilombolas", "Território Quilombola"),
            ("rppn", "RPPN"),
        ]
        sources = []
        if zona and prep_dir.exists():
            for key, label in label_rules:
                cand = prep_dir / f"tema_04_restricoes_{key}_utm{zona}.gpkg"
                if cand.exists():
                    sources.append((cand, label))
        if extra_layer_path:
            ep = Path(extra_layer_path)
            if ep.exists():
                sources.append((ep, "Restrição Usuário"))

        if not sources:
            return None

        tctx = transform_context if transform_context is not None else QgsProject.instance().transformContext()
        utm_crs = QgsCoordinateReferenceSystem(f"EPSG:{int(epsg_utm)}")
        out_vl = QgsVectorLayer(f"MultiPolygon?crs=EPSG:{int(epsg_utm)}", f"restricoes_{uf_up.lower()}", "memory")
        pr = out_vl.dataProvider()
        pr.addAttributes([make_field("restricao_tipo", T_STR)])
        out_vl.updateFields()

        feats_out = []
        for path_obj, label in sources:
            vl_s = QgsVectorLayer(str(path_obj), path_obj.stem, "ogr")
            if not vl_s.isValid():
                vl_s = None
                continue
            try:
                src_crs = vl_s.crs()
                xform = QgsCoordinateTransform(src_crs, utm_crs, tctx) if src_crs != utm_crs else None
                bbox_src = (
                    QgsCoordinateTransform(utm_crs, src_crs, tctx).transformBoundingBox(bbox_utm)
                    if src_crs != utm_crs
                    else bbox_utm
                )
                req = QgsFeatureRequest().setFilterRect(bbox_src)
                for ft in vl_s.getFeatures(req):
                    if not ft.hasGeometry():
                        continue
                    g = QgsGeometry(ft.geometry())
                    if xform is not None:
                        g.transform(xform)
                    g = g.makeValid()
                    if g.isEmpty():
                        continue
                    g.convertToMultiType()
                    nf = QgsFeature(out_vl.fields())
                    nf.setGeometry(g)
                    nf.setAttribute("restricao_tipo", label)
                    feats_out.append(nf)
            finally:
                vl_s = None

        if not feats_out:
            return None
        pr.addFeatures(feats_out)
        out_vl.updateExtents()
        return out_vl

    def preparar_contexto_municipio(
        self,
        uf: str,
        nome_municipio: str,
        codigo_ibge: str,
        apenas_urbana: bool = True,
        transform_context=None,
        dir_saida_override: Optional[Path] = None,
        extra_restrictions_path: Optional[str] = None,
    ) -> Dict[str, object]:
        """
        Prepara em modo somente leitura todas as camadas necessárias para rodar o Estágio 1
        e Estágio 2 de qualquer um dos 79 municípios de MS ou 645 de SP:
          - Fuso UTM SIRGAS 2000 dinâmico (MS: 20S/21S/22S | SP: 22S/23S)
          - Limite (ou mancha urbana + buffer 50 m) e setores censitários em EPSG:<epsg_utm>
          - POIs CNEFE 2022 filtrados via SQLite `?mode=ro`
          - Malha viária OSM disponível (recortada ou Silver R-Tree)
        """
        from osgeo import ogr
        from qgis.core import (
            QgsCoordinateReferenceSystem,
            QgsCoordinateTransform,
            QgsFeature,
            QgsGeometry,
            QgsProject,
            QgsVectorLayer,
        )
        from ..core.qgis_compat import T_DBL, T_STR, make_field, safe_float

        uf_up = str(uf).strip().upper()
        cd_mun = str(codigo_ibge).strip()
        if not cd_mun.isdigit():
            raise ValueError(f"Código IBGE inválido: '{codigo_ibge}'")

        slug = _normalizar_slug(nome_municipio)
        lim_path = self._resolver_limites_municipais(uf_up)
        if lim_path is None:
            raise FileNotFoundError(f"Base de limites municipais não encontrada para {uf_up}.")

        # 1. Lê polígono do município em modo RO e resolve fuso UTM pelo centroide
        ogr.UseExceptions()
        ds_lim = ogr.Open(str(lim_path), 0)
        if ds_lim is None:
            raise RuntimeError(f"Falha ao abrir {lim_path}")
        mun_wkb = None
        lim_epsg = 4674
        try:
            lyr_lim = ds_lim.GetLayer(0)
            srs_lim = lyr_lim.GetSpatialRef()
            if srs_lim and srs_lim.GetAuthorityCode(None):
                try:
                    lim_epsg = int(srs_lim.GetAuthorityCode(None))
                except ValueError:
                    lim_epsg = 4674
            lyr_lim.SetAttributeFilter("codigo_ibge = '" + cd_mun + "'")
            f_mun = lyr_lim.GetNextFeature()
            if f_mun is None:
                raise LookupError(f"Município IBGE {cd_mun} ({nome_municipio}) não encontrado em {lim_path.name}.")
            geom_ogr = f_mun.GetGeometryRef()
            mun_wkb = bytes(geom_ogr.ExportToWkb()) if geom_ogr is not None else None
            f_mun = None
        finally:
            ds_lim = None

        if not mun_wkb:
            raise RuntimeError(f"Geometria vazia para o município {nome_municipio} ({cd_mun}).")

        tctx = transform_context if transform_context is not None else QgsProject.instance().transformContext()
        mun_geom = QgsGeometry()
        mun_geom.fromWkb(mun_wkb)
        mun_geom = mun_geom.makeValid()

        src_lim_crs = QgsCoordinateReferenceSystem(f"EPSG:{lim_epsg}")
        geo_crs = QgsCoordinateReferenceSystem("EPSG:4674")
        centro = mun_geom.centroid().asPoint()
        if src_lim_crs != geo_crs:
            centro = QgsCoordinateTransform(src_lim_crs, geo_crs, tctx).transform(centro)
        zona_utm, epsg_utm = self.resolver_fuso_utm(uf_up, float(centro.x()))
        utm_crs = QgsCoordinateReferenceSystem(f"EPSG:{epsg_utm}")

        if src_lim_crs != utm_crs:
            mun_geom.transform(QgsCoordinateTransform(src_lim_crs, utm_crs, tctx))
        mun_geom = mun_geom.makeValid()

        # 2. Localiza camadas complementares já processadas
        camadas = self.resolver_camadas_municipio(uf_up, nome_municipio, epsg_utm=epsg_utm)
        setores_src_path = None
        campo_pop = "v0001"
        campo_renda = ""

        # Usa socioeconomia municipal somente se possuir campo de renda válido e filtro urbano/situação
        cand_socio = camadas.get("setores_socioeconomia")
        if cand_socio is not None and cand_socio.exists():
            ds_check = ogr.Open(str(cand_socio), 0)
            if ds_check is not None:
                try:
                    defn = ds_check.GetLayer(0).GetLayerDefn()
                    cols = [defn.GetFieldDefn(i).GetName() for i in range(defn.GetFieldCount())]
                    renda_cands = [c for c in cols if "renda" in c.lower()]
                    has_urb_col = ("SITUACAO" in cols) or ("tipologia_territorio" in cols)
                    if renda_cands and (not apenas_urbana or has_urb_col):
                        setores_src_path = cand_socio
                        campo_renda = "renda_media" if "renda_media" in cols else renda_cands[0]
                        for pc in ("pop_residente_censo", "pop_residente", "v0001"):
                            if pc in cols:
                                campo_pop = pc
                                break
                finally:
                    ds_check = None

        if setores_src_path is None:
            setores_src_path = self.resolver_setores_estaduais(uf_up)
            if setores_src_path is None:
                raise FileNotFoundError(f"Malha estadual de setores censitários ({uf_up}_setores_CD2022.gpkg) não encontrada.")

        # 3. Extrai setores censitários do município (RO, apenas_urbana opcional com fallback)
        def _extrair_setores(somente_urb: bool) -> Tuple[List[Tuple[QgsGeometry, str, float, Optional[float]]], int]:
            ds_s = ogr.Open(str(setores_src_path), 0)
            if ds_s is None:
                raise RuntimeError(f"Falha ao abrir setores: {setores_src_path}")
            rows_out: List[Tuple[QgsGeometry, str, float, Optional[float]]] = []
            try:
                lyr_s = ds_s.GetLayer(0)
                srs_s = lyr_s.GetSpatialRef()
                s_epsg = 4674
                if srs_s and srs_s.GetAuthorityCode(None):
                    try:
                        s_epsg = int(srs_s.GetAuthorityCode(None))
                    except ValueError:
                        s_epsg = 4674
                src_s_crs = QgsCoordinateReferenceSystem(f"EPSG:{s_epsg}")
                xform_s = QgsCoordinateTransform(src_s_crs, utm_crs, tctx) if src_s_crs != utm_crs else None

                defn_s = lyr_s.GetLayerDefn()
                col_names = {defn_s.GetFieldDefn(i).GetName() for i in range(defn_s.GetFieldCount())}
                cd_mun_col = "CD_MUN" if "CD_MUN" in col_names else ("cd_mun" if "cd_mun" in col_names else None)
                filtro = ""
                if cd_mun_col is not None:
                    filtro = cd_mun_col + " = '" + cd_mun + "'"
                if somente_urb:
                    if "SITUACAO" in col_names:
                        filtro = (filtro + " AND SITUACAO = 'Urbana'") if filtro else "SITUACAO = 'Urbana'"
                    elif "tipologia_territorio" in col_names:
                        urb_expr = "tipologia_territorio = 'Área Urbana Consolidada'"
                        filtro = (filtro + " AND " + urb_expr) if filtro else urb_expr
                if filtro:
                    lyr_s.SetAttributeFilter(filtro)

                f_s = lyr_s.GetNextFeature()
                while f_s is not None:
                    g_o = f_s.GetGeometryRef()
                    if g_o is not None:
                        gq = QgsGeometry()
                        gq.fromWkb(bytes(g_o.ExportToWkb()))
                        if xform_s is not None:
                            gq.transform(xform_s)
                        gq = gq.makeValid()
                        if not gq.isEmpty():
                            cd_set = str(f_s.GetField("CD_SETOR") if "CD_SETOR" in col_names else (f_s.GetField("cd_setor") if "cd_setor" in col_names else ""))
                            pop_v = safe_float(f_s.GetField(campo_pop)) if campo_pop in col_names else 0.0
                            renda_v = safe_float(f_s.GetField(campo_renda)) if (campo_renda and campo_renda in col_names) else None
                            rows_out.append((gq, cd_set, float(pop_v or 0.0), renda_v))
                    f_s = None
                    f_s = lyr_s.GetNextFeature()
            finally:
                ds_s = None
            return rows_out, epsg_utm

        usou_urbana = bool(apenas_urbana)
        setores_rows, _ = _extrair_setores(usou_urbana)
        if not setores_rows and usou_urbana:
            usou_urbana = False
            setores_rows, _ = _extrair_setores(False)
        if not setores_rows:
            raise LookupError(f"Nenhum setor censitário encontrado para {nome_municipio} ({cd_mun}).")

        # 3b. Enriquecimento automático demografia + renda real do Censo 2022 via SQLite ?mode=ro
        demog_map = self.consultar_demografia_municipio(uf_up, cd_mun)
        has_income_sql = any(
            (v.get("renda_media") is not None or v.get("renda_mediana") is not None)
            for v in demog_map.values()
        )
        has_income_final = bool(campo_renda) or has_income_sql

        extra_demog_cols = [
            "dom_ocupados",
            "dom_temporada",
            "dom_vagos",
            "moradores_por_dom",
            "pop_0_14",
            "pop_15_59",
            "pop_60_mais",
            "total_responsaveis",
            "renda_mediana",
        ]

        setores_layer = QgsVectorLayer(f"MultiPolygon?crs=EPSG:{epsg_utm}", f"setores_{slug}", "memory")
        pr_s = setores_layer.dataProvider()
        attrs_def = [make_field("cd_setor", T_STR), make_field("pop_res", T_DBL)]
        if has_income_final:
            attrs_def.append(make_field("renda_media", T_DBL))
        for col in extra_demog_cols:
            attrs_def.append(make_field(col, T_DBL))
        pr_s.addAttributes(attrs_def)
        setores_layer.updateFields()
        feats_s = []
        for gq, cd_set, pop_v, renda_v in setores_rows:
            gq.convertToMultiType()
            ft = QgsFeature(setores_layer.fields())
            ft.setGeometry(gq)
            drec = demog_map.get(str(cd_set).strip().rstrip("P"), {})
            ft.setAttribute("cd_setor", cd_set)
            ft.setAttribute("pop_res", pop_v)
            if has_income_final:
                if campo_renda:
                    ft.setAttribute("renda_media", renda_v)
                else:
                    rm = drec.get("renda_media")
                    rmed = drec.get("renda_mediana")
                    # Usa V06004 (média) como principal ABEP/FGV, com fallback V06006 (mediana) somente se V06004 for NULL
                    ft.setAttribute("renda_media", rm if rm is not None else rmed)
            for col in extra_demog_cols:
                ft.setAttribute(col, drec.get(col))
            feats_s.append(ft)
        pr_s.addFeatures(feats_s)
        setores_layer.updateExtents()

        # 4. Constrói limite de trabalho (mancha urbana + buffer 50 m quando apenas_urbana=True)
        if usou_urbana:
            lim_geom = QgsGeometry.unaryUnion([r[0] for r in setores_rows]).makeValid()
            lim_geom = lim_geom.buffer(50.0, 8).makeValid()
        else:
            lim_geom = mun_geom
        lim_geom.convertToMultiType()

        limite_layer = QgsVectorLayer(f"MultiPolygon?crs=EPSG:{epsg_utm}", f"limite_{slug}", "memory")
        pr_l = limite_layer.dataProvider()
        pr_l.addAttributes([make_field("municipio", T_STR), make_field("codigo_ibge", T_STR)])
        limite_layer.updateFields()
        f_l = QgsFeature(limite_layer.fields())
        f_l.setGeometry(lim_geom)
        f_l.setAttributes([nome_municipio, cd_mun])
        pr_l.addFeatures([f_l])
        limite_layer.updateExtents()

        # 5. POIs CNEFE 2022 em SQLite ?mode=ro (opcional se base não existir)
        pois_layer = None
        if camadas.get("cnefe_sqlite") is not None:
            pois_layer = self.carregar_camada_pois_cnefe(
                uf=uf_up,
                codigo_ibge=cd_mun,
                epsg_destino=epsg_utm,
                codigos_especie=(2, 4, 5, 6),
                transform_context=tctx,
            )

        # 6. Malha viária disponível (recortada municipal ou Silver R-Tree estadual)
        malha_viaria_path = camadas.get("malha_viaria_municipio") or camadas.get("osm_roads_silver")

        # 6b. Restrições ambientais/legais Silver POQM (tema_04_restricoes_*) + camada extra opcional
        restricoes_layer = self.carregar_camada_restricoes(
            uf=uf_up,
            epsg_utm=epsg_utm,
            bbox_utm=lim_geom.boundingBox(),
            transform_context=tctx,
            extra_layer_path=extra_restrictions_path,
        )

        # 7. Diretório de saída seguro e isolado
        if dir_saida_override is not None:
            dir_saida = Path(dir_saida_override).resolve()
        else:
            dir_saida = (self.dir_dados / uf_up / "dados_processados" / "geomarketing" / slug).resolve()
        if {p.lower() for p in dir_saida.parts} & {"dados_brutos", "fundamentais"}:
            raise PermissionError(f"Diretório de saída bloqueado (somente leitura): {dir_saida}")
        dir_saida.mkdir(parents=True, exist_ok=True)

        return {
            "uf": uf_up,
            "nome_municipio": nome_municipio,
            "codigo_ibge": cd_mun,
            "slug": slug,
            "zona_utm": zona_utm,
            "epsg_utm": epsg_utm,
            "apenas_urbana": usou_urbana,
            "limite_layer": limite_layer,
            "setores_layer": setores_layer,
            "pois_layer": pois_layer,
            "campo_pop": "pop_res",
            "campo_renda": "renda_media" if has_income_final else "",
            "has_income": has_income_final,
            "malha_viaria_path": str(malha_viaria_path) if malha_viaria_path else None,
            "restricoes_layer": restricoes_layer,
            "dir_saida": str(dir_saida),
            "setores_count": len(setores_rows),
            "pois_count": int(pois_layer.featureCount()) if pois_layer is not None else 0,
            "camadas_aux": {k: str(v) if v else None for k, v in camadas.items()},
        }

    def consultar_cnefe_municipio(
        self,
        uf: str,
        codigo_ibge: str,
        codigos_especie: Optional[Sequence[int]] = None,
        bbox_wgs84: Optional[Tuple[float, float, float, float]] = None,
    ) -> List[Tuple[int, float, float]]:
        """
        Consulta estabelecimentos CNEFE 2022 em SQLite via `?mode=ro` (URI somente leitura)
        com queries estritamente parametrizadas para respeitar o teto de 4 GB RAM.

        bbox_wgs84: tupla opcional (xmin, ymin, xmax, ymax) em EPSG:4326/4674.
        """
        sqlite_path = self.resolver_cnefe_sqlite(uf)
        if sqlite_path is None:
            raise FileNotFoundError(
                f"Base SQLite CNEFE 2022 não encontrada para {uf.upper()} em {self.dir_dados}."
            )

        cd_mun = str(codigo_ibge).strip()
        sql = "SELECT cod_especie, lat, lon FROM cnefe_estabelecimentos WHERE cd_mun = ?"
        params: List[object] = [cd_mun]

        if codigos_especie:
            especies = [int(c) for c in codigos_especie]
            placeholders = ", ".join(["?"] * len(especies))
            sql += " AND cod_especie IN (" + placeholders + ")"
            params.extend(especies)

        if bbox_wgs84 is not None:
            xmin, ymin, xmax, ymax = (float(v) for v in bbox_wgs84)
            sql += " AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ?"
            params.extend([xmin, xmax, ymin, ymax])

        uri = f"file:{sqlite_path.as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            cur = con.cursor()
            cur.execute(sql, tuple(params))
            return [(int(r[0]), float(r[1]), float(r[2])) for r in cur.fetchall() if r[1] is not None and r[2] is not None]
        finally:
            con.close()

    def carregar_camada_pois_cnefe(
        self,
        uf: str,
        codigo_ibge: str,
        epsg_destino: int = 4674,
        codigos_especie: Tuple[int, ...] = (2, 4, 5, 6),
        transform_context=None,
    ):
        """
        Carrega pontos CNEFE 2022 do município em camada de memória QGIS (sem carregar
        a base estadual completa em RAM).
        """
        from qgis.core import (
            QgsCoordinateReferenceSystem,
            QgsCoordinateTransform,
            QgsFeature,
            QgsGeometry,
            QgsPointXY,
            QgsProject,
            QgsVectorLayer,
        )
        from ..core.qgis_compat import T_INT, T_STR, make_field

        rows = self.consultar_cnefe_municipio(
            uf=uf,
            codigo_ibge=str(codigo_ibge),
            codigos_especie=codigos_especie,
        )
        epsg_dest = int(epsg_destino)
        vl = QgsVectorLayer(f"Point?crs=EPSG:{epsg_dest}", f"cnefe_pois_{codigo_ibge}", "memory")
        pr = vl.dataProvider()
        pr.addAttributes([make_field("cod_especie", T_INT), make_field("cd_mun", T_STR)])
        vl.updateFields()

        src_crs = QgsCoordinateReferenceSystem("EPSG:4674")
        dst_crs = QgsCoordinateReferenceSystem(f"EPSG:{epsg_dest}")
        xform = None
        if dst_crs != src_crs:
            tctx = transform_context if transform_context is not None else QgsProject.instance().transformContext()
            xform = QgsCoordinateTransform(src_crs, dst_crs, tctx)

        cd_mun_str = str(codigo_ibge).strip()
        feats = []
        for cod_esp, lat, lon in rows:
            pt = QgsPointXY(lon, lat)
            if xform is not None:
                pt = xform.transform(pt)
            f = QgsFeature(vl.fields())
            f.setGeometry(QgsGeometry.fromPointXY(pt))
            f.setAttributes([int(cod_esp), cd_mun_str])
            feats.append(f)

        if feats:
            pr.addFeatures(feats)
            vl.updateExtents()
        return vl

    def resolver_camadas_municipio(
        self,
        uf: str,
        municipio: str,
        epsg_utm: Optional[int] = None,
    ) -> Dict[str, Optional[Path]]:
        """
        Localiza (somente leitura) as principais bases Geo-Peter disponíveis para o município.
        Retorna dicionário com Paths existentes ou None.
        """
        uf_up = str(uf).strip().upper()
        slug = _normalizar_slug(municipio)
        base_uf = self.dir_dados / uf_up
        dir_vetor_mun = base_uf / "dados_processados" / "vetor" / slug
        dir_socio_mun = base_uf / "dados_processados" / "socioeconomia" / slug
        dir_prep_vetor = base_uf / "dados_preparados" / "vetor"

        perfil = self._carregar_perfil_uf(uf_up)

        limites_municipais = None
        osm_roads_silver = None
        if perfil is not None:
            try:
                cand_lim = perfil.resolver_caminho_bruto("tema_01_limites")
                limites_municipais = cand_lim if cand_lim.exists() else None
            except Exception:
                limites_municipais = None

            if epsg_utm:
                try:
                    cand_osm, _ = perfil.resolver_caminho_vetor("tema_18_osm_roads", epsg_utm=int(epsg_utm))
                    if cand_osm.exists():
                        osm_roads_silver = cand_osm
                except Exception:
                    osm_roads_silver = None

        if osm_roads_silver is None and epsg_utm:
            mapa_zona = {31980: "20s", 31981: "21s", 31982: "22s", 31983: "23s"}
            zona = mapa_zona.get(int(epsg_utm))
            if zona:
                cand = dir_prep_vetor / f"tema_18_osm_roads_utm{zona}.gpkg"
                if cand.exists():
                    osm_roads_silver = cand

        def _buscar_gpkg(diretorio: Path, padroes: Sequence[str]) -> Optional[Path]:
            if not diretorio.exists():
                return None
            for pat in padroes:
                matches = sorted(diretorio.glob(pat))
                if matches:
                    return matches[0]
            return None

        return {
            "limites_municipais": limites_municipais,
            "cnefe_sqlite": self.resolver_cnefe_sqlite(uf_up),
            "osm_roads_silver": osm_roads_silver,
            "malha_viaria_municipio": _buscar_gpkg(
                dir_vetor_mun,
                [f"malha_viaria_urbana_{slug}.gpkg", f"*malha_viaria*{slug}*.gpkg"],
            ),
            "polos_dbscan_tema19": _buscar_gpkg(
                dir_vetor_mun,
                [
                    f"clusters_economicos_cnefe_{slug}.gpkg",
                    f"*dbscan*{slug}*.gpkg",
                    f"*polos_comerciais*{slug}*.gpkg",
                    f"tema_19*{slug}*.gpkg",
                ],
            ),
            "centralidade_tema20": _buscar_gpkg(
                dir_vetor_mun,
                [f"*centralidade*{slug}*.gpkg", f"tema_20*{slug}*.gpkg"],
            ),
            "isocronas_tema21": _buscar_gpkg(
                dir_vetor_mun,
                [f"*isocronas*{slug}*.gpkg", f"tema_21*{slug}*.gpkg"],
            ),
            "voronoi_tema22": _buscar_gpkg(
                dir_vetor_mun,
                [f"*voronoi*{slug}*.gpkg", f"tema_22*{slug}*.gpkg"],
            ),
            "setores_socioeconomia": _buscar_gpkg(
                dir_socio_mun / "vetor",
                [f"setores_socioeconomicos_censo2022_{slug}.gpkg", f"*setores*{slug}*.gpkg", "*.gpkg"],
            )
            or _buscar_gpkg(
                dir_socio_mun,
                [f"*setores*{slug}*.gpkg", f"*socioeconomia*{slug}*.gpkg", "*.gpkg"],
            )
            or _buscar_gpkg(
                dir_vetor_mun,
                [f"*setores_censitarios*{slug}*.gpkg", f"*socioeconomia*{slug}*.gpkg"],
            ),
        }

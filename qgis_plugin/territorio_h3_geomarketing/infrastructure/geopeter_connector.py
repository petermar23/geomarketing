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
            base_uf / "dados_brutos" / "demografia_e_socioeconomia" / f"cnefe_2022_{uf_l}" / f"cnefe_2022_{uf_l}_indexado.sqlite",
        ]
        return _first_existing(candidatos)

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

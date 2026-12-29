# -*- coding: utf-8 -*-
"""
Utilitários de compatibilidade Qt5/Qt6, leitura segura de atributos IBGE,
resolução dinâmica de CRS SIRGAS 2000 UTM (MS 20S/21S/22S e SP 22S/23S)
e proteção de saída contra gravação em diretórios somente leitura.
"""

from datetime import datetime
import math
from pathlib import Path
from typing import Optional

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsField,
    QgsRectangle,
)

try:
    from qgis.PyQt.QtCore import QMetaType

    T_STR = QMetaType.Type.QString
    T_INT = QMetaType.Type.Int
    T_DBL = QMetaType.Type.Double
except (ImportError, AttributeError):
    from qgis.PyQt.QtCore import QVariant

    T_STR = QVariant.String
    T_INT = QVariant.Int
    T_DBL = QVariant.Double


READONLY_DIR_NAMES = {"dados_brutos", "fundamentais"}
# SRIDs inadequados para cálculo métrico (Pseudo-Mercator, Policônica e UTM WGS 84 sul 20S-23S)
_BANNED_METRIC_SRIDS = frozenset({3857, 5000 + 880, *range(32700 + 20, 32700 + 24)})
_NULL_SENTINELS = {"", "NULL", "NONE", "NAN", "X", "-", "..", "..."}


def make_field(name: str, field_type) -> QgsField:
    """Cria QgsField compatível com QGIS 3.x (Qt5) e QGIS 4.x (Qt6)."""
    return QgsField(name, field_type)


def is_null_value(val) -> bool:
    """Detecta None e QVariant(NULL) de forma segura entre Qt5 e Qt6."""
    if val is None:
        return True
    if hasattr(val, "isNull") and callable(val.isNull):
        try:
            if val.isNull():
                return True
        except Exception:
            pass
    return False


def safe_float(val) -> Optional[float]:
    """
    Converte atributo para float sem imputar 0.0 em valores ausentes/sigilo IBGE.
    Retorna None para NULL, vazio, 'X', '-', NaN ou infinito.
    """
    if is_null_value(val):
        return None
    if isinstance(val, (int, float)):
        fval = float(val)
        return None if (math.isnan(fval) or math.isinf(fval)) else fval
    txt = str(val).strip()
    if txt.upper() in _NULL_SENTINELS:
        return None
    txt = txt.replace(",", ".")
    try:
        fval = float(txt)
    except (TypeError, ValueError):
        return None
    if math.isnan(fval) or math.isinf(fval):
        return None
    return fval


def safe_int(val, default: int = 0) -> int:
    """Converte atributo para int de forma segura usando safe_float."""
    fval = safe_float(val)
    return int(round(fval)) if fval is not None else default


def safe_str(val, default: str = "") -> str:
    """Converte atributo para str tratando None e QVariant(NULL)."""
    if is_null_value(val):
        return default
    txt = str(val).strip()
    if txt.upper() in {"NULL", "NONE"}:
        return default
    return txt if txt else default


def resolve_sirgas_utm_crs(
    extent_rect: QgsRectangle,
    src_crs: QgsCoordinateReferenceSystem,
    transform_context,
) -> QgsCoordinateReferenceSystem:
    """
    Resolve CRS métrico SIRGAS 2000 UTM dinâmico pelo centroide da extensão.
    Recalcula automaticamente se a camada usar Pseudo-Mercator, Policônica ou UTM WGS84.
    Cobre automaticamente:
      - MS: 20S (EPSG:31980), 21S (EPSG:31981), 22S (EPSG:31982)
      - SP: 22S (EPSG:31982), 23S (EPSG:31983)
    """
    if src_crs.isValid() and not src_crs.isGeographic():
        auth = src_crs.authid().upper()
        try:
            srid = int(auth.split(":")[1]) if auth.startswith("EPSG:") else None
        except (IndexError, ValueError):
            srid = None
        if srid not in _BANNED_METRIC_SRIDS:
            return src_crs

    sirgas_geo = QgsCoordinateReferenceSystem("EPSG:4674")
    pt = extent_rect.center()
    if src_crs.isValid() and src_crs != sirgas_geo:
        xform = QgsCoordinateTransform(src_crs, sirgas_geo, transform_context)
        pt = xform.transform(pt)

    lon = float(pt.x())
    lat = float(pt.y())
    zone = int((lon + 180.0) // 6.0) + 1
    zone = max(1, min(60, zone))
    epsg = (31960 + zone) if lat < 0.0 else (31954 + zone)
    return QgsCoordinateReferenceSystem(f"EPSG:{epsg}")


def safe_html_output_path(path_str: str) -> Path:
    """
    Valida caminho de saída HTML impedindo escrita em dados_brutos/ ou fundamentais/.
    Cria o diretório pai caso ainda não exista.
    """
    out = Path(path_str).resolve()
    parts_lower = {p.lower() for p in out.parts}
    blocked = parts_lower & READONLY_DIR_NAMES
    if blocked:
        raise PermissionError(
            f"Escrita bloqueada em diretório somente leitura ({sorted(blocked)}): {out}"
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def write_text_with_lock_fallback(path_str: str, content: str, overwrite: bool = True) -> Path:
    """
    Grava arquivo texto em UTF-8 com validação de pasta somente leitura, checagem
    explícita de existência (overwrite) e fallback com timestamp em caso de PermissionError.
    """
    out = safe_html_output_path(path_str)
    if out.exists() and not overwrite:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = out.with_name(f"{out.stem}_{stamp}{out.suffix}")
    try:
        out.write_text(content, encoding="utf-8")
        return out
    except PermissionError:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        fallback = out.with_name(f"{out.stem}_{stamp}{out.suffix}")
        fallback.write_text(content, encoding="utf-8")
        return fallback

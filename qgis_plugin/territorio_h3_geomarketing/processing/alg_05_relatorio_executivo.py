# -*- coding: utf-8 -*-
"""
Algoritmo 2C — Relatório Executivo HTML/PDF + Diagnóstico 4 Ps + Street View
Estágio 2 (Entrega Executiva): consolida o ranking gerado pelo Algoritmo 2B em um
relatório HTML5 autônomo (imprimível em PDF) com recomendação em 1 frase, auditoria
dos 3 erros clássicos, diagnóstico dos 4 Ps Geográficos, nota LGPD e links diretos
para validação de fachada no Google Street View.
"""

from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
)

from ..core.qgis_compat import safe_float, safe_int, safe_str, write_text_with_lock_fallback
from ..core.report_builder import build_executive_html_report


class RelatorioExecutivoAlgorithm(QgsProcessingAlgorithm):
    INPUT_RANKED_CANDIDATES = "INPUT_RANKED_CANDIDATES"
    STUDY_TITLE = "STUDY_TITLE"
    BUSINESS_QUESTION = "BUSINESS_QUESTION"
    SOCIO_CRITERION = "SOCIO_CRITERION"
    DEMOGRAPHIC_BASE = "DEMOGRAPHIC_BASE"
    WEIGHT_METHOD = "WEIGHT_METHOD"
    TRADE_AREA_MODE = "TRADE_AREA_MODE"
    TICKET_MEDIO = "TICKET_MEDIO"
    OUTPUT_HTML = "OUTPUT_HTML"

    def tr(self, text):
        return QCoreApplication.translate("RelatorioExecutivoAlgorithm", text)

    def name(self):
        return "relatorio_executivo"

    def displayName(self):
        return self.tr("2C · Relatório Executivo HTML + Links Street View")

    def group(self):
        return self.tr("Estágio 2 — Simulação Microespacial")

    def groupId(self):
        return "estagio_2_micro"

    def shortHelpString(self):
        return self.tr(
            "Gera o Relatório Executivo HTML5 (pronto para impressão em PDF) a partir da camada "
            "de Ranking de Candidatos (saída do Algoritmo 2B), contendo recomendação em 1 frase, "
            "Auditoria dos 3 Erros Clássicos, Diagnóstico dos 4 Ps Geográficos, nota de Higiene "
            "de Dados LGPD e botões diretos de validação em campo no Google Street View."
        )

    def createInstance(self):
        return RelatorioExecutivoAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_RANKED_CANDIDATES,
                self.tr("Camada de Ranking de Candidatos (saída 2B)"),
                [QgsProcessing.TypeVectorPoint],
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STUDY_TITLE,
                self.tr("Título do Estudo de Expansão"),
                defaultValue="Estudo de Localização — Território H3",
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.BUSINESS_QUESTION,
                self.tr("Etapa 1 — Pergunta de Negócio (com critério de resposta)"),
                defaultValue="Qual ponto candidato concentra mais público-alvo aderente na área de influência com menor canibalização?",
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.SOCIO_CRITERION,
                self.tr("Critério Socioeconômico Documentado"),
                defaultValue="ABEP Critério Brasil",
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.DEMOGRAPHIC_BASE,
                self.tr("Base Demográfica Utilizada"),
                defaultValue="PEA-Dia (Fluxo Diurno)",
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.WEIGHT_METHOD,
                self.tr("Método de Ponderação Utilizado"),
                defaultValue="AHP (CR < 0,10) + Modelo de Huff",
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.TRADE_AREA_MODE,
                self.tr("Desenho de Área de Influência"),
                defaultValue="Isócrona / Rede Viária OSM (3 anéis)",
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.TICKET_MEDIO,
                self.tr("Ticket Médio do Negócio (R$)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=45.0,
                minValue=1.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFileDestination(
                self.OUTPUT_HTML,
                self.tr("Arquivo HTML do Relatório Executivo"),
                fileFilter="Relatório HTML (*.html)",
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        src = self.parameterAsSource(parameters, self.INPUT_RANKED_CANDIDATES, context)
        study_title = self.parameterAsString(parameters, self.STUDY_TITLE, context)
        business_question = self.parameterAsString(parameters, self.BUSINESS_QUESTION, context)
        socio_criterion = self.parameterAsString(parameters, self.SOCIO_CRITERION, context)
        demographic_base = self.parameterAsString(parameters, self.DEMOGRAPHIC_BASE, context)
        weight_method = self.parameterAsString(parameters, self.WEIGHT_METHOD, context)
        trade_area_mode = self.parameterAsString(parameters, self.TRADE_AREA_MODE, context)
        ticket_medio = self.parameterAsDouble(parameters, self.TICKET_MEDIO, context)
        output_html = self.parameterAsFileOutput(parameters, self.OUTPUT_HTML, context)

        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        to_wgs = (
            QgsCoordinateTransform(src.sourceCrs(), wgs84, context.transformContext())
            if src.sourceCrs() != wgs84
            else None
        )

        fnames = set(src.fields().names())
        rows = []
        for idx, feat in enumerate(src.getFeatures(), start=1):
            if not feat.hasGeometry():
                continue
            g = QgsGeometry(feat.geometry())
            if to_wgs:
                g.transform(to_wgs)
            pt = g.centroid().asPoint()

            def _num(col, default=0.0):
                if col not in fnames:
                    return default
                val = safe_float(feat[col])
                return val if val is not None else default

            def _txt(col, default=""):
                return safe_str(feat[col], default) if col in fnames else default

            huff_dem = _num("huff_demanda", 0.0)
            rows.append(
                {
                    "rank": safe_int(feat["rank"], 0) if "rank" in fnames else 0,
                    "nome": _txt("nome", f"Candidato #{idx}"),
                    "lat": _num("lat", pt.y()),
                    "lng": _num("lng", pt.x()),
                    "score_h3": _num("score_h3", 0.0),
                    "pea_dia": _num("pea_dia", 0.0),
                    "pop_res": _num("pop_res", 0.0),
                    "renda_media": _num("renda_media", 0.0),
                    "classe_socio": _txt("classe_socio", "-"),
                    "cluster_nome": _txt("cluster_nome", "Territorial"),
                    "concorrentes": safe_int(feat["concorrentes"], 0) if "concorrentes" in fnames else 0,
                    "huff_demanda": huff_dem,
                    "huff_share_pct": _num("huff_share_pct", 0.0),
                    "ganho_liquido": _num("ganho_liquido", huff_dem),
                    "canibalizacao_pct": _num("canibalizacao_pct", 0.0),
                    "similaridade": _num("similaridade", 0.0),
                }
            )

        html_doc = build_executive_html_report(
            study_title=study_title,
            business_question=business_question,
            socio_criterion=socio_criterion,
            demographic_base=demographic_base,
            weight_method=weight_method,
            trade_area_mode=trade_area_mode,
            ticket_medio=ticket_medio,
            candidates=rows,
        )

        final_path = write_text_with_lock_fallback(output_html, html_doc, overwrite=True)
        if str(final_path) != str(output_html):
            feedback.pushWarning(
                f"Arquivo destino estava bloqueado; relatório salvo em fallback: {final_path}"
            )
        feedback.pushInfo(f"Relatório Executivo gerado com {len(rows)} ponto(s) em: {final_path}")
        return {self.OUTPUT_HTML: str(final_path)}

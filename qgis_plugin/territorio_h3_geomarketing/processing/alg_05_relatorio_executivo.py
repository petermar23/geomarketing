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
    QgsProject,
)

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
            QgsCoordinateTransform(src.sourceCrs(), wgs84, QgsProject.instance())
            if src.sourceCrs() != wgs84
            else None
        )

        fnames = src.fields().names()
        rows = []
        for idx, feat in enumerate(src.getFeatures(), start=1):
            g = QgsGeometry(feat.geometry())
            if to_wgs:
                g.transform(to_wgs)
            pt = g.centroid().asPoint()

            def _get(col, default):
                return feat[col] if (col in fnames and feat[col] is not None) else default

            rows.append(
                {
                    "nome": _get("nome", f"Candidato #{idx}"),
                    "lat": float(_get("lat", pt.y())),
                    "lng": float(_get("lng", pt.x())),
                    "score_h3": float(_get("score_h3", 0.0)),
                    "pea_dia": float(_get("pea_dia", 0.0)),
                    "pop_res": float(_get("pop_res", 0.0)),
                    "renda_media": float(_get("renda_media", 0.0)),
                    "classe_socio": str(_get("classe_socio", "-")),
                    "cluster_nome": str(_get("cluster_nome", "Territorial")),
                    "concorrentes": int(_get("concorrentes", 0)),
                    "huff_demanda": float(_get("huff_demanda", 0.0)),
                    "huff_share_pct": float(_get("huff_share_pct", 0.0)),
                    "canibalizacao_pct": float(_get("canibalizacao_pct", 0.0)),
                    "similaridade": float(_get("similaridade", 0.0)),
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

        with open(output_html, "w", encoding="utf-8") as fp:
            fp.write(html_doc)

        feedback.pushInfo(f"Relatório Executivo gerado com {len(rows)} ponto(s) em: {output_html}")
        return {self.OUTPUT_HTML: output_html}

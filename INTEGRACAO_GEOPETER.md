# Guia de Integração: Território H3 × Ecossistema Geo-Peter (QGIS — MS e SP)

Este documento orienta o **Antigravity** (e a equipe de engenharia GIS) sobre como integrar o plugin `territorio_h3_geomarketing` (localizado em `qgis_plugin/territorio_h3_geomarketing/`) ao ecossistema QGIS **Geo-Peter** (`C:\DADOS`), aproveitando 100% da infraestrutura já consolidada e fechando as 3 lacunas comerciais identificadas frente a plataformas como o Cortex Geofusion.

---

## 1. Decisão Arquitetural: Integração em Camadas (Não Começar do Zero)

O ecossistema **Geo-Peter** já resolve a engenharia pesada de dados locais em baixa memória (~4 GB RAM) para **MS (79 municípios)** e **SP (645 municípios)**. Portanto, o motor matemático desenvolvido neste repositório deve operar como a **Camada de Inteligência Comercial & Decisão (Estágios 1B, 2B e 2C)** conectada sobre os repositórios existentes:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ CAMADA 4 · DECISÃO & ENTREGA EXECUTIVA (reaproveitar deste repositório)     │
│  • core/math_models.py  → AHP (CR < 0,10), PCA, OLS, K-Means, Huff, MaxCap │
│  • core/report_builder.py → Dossiê HTML comparativo + Street View + 4 Ps   │
│  • Integração com LocalizacaoMSPlugin (Mapas de Situação/Encartes) e QML   │
├─────────────────────────────────────────────────────────────────────────────┤
│ CAMADA 3 · GRADE HEXAGONAL UNIFICADA & PROJEÇÃO TEMPORAL (refatorar alg_01) │
│  • Malha H3 (Res 8/9/10) ou Hexágono Métrico em UTM dinâmico (22S / 23S)   │
│  • Fator opcional de projeção demográfica (IBGE/SEADE) e IPCA pós-2022     │
├─────────────────────────────────────────────────────────────────────────────┤
│ CAMADA 2 · MOTORES ESPACIAIS GEO-PETER (reaproveitar integralmente)         │
│  • Tema 19: Clusters DBSCAN (CNEFE) → Polos geradores (POIs)               │
│  • Tema 20: Betweenness Centrality (OSM) → Fluxo de passagem/Acessibilidade│
│  • Tema 21: Isócronas reais OSM (15 min) → Matriz T_ij para Huff & MaxCap  │
│  • Tema 22: Voronoi → Baseline determinístico de Vazios de Mercado         │
│  • Socioeconomia IBGE (domain/) → Setor a setor (sem armadilha das médias) │
├─────────────────────────────────────────────────────────────────────────────┤
│ CAMADA 1 · INFRAESTRUTURA C:\DADOS (reaproveitar integralmente)             │
│  • infrastructure/ibge_reader.py (SQLite ?mode=ro + OGR)                   │
│  • cnefe_2022_sp_indexado.sqlite (~22,9M endereços) / base MS              │
│  • tema_18_osm_roads_utm22s/23s.gpkg (~1,38M vias com R-Tree)              │
│  • Divisor de fuso dinâmico no meridiano -48.0°W (EPSG:31982 / EPSG:31983) │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Opções de empacotamento no QGIS:**
- **Opção A (Recomendada — Plugin Satélite):** Manter `territorio_h3_geomarketing` como plugin independente que consome automaticamente as camadas/bancos de `C:\DADOS` e as saídas dos Temas 18–22. Reduz acoplamento e facilita manutenção.
- **Opção B (Monolito Temático):** Migrar `core/math_models.py`, `core/report_builder.py` e os algoritmos `alg_01` a `alg_05` como **Temas 24 a 27** dentro de `plugin_qgis_inteligencia_urbana_ms` / `_sp`.

---

## 2. Mapa de Reaproveitamento por Arquivo

| Módulo / Arquivo Atual | Ação Recomendada | Como Conectar no Geo-Peter |
| :--- | :--- | :--- |
| `qgis_plugin/territorio_h3_geomarketing/core/math_models.py` | **Manter integralmente (100% reutilizável)** | NumPy puro, sem `scipy`/`sklearn`. Contém AHP (Saaty + CR), PCA (Dantas, 2021), OLS, K-Means, Huff (1963), MaxCap (Goodchild/ReVelle), Similaridade e Fisher-Jenks. |
| `qgis_plugin/territorio_h3_geomarketing/core/report_builder.py` | **Manter e estender** | Conectar com `presentation/socioeconomia_exporters.py` (ReportLab PDF + fallback `PermissionError`) e inserir miniaturas/mapas gerados pelo `LocalizacaoMSPlugin`. |
| `processing/alg_01_grade_geodemanda.py` | **Refatorar ingestão de dados** | Substituir/complementar a entrada vetorial genérica por leitura direta de `C:\DADOS` via `ibge_reader.py` (`?mode=ro`), filtrando por `CD_MUN` / bounding box e fuso `-48.0°W` para manter consumo < 4 GB RAM. |
| `processing/alg_02_pesos_score.py` | **Manter e enriquecer entradas** | Permitir mapear o campo de **Centralidade OSM (Tema 20)** como critério de Acessibilidade e a densidade dos **Clusters DBSCAN (Tema 19)** como critério de Polos/POIs. |
| `processing/alg_03_areas_influencia.py` | **Substituir/Delegar núcleo viário ao Tema 21** | Quando as isócronas do **Tema 21** estiverem disponíveis, usá-las diretamente nos 3 anéis (60% / 25% / 15%) em vez do `native:serviceareafromlayer` genérico; manter o cálculo de matriz de sobreposição (%). |
| `processing/alg_04_huff_maxcap.py` | **Evoluir matriz de impedância $T_{ij}$** | Aceitar matriz de tempo/distância real da rede OSM (Tema 18/21) em vez de apenas distância euclidiana entre centróides, além de opção de calibração empírica de $\beta$ com vendas históricas. |
| `processing/alg_05_relatorio_executivo.py` | **Integrar ao fluxo de entrega** | Aceitar a saída do Comparador de Pontos (`Ponto A vs. B vs. C`) do `inteligencia_urbana` e gerar o dossiê HTML/PDF com links de Street View, 4 Ps e auditoria dos 3 erros clássicos. |

---

## 3. Roteiro de Refatoração para o Antigravity (Ordem de Execução)

### Fase 1 — Conector Nativo `C:\DADOS` e Projeção Temporal (Lacuna 1)
1. Criar `infrastructure/geopeter_connector.py` dentro de `territorio_h3_geomarketing/` espelhando o padrão de `fluxo_socioeconomico_ibge_sp`:
   - Detecção automática do estado (`MS` vs `SP`) e diretório (`C:\DADOS\MS` ou `C:\DADOS\SP`).
   - Cálculo automático do CRS projetado pela regra do meridiano `-48.0°W` (`EPSG:31982` a oeste, `EPSG:31983` a leste).
   - Consulta SQLite somente leitura (`file:...?mode=ro`, `uri=True`) por município/bbox em `cnefe_2022_sp_indexado.sqlite` (sem carregar 22,9M de linhas em RAM).
   - Preservação rigorosa da análise setor a setor (sem "armadilha das médias") e tratamento separado de **FCU (Favelas e Comunidades Urbanas)** e populações tradicionais.
2. Adicionar no `alg_01_grade_geodemanda.py` dois parâmetros numéricos opcionais de atualização pós-Censo 2022:
   - `TAXA_CRESC_POP_ANUAL` (ex.: taxa geométrica anual municipal IBGE/SEADE) × anos desde 2022.
   - `FATOR_IPCA_RENDA` (ex.: fator acumulado IPCA desde 2022) aplicado sobre a renda média domiciliar antes da classificação ABEP/FGV.

### Fase 2 — Grade Hexagonal Unificada + Temas 19, 20 e 22 (Lacuna 2)
1. No `alg_01`, agregar em cada hexágono H3/métrico:
   - Setores censitários IBGE 2022 (por interseção ponderada por área ou centróide CNEFE, preservando `domain/trabalho_rendimento.py` e `indicadores_demograficos.py`).
   - Contagem/peso de **Clusters DBSCAN (Tema 19)** dentro da célula.
   - Média/máximo da **Betweenness Centrality (Tema 20)** das vias OSM que cruzam a célula.
   - Indicador de **Vazio de Mercado (Tema 22 — Voronoi)** para cruzamento com o Score AHP/PCA.
2. No `alg_02`, aplicar estilização automática utilizando a convenção de `presentation/estilos_qml.py` (paleta sequencial/divergente com quebras de Fisher-Jenks já implementadas em `math_models.py`).

### Fase 3 — Huff & MaxCap sobre Rede Viária Real OSM (Tema 18 + Tema 21)
1. Estender `alg_04_huff_maxcap.py` para aceitar opcionalmente uma tabela/camada de **Matriz Origem-Destino (OD)** ou isócronas do **Tema 21** (usando `tema_18_osm_roads_utm22s/23s.gpkg` com índice R-Tree).
2. Substituir $T_{ij}$ euclidiano pelo tempo de viagem em minutos na rede OSM ($T_{ij}^{\text{OSM}}$) na equação de Huff:
   $$P_{ij} = \frac{S_j / (T_{ij}^{\text{OSM}})^\beta}{\sum_{k=1}^{n} S_k / (T_{ik}^{\text{OSM}})^\beta}$$
3. Expor o comparativo **Voronoi (determinístico, Tema 22) vs. Huff (probabilístico, `alg_04`)** nos atributos da camada de candidatos.

### Fase 4 — Benchmarking Comercial, Street View & Relatório Unificado (Lacuna 3)
1. Permitir informar o campo de **Faturamento Mensal Real** nas lojas existentes da rede:
   - Usar a regressão OLS (`compute_ols_weights` em `core/math_models.py`) quando houver $\ge 5$ lojas para calibrar pesos empiricamente.
   - Estimar faturamento potencial dos pontos candidatos via taxa de conversão por demanda capturada no Huff + Similaridade com a loja líder.
2. Integrar `core/report_builder.py` com:
   - Exportação dupla: **HTML executivo interativo** (com links clicáveis para Google Street View, Google Maps e OSM) + **PDF via ReportLab** seguindo o padrão de `socioeconomia_exporters.py` (incluindo fallback automático contra `PermissionError` no Windows).
   - Gancho opcional para acionar o `LocalizacaoMSPlugin` na geração dos Mapas de Situação, Vizinhança e Acessos Viários.

---

## 4. Checklist de Validação Técnica no QGIS (Windows / OSGeo4W)

Antes de liberar a versão integrada em produção:
- [ ] **Compatibilidade Qt5/Qt6:** manter `from qgis.PyQt.QtCore import ...` sem imports diretos de `PyQt5` ou `PyQt6`.
- [ ] **Memória RAM (SP — 645 municípios):** validar execução do `alg_01` sobre um município de grande porte (ex.: Campinas ou zona da RMSP) garantindo pico abaixo de **4 GB de RAM** via leitura `?mode=ro` + filtro espacial/IBGE.
- [ ] **Fuso UTM dinâmico:** testar um município a oeste de `-48.0°W` (`EPSG:31982`, ex.: Presidente Prudente / Campo Grande) e um a leste (`EPSG:31983`, ex.: São Paulo / Santos).
- [ ] **Consistência Matemática:** verificar `CR < 0.10` no AHP, soma dos pesos = `1.0`, soma das probabilidades de Huff por célula = `100%`, e conservação da demanda total no cenário Antes vs. Depois.
- [ ] **Governança & Citações:** manter nos relatórios apenas as referências científicas validadas (*Huff 1963*, *Nakanishi & Cooper 1974*, *Goodchild 1984 / ReVelle 1986*, *Roig-Tierno et al. 2013*, *Efentakis et al. 2013*, *Baviera-Puig et al. 2016*, *Montejano & Cruz Bello 2018*, *Salgado et al. 2019*, *Dantas 2021*, *Banerjee 2019* para LGPD).

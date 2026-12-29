# Território H3 — Plugin de Geomarketing & Localização para QGIS

Plugin de **Inteligência Geográfica e Simulação de Localizações** para **QGIS 3.28+ (LTR) e QGIS 4.x (Qt5/Qt6)**, projetado para análises de expansão comercial no Brasil (Censo IBGE 2022, CNEFE, Rede Viária OSM e base interna de lojas).

## Instalação no QGIS (1 minuto)

1. Baixe o arquivo `territorio_h3_geomarketing.zip`.
2. Abra o QGIS e vá em **Complementos → Gerenciar e Instalar Complementos...**
3. Clique na aba **Instalar a partir do ZIP**, selecione o arquivo `.zip` e clique em **Instalar Complemento**.
4. Os **5 algoritmos** aparecerão automaticamente em:
   - **Caixa de Ferramentas de Processamento → Território H3 — Geomarketing**
   - Menu **Complementos → Território H3 — Geomarketing**

### Dependências

- **Obrigatórias:** Nenhuma externa! Utiliza exclusivamente `qgis.core`, `processing` e `numpy` (já embutidos no instalador padrão do QGIS / OSGeo4W).
- **Opcional:** Se o pacote Python `h3` (`pip install h3`) estiver instalado no ambiente Python do QGIS, o Algoritmo 1A gera índices **Uber H3** nativos (Resoluções 8, 9 ou 10). Caso não esteja instalado, o plugin aciona automaticamente o **fallback nativo** (`native:creategrid`, hexágonos métricos em SIRGAS 2000 UTM), mantendo 100% do pipeline funcional.

---

## Arquitetura em Dois Estágios (Fundamentação Científica)

O fluxo segue o padrão metodológico em **dois estágios** (*Salgado/Libório et al., 2019*; *Roig-Tierno et al., 2013*; *Montejano & Cruz Bello, 2018*):

### Estágio 1 — Triagem Macroterritorial (Grade Hexagonal)
1. **`1A · Grade H3 / Hexagonal (Geodemanda & Geocompetição)`**
   - Gera malha H3 (Res 8/9/10) ou grade hexagonal métrica no recorte municipal.
   - Agrega setores censitários IBGE 2022 (População Residente, Renda Média Domiciliar e cálculo de **PEA-Dia**), pontos de interesse (**Geodemanda** / CNEFE) e concorrentes (**Geocompetição**).
   - Aplica **critério socioeconômico único documentado** (**ABEP Critério Brasil** ou **FGV Social 2024**), evitando a Armadilha 2.
2. **`1B · Score Multicritério (AHP / PCA / OLS) & K-Means`**
   - Calcula o Score territorial (0–100) com 4 modos de obtenção de pesos:
     - **AHP (Saaty / Roig-Tierno et al., 2013):** Matriz de comparação par-a-par com cálculo do autovetor principal e validação automática da Razão de Consistência ($CR < 0{,}10$).
     - **PCA (Dantas, 2021):** Pesos objetivos extraídos do 1º Componente Principal via decomposição espectral da matriz de correlação (`numpy`).
     - **Regressão OLS (Calibração Empírica):** Pesos ajustados sobre o faturamento real das unidades existentes (mínimo 5 lojas).
     - **Manual:** Pesos explícitos informados pelo analista.
   - Suporta polaridade competitiva (*evitar saturação* vs. *confrontar diretamente*).
   - Executa **Clusterização K-Means (4 arquétipos)** em `numpy`, identifica **Áreas Brancas** (alto score fora do raio das lojas atuais) e gera alertas da **Armadilha 1** (alta densidade bruta com baixa aderência ao público-alvo).

### Estágio 2 — Simulação Microespacial de Pontos Candidatos
3. **`2A · Áreas de Influência (3 Anéis / Rede OSM) & Sobreposição`**
   - Constrói anéis Primário (60%), Secundário (25%) e Terciário (15%) em 3 modos:
     - **Isocota (Buffer Métrico)** — triagem uniforme entre muitas praças;
     - **Distância Viária / Isócrona em Rede OSM** (`native:serviceareafromlayer`, *Efentakis et al., 2013*; *Montejano & Cruz, 2018*), respeitando barreiras físicas e viárias;
     - **Agrupamento Hexagonal** — dissolução de células adjacentes por limiar de acesso.
   - Calcula matriz exata de **Sobreposição / Canibalização (%)** entre lojas existentes e pontos candidatos.
4. **`2B · Modelo Probabilístico de Huff, MaxCap & Similaridade`**
   - Implementa o **Modelo de Huff (1963)** (*Montejano & Cruz Bello, 2018*; *Baviera-Puig et al., 2016*):
     $$P_{ij} = \frac{S_j / T_{ij}^\beta}{\sum_{k=1}^{n} (S_k / T_{ik}^\beta)}$$
   - Compara o cenário **Atual vs. Com Candidato**, quantificando a demanda capturada, o ganho líquido de market share e o percentual de canibalização da rede própria.
   - Inclui **Captura Máxima Competitiva (MaxCap / ILACS)** (*Goodchild, 1984*; *ReVelle, 1986*) e **Comparador de Similaridade** (distância euclidiana padronizada em relação à melhor loja existente).
5. **`2C · Relatório Executivo HTML + Street View`**
   - Gera relatório executivo autônomo (pronto para impressão em PDF) com ranking de N endereços, recomendação em 1 frase, **Diagnóstico dos 4 Ps Geográficos**, **Auditoria dos 3 Erros Clássicos**, nota de **Higiene de Dados LGPD** (*Banerjee, 2019*) e links diretos de validação em campo no **Google Street View**.

---

## Referências Bibliográficas Validadas

- **Baviera-Puig, A., Buitrago-Vera, J., & Escriba-Perez, C. (2016).** *Geomarketing Models in Supermarket Location Strategies.* Journal of Business Economics and Management, 17(6), 1205–1221.
- **Dantas, R. F. (2021).** *Análise multivariada de componentes principais e modelo multicritério aplicados à decisão de localização de empresa.* Revista Produção Online, 21(1), 203–230.
- **Efentakis, A. et al. (2013).** *Isochrones, Traffic and DE-MOgraphics.* ACM SIGSPATIAL.
- **Goodchild, M. F. (1984).** *ILACS: A Location Allocation Model for Retail Site Selection.* Journal of Retailing, 60, 84–100.
- **Huff, D. L. (1963).** *A Probabilistic Analysis of Shopping Center Trade Areas.* Land Economics, 39(1), 81–90.
- **Montejano, J. A., & Cruz Bello, G. M. (2018).** *Modelos de localización para geomarketing.* Espacialidades, 8(1), 95–120.
- **Nakanishi, M., & Cooper, L. G. (1974).** *Parameter Estimation for a Multiplicative Competitive Interaction Model.* Journal of Marketing Research, 11(3), 303–311.
- **Roig-Tierno, N., Baviera-Puig, A., & Buitrago-Vera, J. (2013).** *Business Opportunities Analysis Using GIS: The Retail Distribution Sector.* Global Business Perspectives, 1, 226–238.
- **Salgado, R. R., Libório, M. P., Martin, C. A. P., & Bernardes, P. (2019).** *WebGIS de geomarketing: solução de dois estágios para um problema de localização do varejo.* Raega, 46(1), 75–89.

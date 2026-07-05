# Indicadores de Criticidade — Análise Comparativa e Decisão

> Este relatório documenta a investigação que levou à substituição do `score_av`
> original (pesos ad-hoc não citáveis) e do modelo RandomForest de P(fatal) por
> dois indicadores estatisticamente fundamentados, ambos baseados no limite
> inferior de Wilson (1927): **FEAF — Frequência Esperada de Acidentes Fatais**
> (nome anterior "Score AV") e **ICL — Índice de Cauda Longa**.

## 1. Motivação — problemas do `score_av` original

```
score_av_antigo = (n_obitos × 5 + n_graves × 2) × log1p(n_acidentes)
```

- Os pesos 5 e 2 não têm citação: a justificativa interna do projeto ("alinhado
  ao MAIS — Maximum Abbreviated Injury Scale") não se sustenta — MAIS é uma
  escala categórica (1–6) de severidade de lesões *individuais*, não um esquema
  que produza uma razão "óbito pesa 2,5× uma lesão grave" para agregação de
  *contagens* por célula. Não há codificação MAIS nos dados da PRF.
- `n_obitos` é uma contagem de **pessoas mortas**, não de acidentes fatais —
  um acidente com múltiplas vítimas fatais gera `taxa_obito_pct` acima de 100%
  em células de baixo volume (confirmado: 140 das 9.632 células tinham
  `taxa_obito_pct > 100%`, chegando a 700%).

## 2. Revisão da literatura

Quatro artigos foram avaliados para identificar indicadores com base científica
citável (ver seção 8 para as referências completas):

| Artigo | Contribuição relevante |
|---|---|
| Feng et al. (2021) — TSLG Parte I | Criticidade = exposição × "desafio de manobra", inspirada na ISO 26262 (severidade × exposição × controlabilidade). Usa Importance Sampling (citando Zhao et al. 2017) para acelerar avaliação de eventos raros — mas exige distribuição contínua de parâmetros cinemáticos + modelo substituto simulável. |
| Zhang et al. (2022) | Importance Sampling + Normalizing Flows para estimar probabilidade de colisão. Sem dimensão de severidade (só colisão/não-colisão binária); exige simulador-em-loop (IDM) + distribuição contínua ajustada de dados naturalísticos (HighD). |
| Gulino et al. (2024) | Risco = frequência × Injury Risk (IR), onde IR é P(MAIS3+) via regressão logística sobre ΔV e tipo de impacto, calibrada em dados reais de colisão (base IGLAD). Padrão frequência×severidade real, mas exige ΔV/tipo de impacto por caso — indisponível na base da PRF. Filtra por risco ≥ 1/3 do máximo, o que **favorece cenários frequentes** e tende a suprimir cauda longa. |
| Chen et al. (2025) — revisão | Confirma que "Frequency-Severity" não é um método único e citável — é um padrão geral (ISO 26262, FMEA) presente em várias famílias de indicadores (determinísticos, probabilísticos, campos de potencial). Importance Sampling tem fonte canônica clara (Zhao et al. 2017) mas "tem dificuldade em ajustar espaços de parâmetros de alta dimensão espaço-temporalmente correlacionados" e não é portável para dados de contagem discretos sem um modelo de exposição contínuo. |

**Conclusão da revisão:** Importance Sampling acelera *simulação*, não ajuda a
minerar um dataset histórico já completo — não é a ferramenta certa aqui. O
padrão frequência×severidade tem base real na literatura, mas nenhum artigo
fornece uma fórmula pronta para dados de contagem agregada como os da PRF.

## 3. O modelo RandomForest (removido) — por que não foi mantido

Um `RandomForestClassifier` calibrado (isotônico) estimava P(fatal | ODD, modal,
evento). Achados que motivaram a remoção:

- **Bug de cobertura:** `04_modelo_severidade.py` recalculava o evento nível-1
  por acidente usando apenas o *primeiro* rótulo de evento que batesse
  (`first_event()`), enquanto a taxonomia real (script 03) é multi-label. Isso
  deixava **1.898 de 9.632 células (19,7%) sem nenhuma previsão do modelo**,
  incluindo células com até 102 acidentes.
- **Sem uso real na seleção:** os scripts de geração de cenários já ordenavam
  por `score_av` antes de o P(fatal) do RF existir — o RF só decorava um rótulo
  de criticidade após a seleção já ter sido feita.
- **Efeito de suavização real, mas com risco oposto:** o RF empresta força
  estatística de *outras* células via features, podendo atribuir alto risco
  (ex.: 64,3%) a uma célula cujo único acidente observado não foi fatal — uma
  extrapolação poderosa, mas difícil de auditar/defender perante revisão.

## 4. Comparação empírica: bruto vs. Wilson vs. Bayes empírico vs. RandomForest

Recalculando a taxa como **proporção de acidentes fatais** (`n_acidentes_fatais
/ n_acidentes`, não soma de óbitos) já elimina o problema de taxa > 100%, mas
não resolve o ruído estatístico de amostra pequena — ver tabela de encolhimento:

| n_acidentes | células | taxa bruta % | Wilson (95%) % | Bayes emp. (k=20) % | RF % |
|---|---|---|---|---|---|
| 1 | 1.744 | 12,7 | **2,6** | 8,3 | 12,0 |
| 2–5 | 2.058 | 14,5 | **3,7** | 8,9 | 11,4 |
| 6–20 | 1.666 | 15,5 | 6,1 | 10,6 | 11,0 |
| 21–100 | 1.325 | 13,4 | 7,6 | 11,6 | 9,7 |
| 101–1000 | 756 | 10,9 | 8,2 | 10,6 | 8,5 |
| >1000 | 185 | 7,4 | 6,5 | 7,4 | 6,1 |

Wilson é o método mais conservador em amostra pequena; à medida que `n` cresce,
os quatro convergem — comportamento esperado de um estimador que faz *shrinkage*.

### Top-15 "cauda longa" (n_acidentes ≤ 10) por método — sobreposição

```
Raw vs Wilson:  0/15     Raw vs EB:  0/15     Raw vs RF:  0/15
Wilson vs EB:  11/15     Wilson vs RF: 1/15   EB vs RF:  0/15
```

- **Taxa bruta:** dominada por ruído — todas as 15 primeiras são empates em
  100% com n=1 ou n=2 (ex.: "Atropelamento de Animal" em combinações
  aleatórias). Sem informação real para ranquear.
- **Wilson e Bayes empírico concordam fortemente entre si (11/15)** — ambos
  convergem para um bloco temático coerente: Incêndio+Pesado, Atropelamento
  de Pedestre noturno com veículo pesado/multi-veículo, Queda de Ocupante em
  curva — padrões plausíveis e auditáveis à mão.
- **RandomForest é praticamente independente dos outros três** (0–1/15) —
  responde a uma pergunta diferente ("risco aprendido de células parecidas via
  features"), incluindo uma célula com n=1 e P(fatal)=64,3% cujo único
  acidente observado *não* foi fatal.

## 5. Decisão

**Adotado: Wilson score (limite inferior, 95%)** como o único indicador de
severidade, alimentando dois indicadores complementares implementados em
`03_taxonomia_av.py`:

```
wilson_lower      = limite_inferior_wilson(n_acidentes_fatais, n_acidentes, 95%)
score_av          = n_acidentes × wilson_lower
                    (Frequency-Severity — contagem esperada conservadora de
                    acidentes fatais, análoga ao Expected Crash Frequency /
                    Empirical Bayes do AASHTO Highway Safety Manual)
score_cauda_longa = wilson_lower / log1p(n_acidentes)
                    (prioriza severidade estatisticamente confiável em
                    cenários raros, penalizando o volume)
```

**Razões:** cobertura de 100% das células (sem o bug de 19,7% do RF),
transparência total (qualquer leitor recalcula à mão), zero hiperparâmetro de
treino, citação de uma linha (Wilson, 1927), e forte convergência com o método
alternativo mais respeitável (Bayes empírico, 11/15 de sobreposição) —
evidência de robustez da escolha. O RandomForest foi removido do pipeline
(`04_modelo_severidade.py` e artefatos associados).

## 6. Exemplos concretos após a mudança

Top cenário por FEAF (Frequência Esperada de Acidentes Fatais), base recalculada:
`Atropelamento Pedestre / Reta-Noturno-Seco / Pedestre` — n=5.042 acidentes,
1.924 fatais, Wilson=36,8%, score_av=1.856,9.

Top cenário por ICL (Índice de Cauda Longa, n≤30): `Incêndio / Curva-Noturno-Seco /
Pesado+Moto` — n=8 acidentes, Wilson=67,6%.

## 7. Escopo não incluído nesta iteração

Uma terceira família (severidade calibrada por biomecânica real, à la Gulino
et al. 2024, usando ΔV e tipo de impacto) exigiria dados de cinemática de
colisão por caso que a base da PRF não possui — não avaliada quantitativamente,
apenas discutida qualitativamente na Seção 2.

## 8. Referências

- Wilson, E. B. (1927). Probable Inference, the Law of Succession, and
  Statistical Inference. *Journal of the American Statistical Association*,
  22(158), 209–212.
- American Association of State Highway and Transportation Officials (2010).
  *Highway Safety Manual*, 1st ed. AASHTO.
- Feng, S., Feng, Y., Yu, C., Zhang, Y., & Liu, H. X. (2021). Testing Scenario
  Library Generation for Connected and Automated Vehicles, Part I:
  Methodology. *IEEE Transactions on Intelligent Transportation Systems*,
  22(3), 1573–1582.
- Zhang, H., Sun, J., & Tian, Y. (2022). Accelerated Testing for Highly
  Automated Vehicles: A Combined Method Based on Importance Sampling and
  Normalizing Flows. *2022 IEEE 25th International Conference on Intelligent
  Transportation Systems (ITSC)*, 574–579.
- Gulino, M.-S. et al. (2024). An injury risk-based comprehensive framework
  for testing and assessing ADAS functions in critical road scenarios. *IOP
  Conference Series: Materials Science and Engineering*, 1306, 012027.
- Chen, Y., Jiang, H., & Sun, T. (2025). Review of Scenario Virtual Testing
  Technology for Autonomous Vehicles: Migration Challenges Between Symmetric
  Frameworks and Asymmetric Scenarios. *Symmetry*, 17(9), 1503.

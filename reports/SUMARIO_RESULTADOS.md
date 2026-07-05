# Pipeline `analise_acidentes_claude/` — Sumário de Resultados

**Data:** Junho 2026  
**Contexto:** Engenharia de segurança automotiva — geração de cenários críticos para teste de veículos autônomos e conectados (AV/CAV), alinhada ao framework SOTIF (ISO 21448).

---

## Script 01 — Base limpa

- **644.107 acidentes válidos** (12.038 anomalias removidas: 5.427 inversões cronológicas + 6.642 colisões veículo único)
- `anomalias_prf` TABLE + `acidentes_validos` VIEW criadas no banco

---

## Script 02 — Clustering

| Algoritmo | Clusters | Silhouette | Davies-Bouldin |
|---|---|---|---|
| MiniBatchKMeans k=20 | 20 | 0.116 | 2.417 |
| HDBSCAN (50k sample) | 3 | 0.110 | 2.627 |

O Silhouette baixo (~0.11) confirma o esperado: dados de acidente formam um contínuo no espaço SVD. O cluster mais crítico do KMeans (#15) tem 35% de taxa de óbito com predominância noturna.

---

## Indicadores de Criticidade — FEAF e ICL (Wilson Score)

> O modelo RandomForest de P(fatal) (antigo Script 04) foi **removido**: tinha
> um bug de cobertura (19,7% das células sem previsão) e nunca influenciava de
> fato a seleção de cenários. Substituído por dois indicadores baseados no
> limite inferior de Wilson (1927), implementados em `03_taxonomia_av.py`.
> Análise comparativa completa (Wilson vs. taxa bruta vs. Bayes empírico vs.
> RandomForest) em `RELATORIO_INDICADORES_CRITICIDADE.md`.

```
wilson_lower      = limite_inferior_wilson(n_acidentes_fatais, n_acidentes, 95%)
score_av          = n_acidentes × wilson_lower                    (FEAF)
score_cauda_longa = wilson_lower / log1p(n_acidentes)          (ICL)
```

---

## Script 03 — Taxonomia AV/CAV

- **10.212 categorias ativas** (vs. 183.360 da taxonomia original com 10.5% de ativação)
- Top cenários por FEAF (Frequência Esperada de Acidentes Fatais):

| Rank | Evento | ODD | Modal | Taxa bruta | Wilson (95%) | FEAF |
|---|---|---|---|---|---|---|
| 1 | Atropelamento Pedestre | Reta / Noturno / Seco | Pedestre | 38,6% | **36,8%** | 1.856,9 |
| 2 | Atropelamento Pedestre | Reta / Noturno / Seco | Pesado+Pedestre | 51,1% | **48,3%** | 1.097,3 |
| 3 | Queda de Ocupante | Reta / Noturno / Seco | Moto | 7,5% | 6,7% | 1.043,8 |
| 4 | Colisão Frontal | Reta / Diurno / Seco | Pesado | 45,4% | **30,4%** | 858,1 |
| 5 | Colisão Frontal | Reta / Noturno / Seco | Pesado | 42,8% | 29,2% | 824,6 |

- Top cenário por ICL (Índice de Cauda Longa, n_acidentes ≤ 30): Incêndio / Curva / Noturno / Seco / Pesado+Moto — n=8, Wilson=67,6%

Exportados: `cenarios_criticos_av.csv` (top 50) e `taxonomia_completa.csv` (10.212 linhas, colunas `wilson_lower`, `score_av`, `score_cauda_longa`).

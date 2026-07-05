# Clustering Crítico de Acidentes — AV/CAV

> Base: `acidentes_validos` (anomalias removidas). Espaço de features: SVD 40D.
>
> **Nota:** o "Score AV" usado neste relatório é uma métrica exploratória
> específica deste script (`02_clustering_critico.py`), com fórmula distinta
> dos indicadores **FEAF** e **ICL** (baseados no limite inferior de Wilson,
> definidos em `03_taxonomia_av.py` e usados no artigo) — ver
> `RELATORIO_TAXONOMIA_AV.md` e `RELATORIO_INDICADORES_CRITICIDADE.md`.

## 1. Métricas de Qualidade dos Clusters

| Algoritmo | Clusters | Silhouette ↑ | Davies-Bouldin ↓ | Calinski-Harabász ↑ |
|---|---|---|---|---|
| MiniBatchKMeans k=20 | 20 | 0.1160 | 2.4171 | 16,643 |
| HDBSCAN | 3 | 0.1100 | 2.6270 | 17,621 |

> **Silhouette**: [-1,1], maior é melhor (compacidade e separação).
> **Davies-Bouldin**: ≥0, menor é melhor (razão intra/inter-cluster).
> **Calinski-Harabász**: ≥0, maior é melhor (densidade relativa).

## 2. Perfil dos Clusters — MiniBatchKMeans k=20

![Scatter PCA 2D](clusters_minibatchkmeans_k=20.png)

![Top clusters críticos](top_clusters_minibatchkmeans_k=20.png)

### Top 10 clusters por Score AV

| Rank | Cluster | Acidentes | Óbitos | Taxa Óbito | Top Traçado | Top Meteo | Top Fase | Score AV |
|---|---|---|---|---|---|---|---|---|
| 1 | 15 | 31,470 | 11,079 | 35.2% | Reta | Céu Claro | Plena Noite | 999,299 |
| 2 | 13 | 90,527 | 4,447 | 4.9% | Reta | Céu Claro | Pleno dia | 723,280 |
| 3 | 16 | 28,405 | 8,028 | 28.3% | Reta | Céu Claro | Plena Noite | 669,445 |
| 4 | 18 | 48,317 | 2,381 | 4.9% | Reta | Céu Claro | Pleno dia | 480,162 |
| 5 | 11 | 25,613 | 4,792 | 18.7% | Reta | Céu Claro | Pleno dia | 440,082 |
| 6 | 3 | 56,757 | 3,128 | 5.5% | Reta | Céu Claro | Pleno dia | 409,423 |
| 7 | 2 | 25,675 | 3,015 | 11.7% | Reta | Céu Claro | Amanhecer | 299,797 |
| 8 | 10 | 29,679 | 1,471 | 5.0% | Reta | Céu Claro | Pleno dia | 276,724 |
| 9 | 1 | 36,918 | 1,767 | 4.8% | Reta | Céu Claro | Pleno dia | 264,479 |
| 10 | 19 | 32,747 | 1,853 | 5.7% | Reta | Céu Claro | Pleno dia | 239,590 |

## 2. Perfil dos Clusters — HDBSCAN

![Scatter PCA 2D](clusters_hdbscan.png)

![Top clusters críticos](top_clusters_hdbscan.png)

### Top 10 clusters por Score AV

| Rank | Cluster | Acidentes | Óbitos | Taxa Óbito | Top Traçado | Top Meteo | Top Fase | Score AV |
|---|---|---|---|---|---|---|---|---|
| 1 | 1 | 577,607 | 45,192 | 7.8% | Reta | Céu Claro | Pleno dia | 7,039,948 |
| 2 | 0 | 31,253 | 3,783 | 12.1% | Reta | Céu Claro | Amanhecer | 372,131 |
| 3 | 2 | 35,247 | 2,598 | 7.4% | Reta | Céu Claro | Anoitecer | 345,243 |

## 3. Score AV — Metodologia

```
score_av = (n_obitos × 5 + n_graves × 2) × log(1 + n_acidentes)
```

- **n_obitos**: `pessoas.estado_fisico = 'Óbito'` por cluster
- **n_graves**: `pessoas.estado_fisico = 'Lesões Graves'` por cluster
- **log(1 + volume)**: pondera clusters grandes sem deixar pequenos clusters letais passarem despercebidos

Clusters com alto score AV indicam padrões de acidente frequentes E letais — candidatos prioritários para geração de cenários de teste AV.

## 4. Interpretação para Testes AV/CAV

| Atributo | Mapeamento ODD (SOTIF ISO 21448) |
|---|---|
| `top_tracado = Curva` | ODD: geometria de via complexa — testar LKAS/LKA |
| `top_tracado = Interseção de Vias` | ODD: interseção não sinalizada — testar AEB + V2X |
| `top_fase_dia = Plena Noite` | ODD: iluminação reduzida — testar câmera vs. LiDAR |
| `top_meteo = Chuva` | ODD: superfície molhada — testar ABS + controle de tração |
| `top_meteo = Nevoeiro` | ODD: visibilidade limitada — testar sensor fusion |
| `top_tipo_pista = Simples` | ODD: pista única bidirecional — testar detecção de head-on |
# Taxonomia AV/CAV — Cenários Críticos para Testes

> **Alinhamento:** SOTIF ISO 21448 · ODD · ADAS Feature Mapping
> **Base:** `acidentes_validos` (anomalias removidas)

## 1. Resumo da Taxonomia

| Dimensão | Valor |
|---|---|
| Acidentes na base válida | 644,107 |
| Categorias ativas (L1×L2×L3) | 10,212 |
| Categorias total geradas | 10,212 |
| % de ativação | 100.0% |

### Nível 1 — Classes de Evento

| Evento | Acidentes | Óbitos | FEAF | Funções ADAS |
|---|---|---|---|---|
| Colisão Frontal | 45,977 | 17,642 | 10,855 | AEB-FCW, LKA |
| Capotamento/Tombamento | 193,699 | 15,659 | 10,719 | RSC, ESC |
| Saída de Pista | 139,609 | 14,060 | 9,063 | LKA, RDW |
| Atropelamento Pedestre | 32,069 | 9,940 | 8,039 | AEB-VRU-Pedestrian, V2X-GLOSA |
| Queda de Ocupante | 121,476 | 10,391 | 7,600 | Passive-Safety |
| Colisão com Objeto | 90,339 | 7,400 | 4,614 | AEB-FCW |
| Colisão Traseira | 126,096 | 6,232 | 4,004 | AEB-Rear, FCW |
| Colisão Transversal | 83,701 | 4,832 | 2,822 | AEB-Intersection, V2X-GLOSA |
| Colisão Lateral | 86,251 | 4,465 | 2,566 | BSD, LCW |
| Incêndio | 15,188 | 1,382 | 567 | FDS |
| Atropelamento Animal | 11,680 | 754 | 467 | AEB-VRU-Animal |
| Derramamento de Carga | 7,771 | 957 | 449 | HazMat-Alert |
| Engavetamento | 11,226 | 444 | 161 | AEB-Rear, CACC |
| Outro | 1,995 | 93 | 26 |  |

## 2. Distribuição por Classe de Evento

![Distribuição por evento](distribuicao_evento.png)

## 3. Metodologia dos Indicadores de Criticidade

O `score_av` anterior (`n_obitos×5 + n_graves×2 × log1p(n_acidentes)`) usava pesos arbitrários sem base citável. Foi substituído por dois indicadores estatisticamente fundamentados — ver comparação completa em `RELATORIO_INDICADORES_CRITICIDADE.md`.

**Limite inferior de Wilson** — corrige a instabilidade da taxa bruta `n_acidentes_fatais/n_acidentes` em células com poucos registros (uma célula com 1 acidente fatal em 1 registrado leria "100% fatal"; o Wilson reduz isso a ~21%, refletindo a incerteza estatística real) [Wilson, 1927].

```
wilson_lower = limite_inferior_wilson(n_acidentes_fatais, n_acidentes, 95%)
```

**FEAF — Frequência Esperada de Acidentes Fatais** (substitui o nome anterior "Score AV") — contagem esperada conservadora de acidentes fatais por célula, análoga ao método de Expected Crash Frequency / Empirical Bayes do AASHTO Highway Safety Manual, e ao padrão exposição×severidade discutido em Feng et al. (2021) e Gulino et al. (2024):

```
score_av = n_acidentes × wilson_lower   # FEAF
```

**ICL — Índice de Cauda Longa** — prioriza severidade estatisticamente confiável em cenários raros, penalizando o volume (o oposto do FEAF), para não deixar padrões raros-porém-letais mascarados pelos de alto volume:

```
score_cauda_longa = wilson_lower / log1p(n_acidentes)   # ICL
```

## 4. Top 50 Cenários Críticos (FEAF)

![Top cenários](top_cenarios_taxonomia.png)

| Rank | Evento (L1) | ODD (L2) | Modal (L3) | Acidentes | Ac. Fatais | Wilson % | FEAF | ADAS |
|---|---|---|---|---|---|---|---|---|
| 1 | Atropelamento Pedestre | Reta / Noturno / Seco | Pedestre | 5,042 | 1,924 | 36.8% | 1,856.9 | AEB-VRU-Pedestrian, V2X-GLOSA |
| 2 | Atropelamento Pedestre | Reta / Noturno / Seco | Pesado+Pedestre | 2,272 | 1,144 | 48.3% | 1,097.3 | AEB-VRU-Pedestrian, V2X-GLOSA |
| 3 | Queda de Ocupante | Reta / Noturno / Seco | Moto | 15,676 | 1,105 | 6.7% | 1,043.8 | Passive-Safety |
| 4 | Colisão Frontal | Reta / Diurno / Seco | Pesado | 2,819 | 906 | 30.4% | 858.1 | AEB-FCW, LKA |
| 5 | Colisão Frontal | Reta / Noturno / Seco | Pesado | 2,822 | 872 | 29.2% | 824.6 | AEB-FCW, LKA |
| 6 | Saída de Pista | Reta / Diurno / Seco | Pesado | 10,278 | 860 | 7.8% | 806.6 | LKA, RDW |
| 7 | Capotamento/Tombamento | Reta / Noturno / Seco | Moto | 11,631 | 827 | 6.7% | 774.3 | RSC, ESC |
| 8 | Colisão Frontal | Reta / Noturno / Seco | Pesado+Moto | 1,097 | 624 | 53.9% | 591.6 | AEB-FCW, LKA |
| 9 | Saída de Pista | Reta / Noturno / Seco | Pesado | 6,476 | 635 | 9.1% | 589.6 | LKA, RDW |
| 10 | Queda de Ocupante | Reta / Noturno / Seco | Pesado+Moto | 2,227 | 627 | 26.3% | 586.3 | Passive-Safety |
| 11 | Queda de Ocupante | Reta / Diurno / Seco | Moto | 27,958 | 591 | 2.0% | 545.7 | Passive-Safety |
| 12 | Capotamento/Tombamento | Curva / Diurno / Seco | Pesado | 8,541 | 583 | 6.3% | 539.0 | RSC, ESC |
| 13 | Capotamento/Tombamento | Reta / Diurno / Seco | Pesado | 9,331 | 583 | 5.8% | 538.8 | RSC, ESC |
| 14 | Colisão Frontal | Reta / Noturno / Seco | Moto | 2,299 | 578 | 23.4% | 538.2 | AEB-FCW, LKA |
| 15 | Queda de Ocupante | Reta / Diurno / Seco | Pesado+Moto | 5,659 | 568 | 9.3% | 525.2 | Passive-Safety |
| 16 | Saída de Pista | Curva / Diurno / Seco | Pesado | 5,196 | 520 | 9.2% | 479.1 | LKA, RDW |
| 17 | Saída de Pista | Reta / Diurno / Seco | 1 VL | 12,347 | 519 | 3.9% | 477.0 | LKA, RDW |
| 18 | Colisão Frontal | Reta / Diurno / Seco | Multi-veículo+Pesado | 1,508 | 512 | 31.6% | 476.6 | AEB-FCW, LKA |
| 19 | Atropelamento Pedestre | Reta / Diurno / Seco | Pesado+Pedestre | 1,872 | 499 | 24.7% | 462.4 | AEB-VRU-Pedestrian, V2X-GLOSA |
| 20 | Capotamento/Tombamento | Reta / Noturno / Seco | Pesado+Moto | 1,721 | 496 | 26.7% | 460.0 | RSC, ESC |
| 21 | Capotamento/Tombamento | Reta / Noturno / Seco | Pesado | 5,328 | 455 | 7.8% | 416.6 | RSC, ESC |
| 22 | Capotamento/Tombamento | Curva / Noturno / Seco | Pesado | 4,076 | 447 | 10.0% | 409.4 | RSC, ESC |
| 23 | Capotamento/Tombamento | Reta / Diurno / Seco | Pesado+Moto | 4,463 | 435 | 8.9% | 397.7 | RSC, ESC |
| 24 | Capotamento/Tombamento | Reta / Diurno / Seco | Moto | 21,358 | 434 | 1.9% | 395.4 | RSC, ESC |
| 25 | Atropelamento Pedestre | Reta / Diurno / Seco | Pedestre | 2,716 | 416 | 14.0% | 380.5 | AEB-VRU-Pedestrian, V2X-GLOSA |
| 26 | Capotamento/Tombamento | Reta / Diurno / Seco | 1 VL | 8,782 | 414 | 4.3% | 376.8 | RSC, ESC |
| 27 | Colisão Frontal | Curva / Diurno / Seco | Pesado | 1,328 | 405 | 28.1% | 372.9 | AEB-FCW, LKA |
| 28 | Saída de Pista | Reta / Noturno / Seco | 1 VL | 9,231 | 408 | 4.0% | 371.0 | LKA, RDW |
| 29 | Saída de Pista | Curva / Noturno / Seco | Pesado | 2,998 | 397 | 12.1% | 362.0 | LKA, RDW |
| 30 | Saída de Pista | Reta / Noturno / Seco | Moto | 2,329 | 392 | 15.4% | 357.9 | LKA, RDW |
| 31 | Colisão com Objeto | Reta / Noturno / Seco | Moto | 2,237 | 386 | 15.7% | 352.2 | AEB-FCW |
| 32 | Colisão Frontal | Reta / Diurno / Seco | Pesado+Moto | 884 | 380 | 39.8% | 351.5 | AEB-FCW, LKA |
| 33 | Colisão Traseira | Reta / Noturno / Seco | Pesado+Moto | 2,050 | 358 | 15.9% | 325.6 | AEB-Rear, FCW |
| 34 | Colisão Traseira | Reta / Noturno / Seco | Moto | 6,520 | 355 | 4.9% | 320.8 | AEB-Rear, FCW |
| 35 | Atropelamento Pedestre | Declive/Aclive / Noturno / Seco | Pedestre | 725 | 342 | 43.6% | 315.8 | AEB-VRU-Pedestrian, V2X-GLOSA |
| 36 | Colisão Frontal | Curva / Noturno / Seco | Pesado | 1,027 | 335 | 29.8% | 306.3 | AEB-FCW, LKA |
| 37 | Capotamento/Tombamento | Reta / Noturno / Seco | 1 VL | 6,147 | 332 | 4.9% | 298.9 | RSC, ESC |
| 38 | Colisão Traseira | Reta / Noturno / Seco | Pesado | 6,217 | 313 | 4.5% | 280.9 | AEB-Rear, FCW |
| 39 | Queda de Ocupante | Reta / Diurno / Seco | Multi-veículo+Pesado+Moto | 1,637 | 307 | 16.9% | 277.3 | Passive-Safety |
| 40 | Colisão com Objeto | Reta / Diurno / Seco | 1 VL | 6,889 | 307 | 4.0% | 275.1 | AEB-FCW |
| 41 | Colisão Frontal | Reta / Noturno / Seco | Multi-veículo+Pesado | 826 | 291 | 32.0% | 264.7 | AEB-FCW, LKA |
| 42 | Saída de Pista | Reta / Diurno / Seco | Moto | 3,154 | 295 | 8.4% | 264.5 | LKA, RDW |
| 43 | Colisão com Objeto | Reta / Noturno / Seco | 1 VL | 6,723 | 290 | 3.9% | 259.1 | AEB-FCW |
| 44 | Saída de Pista | Declive/Aclive / Diurno / Seco | Pesado | 3,401 | 279 | 7.3% | 249.2 | LKA, RDW |
| 45 | Saída de Pista | Reta / Diurno / Seco | Multi-veículo+Pesado | 1,311 | 273 | 18.7% | 245.3 | LKA, RDW |
| 46 | Colisão com Objeto | Reta / Diurno / Seco | Pesado | 5,096 | 274 | 4.8% | 244.1 | AEB-FCW |
| 47 | Colisão Frontal | Declive/Aclive / Diurno / Seco | Pesado | 810 | 265 | 29.6% | 239.5 | AEB-FCW, LKA |
| 48 | Colisão Frontal | Curva / Diurno / Chuva | Pesado | 952 | 259 | 24.5% | 233.0 | AEB-FCW, LKA |
| 49 | Atropelamento Pedestre | Reta / Noturno / Chuva | Pedestre | 704 | 257 | 33.0% | 232.5 | AEB-VRU-Pedestrian, V2X-GLOSA |
| 50 | Queda de Ocupante | Declive/Aclive / Noturno / Seco | Moto | 2,684 | 259 | 8.6% | 230.6 | Passive-Safety |

## 5. Top 20 Cenários de Cauda Longa — ICL (raros, n_acidentes ≤ 30)

![Cauda longa](cauda_longa_taxonomia.png)

| Rank | Evento (L1) | ODD (L2) | Modal (L3) | Acidentes | Ac. Fatais | Wilson % |
|---|---|---|---|---|---|---|
| 1 | Atropelamento Pedestre | Reta / Noturno / Outro | Multi-veículo+Pesado+Pedestre | 4 | 4 | 51.0% |
| 2 | Queda de Ocupante | Reta / Noturno / Neblina | Pesado+Ciclista | 4 | 4 | 51.0% |
| 3 | Queda de Ocupante | Declive/Aclive / Noturno / Neblina | Pesado | 4 | 4 | 51.0% |
| 4 | Capotamento/Tombamento | Reta / Anoitecer / Neblina | Pesado | 3 | 3 | 43.8% |
| 5 | Queda de Ocupante | Curva / Anoitecer / Chuva | Multi-veículo+Pesado | 3 | 3 | 43.8% |
| 6 | Saída de Pista | Reta / Noturno / Neblina | Pesado+Ciclista | 3 | 3 | 43.8% |
| 7 | Atropelamento Pedestre | Reta / Noturno / Seco | Multi-veículo+Pesado+Ciclista+Pedestre | 3 | 3 | 43.8% |
| 8 | Capotamento/Tombamento | Declive/Aclive / Diurno / Chuva | Multi-veículo+Pesado+Pedestre | 3 | 3 | 43.8% |
| 9 | Atropelamento Pedestre | Declive/Aclive / Amanhecer / Seco | Multi-veículo+Moto | 3 | 3 | 43.8% |
| 10 | Atropelamento Pedestre | Declive/Aclive / Noturno / Chuva | Multi-veículo+Pesado+Ciclista | 3 | 3 | 43.8% |
| 11 | Atropelamento Pedestre | Declive/Aclive / Amanhecer / Seco | Multi-veículo+Pesado | 3 | 3 | 43.8% |
| 12 | Incêndio | Declive/Aclive / Noturno / Outro | Multi-veículo+Pesado | 3 | 3 | 43.8% |
| 13 | Atropelamento Pedestre | Reta / Noturno / Neblina | Multi-veículo+Pedestre | 3 | 3 | 43.8% |
| 14 | Capotamento/Tombamento | Declive/Aclive / Diurno / Seco | Multi-veículo+Moto+Pedestre | 3 | 3 | 43.8% |
| 15 | Atropelamento Pedestre | Reta / Noturno / Outro | Multi-veículo+Pesado+Moto | 3 | 3 | 43.8% |
| 16 | Atropelamento Pedestre | Obra-de-Arte / Noturno / Seco | Moto | 5 | 5 | 56.6% |
| 17 | Queda de Ocupante | Curva / Diurno / Chuva | 2 VLs | 5 | 5 | 56.6% |
| 18 | Atropelamento Pedestre | Outro / Noturno / Seco | Pesado+Moto | 6 | 6 | 61.0% |
| 19 | Atropelamento Pedestre | Declive/Aclive / Noturno / Chuva | Multi-veículo+Moto | 6 | 6 | 61.0% |
| 20 | Colisão Traseira | Outro / Noturno / Seco | Pesado+Ciclista | 2 | 2 | 34.2% |

## 6. Taxonomia — 3 Níveis

```
Nível 1 — Classe de Evento (13 + Outro = 14 classes)
  Colisão Frontal | Colisão Traseira | Colisão Lateral | Colisão Transversal
  Atropelamento Pedestre | Atropelamento Animal | Capotamento/Tombamento
  Saída de Pista | Queda de Ocupante | Engavetamento | Colisão com Objeto
  Incêndio | Derramamento de Carga | Outro
  (Sem 'Colisão com Ciclista': para a PRF bicicleta é tipo de veículo, não
   tipo de vítima — acidentes com ciclista são classificados pelo mecanismo
   real da colisão. Ciclista é atributo modal — Nível 3, '+Ciclista' —,
   simétrico ao tratamento de motocicleta)

Nível 2 — ODD: Geometria / Iluminação / Condição Climática
  Geometria:   Reta | Curva | Declive/Aclive | Interseção | Rotatória | Obra-de-Arte | Outro
  Iluminação:  Diurno | Amanhecer | Anoitecer | Noturno
  Condição:    Seco | Chuva | Neblina | Adverso | Outro
  → max 7 × 4 × 5 = 140 ODDs
  (Iluminação não tem 'Outro': fases_dia tem exatamente 4 valores no banco,
   sem nulos possíveis — diferente de Geometria/Clima, onde 'Outro' é
   alcançável por traçados não mapeados / condição 'Ignorado')

Nível 3 — Perfil Modal
  1 VL | 2 VLs | Multi-veículo | +Pesado | +Moto | +Ciclista | +Pedestre
  → max ~10 combinações relevantes

Total máximo: 14 × 140 × 10 = 19.600 (vs 183.360 da taxonomia 5-níveis original)
```

## 7. Mapeamento ADAS/SOTIF

| Classe de Evento | Funções ADAS | Cenário SOTIF |
|---|---|---|
| Colisão Frontal | AEB-FCW, LKA | Falha de manutenção de faixa em reta/curva |
| Colisão Traseira | AEB-Rear, FCW | Falha de detecção de veículo lento à frente |
| Atropelamento Pedestre | AEB-VRU-Pedestrian | Pedestre em cruzamento não sinalizado |
| Capotamento/Tombamento | RSC, ESC | Perda de controle em curva molhada |
| Saída de Pista | LKA, RDW | Fadiga do condutor em trecho noturno |
| Engavetamento | AEB-Rear, CACC | Veículo de referência em freio abrupto |
| Colisão Transversal | AEB-Intersection, V2X | Veículo invadindo preferencial |

> **Ciclista (AEB-VRU-Cyclist):** não é uma classe de evento própria — é um
> atributo modal (Nível 3, `n_bicicletas`/"+Ciclista"). Cenários relevantes
> para essa função ADAS devem ser filtrados pelo perfil modal, não pela
> classe de evento; eles já aparecem distribuídos entre Colisão Transversal,
> Traseira, Frontal, Queda de Ocupante etc., conforme o mecanismo real.

## 8. Arquivo de Exportação

Ver `cenarios_criticos_av.csv` — os 50 cenários mais críticos com todos os
atributos para priorização de simulações SIL/HIL.
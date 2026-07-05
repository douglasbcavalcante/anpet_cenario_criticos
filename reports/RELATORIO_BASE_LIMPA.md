# Base de Dados Limpa — Relatório de Validação

## Resumo

| Item | Valor |
|---|---|
| Total de acidentes (bruto) | 656,145 |
| Acidentes com anomalia | 12,038 (1.83%) |
| **Acidentes válidos** | **644,107** |

## Anomalias por Tipo

| Tipo | Acidentes | % do total |
|---|---|---|
| colisao_veiculo_unico | 6,611 | 1.01% |
| inversao_cronologica | 5,427 | 0.83% |

## Definição das Anomalias

### 1. Inversão Cronológica
Acidentes onde um evento de **consequência** (Tombamento, Capotamento, Incêndio, Derramamento de carga) aparece como `ordem_tipo_acidente = 1` e uma Colisão aparece em ordem superior. Fisicamente, a colisão deveria ser o gatilho do tombamento/capotamento.

### 2. Colisão com Veículo Único
Registros de colisão interveicular (`Colisão traseira`, `frontal`, `transversal`, `lateral`) com apenas 1 veículo cadastrado. Uma colisão entre veículos exige no mínimo 2.

### 3. Evento Duplicado Consecutivo
Mesmo tipo de evento registrado em posições consecutivas de `ordem_tipo_acidente` (ex: `Colisão traseira → Colisão traseira`). Indica redundância de preenchimento do BO.

## View Criada

```sql
CREATE OR REPLACE VIEW acidentes_validos AS
SELECT a.* FROM acidentes a
WHERE  a.id NOT IN (SELECT acidente_id FROM anomalias_prf);
```

Todos os scripts de análise devem referenciar `acidentes_validos` como fonte canônica.
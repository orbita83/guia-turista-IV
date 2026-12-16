# Plano: corrige a penalidade de relevo e adiciona reserva para a altimetria (issue #45)

**Objetivo:** o perfil de relevo aparece mesmo com o Open-Elevation fora do ar, e o custo não cresce só porque a viagem é longa.

**Estado atual:** o Open-Elevation respondeu 503 em todas as consultas de 16/12/2026. A penalidade usa a subida total, sem dividir pela distância.

| Rota | Distância | Antes | Depois |
| --- | --- | --- | --- |
| Recife → João Pessoa | 117 km | 3,67% | 3,14% |
| Recife → Salvador | 806 km | 6,11% | 0,76% |
| São Paulo → Gramado | 1.118 km | 11,98% | 1,07% |

**Passos:**

1. Dividir a penalidade pela distância, mantendo os fatores 0,7 e 0,25 e os limites de -5% e +30%.
2. Consultar o Open-Meteo quando o Open-Elevation falhar, com limite de 5 segundos. Se os dois falharem, vale a falha original.
3. Informar a origem do dado na mensagem do perfil e na fonte do custo.
4. Atualizar a documentação.

**Arquivos:** `services/altimetria_service.py`, `services/trips.py` (texto da fonte), `tests/test_altimetria_service.py`, `docs/api/altimetria.md`, `docs/api/custos.md` e `docs/arquitetura/integracoes.md`.

**Contrato HTTP:** nenhum campo muda, só valores e textos.

**Banco e dependências:** sem mudança.

**Testes:** penalidade independente da distância, distância zero, reserva em cada tipo de falha, reserva inválida e os dois serviços fora do ar.

**Riscos:**

- O painel mostra "Open-Elevation: Disponível" também quando a reserva responde. Corrigir exige mudar o frontend e ficou fora do escopo.
- Com 100 amostras, rotas longas têm um ponto a cada 8 km ou mais, e subidas curtas podem não aparecer.

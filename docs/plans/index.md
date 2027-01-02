# Planos de Implementacao

Esta secao centraliza o acompanhamento das fases de desenvolvimento da **BarberFlow API**, separadas por status de execucao.

## Como esta organizado

- **Completed** (`plans/completed/`): fases e entregas ja concluidas e mergeadas na `main`.
- **In Progress** (`plans/in_progress/`): fase em execucao no momento, com diagnostico real do repositorio e checklists de entrega.
- **Backlog** (`plans/backlog/`): visao de produto, melhorias futuras e proximas etapas planejadas.

## Resumo das fases

| Fase | Status | Escopo principal | Documento |
| --- | --- | --- | --- |
| Fases 01 a 08 | Completed | Base multiempresa, auth JWT, catalogo, agenda, notificacoes, fidelidade, Pix + webhook, testes por dominio e Django Admin | [Fases 01 a 08 — Core e Operacao](completed/fases-01-a-08-core-e-operacao.md) |
| Fase 09 | Completed | Testes criticos, observabilidade/logs, tratamento de excecoes, hardening de producao, CI e infraestrutura/runbook de deploy manual em servidor Ubuntu de producao (execucao real do deploy em Ubuntu/AWS/Oracle como operacao pos-planos) | [Fase 09 — Producao e Observabilidade](completed/fase-09-producao-e-observabilidade.md) |
| Idempotencia em Pagamentos | Completed | Isolamento de I/O do gateway fora de `transaction.atomic()`, status `INITIATED`, lease de concorrencia, savepoint e fallback por `external_reference` | [Idempotencia e Concorrencia em Pagamentos](completed/backend-payments-idempotency-plan.md) |
| Pagamentos Assincronos | Completed | Reconciliacao periodica com Mercado Pago e expiracao automatica de Pix/reservas via Celery Beat | [Pagamentos Assincronos — Reconciliacao e Expiracao](completed/backend-payments-async-tasks-plan.md) |
| Modularizacao de Payments | Completed | Divisao de `payments/services.py` em pacote modular, padronizacao de ordem de locks e limpeza de helpers | [Modularizacao de Payments Services](completed/backend-payments-services-modularization-plan.md) |
| Correcao OpenAPI Agendamentos e 409 | Completed | Separacao de schemas `GET`/`POST` em agendamentos e `/me/`, `409 Conflict` em conflito de horario e `404` para empresa inexistente no `GET` | [Correcao OpenAPI Agendamentos e 409](completed/fix-openapi-appointments-schema-plan.md) |
| Higiene de Validacoes e Erros | Completed | Rejeicao de reagendamento no mesmo horario, handlers JSON 404/500, parametros UUID no OpenAPI e padronizacao de erros `400` em `accounts` | [Higiene de Validacoes e Erros da API](completed/api-validation-and-error-hygiene-plan.md) |
| Migração para Ruff e CI Docker | Completed | Substituição de `flake8`/`black`/`isort` por `ruff` e adição de `make ci-image`, `make ci-docker` e `make docs-check` no `Makefile` | [Migração para Ruff e CI Docker](completed/chore-ruff-and-docker-ci-plan.md) |
| Etapa 10 | Backlog | Roadmap de produto (UX, notificacoes avancadas, financeiro, fidelidade, dashboard, painel Next.js e SaaS) | [Etapa 10 — Roadmap de Produto](backlog/etapa-10-roadmap-de-produto.md) |
| Ciclo 2 — Prateleira e Dashboard | In Progress | Novos campos em `Company`, `memberships` em `/me/`, prateleira/vitrine pública, ajustes OpenAPI, dashboard operacional Owner/Barber e métricas em 7 PRs incrementais (PRs 1 e 2 concluídos) | [Ciclo 2 — Prateleira e Dashboard Owner/Barber](in_progress/cycle-2-companies-and-owner-dashboard-plan.md) |

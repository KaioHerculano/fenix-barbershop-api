# Planos de Implementacao

Esta secao centraliza o acompanhamento das fases de desenvolvimento da **Fenix BarberShop API**, separadas por status de execucao.

## Como esta organizado

- **Completed** (`plans/completed/`): fases e entregas ja concluidas e mergeadas na `main`.
- **In Progress** (`plans/in_progress/`): fase em execucao no momento, com diagnostico real do repositorio e checklists de entrega.
- **Backlog** (`plans/backlog/`): visao de produto, melhorias futuras e proximas etapas planejadas.

## Resumo das fases

| Fase | Status | Escopo principal | Documento |
| --- | --- | --- | --- |
| Fases 01 a 08 | Completed | Base multiempresa, auth JWT, catalogo, agenda, notificacoes, fidelidade, Pix + webhook, testes por dominio e Django Admin | [Fases 01 a 08 — Core e Operacao](completed/fases-01-a-08-core-e-operacao.md) |
| Fase 09 | Completed | Testes criticos, observabilidade/logs, tratamento de excecoes, hardening de producao, CI e infraestrutura/runbook de deploy manual em servidor Ubuntu de producao (execucao real do deploy em Ubuntu/AWS/Oracle como operacao pos-planos) | [Fase 09 — Producao e Observabilidade](completed/fase-09-producao-e-observabilidade.md) |
| Etapa 10 | Backlog | Roadmap de produto (UX, notificacoes avancadas, financeiro, fidelidade, dashboard, painel Next.js e SaaS) | [Etapa 10 — Roadmap de Produto](backlog/etapa-10-roadmap-de-produto.md) |
| Pagamentos Assincronos | Backlog | Reconciliacao periodica com Mercado Pago e expiracao automatica de Pix/reservas via Celery Beat | [Pagamentos Assincronos — Reconciliacao e Expiracao](backlog/backend-payments-async-tasks-plan.md) |

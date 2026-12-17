# Fases 01 a 08 — Core e Operacao

!!! success "Status: Concluido na `main` (ate o PR #19)"
    Todas as entregas essenciais do MVP backend estao implementadas, integradas e mergeadas na branch `main`.

## Resumo das entregas concluidas

- [x] **Autenticacao e contas (`accounts`, PRs #4, #8)**
  - Cadastro de `owner` com criacao automatica da empresa e cadastro de cliente.
  - Login JWT, refresh com rotacao e blacklist, consulta/edicao de perfil (`/api/v1/accounts/me/`) e recuperacao de senha.
- [x] **Multiempresa e equipe (`company`, PRs #4, #6, #11)**
  - Isolamento por `company_slug`, identificadores UUID e gestao de funcionarios vinculados a empresa.
  - Convites seguros de barbeiro com geracao de token (sem salvar token puro no banco), consulta e aceite.
- [x] **Catalogo publico e horarios (`services`, `barbers`, `scheduling`, PR #9)**
  - Listagem e detalhe publicos de servicos ativos, barbeiros ativos, servicos executados por barbeiro e horarios de funcionamento.
- [x] **Core de agendamentos (`scheduling`, PR #10)**
  - Calculo de slots disponiveis e ciclo completo de agendamento: criacao, listagem, detalhe, cancelamento, reagendamento e conclusao.
- [x] **Notificacoes transacionais (`notifications`, PR #11)**
  - Envio assincrono de e-mails via Celery (boas-vindas, reset de senha, convite de barbeiro, confirmacao e cancelamento de agendamento).
- [x] **Documentacao tecnica e CI inicial (`docs`, `.github/workflows/ci.yml`, PRs #12, #14)**
  - Documentacao em MkDocs Material, schema OpenAPI via `drf-spectacular` e pipeline de CI em Pull Requests para `main`.
- [x] **Programa de fidelidade (`loyalty`, PR #13)**
  - Cartoes fidelidade por cliente e empresa, pontuacao automatica na conclusao do agendamento, historico transacional e resgate simples de pontos.
- [x] **Pagamentos Pix e integracao com agenda (`payments`, PRs #15, #16, #18)**
  - Criacao e consulta de pagamentos Pix com idempotencia, adapters de gateway (`internal` e `mercado_pago`), recebimento de webhook e sincronizacao automatica do status do agendamento.
- [x] **Organizacao de testes por dominio (`*/tests/`, PR #17)**
  - Suite separada por modulo (`test_models`, `test_services`, `test_views`, `test_admin`, `test_gateways`, `factories`) com meta minima de 90% de cobertura no `Makefile`.
- [x] **Painel operacional no Django Admin (PR #19)**
  - Gestao de clientes, empresas, equipe, catalogo, agenda (com acoes em lote integradas a pagamento e fidelidade), auditoria read-only de pagamentos/webhooks e ajuste manual de pontos.

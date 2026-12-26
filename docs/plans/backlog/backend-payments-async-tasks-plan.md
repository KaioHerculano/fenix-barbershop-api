# Plano Tecnico — Tarefas Assincronas de Pagamentos e Reservas (`fenix-barbershop-api`)

> [!IMPORTANT]
> **Escopo deste documento:** este plano e exclusivamente tecnico/documental para execucao futura no repositorio `fenix-barbershop-api`. Nenhuma alteracao de codigo foi feita nesta etapa.

---

## 1. Diagnostico e Motivacao

Apos o merge da correcao de idempotencia e concorrencia em pagamentos (PR #28, `fix/payments-idempotency-concurrency`), o fluxo sincrono de criacao de Pix e a confirmacao por webhook estao protegidos contra duplicidade e travamento do banco. Porem, dois lacos operacionais continuam sem automacao periodica:

| Problema | Onde impacta | Consequencia Real |
| :--- | :--- | :--- |
| **Reservas `PENDING` sem expiracao automatica** | `scheduling/models.py` (`Appointment.Status.EXPIRED` e `BLOCKING_STATUSES = [PENDING, CONFIRMED]` ja existem, mas nada os expira) e `payments/models.py` | Quando o cliente gera um agendamento/Pix e abandona sem pagar, o horario fica bloqueado indefinidamente em `list_available_slots`, impedindo outros clientes de agendar. |
| **Pagamentos presos em `INITIATED` ou `PENDING` sem reconciliacao** | `payments/services.py` e `payments/gateways/mercado_pago.py` | Se um webhook do Mercado Pago se perder, atrasar ou o worker cair apos o `COMMIT 1` sem novo retry do cliente, o pagamento nunca e confirmado nem liberado automaticamente. |
| **Ausencia de agendador Celery Beat** | `app/celery.py`, `app/settings.py`, `docker-compose.yml` e `docker-compose.prod.yml` | O projeto possui `celery` worker e `redis`, mas ainda nao tem `CELERY_BEAT_SCHEDULE` nem container `celery-beat` configurado para executar tasks periodicas. |

> [!NOTE]
> **Decisao arquitetural mantida:** a criacao da cobranca Pix (`POST /api/v1/payments/create/`) **permanece sincrona** (duas transacoes curtas + chamada HTTP fora de transacao) para entregar o QR Code imediatamente ao cliente. Apenas **reconciliacao**, **expiracao automatica** e **notificacoes** (que ja estao no Celery) rodam de forma assincrona.

---

## 2. Escopo e Arquivos Envolvidos

### Inclui
- Configuracao do **Celery Beat** (`CELERY_BEAT_SCHEDULE` + servico `celery-beat` em dev e prod com exatamente 1 replica).
- **Lock distribuido via Redis** para impedir execucoes sobrepostas da mesma task periodica.
- **Task 1 — Reconciliacao periodica** (`payments.tasks.reconcile_stuck_payments`).
- **Task 2 — Expiracao automatica** (`payments.tasks.expire_unpaid_payments_and_appointments`) para pagamentos vencidos e agendamentos `PENDING` abandonados.
- Novo status `Payment.Status.EXPIRED` (via `python manage.py makemigrations payments`, **nunca** criada manualmente) para diferenciar expiracao automatica de cancelamento manual na auditoria.
- Testes unitarios, de tasks, de integracao e de race condition contra PostgreSQL.

### Nao inclui
- Tornar `POST /api/v1/payments/create/` assincrono via Celery.
- Reembolso automatico, chargebacks ou split de pagamentos/comissao.
- Observabilidade enterprise ou multi-regiao (Prometheus/Grafana/OpenTelemetry).
- Deploy automatizado (CD) ou IaC.

### Arquivos envolvidos
- `app/settings.py` e `app/config.py` — `CELERY_BEAT_SCHEDULE` e leitura/validacao de intervalos e TTLs via env.
- `.env.example` e `.env.prod.example` — documentacao das novas variaveis.
- `docker-compose.yml` e `docker-compose.prod.yml` — servico `celery-beat`.
- `payments/models.py` + migracao `payments/migrations/0004_...py` (gerada via `makemigrations`).
- `payments/gateways/base.py`, `payments/gateways/internal.py`, `payments/gateways/mercado_pago.py` — metodos de consulta de status e busca por `external_reference`.
- `payments/services.py` — funcoes `reconcile_payment` e `expire_unpaid_payments_and_appointments` (mantendo regras de negocio fora das tasks).
- `payments/tasks.py` — tasks Celery finas com lock Redis, processamento em lote e isolamento de falhas por registro.
- `payments/tests/` (`test_gateways.py`, `test_services.py`, `test_tasks.py`).
- `docs/docker.md`, `docs/production-deploy.md` e `docs/workflows.md` — atualizacao operacional apos implementacao.

---

## 3. Infraestrutura Celery Beat e Lock Distribuido

### Variaveis de ambiente recomendadas
| Variavel | Default | Descricao |
| :--- | :--- | :--- |
| `PAYMENT_RECONCILE_INTERVAL_SECONDS` | `120` | Frequencia de execucao da reconciliacao (em segundos). |
| `PAYMENT_EXPIRE_INTERVAL_SECONDS` | `60` | Frequencia de execucao da expiracao (em segundos). |
| `PAYMENT_RECONCILE_MIN_AGE_SECONDS` | `120` | Idade minima de um pagamento `INITIATED`/`PENDING` antes de ser consultado no gateway. |
| `PAYMENT_INITIATED_GRACE_MINUTES` | `15` | Tempo maximo para manter um `INITIATED` nao encontrado no gateway antes de marca-lo como `FAILED`. |
| `PAYMENT_RESERVATION_TTL_MINUTES` | `30` | Prazo padrao de validade da reserva quando `expires_at` nao vier preenchido pelo gateway. |
| `APPOINTMENT_PENDING_TTL_MINUTES` | `30` | Prazo para expirar agendamentos `PENDING` abandonados antes mesmo da criacao de um `Payment`. |
| `PAYMENT_TASK_BATCH_SIZE` | `50` | Limite de registros processados por rodada de cada task. |

### `CELERY_BEAT_SCHEDULE` em `app/settings.py`
- Registrar `reconcile-stuck-payments` apontando para `payments.tasks.reconcile_stuck_payments`.
- Registrar `expire-unpaid-payments-and-appointments` apontando para `payments.tasks.expire_unpaid_payments_and_appointments`.
- Respeitar `TIME_ZONE = "America/Sao_Paulo"` e `CELERY_TIMEZONE = TIME_ZONE`.

### Servico `celery-beat` nos Compose files
- Adicionar `celery-beat` em `docker-compose.yml` (dev, com `INSTALL_DEV: "true"`) e `docker-compose.prod.yml` (prod, com `INSTALL_DEV: "false"`):
  - `command`: `celery -A app beat --loglevel=info --schedule=/tmp/celerybeat-schedule` (em prod, usar volume ou `/tmp` gravavel pelo usuario nao-root `appuser`).
  - `restart: unless-stopped`, `depends_on: redis` (`condition: service_healthy`), rede `internal` e rotacao de logs (`json-file`, `10m` x `5`).
  - **Invariante operacional:** rodar sempre exatamente **1 replica** de `celery-beat` para evitar agendamento duplicado.

### Lock distribuido via Redis
- Helper reutilizavel (ex.: context manager `acquire_redis_lock(key, ttl_seconds)`):
  - Usa `redis.Redis.from_url(settings.REDIS_URL).set(key, token, nx=True, ex=ttl_seconds)`.
  - Libera a chave no `finally` apenas se o valor ainda corresponder ao `token` (script Lua atomico ou comparacao segura), evitando que uma execucao lenta apague o lock de outra.
  - Se o lock ja estiver ocupado, a task registra log `INFO` (`skipping overlapped run`) e encerra sem erro.

---

## 4. Task 1 — Reconciliacao Periodica (`payments.tasks.reconcile_stuck_payments`)

### Objetivo
Detectar e resolver pagamentos `MERCADO_PAGO` que ficaram presos em `INITIATED` ou `PENDING` quando um webhook se perdeu ou ocorreu crash entre as transacoes 1 e 2.

### Criterios de selecao (lote limitado por `PAYMENT_TASK_BATCH_SIZE`)
1. `provider == Payment.Provider.MERCADO_PAGO`.
2. Elegiveis:
   - `status == Payment.Status.INITIATED` com `charge_attempt_started_at` nulo ou expirado (`< now - PAYMENT_RECONCILE_MIN_AGE_SECONDS`); **ou**
   - `status == Payment.Status.PENDING` com `updated_at < now - PAYMENT_RECONCILE_MIN_AGE_SECONDS`.
3. Ordenar por `created_at` ascendente (mais antigos primeiro).

### Novos metodos no adapter de gateway (`payments/gateways/`)
- `get_payment_status(provider_payment_id: str) -> PaymentStatusResult | None` (`GET /v1/payments/{id}`).
- `find_payment_by_external_reference(payment_id: str) -> PaymentStatusResult | None` (`GET /v1/payments/search?external_reference={payment_id}`).
- Ambos seguem a classificacao existente de erros (`PaymentGatewayTransientError` vs `PaymentGatewayDefinitiveError`), **sempre chamados 100% fora de `transaction.atomic()`**.
- `InternalPaymentGateway` implementa retorno no-op / consulta local consistente para manter a interface uniforme.

### Maquina de estados da reconciliacao (`payments/services.py`)
1. **Fora da transacao:**
   - Se `payment.provider_payment_id` existir → chama `get_payment_status(payment.provider_payment_id)`.
   - Caso contrario (`INITIATED` sem ID externo) → chama `find_payment_by_external_reference(str(payment.id))`.
2. **Transacao curta com `Payment.objects.select_for_update()` (revalidando status atual):**
   - Se `status` nao estiver mais em `ACTIVE_STATUSES` (ex.: webhook acabou de confirmar ou cliente cancelou) → ignora com log `INFO`.
   - **`approved`:** grava `provider_payment_id` (se vazio), `status = PAID`, `paid_at`, `charge_attempt_started_at = None`, `provider_payload` e chama `confirm_paid_appointment(payment.appointment)` (e-mail via `transaction.on_commit`).
   - **`pending` / `in_process`:** se `Payment` ainda estava `INITIATED`, promove para `PENDING` preenchendo os metadados retornados (`provider_payment_id`, QR Code se disponivel, `expires_at`).
   - **`cancelled` / `rejected`:** marca `Payment` como `CANCELLED` (se `cancelled`) ou `FAILED` (se `rejected`) e limpa `charge_attempt_started_at = None`.
   - **Nao encontrado (`None`) em `INITIATED`:** se `created_at < now - PAYMENT_INITIATED_GRACE_MINUTES`, marca `status = FAILED` e limpa `charge_attempt_started_at = None`.
3. **Isolamento de falhas no lote:**
   - Se um item sofrer `PaymentGatewayTransientError` ou excecao inesperada, registrar `WARNING`/`ERROR` com `payment_id` (sem dados sensiveis) e continuar processando os demais itens do lote.

---

## 5. Task 2 — Expiracao Automatica (`payments.tasks.expire_unpaid_payments_and_appointments`)

### Objetivo
Liberar automaticamente horarios de agenda travados por Pix vencidos ou agendamentos `PENDING` abandonados, garantindo que um pagamento recem-aprovado **nunca** seja expirado por engano.

### Ajuste de modelo
- Adicionar `EXPIRED = "expired", "Expired"` em `Payment.Status` (`payments/models.py`) e gerar migracao via `python manage.py makemigrations payments` (**nunca** manual), mantendo `ACTIVE_STATUSES = [Status.INITIATED, Status.PENDING]`.
- Diferenciar `EXPIRED` (rotina automatica por prazo) de `CANCELLED` (cancelamento manual pelo cliente ou admin) preserva fidelidade de auditoria e metricas futuras.

### Fluxo de expiracao de pagamentos vencidos
1. **Selecao:** pagamentos com `status__in=Payment.ACTIVE_STATUSES` e:
   - `expires_at IS NOT NULL AND expires_at <= now`; **ou**
   - `expires_at IS NULL AND created_at <= now - PAYMENT_RESERVATION_TTL_MINUTES`.
2. **Verificacao anti-race-condition (obrigatoria para `MERCADO_PAGO`, fora de transacao):**
   - Antes de expirar, consultar o status real no gateway (`get_payment_status` ou `find_payment_by_external_reference`).
   - Se o gateway retornar **`approved`** → **NAO expirar**; confirmar como `PAID` e confirmar o agendamento usando o mesmo fluxo da reconciliacao.
   - Se houver `PaymentGatewayTransientError` → **NAO expirar** nesta rodada; logar `WARNING` e tentar novamente na proxima execucao do Beat.
3. **Transacao curta com `select_for_update()` (travando `Appointment` e `Payment`):**
   - Revalidar que `payment.status in Payment.ACTIVE_STATUSES` (nunca sobrescrever `PAID`).
   - Atualizar `payment.status = Payment.Status.EXPIRED` e `charge_attempt_started_at = None`.
   - Se `appointment.status == Appointment.Status.PENDING` e nao houver outro pagamento `PAID` nem em `ACTIVE_STATUSES` para ele → atualizar `appointment.status = Appointment.Status.EXPIRED` (liberando o slot imediatamente em `list_available_slots`).

### Fluxo de expiracao de agendamentos `PENDING` abandonados sem `Payment`
- Selecionar agendamentos `status == Appointment.Status.PENDING`, `created_at <= now - APPOINTMENT_PENDING_TTL_MINUTES`, sem nenhum `Payment` vinculado (`payments__isnull=True`).
- Em transacao curta com `select_for_update()`, revalidar as condicoes e atualizar `status = Appointment.Status.EXPIRED`.

---

## 6. Analise de Race Conditions e Idempotencia

| Cenario | Risco | Protecao Definida |
| :--- | :--- | :--- |
| **Webhook chega durante reconciliacao** | Sobrescrever `PAID` ou enviar e-mail duplicado | Ambas as rotinas usam `select_for_update()` e revalidam `status in ACTIVE_STATUSES`; `confirm_paid_appointment` e idempotente (`CONFIRMED` retorna sem novo e-mail). |
| **Cliente paga segundos antes da task de expiracao rodar** | Expirar um agendamento que ja foi pago | Consulta obrigatoria ao Mercado Pago **antes** de expirar; se `approved`, promove para `PAID` em vez de expirar. |
| **Mercado Pago fora do ar durante expiracao** | Expirar erroneamente um pagamento aprovado cujo webhook atrasou | Em `PaymentGatewayTransientError`, o pagamento e pulado e permanece ativo ate a proxima rodada com o gateway acessivel. |
| **Duas rodadas do Beat rodam sobrepostas** | Processamento duplicado e chamadas extras ao gateway | Lock distribuido no Redis (`SET NX EX`) + `select_for_update()` no PostgreSQL. |
| **Reexecucao da mesma task apos falha parcial** | Reprocessar itens ja concluidos ou abortar o lote | Cada item comita sua propria transacao curta; falha em 1 registro e logada e nao bloqueia os demais; execucao repetida encontra apenas itens ainda pendentes. |

---

## 7. Estrategia de Testes

1. **Gateways (`payments/tests/test_gateways.py`):**
   - `get_payment_status` retornando `approved`, `pending`, `cancelled`, `rejected` e erro transitorio (`5xx`/timeout).
   - `find_payment_by_external_reference` retornando pagamento encontrado, lista vazia (`None`) e erro transitorio.
2. **Servicos (`payments/tests/test_services.py`):**
   - Reconciliacao de `INITIATED` (via `external_reference`) e `PENDING` (via `provider_payment_id`) promovendo para `PAID` e confirmando agendamento + enfileirando e-mail.
   - Reconciliacao de `INITIATED` sem pagamento no gateway apos `PAYMENT_INITIATED_GRACE_MINUTES` marcando `FAILED`.
   - Reconciliacao preservando `PAID` quando webhook chega antes do `COMMIT`.
   - Expiracao de pagamento `EXPIRED` + liberacao do `Appointment` para `EXPIRED` (verificando que o slot volta a aparecer em `list_available_slots`).
   - Expiracao de agendamento `PENDING` sem pagamento apos TTL.
   - Regra anti-race: pagamento `MERCADO_PAGO` vencido mas `approved` no gateway e confirmado como `PAID` (nunca `EXPIRED`), e erro transitorio impede expiracao prematura.
   - Verificacao de que chamadas ao gateway rodam **fora** de `transaction.atomic()` (`TransactionTestCase`).
3. **Tasks Celery (`payments/tests/test_tasks.py`):**
   - Lock Redis impedindo execucao sobreposta e liberando lock em caso de excecao.
   - Isolamento de falha por item dentro do lote (item 1 falha com erro transitorio, item 2 e processado normalmente).
   - Idempotencia ao executar a mesma task duas vezes seguidas.
4. **Cenario de concorrencia no PostgreSQL:**
   - Webhook + reconciliacao simultaneos para o mesmo pagamento resultando em exatamente 1 transicao para `PAID` e 1 disparo de e-mail.

---

## 8. Ordem Recomendada de Execucao (Branches e PRs Pequenos)

Executar sempre em branches curtas criadas a partir da `main` atualizada:

1. **`feat/payments-async-status-gateways`** — `Payment.Status.EXPIRED` (via `makemigrations`), novos metodos de consulta no `PaymentGateway`/`MercadoPagoPaymentGateway` e variaveis de configuracao em `app/settings.py`/`.env*.example`.
2. **`feat/payments-reconciliation-expiration`** — servicos `reconcile_payment` e `expire_unpaid_payments_and_appointments`, `payments/tasks.py` com lock Redis, `CELERY_BEAT_SCHEDULE`, servico `celery-beat` nos Compose files e testes completos.
3. **`docs/payments-async-closeout`** — atualizacao de `docs/docker.md`, `docs/production-deploy.md`, `docs/workflows.md` e movimentacao deste plano para `docs/plans/completed/`.

### Criterios Objetivos de Conclusao
- [ ] `Payment.Status.EXPIRED` adicionado com migracao gerada via `python manage.py makemigrations` (nunca manual).
- [ ] `CELERY_BEAT_SCHEDULE` configurado e servico `celery-beat` presente em `docker-compose.yml` e `docker-compose.prod.yml` (1 replica).
- [ ] Lock distribuido no Redis impedindo execucoes sobrepostas de cada task periodica.
- [ ] Nenhuma chamada HTTP ao Mercado Pago executa dentro de `transaction.atomic()`.
- [ ] Reconciliacao recupera pagamentos `INITIATED`/`PENDING` aprovados mesmo sem webhook e isola falhas por item no lote.
- [ ] Expiracao nunca expira um pagamento `MERCADO_PAGO` que ja esteja `approved` ou durante indisponibilidade transitoria do gateway.
- [ ] Agendamentos `PENDING` abandonados ou com Pix expirado passam para `EXPIRED` e liberam o horario na agenda.
- [ ] Suite validada no Docker com `flake8`, `makemigrations --check`, `manage.py check`, OpenAPI e cobertura >= 90%.

# Plano Técnico — Correção de Idempotência, Concorrência e Transações em Pagamentos (`fenix-barbershop-api`)

> [!IMPORTANT]
> **Escopo deste documento:** este plano é exclusivamente técnico/documental para execução futura no repositório `fenix-barbershop-api`. Nenhuma alteração foi feita no backend nesta etapa.

---

## 1. Diagnóstico e Arquivos Envolvidos

A auditoria direta do fluxo de criação de cobrança Pix em `fenix-barbershop-api` identificou **3 problemas reais** que comprometem a garantia de que uma única intenção de pagamento nunca gere duas cobranças Pix diante de concorrência e falhas de comunicação:

| Severidade | Problema | Onde ocorre | Consequência Real |
| :--- | :--- | :--- | :--- |
| **CRÍTICO** | Chamada HTTP externa (`MercadoPagoPaymentGateway.create_pix_charge`, `timeout=20s`) executada dentro de `transaction.atomic()` com `Appointment.objects.select_for_update()` | `payments/services.py` (`create_payment_for_appointment` → `ensure_payment_charge`) e `payments/gateways/mercado_pago.py` (`urlopen`) | 1) Retém conexão e lock no PostgreSQL por até 20s.<br>2) Se o Mercado Pago criar o Pix e houver timeout/queda antes da resposta voltar ao Django, o `atomic()` faz **ROLLBACK**, apagando o `Payment` e sua `idempotency_key` do banco. O próximo retry gera nova `idempotency_key` e cria **um 2º Pix duplicado no Mercado Pago**; além disso, se o cliente pagar o 1º Pix, o webhook retorna `404`. |
| **ALTO** | `except IntegrityError:` dentro de `transaction.atomic()` sem savepoint | `payments/services.py` (`create_payment_for_appointment`) | No PostgreSQL, qualquer `IntegrityError` marca a transação inteira como abortada; executar `Payment.objects.filter(...)` no `except` sem um sub-bloco `with transaction.atomic():` lança `TransactionManagementError` (HTTP `500`) em vez de reaproveitar o pagamento pendente. |
| **MÉDIO** | `get_existing_payment_for_idempotency_key(user, idempotency_key)` não valida `appointment_id` | `payments/services.py` (`get_existing_payment_for_idempotency_key`) | Se o mesmo usuário enviar uma `Idempotency-Key` já usada em outro agendamento, o endpoint retorna o pagamento do agendamento errado silenciosamente. |

### Arquivos envolvidos no repositório `fenix-barbershop-api`
- `payments/models.py` — `Payment.Status`, `charge_attempt_started_at` (lease), `UniqueConstraint` parcial.
- `payments/migrations/0003_...py` — migração aditiva de schema/constraint.
- `payments/services.py` — separação de transações, savepoint, validação de `appointment_id`, máquina de estados e tratamento de resultado desconhecido.
- `payments/views.py` — mapeamento HTTP para estado em processamento (`202 Accepted` ou `409 Conflict` se lease ainda ativo) vs `200`/`201`.
- `payments/gateways/mercado_pago.py` — classificação explícita de erro definitivo (`4xx`) vs erro transitório/desconhecido (`timeout`/`URLError`/`5xx`) + método de consulta por `external_reference` (`/v1/payments/search`) para reconciliação se necessário.
- `payments/tests/` (`test_models.py`, `test_services.py`, `test_views.py`, `test_gateways.py`).

---

## 2. Estratégia de Implementação por Problema

### Problema 1 (CRÍTICO) — Separar reserva transacional da chamada HTTP ao gateway

Em vez de 1 transação longa envolvendo I/O de rede, o fluxo passa a usar **um estado intermediário persistido (`INITIATED`)** e **duas transações curtas**:

```text
[Transação 1 (ms)] ──▶ COMMIT (Payment status='initiated', idempotency_key gravada)
        │
        ▼ (fora de qualquer transação SQL)
[HTTP POST /v1/payments no Mercado Pago com X-Idempotency-Key = payment.idempotency_key]
        │
        ├─ Sucesso ──────────▶ [Transação 2 (ms)] status='pending', provider_payment_id, QR Code ──▶ COMMIT
        ├─ Erro 4xx definitivo ─▶ [Transação 2 (ms)] status='failed' (libera nova tentativa) ──────▶ COMMIT
        └─ Timeout / 5xx / crash ─▶ Mantém status='initiated' com MESMA idempotency_key (reutilizada no retry)
```

### Problema 2 (ALTO) — Savepoint adequado no `IntegrityError`

Envolver exclusivamente o `Payment.objects.create(...)` em um savepoint interno:

```python
try:
    with transaction.atomic():
        payment = Payment.objects.create(...)
except IntegrityError:
    # Savepoint sofreu rollback limpo; a transação externa continua saudável no PostgreSQL
    payment = Payment.objects.filter(
        appointment=appointment,
        status__in=Payment.ACTIVE_STATUSES,
    ).first()
```

### Problema 3 (MÉDIO) — Validar `appointment_id` na recuperação por `Idempotency-Key`

Em `get_existing_payment_for_idempotency_key(user, appointment_id, idempotency_key)`:
- Além de verificar `payment.user_id != user.id`, verificar `str(payment.appointment_id) != str(appointment_id)` e lançar `ValidationError({"idempotency_key": "Chave de idempotencia nao corresponde ao agendamento informado."})`.

---

## 3. Separação Adequada das Transações PostgreSQL

### Ajustes em `payments/models.py`
1. Adicionar o status intermediário em `Payment.Status`:
   - `INITIATED = "initiated", "Initiated"`
   - Atualizar `ACTIVE_STATUSES = [Status.INITIATED, Status.PENDING]`.
2. Adicionar campo opcional para controle de *lease* de chamada externa:
   - `charge_attempt_started_at = models.DateTimeField(blank=True, null=True)`
3. Atualizar a constraint parcial no `Meta.constraints`:
   - Substituir `condition=Q(status="pending")` por `condition=Q(status__in=["initiated", "pending"])` em `unique_pending_payment_per_appointment` (mantendo **no máximo 1 pagamento ativo — em criação ou pendente — por agendamento**).

### Fluxo detalhado das 2 transações em `payments/services.py`
1. **Transação 1 (curta, apenas banco — milissegundos):**
   - Checa `get_existing_payment_for_idempotency_key(user, appointment_id, idempotency_key)`.
   - Se `payment` existir:
     - Se `status == PENDING` e `provider_payment_id` preenchido → retorna `(payment, False)` imediatamente.
     - Se `status == INITIATED` → avalia lease (`charge_attempt_started_at`); se ainda ativo (ex.: `< 25s`), retorna erro de processamento em curso sem abrir 2ª chamada ao gateway; se lease expirado (worker caiu ou sofreu timeout), assume o retry fora da transação usando **a mesma `payment.idempotency_key`**.
   - Caso contrário, trava `Appointment.objects.select_for_update()` (apenas durante os poucos milissegundos desta Transação 1), valida se o agendamento pode ser pago e verifica se não existe pagamento `PAID` nem `ACTIVE_STATUSES`.
   - Cria o `Payment(status=INITIATED, idempotency_key=..., charge_attempt_started_at=timezone.now())` dentro de savepoint (`with transaction.atomic():`) com fallback limpo em `IntegrityError`.
   - **COMMIT da Transação 1.** O registro + `idempotency_key` agora existem duravelmente no PostgreSQL.
2. **Chamada externa ao gateway (100% fora de transação SQL):**
   - Executa `ensure_payment_charge(payment)` enviando `X-Idempotency-Key: payment.idempotency_key` e `external_reference: str(payment.id)`.
3. **Transação 2 (curta, apenas banco — milissegundos):**
   - Atualiza `Payment` com `select_for_update()`: grava `provider_payment_id`, `payment_code`, `qr_code_base64`, `checkout_url`, `expires_at` e promove `status = PENDING` (preservando se um webhook já o tiver promovido para `PAID`!).

---

## 4. Análise de Falhas Entre COMMIT 1, Chamada ao Gateway e COMMIT 2

Dividir em duas transações não basta sozinho — cada ponto de falha entre os dois commits exige comportamento explícito:

| Ponto de Falha | Estado no Banco | Estado no Mercado Pago | Como o Sistema se Recupera sem Duplicar |
| :--- | :--- | :--- | :--- |
| **A. Crash/OOM após COMMIT 1, antes do HTTP** | `Payment(status='initiated', provider_payment_id='')` | Nada criado | Após o lease expirar (ex.: `25s`, maior que `timeout=20s` do gateway), o próximo `POST /payments/create/` vê o registro `initiated` sem `provider_payment_id`, renova `charge_attempt_started_at` e chama o Mercado Pago com a **mesma `idempotency_key`**. |
| **B. Timeout / queda de rede após Mercado Pago criar o Pix** | `Payment(status='initiated', provider_payment_id='')` | Pix criado lá vinculado a `X-Idempotency-Key = payment.idempotency_key` e `external_reference = payment.id` | **Não** marcar como `failed`. Manter `status='initiated'` com a **mesma `idempotency_key`**. No retry do cliente, o Django reenvia `X-Idempotency-Key = payment.idempotency_key`; o Mercado Pago reconhece a chave e devolve o **mesmo Pix já criado**, permitindo ao Django concluir a Transação 2 com `status='pending'` e os dados reais do QR Code. |
| **C. Crash do worker após resposta 201 do Mercado Pago, antes do COMMIT 2** | `Payment(status='initiated', provider_payment_id='')` | Pix já criado | Idêntico ao cenário B: o próximo retry (ou task de reconciliação) chama com a mesma `idempotency_key` (ou busca por `external_reference = payment.id`), recebe o Pix existente e preenche a Transação 2. |
| **D. Erro definitivo `4xx` do Mercado Pago (ex.: e-mail inválido, token inválido)** | Transação 2 marca `status='failed'` | Nada criado | Somente erros HTTP `400`/`422` definitivos marcam `status='failed'`, liberando a `unique_pending_payment_per_appointment` para uma nova tentativa corrigida (com nova `idempotency_key`). |

> [!WARNING]
> Em `mercado_pago.py`, `HTTPError` atualmente converte qualquer status HTTP em `ValidationError`. Na implementação, é obrigatório distinguir **erros definitivos (`400`, `401`, `403`, `422`)** de **erros transitórios/desconhecidos (`408`, `429`, `5xx`, `URLError`, `TimeoutError`)** para nunca marcar como `failed` uma cobrança que pode ter sido criada no gateway.

---

## 5. Reutilização da Mesma Chave Idempotente e Lease

- Mesmo que o cliente dê `F5`, troque de dispositivo ou envie uma `Idempotency-Key` diferente (ou nenhuma) no retry, a Transação 1 encontra o `Payment` ativo (`INITIATED` ou `PENDING`) do `appointment_id` pela constraint parcial e **reutiliza o `payment.idempotency_key` original** ao chamar o Mercado Pago.
- Para evitar que duas requisições concorrentes chamem o Mercado Pago simultaneamente enquanto um `INITIATED` está em andamento:
  - Antes de iniciar o HTTP fora da transação, a Transação 1 tenta adquirir/atualizar o lease atomicamente (`WHERE id=payment.id AND status='initiated' AND (charge_attempt_started_at IS NULL OR charge_attempt_started_at < now - 25s)`).
  - Quem vence (`updated == 1`) chama o Mercado Pago; quem perde recebe resposta explícita de processamento em andamento (`202` ou `409`) sem disparar chamada duplicada ao gateway.

---

## 6. Tratamento de Concorrência e Retries

- **Clique duplo / 2 abas simultâneas:** ambas entram na Transação 1. A constraint parcial `unique_pending_payment_per_appointment` + lock no `Appointment` garante que apenas 1 linha `INITIATED` é criada. A 2ª requisição enxerga o `INITIATED` com lease ativo (`< 25s`) e retorna sem chamar o Mercado Pago.
- **Retry do frontend após timeout:** ao refazer o `POST /api/v1/payments/create/` após os ~20–25s, o lease expirou (ou o Pix já virou `PENDING` no banco). Se já for `PENDING`, retorna `200 OK` imediato do banco; se ainda estiver `INITIATED` com lease expirado, o Django assume o retry usando a mesma `payment.idempotency_key` no `X-Idempotency-Key` do Mercado Pago.

---

## 7. Compatibilidade com Webhooks

Existe uma **condição de corrida clássica** quando a Transação 1 já liberou o Pix no Mercado Pago e o cliente paga antes da Transação 2 terminar (ou durante o cenário B/C):
- O Mercado Pago já tem `external_reference = str(payment.id)` (enviado em `mercado_pago.py:43`), mas `payment.provider_payment_id` no Django ainda pode estar vazio (`""`) enquanto `status == 'initiated'`.
- **Ajuste necessário em `process_payment_webhook` (`payments/services.py`):**
  1. Tentar localizar o `Payment` por `(provider, provider_payment_id)` **com fallback por `id = webhook_result.external_reference`** (extraído de `provider_payment.get("external_reference")` em `parse_webhook`).
  2. Permitir que o webhook confirme pagamento que esteja em `Payment.Status.PENDING` **ou** `Payment.Status.INITIATED` — gravando `provider_payment_id`, `status = PAID` e `paid_at` atomicamente.
  3. Na Transação 2 de `ensure_payment_charge`, antes de setar `status = PENDING`, verificar se `payment.status == PAID`: se o webhook já confirmou o pagamento antes da Transação 2 rodar, **nunca regredir `PAID` para `PENDING`** (preencher apenas metadados faltantes como `payment_code`/`qr_code_base64` se vazios).

---

## 8. Estratégia de Testes Unitários e de Integração

1. **Testes com PostgreSQL real (não apenas SQLite):**
   - Testar concorrência real (`ThreadPoolExecutor`) disparando 2–5 chamadas simultâneas para o mesmo `appointment_id` sem `Idempotency-Key` e validar que apenas **1** chamada chega ao mock do gateway e apenas **1** linha `Payment` é criada.
   - Testar `IntegrityError` dentro de `transaction.atomic()` garantindo que o savepoint não aborta a transação externa (`TransactionManagementError` nunca ocorre).
2. **Simulação de falhas entre transações:**
   - Simular `TimeoutError` / `URLError` após o gateway "criar" a cobrança: confirmar que `Payment` permanece no banco em `INITIATED` com a mesma `idempotency_key`, e que no retry subsequente o gateway recebe exatamente a mesma `X-Idempotency-Key` e promove para `PENDING` (`200`/`201`).
   - Simular erro `422` definitivo do gateway: confirmar transição para `FAILED` e possibilidade de nova tentativa para o mesmo agendamento.
3. **Validação de `appointment_id` na `Idempotency-Key`:**
   - Enviar `Idempotency-Key` já associada ao agendamento A tentando criar pagamento para o agendamento B do mesmo usuário → deve falhar com `400 ValidationError`.
4. **Race condition de Webhook:**
   - Simular webhook chegando enquanto `Payment` está `INITIATED` (`provider_payment_id=""`) usando `external_reference`, seguido da chegada tardia da Transação 2 → `Payment` deve permanecer `PAID` e nunca regredir para `PENDING`.

---

## 9. Impactos nos Pagamentos Já Existentes e Migração

- Pagamentos existentes estão em `pending`, `paid`, `failed` ou `cancelled`.
- A migração que adiciona `Status.INITIATED` e `charge_attempt_started_at` (nullable) e atualiza a constraint parcial `unique_pending_payment_per_appointment` para `status__in=["initiated", "pending"]`:
  - **É 100% retrocompatível** com registros atuais (`pending` continua coberto pela constraint; `paid`/`failed`/`cancelled` não são afetados; `charge_attempt_started_at` aceita `NULL`).
  - Usar `migrations.RemoveConstraint` + `migrations.AddConstraint` na ordem correta.

---

## 10. Ordem Recomendada de Execução e Critérios de Conclusão

1. **Etapa 1 — Modelo & Migração (`payments/models.py`):** adicionar `Status.INITIATED`, `ACTIVE_STATUSES`, `charge_attempt_started_at` e atualizar `UniqueConstraint`.
2. **Etapa 2 — Classificação de erros no gateway (`payments/gateways/mercado_pago.py`):** diferenciar erro `4xx` definitivo de erro transitório/timeout e expor `external_reference` no `PaymentWebhookResult`.
3. **Etapa 3 — Serviço transacional (`payments/services.py` + `payments/views.py`):** implementar Transação 1 + savepoint + lease + chamada HTTP fora de transação + Transação 2 + validação de `appointment_id` + fallback do webhook.
4. **Etapa 4 — Suíte de testes (`payments/tests/`):** rodar toda a suíte (unitários + concorrência em PostgreSQL) e validar contrato OpenAPI (`GET /api/schema/`) para eventual `pnpm openapi:sync` no frontend.

### Critérios Objetivos de Conclusão
- [x] Nenhuma chamada HTTP externa (`urlopen` / gateway) executa dentro de `transaction.atomic()`.
- [x] `IntegrityError` isolado por savepoint sem `TransactionManagementError` no PostgreSQL.
- [x] `Idempotency-Key` reutilizada para `appointment_id` diferente é rejeitada com `400`.
- [x] Timeout ou crash após criação no Mercado Pago recupera o mesmo pagamento na tentativa seguinte via `X-Idempotency-Key` sem gerar cobrança duplicada.
- [x] Webhook recebido antes do COMMIT 2 confirma o pagamento via `external_reference` e nunca é sobrescrito para `PENDING`.

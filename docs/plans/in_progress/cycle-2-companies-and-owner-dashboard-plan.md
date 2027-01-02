# Plano Técnico — Ciclo 2: Prateleira de Barbearias e Dashboard Owner/Barber (`barberflow-api`)

> [!NOTE]
> **Status:** Em execução — **PR 1 concluído** na branch `feat/cycle2-company-model-and-me-memberships` (281 testes passando, 97% de cobertura total). Próximo: PR 2 (`feat/cycle2-company-public-showcase`).

---

## 1. Objetivo e Visão do Ciclo 2

Evoluir a `barberflow-api` em PRs pequenos e incrementais para desbloquear no frontend (`barberflow-web`):

1. Redirecionamento inteligente pós-login (`OWNER`/`BARBER` vs `CUSTOMER`).
2. Prateleira pública de barbearias cadastradas ("Explorar barbearias") com filtros por busca, cidade e UF.
3. Vitrine completa com nome oficial, endereço, WhatsApp comercial e integração com Google Maps.
4. Dashboard operacional do dono e do barbeiro (agenda, serviços, expediente, equipe e métricas).

---

## 2. Arquitetura e Decisões Alinhadas (`codebase-design` + TDD)

1. **Model `Company` (`company/models.py`):**
   - Todos os novos campos opcionais (`blank=True, default=""`, ou `null=True, blank=True` em `latitude`/`longitude`) para não quebrar cadastros existentes nem o onboarding rápido de `POST /api/v1/accounts/register/owner/`.
   - **Remover `Company.phone`:** o campo `phone` de `Company` não é utilizado em nenhuma rota/fluxo e será substituído por `whatsapp` (o telefone pessoal do cliente/usuário em `User.phone` permanece intacto). Migrar `address` para não-nulo (`default=""`).
   - Google Places API será usada apenas no fluxo de cadastro/edição pelo dono para persistir os campos de endereço/localização no PostgreSQL; toda leitura pública lê exclusivamente do PostgreSQL (0 chamadas externas por visualização).

   **Preview da tabela `company_company` após o PR 1:**

   ```mermaid
   erDiagram
       COMPANY {
           uuid id PK
           varchar name
           varchar slug UK
           text description
           varchar whatsapp
           varchar zip_code
           varchar address
           varchar neighborhood
           varchar city
           varchar state
           varchar google_place_id
           varchar google_maps_url
           decimal latitude
           decimal longitude
           boolean is_active
           timestamp created_at
           timestamp updated_at
       }
   ```

   **Detalhamento das colunas:**

   | Campo | Tipo Django | Regras / Default / Índice | Uso |
   | :--- | :--- | :--- | :--- |
   | `id` | `UUIDField` | PK (`default=uuid.uuid4`, `editable=False`) | Identificador único |
   | `name` | `CharField(255)` | Obrigatório | Nome oficial da barbearia |
   | `slug` | `SlugField(100)` | `unique=True` | Slug público na URL |
   | `description` | `TextField(max_length=500)` | `blank=True, default=""` | Bio curta da barbearia |
   | `whatsapp` | `CharField(20)` | `blank=True, default=""`, normalizado (`55` + 10–11 dígitos) | Contato comercial (`wa.me`) |
   | `zip_code` | `CharField(9)` | `blank=True, default=""`, formato `XXXXX-XXX` | CEP |
   | `address` | `CharField(255)` | `blank=True, default=""` | Logradouro/número |
   | `neighborhood` | `CharField(120)` | `blank=True, default=""` | Bairro (incluído em `?search=`) |
   | `city` | `CharField(120)` | `blank=True, default=""`, `db_index=True` | Cidade (filtro `?city=`) |
   | `state` | `CharField(2)` | `choices=BrazilianState.choices` (27 UFs), `blank=True, default=""`, índice `(state, city)` | UF (filtro `?state=`) |
   | `google_place_id` | `CharField(255)` | `blank=True, default=""` | ID do lugar no Google Places |
   | `google_maps_url` | `URLField(500)` | `blank=True, default=""`, HTTPS + whitelist Google Maps | Link direto para o mapa |
   | `latitude` | `DecimalField(9, 6)` | `null=True, blank=True` (par obrigatório com `longitude`, `-90..90`) | Coordenada geográfica |
   | `longitude` | `DecimalField(9, 6)` | `null=True, blank=True` (par obrigatório com `latitude`, `-180..180`) | Coordenada geográfica |
   | `is_active` | `BooleanField` | `default=True` | Visibilidade pública e operação |
   | `created_at` | `DateTimeField` | `auto_now_add=True` | Auditoria |
   | `updated_at` | `DateTimeField` | `auto_now=True` | Auditoria |

2. **Módulo profundo de validação (`company/validators.py`):**
   - Centralizar em um único módulo (chamado pelo serializer e por `Company.clean()`):
     - `normalize_whatsapp`: remove máscara, prefixa `55` quando vier com 10–11 dígitos e rejeita comprimentos inválidos.
     - `normalize_zip_code`: valida 8 dígitos e normaliza para `XXXXX-XXX`.
     - `validate_google_maps_url`: exige `https://` + whitelist estrita de domínios oficiais do Google Maps (`maps.app.goo.gl`, `goo.gl/maps/...`, `maps.google.com(.br)`, `google.com(.br)/maps...`).
     - `validate_coordinates_pair`: exige `latitude` e `longitude` sempre em par válido (`-90..90` e `-180..180`).
3. **Relacionamentos e seletores sem N+1 (`company/selectors.py`):**
   - Adicionar `related_name="memberships"` e `related_name="employees"` em `CompanyEmployee`.
   - Calcular `services_count` (ativos) e `barbers_count` (`BARBER` ativos com usuário ativo) via `annotate(Count(..., distinct=True, filter=Q(...)))`.
4. **Paginação isolada (`CompanyPagination`):**
   - Aplicar `PageNumberPagination` (`{count, next, previous, results}`, `page_size=12`, `?page_size=` até `50`, ordenação por `name`) **exclusivamente** em `GET /api/v1/companies/`, preservando o contrato de array direto das demais rotas.
5. **Vitrine vs edição do owner:**
   - Vitrine (`GET /api/v1/companies/` e `GET /api/v1/companies/{company_slug}/`) inclui `zip_code` e nunca expõe dados privados do owner; `google_place_id` é exposto no detalhe `GET /companies/{company_slug}/` e no retorno do `PATCH`.
6. **Memberships em `/api/v1/accounts/me/`:**
   - `GET` e `PATCH /api/v1/accounts/me/` retornam `memberships: []` apenas com vínculos ativos (`is_active=True`) em empresas ativas (`company__is_active=True`), ordenados por `company__name`.

---

## 3. Blocos de Entrega (Escopo Funcional)

### Bloco 1 — Prioridade Alta (Login Inteligente, Prateleira e Vitrine)
- `GET` e `PATCH /api/v1/accounts/me/` enriquecidos com `memberships`.
- `GET /api/v1/companies/` (`AllowAny`, paginado, filtros `?search=`, `?state=`, `?city=`).
- `GET /api/v1/companies/{company_slug}/` (`AllowAny`, `200`/`404`).
- `PATCH /api/v1/companies/{company_slug}/` (`OWNER` da empresa, `403` demais roles/empresas).

### Bloco 4 — Ajustes de OpenAPI Pendentes (Regra do Escoteiro)
- `PATCH .../appointments/{appointment_id}/cancel/` e `PATCH .../appointments/{appointment_id}/complete/`: anotar `request=None` no `@extend_schema` para remover o `requestBody` `PatchedAppointment`.
- `GET .../scheduling/availability/`: tipar query param `date` com `OpenApiTypes.DATE` (`format: "date"`).
- Atualizar `SPECTACULAR_SETTINGS["VERSION"]` para `"0.3.0"`.

### Bloco 2 — Prioridade Média (Dashboard Operacional Owner / Barber)
- `GET /api/v1/companies/{company_slug}/staff/appointments/` (`OWNER` vê todos; `BARBER` vê apenas os seus; `CUSTOMER` recebe `403`; filtros `?date=`, `?date_from=`, `?date_to=`, `?status=`, `?barber_id=`; payload com `customer_name` e `customer_phone`) + `PATCH .../staff/appointments/{appointment_id}/cancel/`.
- CRUD de Serviços (`OWNER`): `POST`, `PATCH` e `DELETE` (soft-delete `is_active=False`).
- Gestão de Expediente (`OWNER`): `POST`, `PATCH` e `DELETE` em `working-hours` (ou `PUT` em lote).
- Gestão de Equipe e Convites (`OWNER`): `GET .../staff-invitations/`, `PATCH .../barbers/{barber_id}/services/` e `PATCH .../barbers/{barber_id}/`.

### Bloco 3 — Prioridade Futura (Métricas do Dashboard)
- `GET /api/v1/companies/{company_slug}/dashboard/summary/` (`OWNER`, `?date_from=&date_to=` com default no mês atual).

---

## 4. Estratégia de Testes (3 Seams)

1. **Seam 1 — Validação de domínio (`company/validators.py` e `Company.clean()`):** normalização de `whatsapp`, `zip_code`, whitelist HTTPS de `google_maps_url`, par/faixa de coordenadas e `BrazilianState`.
2. **Seam 2 — HTTP/API (`APITestCase`):** `memberships` em `/me/`, paginação/filtros/contagens ativas na prateleira, RBAC e isolamento multi-tenant (`OWNER` empresa A vs empresa B, `BARBER`, `CUSTOMER` -> `403`).
3. **Seam 3 — Contrato OpenAPI (`/api/schema/?format=json`):** `request=None` em `cancel`/`complete`, `format: "date"` em `availability`, `info.version`, paginação e separação de schemas `GET`/`PATCH`.

---

## 5. Quebra em PRs Pequenos e Incrementais

1. **PR 1 (`feat/cycle2-company-model-and-me-memberships`):** campos da model `Company` + `BrazilianState` + `company/validators.py` + `related_name` em `CompanyEmployee` + migração gerada via `makemigrations` + `memberships` em `GET`/`PATCH /api/v1/accounts/me/`.
2. **PR 2 (`feat/cycle2-company-public-showcase`):** `company/selectors.py`, `CompanyPagination`, `GET /api/v1/companies/` (filtros `?search=`, `?state=`, `?city=`) e `GET /api/v1/companies/{company_slug}/`.
3. **PR 3 (`feat/cycle2-company-owner-update-and-openapi`):** `PATCH /api/v1/companies/{company_slug}/` (`OWNER` + isolamento multi-tenant) + Bloco 4 OpenAPI (`request=None` em `cancel`/`complete`, `OpenApiTypes.DATE` em `availability`, `VERSION = "0.3.0"`).
4. **PR 4 (`feat/cycle2-staff-appointments`):** `GET /api/v1/companies/{company_slug}/staff/appointments/` + `PATCH .../staff/appointments/{appointment_id}/cancel/`.
5. **PR 5 (`feat/cycle2-owner-services-and-working-hours`):** CRUD de serviços (`POST`/`PATCH`/`DELETE` soft-delete) e gestão de expediente (`working-hours`) para `OWNER`.
6. **PR 6 (`feat/cycle2-owner-team-management`):** `GET .../staff-invitations/`, `PATCH .../barbers/{barber_id}/services/` e `PATCH .../barbers/{barber_id}/`.
7. **PR 7 (`feat/cycle2-owner-dashboard-summary`):** `GET /api/v1/companies/{company_slug}/dashboard/summary/`.

### Critérios Objetivos de Conclusão
- [x] PR 1 concluído (`Company` + `validators.py` + `makemigrations` + `/me/` `memberships`).
- [ ] PR 2 concluído (prateleira paginada + detalhe público sem N+1).
- [ ] PR 3 concluído (`PATCH /companies/{company_slug}/` + ajustes OpenAPI do Bloco 4 + `VERSION = "0.3.0"`).
- [ ] PRs 4, 5 e 6 concluídos (Bloco 2: agenda staff, serviços, expediente e equipe).
- [ ] PR 7 concluído (Bloco 3: métricas do dashboard).
- [ ] Suíte validada no Docker em cada PR com `flake8`, `makemigrations --check`, `manage.py check`, OpenAPI e cobertura >= 90%.

# Fase 09 — Producao e Observabilidade

!!! success "Status: Concluido no repositorio"
    - **Testes e CI:** base de testes por dominio ja implementada em todos os 8 apps com exigencia de cobertura >= 90% no `Makefile`, e pipeline de CI ativo em `.github/workflows/ci.yml` para PRs na `main` (lint, verificacao de migracoes, checks do Django, validacao OpenAPI e testes com cobertura).
    - **Decisao de entrega:** CD/deploy automatizado nao sera implementado nesta fase (registrado como backlog futuro). O alvo desta fase e preparar e documentar um deploy manual, reproduzivel e seguro em servidor Ubuntu de producao.
    - **Observabilidade:** `LOGGING` estruturado no Django com correlacao via `X-Request-ID` e filtro de dados sensiveis, logs nos fluxos criticos (`payments`, `scheduling`, webhooks e `notifications`/tasks) e endpoint `GET /api/v1/health/` validando aplicacao, PostgreSQL e Redis.
    - **Hardening de producao:** `app/settings.py` endurecido com validacao fail-fast em `app/config.py` para `DEBUG=False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SECURE_PROXY_SSL_HEADER` opcional, redirecionamento/cookies/headers SSL/HSTS, `STATIC_ROOT`/`MEDIA_ROOT`, configuracao resiliente de PostgreSQL (`CONN_MAX_AGE`, `CONN_HEALTH_CHECKS`, `connect_timeout`, `sslmode` opcional) e testes automatizados de configuracao; CORS mantido desabilitado enquanto nao houver frontend separado.
    - **Deploy manual (infraestrutura e runbook prontos):** `Dockerfile` atualizado para rodar com usuario nao-root e Gunicorn, `WhiteNoise` configurado para estaticos, `docker-compose.prod.yml` com `restart: unless-stopped`, healthchecks, rotacao de logs e rede interna isolada, `.env.prod.example`, scripts `scripts/backup_postgres.sh` / `scripts/restore_postgres.sh` e runbook operacional completo em [Deploy manual em servidor de producao](../../production-deploy.md).
    - **Execucao do deploy real (operacao pos-planos):** todas as entregas tecnicas e operacionais da Fase 09 estao concluidas no repositorio. A publicacao real do backend em servidor Ubuntu (ex.: AWS, Oracle Cloud ou ambiente equivalente) sera executada posteriormente como operacao pos-planos, somente apos a conclusao de todos os planos do projeto.

## Escopo da fase

### Inclui

- testes automatizados
- testes dos fluxos criticos
- logs
- observabilidade basica
- tratamento padronizado de excecoes
- hardening de producao
- CI no GitHub (lint, migracoes, testes e cobertura)
- deploy manual, documentado e seguro do backend em servidor Ubuntu de producao
- preparacao de containers, banco, variaveis de ambiente, backup e operacao manual

### Nao inclui

- CD / deploy automatizado (backlog futuro)
- push automatico de imagem para registry (backlog futuro)
- rollback automatizado (backlog futuro)
- infraestrutura como codigo / IaC (backlog futuro)
- observabilidade avancada de nivel enterprise
- escalabilidade horizontal complexa
- multi-regiao
- arquitetura distribuida
- alta disponibilidade sofisticada

---

## Estrategia de implementacao em branches e PRs pequenos

A execucao dos itens pendentes desta fase sera conduzida de forma incremental, em branches curtas e Pull Requests (PRs) pequenos e focados, preservando integralmente o escopo tecnico ja aprovado.

### Sequencia recomendada de branches

1. `feat/phase09-tests-exceptions` — testes faltantes, handler global e schemas de erro;
2. `feat/phase09-observability` — logging, healthcheck e rastreabilidade;
3. `feat/phase09-production-hardening` — settings, seguranca e configuracao de producao;
4. `feat/phase09-manual-deploy` — Docker/Compose, Gunicorn, backup, operacao e deploy manual em servidor de producao;
5. `docs/phase09-closeout` — runbook final, checklists e encerramento da fase.

### Regras de execucao e integracao

- **Encadeamento apos merge/revisao:** cada branch deve partir do estado atualizado da anterior somente apos revisao aprovada e merge na branch principal.
- **Regra de bloqueio entre etapas:** nao iniciar a proxima branch antes de a anterior estar totalmente validada, revisada e integrada.
- **Disciplina por PR:** cada branch deve ter PR proprio, commits convencionais (`feat`, `fix`, `test`, `docs`, `refactor`), testes especificos para o que foi alterado e documentacao atualizada quando aplicavel (incluindo validacao OpenAPI e MkDocs quando houver impacto).
- **Portao de qualidade obrigatorio:** todas as entregas devem passar por `pre-commit`, verificacao de migracoes (`check-migrations`), cobertura minima de testes e checks do CI antes da integracao.
- **Limite explicito de escopo:** **CD / deploy automatizado** continua fora de todas essas branches e permanece exclusivamente no backlog futuro.

---

## Por que essa fase e necessaria

O sistema agora ja tem:

- autenticacao
- agendamento
- notificacoes
- fidelidade
- pagamento Pix
- administracao

Ou seja, ja existe risco real de:

- bug financeiro
- conflito de agenda
- falha silenciosa em webhook
- erro em fidelidade
- regressao em autenticacao
- inconsistencia em producao

Sem essa fase, o projeto fica funcional, mas fragil.

---

## Bloco 1 — Testes automatizados

Essa e a parte mais importante da fase.

A ideia nao e testar tudo cegamente, e sim priorizar o que e critico para o negocio.

### O que deve ser testado primeiro

#### 1. Accounts

- cadastro de usuario
- login
- acesso autenticado ao endpoint `me`
- atualizacao de perfil
- recuperacao de senha, se ja estiver implementada

#### 2. Services e Barbers

- listagem apenas de registros ativos
- criacao/admin basica
- relacionamento barbeiro <-> servico, se existir

#### 3. Scheduling

- criacao de agendamento valido
- bloqueio de horario em conflito
- calculo correto de `end_time`
- nao permitir agendamento no passado
- cancelamento
- reagendamento
- listagem apenas dos proprios agendamentos

#### 4. Notifications

- disparo de task de e-mail
- nao quebrar request em caso de falha no envio
- integracao basica com templates

#### 5. Loyalty

- gerar pontos ao concluir agendamento
- nao duplicar pontuacao
- historico consistente
- impedir saldo negativo em resgates, se existir

#### 6. Payments

- criacao de pagamento
- idempotencia na criacao
- processamento de webhook
- idempotencia no webhook
- atualizacao correta do agendamento apos pagamento

### Tipos de teste recomendados

#### Testes unitarios

Para regras pequenas e isoladas:

- validadores
- services
- calculos
- regras de negocio

#### Testes de integracao

Para fluxos entre camadas:

- criacao de agendamento
- conclusao com fidelidade
- pagamento com webhook
- autenticacao com endpoints

#### Testes de API

Para validar contrato e comportamento dos endpoints.

### Estrategia pratica

Nao precisa comecar buscando 100% de cobertura.

Comece cobrindo:

- fluxos criticos
- cenarios de falha
- regras que podem gerar prejuizo ou inconsistencia

---

## Bloco 2 — Cenarios criticos obrigatorios

Esses sao os cenarios que mais merecem atencao.

### Agendamento

- criar agendamento valido
- impedir conflito parcial
- impedir conflito total
- impedir horario fora do expediente
- impedir reagendamento invalido
- impedir cancelamento duplicado

### Pagamento

- impedir pagamento duplicado
- webhook duplicado nao pode duplicar efeito
- pagamento de agendamento cancelado deve falhar ou ser tratado
- confirmacao deve atualizar status corretamente

### Fidelidade

- concluir agendamento gera pontos
- concluir duas vezes nao pode gerar pontos duas vezes
- ajuste manual mantem historico

### Autenticacao

- login com credenciais validas
- bloqueio para usuario invalido/inativo, se aplicavel
- acesso nao autenticado protegido corretamente

---

## Bloco 3 — Observabilidade e logs

Quando algo der errado em producao, voce precisa conseguir entender o que aconteceu.

Entao o sistema precisa de logs minimamente uteis.

### O que logar

#### Aplicacao

- erros inesperados
- falhas em integracoes externas
- excecoes em tasks assincronas
- falhas em webhook

#### Pagamentos

- recebimento de webhook
- tentativa de processamento
- confirmacao de pagamento
- rejeicao por duplicidade/idempotencia

#### E-mails

- tentativa de envio
- falha no envio
- sucesso, se fizer sentido

#### Agendamento

- conflitos detectados
- cancelamentos
- reagendamentos

### Diretriz importante

Logar o suficiente para investigar, mas sem expor dados sensiveis desnecessariamente.

---

## Bloco 4 — Tratamento de excecoes

Voce ja pode estruturar melhor como o sistema responde a erros.

### Objetivos

- respostas consistentes
- mensagens claras
- menos traceback exposto
- rastreabilidade interna

### Pode incluir

- handlers customizados
- padronizacao de erros da API
- melhoria no retorno das excecoes de negocio

---

## Bloco 5 — Configuracao de producao

Aqui entra a parte de deixar o sistema seguro para subir.

### Itens importantes

#### Seguranca do Django

- `DEBUG = False`
- `ALLOWED_HOSTS`
- `CSRF_TRUSTED_ORIGINS`
- `SECURE_PROXY_SSL_HEADER`, se necessario
- cookies seguros, se aplicavel
- configuracao correta de CORS, se houver frontend separado

#### Banco

- conexao por variavel de ambiente
- migracoes organizadas
- backup pensado futuramente

#### Estaticos e midia

- estrategia definida
- armazenamento configurado conforme ambiente

#### Secrets

- nada sensivel hardcoded
- uso correto de `.env` e variaveis do ambiente

---

## Bloco 6 — Integracao Continua (CI)

O foco de automacao no GitHub nesta fase e exclusivamente a **Integracao Continua (CI)** para proteger a `main` contra regressoes.

### O que o CI preserva no GitHub

Em cada pull request direcionado para a `main` (`.github/workflows/ci.yml`):

- instalar dependencias com Poetry
- rodar lint (`make lint`)
- verificar migracoes pendentes (`make check-migrations`) e checks do Django
- validar geracao do schema OpenAPI
- rodar a suite de testes com validacao de cobertura minima (`make test-coverage`)

### Backlog futuro (fora desta fase)

Ficam explicitamente adiados para evolucao futura — nao existindo hoje no repositorio nem fazendo parte desta entrega:

- **CD / deploy automatizado** acionado por push ou merge
- **build e push automatico de imagem** para registry externo
- **rollback automatizado** via pipeline
- **infraestrutura como codigo (IaC)** para provisionamento de servidor e rede

---

## Bloco 7 — Deploy manual em servidor de producao

O alvo desta fase e preparar e documentar a publicacao do backend de forma **manual, documentada, reproduzivel e segura em um servidor Ubuntu de producao** (como instancias em AWS, Oracle Cloud ou ambiente equivalente), sem depender de pipelines de CD.

### O que o deploy manual deve contemplar

- **Docker e Docker Compose de producao:** composicao voltada para producao (separada do modo de desenvolvimento com `runserver` e bind mount de codigo), com politicas de `restart` e isolamento de rede entre os containers.
- **Gunicorn + Django:** execucao da aplicacao WSGI via Gunicorn (ainda a adicionar e configurar no projeto), sem expor servidor de desenvolvimento em producao e com coleta de estaticos (`collectstatic`) se aplicavel.
- **PostgreSQL, Redis e Celery:** banco PostgreSQL com volume persistente dedicado, Redis restrito a rede interna do Compose e worker do Celery dedicado para processamento de e-mails e tarefas assincronas.
- **Variaveis de ambiente e segredos:** arquivo `.env`/`.env.prod` mantido apenas no servidor de producao com permissoes restritas, `DEBUG=False`, `SECRET_KEY` forte, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` e credenciais reais fora do Git.
- **HTTPS e proxy reverso (se aplicavel):** exposicao externa intermediada por proxy reverso ou tunel seguro com HTTPS/TLS na borda, ajustando `SECURE_PROXY_SSL_HEADER` quando necessario e evitando expor portas de PostgreSQL, Redis ou Gunicorn diretamente na internet.
- **Logs operacionais:** padrao de consulta de logs de `web`, `celery`, `db` e `redis` via `docker compose logs` e configuracao basica de rotacao de logs do Docker para proteger o disco do servidor de producao.
- **Backup do banco:** rotina simples e documentada de backup do PostgreSQL (`pg_dump`) armazenado fora do ciclo de vida efemero do container, acompanhada do procedimento de restauracao.
- **Comandos operacionais padronizados:**
    - **atualizacao:** obter codigo revisado no servidor (checkout de tag ou commit especifico da `main`) e reconstruir imagens de forma controlada
    - **migracao:** aplicar `python manage.py migrate --noinput` com validacao previa
    - **reinicio:** reiniciar `web` (Gunicorn) e `celery` na ordem adequada e verificar saude basica da API
    - **rollback manual:** procedimento passo a passo para retornar a uma tag/commit estavel anterior, subir novamente os containers da versao anterior e lidar com backup/compatibilidade de migracoes caso necessario

---

## Bloco 8 — Documentacao operacional

Essa fase fecha com um guia pratico de operacao para evitar improviso ou dependencia de memoria.

### O que documentar

- como subir localmente
- como rodar testes e validacoes de qualidade
- como preparar variaveis de ambiente de producao no servidor Ubuntu
- como subir o ambiente de producao com Docker Compose e Gunicorn
- como executar deploy manual, aplicar migracoes, reiniciar servicos e acompanhar logs
- como executar backup/restauracao do PostgreSQL e rollback manual em caso de falha

---

## Entregaveis tecnicos da fase

### Testes

- [x] criar base de testes por app
- [x] cobrir fluxos criticos de autenticacao
- [x] cobrir fluxos criticos de agendamento
- [x] cobrir fluxos criticos de pagamentos
- [x] cobrir fluxos criticos de fidelidade

### Observabilidade

- [x] configurar logs basicos
- [x] logar falhas importantes
- [x] melhorar rastreabilidade de webhook e tasks

### Excecoes

- [x] padronizar respostas de erro
- [x] tratar excecoes sensiveis da API

### Producao

- [x] revisar settings de producao
- [x] adicionar e configurar Gunicorn e Docker/Compose de producao
- [x] validar variaveis de ambiente e segredos
- [x] preparar PostgreSQL, Redis, Celery e proxy/HTTPS (se aplicavel)
- [x] definir rotina basica de logs e backup no servidor de producao
- [x] revisar seguranca basica

### CI e deploy manual

- [x] criar pipeline de CI no GitHub
- [x] validar lint, migracoes, checks e testes com cobertura no CI
- [x] documentar deploy manual em servidor Ubuntu de producao (atualizacao, migracao, reinicio e rollback manual)
- [x] preparar artefatos e checklist pos-deploy para servidor de producao (execucao real em Ubuntu/AWS/Oracle registrada como operacao pos-planos)

### Documentacao

- [x] documentar setup local
- [x] documentar comandos operacionais locais
- [x] documentar runbook de deploy manual, backup e rollback em servidor de producao

---

## Criterios de conclusao da fase

A fase estara concluida quando:

- os fluxos mais criticos estiverem cobertos por testes e validados continuamente pelo CI no GitHub (lint, testes, migracoes e cobertura)
- os erros principais puderem ser investigados por logs sem vazamento de dados sensiveis
- o backend estiver configurado com hardening para producao (Gunicorn, Docker/Compose, variaveis seguras, PostgreSQL, Redis e Celery)
- o procedimento de deploy manual em servidor Ubuntu de producao — incluindo configuracao, proxy/HTTPS (se aplicavel), backup, atualizacao, reinicio, migracao e rollback manual — estiver documentado e pronto para execucao
- o sistema estiver pronto para ser publicado e operado manualmente em servidor de producao com seguranca basica
- todas as entregas da sequencia de branches e PRs pequenos estiverem validadas e integradas em ordem, encerrando a fase em `docs/phase09-closeout`

### Operacao pos-planos (execucao real do deploy)

Todas as entregas de codigo, testes, CI, hardening, infraestrutura Docker/Gunicorn, scripts de backup/restauracao e documentacao operacional ([Deploy manual em servidor de producao](../../production-deploy.md)) desta fase estao concluidas no repositorio.

A execucao real do deploy em servidor Ubuntu de producao (por exemplo, em AWS, Oracle Cloud ou ambiente equivalente) nao constitui bloqueio da Fase 09 e sera realizada posteriormente como **operacao pos-planos**, somente depois que todos os planos forem concluidos, aplicando o checklist operacional ja definido no runbook:

1. Provisionamento de `.env.prod` com segredos reais (`chmod 600`) e subida de `docker-compose.prod.yml` no servidor Ubuntu de producao.
2. Execucao de `migrate --noinput` e `collectstatic --noinput` no ambiente de producao e verificacao de estaticos do Django Admin via WhiteNoise.
3. Validacao de `GET /api/v1/health/` retornando `HTTP 200` (`app`, `database` e `redis` = `ok`) localmente (`127.0.0.1`) e externamente via HTTPS no proxy reverso/tunel do servidor de producao.
4. Validacao do worker `celery` conectado ao Redis e execucao de dump real com `scripts/backup_postgres.sh` no armazenamento do servidor.

---

## Riscos evitados com esta fase

- regressões silenciosas
- bugs criticos em producao
- dificuldade de investigar falhas
- deploy improvisado
- quebra de funcionalidades sensiveis
- inseguranca na publicacao

---

## Observacoes importantes

Essa fase e o que separa um projeto "que funciona na maquina" de um projeto com cara real de produto.

Ela nao e opcional se voce pretende:

- mostrar isso profissionalmente
- usar com clientes reais
- transformar em servico
- escalar depois sem caos

---

## Proximo passo

Apos concluir esta fase:

- a evolucao funcional de produto segue na [Etapa 10 — Roadmap de Produto](../backlog/etapa-10-roadmap-de-produto.md);
- a execucao real da publicacao manual em servidor Ubuntu (AWS, Oracle Cloud ou equivalente) fica programada como operacao pos-planos apos a conclusao de todos os planos;
- automacoes de entrega e infraestrutura — **CD/deploy automatizado**, **push automatico de imagem**, **rollback automatizado** e **infraestrutura como codigo (IaC)** — permanecem registradas como **backlog futuro** de engenharia, a serem planejadas apenas quando a operacao manual em servidor de producao deixar de ser suficiente.

---

## Checklist resumido

- [x] criar testes dos fluxos criticos
- [x] validar agendamento, pagamento e fidelidade
- [x] manter CI no GitHub (lint, migracoes, testes e cobertura)
- [x] configurar logs e observabilidade basica
- [x] padronizar tratamento de erros
- [x] revisar settings de producao, Gunicorn e Docker/Compose
- [x] definir rotina de logs, backup e proxy/HTTPS (se aplicavel) em servidor de producao
- [x] documentar deploy manual em servidor Ubuntu (atualizacao, reinicio, migracao e rollback manual)
- [x] preparar artefatos e checklist pos-deploy para servidor de producao (execucao real em Ubuntu/AWS/Oracle como operacao pos-planos)

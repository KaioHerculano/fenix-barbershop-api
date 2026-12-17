# Fase 09 — Producao e Observabilidade

!!! info "Status atual"
    - **Testes e CI:** base de testes por dominio ja implementada em todos os 8 apps com exigencia de cobertura >= 90% no `Makefile`, e pipeline inicial ativo em `.github/workflows/ci.yml` para PRs na `main`.
    - **Pendente:** configuracao de `LOGGING` no Django e logs nos fluxos criticos (`payments`, `scheduling`, tasks), `EXCEPTION_HANDLER` padronizado no DRF, hardening de producao (`settings.py`, `gunicorn`, estaticos/CORS), etapa de CD/deploy (`Dockerfile` prod, healthcheck) e documentacao operacional de producao.

## Escopo da fase

### Inclui

- testes automatizados
- testes dos fluxos criticos
- logs
- observabilidade basica
- hardening de producao
- CI/CD inicial
- deploy do backend
- preparacao do banco e variaveis de ambiente

### Nao inclui

- observabilidade avancada de nivel enterprise
- escalabilidade horizontal complexa
- multi-regiao
- arquitetura distribuida
- alta disponibilidade sofisticada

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

## Bloco 6 — CI/CD inicial

Mesmo algo simples ja ajuda muito.

### Sugestao minima

No push ou pull request:

- instalar dependencias
- rodar lint
- rodar testes

### Depois, em producao

- pipeline de build
- migracoes
- deploy

---

## Bloco 7 — Deploy

Aqui voce define como o backend sera publicado.

Voce pode usar o que fizer mais sentido para voce, mas o importante e documentar e padronizar.

### O deploy deve considerar

- aplicacao Django
- banco PostgreSQL
- Redis
- worker do Celery
- variaveis de ambiente
- dominio
- HTTPS
- comando de migracao
- comando de collectstatic, se necessario

---

## Bloco 8 — Documentacao operacional

Essa fase tambem pode fechar com uma documentacao minima de operacao.

### Exemplo do que documentar

- como subir localmente
- como rodar testes
- como aplicar migracoes
- como subir worker
- como fazer deploy
- como configurar variaveis de ambiente

Isso evita dependencia da memoria.

---

## Entregaveis tecnicos da fase

### Testes

- [x] criar base de testes por app
- [x] cobrir fluxos criticos de autenticacao
- [x] cobrir fluxos criticos de agendamento
- [x] cobrir fluxos criticos de pagamentos
- [x] cobrir fluxos criticos de fidelidade

### Observabilidade

- [ ] configurar logs basicos
- [ ] logar falhas importantes
- [ ] melhorar rastreabilidade de webhook e tasks

### Excecoes

- [ ] padronizar respostas de erro
- [ ] tratar excecoes sensiveis da API

### Producao

- [ ] revisar settings de producao
- [ ] validar envs
- [ ] preparar banco e servicos auxiliares
- [ ] revisar seguranca basica

### CI/CD e deploy

- [x] criar pipeline inicial
- [x] rodar testes no pipeline
- [ ] documentar deploy
- [ ] validar publicacao do backend

### Documentacao

- [x] documentar setup local
- [x] documentar comandos operacionais
- [ ] documentar fluxo de deploy

---

## Criterios de conclusao da fase

A fase estara concluida quando:

- os fluxos mais criticos estiverem cobertos por testes
- os erros principais puderem ser investigados por logs
- o backend estiver configurado corretamente para producao
- o deploy estiver documentado e validado
- o sistema puder ser publicado com seguranca basica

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

Apos concluir esta fase, a evolucao de produto segue na [Etapa 10 — Roadmap de Produto](../backlog/etapa-10-roadmap-de-produto.md).

---

## Checklist resumido

- [x] criar testes dos fluxos criticos
- [x] validar agendamento, pagamento e fidelidade
- [ ] configurar logs
- [ ] padronizar tratamento de erros
- [ ] revisar settings de producao
- [x] preparar CI/CD (CI pronto em PRs; falta CD de deploy)
- [ ] documentar deploy
- [ ] validar publicacao do backend

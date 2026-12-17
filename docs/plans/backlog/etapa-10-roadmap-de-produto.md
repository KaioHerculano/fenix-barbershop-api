# Etapa 10 — Roadmap de Produto

## Objetivo da fase

Definir a visao de evolucao da **Fenix BarberShop** como produto, organizando melhorias futuras, novas funcionalidades e possibilidades de escala.

Essa fase nao e sobre implementar tudo agora, mas sim:

- nao perder ideias boas
- organizar prioridades
- transformar o sistema em algo vendavel
- preparar evolucao sem bagunca

---

## Resultado esperado ao final da fase

Ao concluir esta fase, voce deve ter:

- backlog estruturado de melhorias
- visao de produto
- possiveis diferenciais competitivos
- ideias organizadas por prioridade
- base para evolucao continua

---

## Escopo da fase

### Inclui

- organizacao de backlog
- melhorias futuras
- ideias de produto
- possiveis features avancadas
- visao de crescimento

### Nao inclui

- implementacao imediata dessas features

---

## 1. Experiencia do Usuario (UX)

Melhorias focadas no cliente final.

- [ ] interface mais fluida para agendamento
- [ ] selecao de horario estilo calendario visual
- [ ] historico de agendamentos com UX melhor
- [ ] opcao de repetir agendamento
- [ ] favoritos (barbeiro preferido)
- [ ] perfil do cliente com mais informacoes
- [ ] cancelamento com um clique
- [ ] frontend para aceitar convite de barbeiro

---

## 2. Notificacoes avancadas

Expandir comunicacao com o cliente.

- [ ] lembrete de agendamento (1h antes)
- [ ] lembrete 1 dia antes
- [ ] notificacao de pagamento confirmado
- [ ] integracao com WhatsApp ou SMS
- [ ] notificacao push (futuro app)
- [ ] reenvio manual e registro historico de entregas

---

## 3. Pagamentos avancados

Evoluir o modulo financeiro.

- [ ] reserva temporaria de horario enquanto pagamento esta pendente
- [ ] expiracao automatica de pagamento e liberacao de horario nao pago
- [ ] historico financeiro do cliente
- [ ] multiplos metodos de pagamento
- [ ] reembolso manual
- [ ] cupons de desconto e promocoes por periodo
- [ ] conexao Mercado Pago do barbeiro e comissao da plataforma

---

## 4. Fidelidade avancada

Transformar fidelidade em diferencial.

- [ ] niveis de cliente (bronze, prata, ouro)
- [ ] bonus por frequencia
- [ ] recompensas e beneficios configuraveis
- [ ] campanhas promocionais
- [ ] pontos por valor gasto
- [ ] validade de pontos

---

## 5. Dashboard e metricas

Visao de negocio para o dono da barbearia.

- [ ] faturamento por periodo
- [ ] servicos mais vendidos
- [ ] barbeiro mais produtivo
- [ ] taxa de cancelamento
- [ ] taxa de comparecimento (no-show)
- [ ] clientes recorrentes
- [ ] relatorios para owner

---

## 6. Painel custom e API administrativa

Depois que o produto evoluir:

- [ ] endpoints REST administrativos para owner gerenciar servicos e horarios
- [ ] listagem de agenda da barbearia para owner e barbeiro
- [ ] bloqueios manuais de horario, janelas especiais por data e regras de antecedencia/cancelamento
- [ ] painel proprio em Next.js
- [ ] visao de agenda em calendario
- [ ] dashboard com graficos
- [ ] gestao mais visual e area do barbeiro

---

## 7. Multi-barbearia (SaaS)

Transformar isso em produto vendavel.

- [ ] multiplas barbearias no mesmo sistema
- [ ] isolamento de dados por empresa (ja preparado via `company_slug`, evoluir para onboarding SaaS)
- [ ] planos (assinatura)
- [ ] onboarding automatico
- [ ] dominio proprio por cliente
- [ ] painel por empresa

---

## 8. Automacoes

Automatizar processos do negocio.

- [ ] confirmacao automatica de agendamento
- [ ] lembretes automaticos
- [ ] follow-up pos atendimento
- [ ] campanhas automaticas
- [ ] recuperacao de cliente inativo
- [ ] fila de espera

---

## 9. App Mobile (futuro)

Expansao do produto.

- [ ] app para cliente
- [ ] app para barbeiro
- [ ] notificacoes push
- [ ] check-in pelo app

---

## 10. Qualidade e evolucao tecnica

Melhorias internas.

- [ ] cache para performance (disponibilidade e blacklist JWT em Redis)
- [ ] otimizacao de queries
- [ ] melhorias de seguranca
- [ ] observabilidade avancada
- [ ] testes mais robustos
- [ ] versionamento de API

---

## Estrategia de priorizacao

### Curto prazo (MVP+)

- endpoints administrativos para owner gerenciar servicos e horarios + listagem de agenda para owner/barbeiro
- bloqueios manuais de horario e regras basicas de antecedencia/cancelamento
- notificacoes melhores e lembretes basicos
- expiracao automatica de pagamento / reserva temporaria
- melhorias de UX e frontend para aceite de convite de barbeiro
- pequenos ajustes de fidelidade

### Medio prazo

- dashboard de metricas
- painel custom em Next.js
- melhorias financeiras (comissao, multi-metodos, cupons)

### Longo prazo

- SaaS multi-barbearia com assinaturas
- app mobile
- automacoes avancadas

---

## Visao de produto

Esse sistema pode evoluir em camadas:

1. Sistema interno da barbearia
2. Sistema vendavel para outras barbearias
3. SaaS de gestao de barbearias
4. Plataforma com assinatura

---

## Diferenciais que o projeto ja tem

Com o que ja foi construido nas Fases 01 a 08:

- agendamento robusto
- pagamento Pix com idempotencia e webhook
- fidelidade integrada
- notificacoes transacionais assincronas
- arquitetura organizada e modular

---

## Checklist resumido

- [x] criar estrutura de roadmap na documentacao (`Plans / Backlog`)
- [x] organizar ideias por categoria
- [x] separar por prioridade
- [ ] manter atualizado ao longo do projeto

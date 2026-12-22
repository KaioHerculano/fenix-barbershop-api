# Configuracao

As configuracoes locais ficam em `.env`. Use `.env.example` como base.

## Variaveis principais

| Variavel | Obrigatoria | Descricao |
| --- | --- | --- |
| `SECRET_KEY` | Sim | Chave secreta do Django (em producao exige >= 50 caracteres e >= 5 caracteres unicos, sem prefixo `django-insecure-`) |
| `DEBUG` | Sim | Deve ser `False` em producao |
| `ALLOWED_HOSTS` | Sim | Lista separada por virgula dos hosts aceitos pela aplicacao (`*` e bloqueado quando `DEBUG=False`) |
| `CSRF_TRUSTED_ORIGINS` | Nao | Lista separada por virgula de origens confiaveis (ex.: `https://api.exemplo.com`); exige `https://` quando `DEBUG=False` |
| `POSTGRES_DB` | Sim | Nome do banco |
| `POSTGRES_USER` | Sim | Usuario do banco |
| `POSTGRES_PASSWORD` | Sim | Senha do banco |
| `POSTGRES_HOST` | Sim | Host do banco |
| `POSTGRES_PORT` | Sim | Porta do banco (`1` a `65535`) |
| `POSTGRES_SSLMODE` | Nao | Modo SSL da conexao PostgreSQL (ex.: `require`), enviado em `DATABASES['default']['OPTIONS']['sslmode']` quando preenchido |
| `DB_CONN_MAX_AGE` | Nao | Tempo de reutilizacao de conexao em segundos (padrao `60` com `DEBUG=False`, `0` em dev/test) |
| `DB_CONN_HEALTH_CHECKS` | Nao | Habilita verificacao de saude de conexoes persistentes (padrao `True` com `DEBUG=False`) |
| `DB_CONNECT_TIMEOUT` | Nao | Timeout de conexao com PostgreSQL em segundos (padrao `10`) |
| `REDIS_URL` | Sim em producao | URL do Redis usada por Celery e healthcheck |
| `STATIC_ROOT` | Nao | Diretorio de destino do `collectstatic` (padrao `staticfiles/`) |
| `MEDIA_ROOT` | Nao | Diretorio de arquivos de midia (padrao `media/`) |
| `USE_X_FORWARDED_HOST` | Nao | Confia no cabecalho `X-Forwarded-Host` atras de proxy reverso (padrao `False`) |
| `USE_SECURE_PROXY_SSL_HEADER` | Nao | Habilita `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")` atras de proxy TLS (padrao `False`) |
| `SECURE_SSL_REDIRECT` | Nao | Redireciona HTTP para HTTPS (padrao `True` quando `DEBUG=False`) |
| `SESSION_COOKIE_SECURE` | Nao | Restringe cookie de sessao a HTTPS (padrao `True` quando `DEBUG=False`) |
| `CSRF_COOKIE_SECURE` | Nao | Restringe cookie CSRF a HTTPS (padrao `True` quando `DEBUG=False`) |
| `SECURE_HSTS_SECONDS` | Nao | Duracao do cabecalho HSTS em segundos (padrao `31536000` quando `DEBUG=False`, `0` quando `DEBUG=True`) |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | Nao | Inclui subdominios no HSTS (padrao `True` quando `DEBUG=False`) |
| `SECURE_HSTS_PRELOAD` | Nao | Inclui diretiva `preload` no HSTS (padrao `True` quando `DEBUG=False`) |
| `FRONTEND_URL` | Nao | Base usada nos links de reset e convite |
| `RESEND_API_KEY` | Nao | Chave da API Resend para envio real de e-mails |
| `RESEND_FROM_EMAIL` | Nao | Remetente usado nos e-mails transacionais |
| `PAYMENT_GATEWAY` | Nao | Gateway de pagamento ativo. Padrao: `internal` |
| `PAYMENT_WEBHOOK_BASE_URL` | Nao | Base publica usada para montar URL de webhook enviada ao gateway (exige HTTPS em producao com `mercado_pago`) |
| `MERCADO_PAGO_ACCESS_TOKEN` | Nao | Access token usado pelo adapter Mercado Pago (obrigatorio em producao com `PAYMENT_GATEWAY=mercado_pago`) |
| `MERCADO_PAGO_WEBHOOK_SECRET` | Nao | Secret usado para validar assinatura dos webhooks Mercado Pago (obrigatorio em producao com `PAYMENT_GATEWAY=mercado_pago`) |
| `DJANGO_LOG_LEVEL` | Nao | Nivel de log dos loggers da aplicacao e Celery (padrao `INFO`) |
| `DJANGO_FRAMEWORK_LOG_LEVEL` | Nao | Nivel de log do logger `django` (padrao `INFO`) |

## Hardening de producao (`DEBUG=False`)

Quando `DEBUG=False`, o carregamento de `app/settings.py` executa validacao fail-fast e interrompe a inicializacao com `ImproperlyConfigured` se alguma variavel critica estiver ausente ou insegura:

- `SECRET_KEY` forte (>= 50 caracteres, >= 5 caracteres unicos, sem valores padrao ou prefixo `django-insecure-`);
- `ALLOWED_HOSTS` definido explicitamente e sem wildcard (`*`);
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` e `REDIS_URL` definidos explicitamente;
- `CSRF_TRUSTED_ORIGINS` com origens `https://` validas, quando informado;
- `MERCADO_PAGO_ACCESS_TOKEN`, `MERCADO_PAGO_WEBHOOK_SECRET` e `PAYMENT_WEBHOOK_BASE_URL` (`https://`) quando `PAYMENT_GATEWAY=mercado_pago`.

Em producao (`DEBUG=False`), a API tambem restringe o DRF ao `JSONRenderer` (desabilitando a Browsable API) e ativa cookies seguros, redirecionamento HTTPS, HSTS, `SECURE_CONTENT_TYPE_NOSNIFF`, `X_FRAME_OPTIONS=DENY` e `SECURE_REFERRER_POLICY=same-origin`.

### CORS

CORS nao esta habilitado no projeto porque ainda nao existe um frontend browser separado em producao. Manter CORS desabilitado reduz a superficie de exposicao ate que um frontend dedicado seja publicado.

### Operacao e deploy manual

O passo a passo para preparar `.env.prod` no servidor de producao, validar inicializacao e operar Docker Compose + Gunicorn esta documentado em [Deploy manual em servidor de producao](production-deploy.md).

## Modo desenvolvimento para convites

Quando `DEBUG=True` e `RESEND_API_KEY` nao esta configurada, a rota de criacao de convite retorna `dev_invitation_url`.

Esse comportamento existe para testes locais. Em producao, ou quando `RESEND_API_KEY` esta preenchida, o link de convite nao e exposto na resposta.

## E-mails

O envio real usa Resend. Sem `RESEND_API_KEY`, o envio e ignorado de forma segura e fica registrado no log da aplicacao.

## Pagamentos

O gateway padrao e `internal`, usado para desenvolvimento e testes sem chamada externa.

Para criar cobrancas Pix reais via Mercado Pago, configure `PAYMENT_GATEWAY=mercado_pago`, `MERCADO_PAGO_ACCESS_TOKEN` e `PAYMENT_WEBHOOK_BASE_URL`.

Em producao, configure tambem `MERCADO_PAGO_WEBHOOK_SECRET` para validar a origem dos webhooks recebidos.

## LGPD

Rotas publicas devem expor somente dados minimos. Hoje, barbeiros publicos retornam `id`, `full_name` e servicos executados. Dados como telefone, permissoes internas e credenciais nao sao expostos no catalogo publico.

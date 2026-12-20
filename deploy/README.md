# Aster Coach — publicação e homologação

O frontend é servido estaticamente pelo Nginx interno; /api e /django-admin são repassados ao Gunicorn. O PostgreSQL e Redis não expõem portas públicas. O Nginx do host deve terminar TLS e sobrescrever X-Forwarded-Proto; a porta da aplicação fica somente em loopback.

## Preparação

1. Instale Docker Engine, plugin Compose e Nginx no host. Reserve domínio DNS, certificado TLS, SMTP válido e credenciais do provedor de IA se utilizar o chat.
2. Copie .env.production.example para .env.production, chmod 600, preencha valores. Gere DJANGO_SECRET_KEY e POSTGRES_PASSWORD únicos com um gerador criptográfico. Não coloque dados reais em commits.
3. Configure o Nginx do host conforme nginx-host.conf.example e ajuste a porta. Teste a configuração antes de recarregar. Nunca exponha o Nginx interno diretamente. HSTS é ativado para o host; includeSubDomains e preload são opcionais e devem ser ativados apenas após confirmar todos os subdomínios e seus certificados (W005/W021 são silenciados intencionalmente).
4. Se importar uma base existente, revise e resolva e-mails não vazios duplicados (inclusive diferenças maiúsculas/minúsculas); a migration de unicidade falha em vez de apagar ou fundir contas. Não importe senhas salvas no navegador. Usuários de demos locais devem recriar a conta e trocar senhas reutilizadas.
5. Execute ./deploy/deploy.sh. Crie a primeira conta gestora com docker compose --env-file .env.production exec api python manage.py createsuperuser. Use /django-admin/ para a administração Django, /admin/login para o portal de gestão.

## Backups

Execute ./deploy/backup.sh de forma agendada com usuário autorizado e diretório protegido. Copie os dumps criptografados para armazenamento externo, aplique retenção e teste restauração em outro banco. Faça backup separado do volume media e da configuração/segredos, fora do Git. Para testar um dump, use pg_restore --list; restaure em uma base vazia isolada com pg_restore --exit-on-error --no-owner --dbname=BASE_TESTE ARQUIVO.dump. Nunca restaure sobre a base ativa sem procedimento escrito, backup e autorização. A reversão de código depende de compatibilidade da migration: valide em staging primeiro.

## Critérios de publicação

- HTTPS válido; redirecionamento HTTP, cookies Secure/HttpOnly, recuperação de senha SMTP real.
- Criar conta, login/logout, reiniciar navegador, onboarding e persistência.
- Criar catálogo publicado com conteúdo revisado; gerar agenda respeitando o perfil, verificar isolamento entre alunos.
- Verificar professor não altera conteúdo de terceiros; testar reservas limitadas e chat compartilhado.
- Configurar transmissão HTTPS em cada aula e testar no navegador. O app não fornece um servidor de videoconferência; controles de áudio/câmera são do provedor.
- Avaliar recomendações de IA, custo e limites do provedor; nenhum vídeo placeholder deve ser publicado como demonstração real.
- Conferir privacidade, base de tratamento de dados, retenção e política de atendimento ao titular antes do uso comercial.
- Testar restauração e verificar logs, health check, disco, CPU, memória e alertas.
- Dispositivos Android/iOS reais, câmera e voz, acessibilidade, baixa velocidade de rede.
- Validar dependências, CI e testes com PostgreSQL; não confundir build bem-sucedido com aprovação comercial.

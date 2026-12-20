# Aster Coach — operação comercial com Asaas
## Modelo
Uma única conta Asaas do proprietário do aplicativo recebe todos os pagamentos. O responsável registra a própria conta bancária e realiza a validação cadastral e transferências pelo painel oficial do Asaas. O Aster não realiza transferências, não recebe/guarda dados de cartão, não armazena o CPF/CNPJ usado para criar pagador e não solicita senhas bancárias. O financeiro mostra a conta Asaas consultada (número mascarado), não confirma uma conta externa ou a liquidação bancária.

## Configuração (homologação primeiro)
1. Crie uma conta **sandbox** e depois uma conta de produção no Asaas; confirme cadastro, Pix, cartão, recebimento e regras comerciais.
2. Na raiz do projeto, copie `.env.production.example` para `.env.production` (se já existir, acrescente as variáveis), chmod 600. Configure:
   - `ASAAS_ENVIRONMENT=sandbox` (depois production)
   - `ASAAS_API_KEY=` (chave correspondente ao ambiente, permissões de leitura e escrita de clientes/assinaturas, leitura de cobranças e detalhes da conta)
   - `ASAAS_WEBHOOK_TOKEN=` (gere um segredo aleatório de pelo menos 32 caracteres com `openssl rand -hex 32`)
   - `BILLING_REQUIRED=false` (somente true após testes com conta real e preços publicados).
3. No Asaas, configure webhook v3 com URL HTTPS `https://SEU-DOMINIO/api/billing/webhook/asaas/`, token igual ao do servidor, envio sequencial. Selecione: PAYMENT_CREATED, PAYMENT_UPDATED, PAYMENT_CONFIRMED, PAYMENT_RECEIVED, PAYMENT_OVERDUE, PAYMENT_DELETED, PAYMENT_RESTORED, PAYMENT_REFUNDED, PAYMENT_PARTIALLY_REFUNDED, PAYMENT_REFUND_IN_PROGRESS, PAYMENT_CHARGEBACK_REQUESTED, PAYMENT_CHARGEBACK_DISPUTE, PAYMENT_AWAITING_CHARGEBACK_REVERSAL, PAYMENT_CREDIT_CARD_CAPTURE_REFUSED, SUBSCRIPTION_CREATED, SUBSCRIPTION_UPDATED, SUBSCRIPTION_INACTIVATED, SUBSCRIPTION_DELETED (valide nomes disponíveis no painel).
4. Execute `./deploy/deploy.sh`. A migration billing cria tabelas. O worker atualiza inadimplência e lembretes a cada 15 min.
5. Entre como administrador: **Financeiro → Conta recebedora → Abrir Asaas**. Cadastre a conta bancária no painel do Asaas; volte e verifique a conexão. Cadastre preços de planos mensais e anuais e habilite publicação. Nenhum preço fictício é publicado automaticamente.
6. Como aluno, abra **Perfil → Minha assinatura**. Contrate plano, informe CPF/CNPJ do pagador se necessário e escolha Pix ou cartão. A fatura é aberta no Asaas; Pix requer pagamento a cada vencimento; cartão é informado no Asaas na primeira fatura e a recorrência é feita pelo provedor.
7. Verifique confirmação por webhook no painel, cobrança, avisos, cancelamento e estorno. O acesso só recebe período pago quando o provedor confirma cobrança de valor correspondente ao contrato. Redirecionamentos e o navegador nunca confirmam pagamento.
8. Antes da comercialização, selecione production, configure chave e token de produção distintos; publique webhook de produção. Mantenha sandbox e produção em contas e, preferencialmente, bancos separados. Mesmo com banco compartilhado, assinaturas de sandbox não concedem acesso no ambiente production. Ative BILLING_REQUIRED=true após homologação. O modo obrigatório bloqueia catálogo, aulas, novas sessões, assistente e análise de movimento; permite dados pessoais, histórico disponível via API, notificações e área de cobrança. Todos os antigos usuários sem período pago passam a precisar de uma assinatura; informe-os antes de ativar.

## Operação e conciliação
- Planos publicados podem ser editados só para vendas novas; preços/períodos existentes preservados.
- O financeiro exibe valores **brutos**, não saldo liquidado ou receita contábil. Valores descontados por taxas, notas fiscais, impostos e transferências são tratados no Asaas/contabilidade. CSV disponível para administradores.
- Pagamentos com estorno total ou parcial concluído/contestação deixam de contar para o período pago. O vencimento define o ciclo; nomes de status livres do provedor não concedem acesso.
- Cancelamento encerra recorrência no Asaas e preserva período já pago. Sem renovação, o acesso expira. Pix vence a cada ciclo, não é Pix Automático.
- Se ocorrer erro incerto ao provisionar, a assinatura fica em conciliação. **Nunca crie outra antes de verificar o Asaas**. Use Conciliar no financeiro para recuperar a assinatura por referência; quando não houver registro remoto, investigue manualmente no Asaas e, após 15 minutos, use Liberar tentativa (o servidor verifica novamente a referência e registra auditoria). Não altere referências do banco de dados sem revisar o histórico do Asaas.
- Usuários recebem notificações no aplicativo por pagamento confirmado, atraso, vencimento próximo e reversão. O Asaas tem seus próprios canais de notificação; configure-os conforme contrato e preferências. Push, SMS e envio WhatsApp não estão integrados.
- CPF/CNPJ é enviado ao Asaas apenas na criação do pagador. Informe este compartilhamento na política de privacidade. O histórico financeiro é preservado para auditoria; defina políticas de retenção, suporte, cancelamento, reembolso e emissão fiscal antes do lançamento.

## Monitoramento
- GET `/api/health/` checa banco e cache, retorna 503 se indisponível.
- Financeiro exibe conexão, último webhook, último heartbeat do worker, agregados HTTP 5xx por hora em cache; não grava payload ou URL do usuário. Contagens em Redis são operacionais, não log contábil.
- `docker compose --env-file .env.production logs -f api billing-worker web`. Configure retenção dos logs, alertas externos no endpoint HTTPS e monitore a fila de webhooks no painel Asaas. Sem um serviço externo ainda não há aviso quando todo o servidor cai.

## Referências oficiais
- https://docs.asaas.com/reference/criar-nova-assinatura
- https://docs.asaas.com/reference/listar-assinaturas
- https://docs.asaas.com/docs/webhook-para-cobrancas
- https://docs.asaas.com/docs/receba-eventos-do-asaas-no-seu-endpoint-de-webhook
- https://central.ajuda.asaas.com/hc/pt-br/articles/54672181332379-Quais-s%C3%A3o-as-formas-de-pagamento-dispon%C3%ADveis-para-cobran%C3%A7as-por-assinatura

## Checklist de liberação
- [ ] Cadastro aprovado e recebimento/transferência na conta oficial
- [ ] Pix e cartão reais: autorização, primeira fatura, renovação, cancelamento, estorno
- [ ] Webhook verificado e reentregas testadas, validação de acesso pago
- [ ] Preços e políticas confirmados pelo proprietário
- [ ] Desktop/celular, backup/restauração, PostgreSQL e worker no servidor
- [ ] Alerta de indisponibilidade externo

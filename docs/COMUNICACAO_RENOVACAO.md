# Comunicação e renovação

## Escolhas do associado

Em **Avisos → Preferências de comunicados**, o associado escolhe separadamente divulgações, e-mail e WhatsApp. No app, as mesmas opções ficam em **Carteirinha, contratos e avisos → Avisos**. E-mail e WhatsApp começam desativados para todos, inclusive contas antigas. Salvar somente a preferência de divulgações por um cliente antigo preserva as escolhas dos canais externos.

A autorização se aplica aos próximos avisos. Mensagens anteriores registradas com canal desativado não são enviadas retroativamente ao autorizar o canal. A central do sistema continua disponível, e desativar divulgações não elimina os avisos operacionais da central. A mudança de preferências é registrada no histórico.

## Fila e relatório

As publicações geram registros por aviso e canal, com unicidade para evitar duplicação. No módulo **Avisos** da presidência ou administração, abra **Fila e relatório de comunicação**. O relatório mostra as últimas 100 entradas do clube, com associado, título, canal, tentativas e motivo.

| Situação | Significado |
| --- | --- |
| Na fila | Aguarda processamento. |
| Arquivo local · não enviado | Foi criado um `.eml` de demonstração, sem envio externo. |
| Aceito pelo provedor | SMTP ou Meta aceitou a solicitação. Não significa entrega ou leitura confirmada. |
| Não enviado | Associado desativou o canal, contato é inválido ou cadastro não permite o aviso. |
| Aguardando configuração | Faltam dados do provedor ou do modelo adequado à mensagem. |
| Falha confirmada | Provedor recusou a solicitação; a equipe pode tentar novamente após corrigir. |
| Sem confirmação | Resultado inconclusivo, por exemplo após timeout ou interrupção do processador. |

**Preparar avisos anteriores** apenas registra as decisões de canal para avisos ainda sem fila. **Repetir falhas confirmadas** recoloca falhas e bloqueios de configuração na fila; não repete mensagens já aceitas, arquivos locais ou tentativas inconclusivas.

O botão **Processar fila de comunicação** processa até 20 entradas. Com SMTP/Meta configurado e canais autorizados, pode enviar mensagens reais. Esse processamento também pode ser executado pela linha de comando:

```powershell
.\.venv\Scripts\python.exe manage.py deliveries --club 1 --limit 50
```

O limite aceito é de 1 a 200 entradas por execução. Sem `--club`, o comando considera os clubes da instalação. O processador confirma a posse de cada entrada antes de chamar o provedor, permitindo execuções concorrentes sem selecionar a mesma mensagem para envio.

Preferências, situação cadastral e contato são verificados novamente imediatamente antes da tentativa. Se o contato foi alterado desde a criação do aviso, a entrega é cancelada. Publicações promocionais são restritas a associados ativos; avisos operacionais podem atender candidatos pendentes.

Não existe garantia de entrega exatamente uma vez no transporte externo. Um timeout pode acontecer após o provedor aceitar a mensagem. Por isso, tentativas sem confirmação não são repetidas automaticamente. Depois de conferir no provedor que não houve envio, a equipe pode usar **Registrar conferência no provedor** para liberar uma nova tentativa, com registro no histórico. Entradas abandonadas em processamento por mais de dez minutos passam para conferência na próxima execução.

## E-mail local ou SMTP

Por padrão, `CLUBES_EMAIL_MODE=file`. Após o associado autorizar o canal, o processamento grava arquivos em `instance/mail-outbox/clube-ID/aviso-ID.eml`. O conteúdo pode ser aberto em um leitor de e-mail. Esses arquivos nunca são enviados pelo modo Arquivo.

Para SMTP, configure o ambiente do processo que inicia o servidor e do processo que executa a fila:

```powershell
$env:CLUBES_EMAIL_MODE = "smtp"
$env:SMTP_HOST_1 = "smtp.seu-provedor.com"
$env:SMTP_PORT_1 = "587"
$env:SMTP_FROM_1 = "clube@seu-dominio.com"
$env:SMTP_USER_1 = "USUARIO_DO_PROVEDOR"
$env:SMTP_PASSWORD_1 = "SENHA_DO_PROVEDOR"
.\iniciar.cmd
```

O sufixo identifica o clube. A porta 465 usa TLS desde a conexão; outras portas exigem STARTTLS, com verificação dos certificados. Não há fallback para conexão sem TLS. Se os certificados do servidor local estiverem indisponíveis, o relatório informa o bloqueio de configuração. `CLUBES_EMAIL_MODE=disabled` desativa esse canal no servidor. Não coloque senhas no repositório.

## WhatsApp Business Cloud API

Configure uma conta da Meta com número de WhatsApp Business e modelos aprovados. O sistema envia modelos com três variáveis posicionais no corpo: nome, título e resumo do aviso. Use um modelo de utilidade para avisos operacionais e um de marketing para divulgações. O resumo pode ser reduzido; a mensagem completa permanece na central.

Defina no ambiente:

- `WHATSAPP_GRAPH_VERSION`: versão da Graph API suportada pela sua conta, no formato `vNN.0`; não há versão fixa embutida no código.
- `WHATSAPP_TOKEN_1`: token de acesso da conta do clube 1.
- `WHATSAPP_PHONE_ID_1`: ID numérico do telefone remetente do clube.
- `WHATSAPP_UTILITY_TEMPLATE_1`: nome do modelo aprovado de avisos operacionais.
- `WHATSAPP_MARKETING_TEMPLATE_1`: nome do modelo aprovado de divulgações.
- `WHATSAPP_LANGUAGE_1`: idioma dos modelos, padrão `pt_BR`.

Esses valores não acompanham a instalação. A falta do modelo correspondente bloqueia apenas aquele tipo de mensagem, com motivo no relatório. O destinatário vem do telefone cadastrado e autorizado pelo associado. Números nacionais brasileiros de 10 ou 11 dígitos recebem o código 55; números internacionais devem incluir o país. Números inválidos não são enviados.

Referências oficiais: [modelos de mensagem](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/overview) e [envio e autorização do destinatário](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages). Os testes deste projeto simulam as respostas da Meta e do SMTP. Não comprovam aprovação de modelos, entrega na conta real ou leitura do destinatário. Webhooks de entrega/leitura do WhatsApp não estão implementados.

## Renovação automática de contrato

O associado pode autorizar a renovação ao aceitar a proposta ou depois, em **Contratos → Alterar renovação automática**. No app, a opção aparece no próprio contrato. A autorização é opcional e começa desativada em contratos antigos. A presidência não pode conceder essa autorização pelo associado.

Ao autorizar, o associado concorda com mais 12 meses pelo mesmo valor e termos. Ele pode desativar antes da próxima renovação. Alterações de valor ou de termos exigem nova proposta e aceite.

Ao executar:

```powershell
.\.venv\Scripts\python.exe manage.py jobs
```

o sistema procura contratos aprovados vencidos, com autorização e consentimento registrados, de associados ativos. Para cada um, cria um único sucessor, encerra o anterior, mantém a trilha de consentimento e gera as 12 competências. Parcelas ou mensalidades já existentes são preservadas e não são emitidas duas vezes. A renovação cria cobranças locais; não emite automaticamente pagamentos no gateway.

As operações acontecem na mesma transação da rotina de mensalidades. Um índice único liga cada contrato ao seu sucessor e impede repetir a renovação. Um novo aviso e uma operação de histórico identificam a origem da renovação. Sem autorização, sem consentimento ou com associado suspenso, nenhuma renovação é gerada.

Se a rotina ficou sem executar depois do vencimento, o novo contrato começa na data efetiva da execução; não são geradas parcelas retroativas pelo período de interrupção. O contrato novo herda a autorização enquanto ela não for desativada. O documento impresso identifica a renovação automática e o consentimento de origem, sem registrar um aceite ou decisão humana fictícios.

Nenhum agendamento foi criado automaticamente. Em uma instalação contínua, execute as rotinas e a fila pelo agendador do servidor, com as mesmas variáveis de ambiente da aplicação. `jobs` não envia mensagens externas; `deliveries` é a etapa separada de processamento dos canais.

## Atualização e validação

A migração 4 preserva os registros e cria `instance/backup-antes-comunicacao-v4.sqlite` antes de adicionar campos e fila. Os canais e a renovação ficam desativados por padrão, e a migração pode ser aplicada novamente sem duplicar tabelas ou dados.

Os testes cobrem autorização, cancelamento, contatos alterados, modo local, SMTP/Meta simulados, falha TLS, timeout, recuperação da fila, isolamento entre clubes e repetição das rotinas de renovação. Nenhuma mensagem real é enviada durante os testes.

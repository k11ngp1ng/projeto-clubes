# Operação e módulos do clube

## Acesso e demonstração

Execute `iniciar.cmd` para a web e `iniciar-app.cmd` para o app Windows. Reinicie o servidor depois de atualizar o código. A senha das contas de exemplo continua no arquivo local `instance/acesso-demo.txt`.

Os novos módulos ficam em **Abrir módulos do clube**, no painel web. No app do sócio, entre em **Carteirinha, contratos e avisos**. Use o navegador para as tarefas da equipe.

| Perfil | Acesso |
| --- | --- |
| Superadministrador | Escolhe o clube no painel, administra equipe, regras e todos os módulos administrativos. |
| Presidente | Sócios, contratos, espaços, eventos, comunicados, diretoria, portaria e histórico do próprio clube. |
| Tesoureiro | Mensalidades, parcelas/taxas, recebimentos, isenções, exportação e conciliação do próprio clube. |
| Portaria | Validação de QR e últimas leituras do próprio clube. Não acessa o financeiro. |
| Associado ativo | Própria carteirinha/dependentes, reservas, inscrições, contratos, cobranças e avisos. |
| Candidato ou associado inativo | Situação cadastral, propostas e avisos. Sem carteirinha ou novas reservas/inscrições. |

O administrador cria um usuário de portaria em **Gestão do clube → Criar acesso da equipe**, selecionando `portaria`. Não é criada uma senha fixa para esse perfil.

## Carteirinha e portaria

Cada titular e dependente recebe um QR assinado pelo servidor, válido por 90 segundos. Atualize a carteirinha antes de apresentar o código. A renovação invalida os códigos anteriores do titular e seus dependentes. Suspender o titular bloqueia a validação, mesmo que o código ainda não tenha expirado.

O formulário de portaria aceita leitores USB/Bluetooth que funcionam como teclado. Também é possível copiar o conteúdo em **Mostrar código para leitor manual**. O servidor verifica validade, clube, titular, dependente, revogação e inadimplência. Toda tentativa fica registrada, inclusive códigos inválidos. Não se trata de autorização de acesso offline nem de controle de saída/presença.

## Espaços, eventos e financeiro

Cadastre espaços com tipo, capacidade, taxa, antecedência e prazo de cancelamento. O salão antigo é preservado como primeiro espaço de cada clube, com taxa zero e cancelamento antes do início. As reservas antigas são vinculadas a ele.

Dois espaços diferentes podem ser ocupados no mesmo horário. No mesmo espaço, uma reserva aprovada impede outra reserva ou evento sobreposto. Eventos publicados com espaço definido também bloqueiam reservas no período. O evento admite um espaço nesta versão; um evento externo pode ficar sem espaço associado.

A aprovação de reserva com taxa cria uma cobrança. A inscrição em evento considera o número de pessoas e gera a taxa multiplicada pelo grupo. A transação de escrita serializa a verificação e a ocupação das vagas no SQLite. Cancelar o evento ou uma inscrição cancela as cobranças ainda em aberto. Valores já recebidos são preservados; reembolsos precisam ser tratados pela tesouraria.

As regras de inadimplência são configuradas pelo superadministrador. É possível apenas avisar na portaria ou bloquear portaria, reservas e inscrições após a tolerância. A política considera parcelas/taxas e mensalidades avulsas; as avulsas usam o dia de vencimento configurado no clube.

## Contratos

1. A presidência cria a proposta para um associado, com valor mensal, primeiro vencimento e termos.
2. O associado autenticado consulta os termos e registra o aceite, inclusive se ainda está aguardando aprovação cadastral. São registrados data, hora e IP.
3. A presidência aprova ou recusa. A aprovação ativa o cadastro e cria as parcelas de 12 competências, calculando corretamente meses curtos. Mensalidades avulsas já emitidas na mesma competência são aproveitadas, sem uma segunda cobrança.
4. O contrato tem versão para impressão e pode ser salvo em PDF pela opção Imprimir do navegador.
5. Encerrar cancela parcelas futuras em aberto. Parcelas vencidas e pagamentos realizados são preservados. Para renovar, encerre o contrato anterior e emita nova proposta com novo aceite.

O aceite acontece na área autenticada. A proposta gera um aviso, que pode seguir pelos canais externos autorizados e configurados. A renovação automática está disponível com escolha explícita do associado e é aplicada pelas rotinas; detalhes em [Comunicação e renovação](COMUNICACAO_RENOVACAO.md). A geração de anexos DOCX/PDF no servidor ainda não está implementada.

## Asaas: integração opcional

As parcelas e taxas podem ser emitidas por Pix ou boleto no Asaas. Mensalidades avulsas legadas continuam com baixa manual. Por padrão não há chave e nenhuma chamada ao provedor é feita. Os testes usam respostas simuladas, sem movimentação financeira real.

Configure no ambiente do processo que executa o servidor. O sufixo é o ID do clube, visto no painel de gestão:

```powershell
$env:ASAAS_ENV = "sandbox"
$env:ASAAS_API_KEY_1 = "CHAVE_DA_CONTA_SANDBOX_DO_CLUBE_1"
$env:ASAAS_WEBHOOK_TOKEN_1 = "TOKEN_EXCLUSIVO_DO_WEBHOOK"
.\iniciar.cmd
```

Cada clube usa suas próprias variáveis `ASAAS_API_KEY_<ID>` e `ASAAS_WEBHOOK_TOKEN_<ID>`. `ASAAS_ENV=production` seleciona a API de produção para os clubes configurados; qualquer outro valor usa o Sandbox. Não coloque credenciais no Git.

Na conta do Asaas, cadastre os pagadores. Na aplicação, a tesouraria vincula o associado ao identificador `cus_...` da mesma conta em **Cobranças → Configurar vínculo dos pagadores**. Depois, o associado ou tesoureiro escolhe Pix/boleto e emite a cobrança. A tela disponibiliza a fatura hospedada pelo provedor; não é criado um QR Pix fictício.

Cadastre no Asaas o webhook `https://SEU-SERVIDOR/webhooks/asaas/ID-DO-CLUBE`, com o token correspondente e os eventos `PAYMENT_RECEIVED` e `PAYMENT_DELETED`. O servidor valida o cabeçalho `asaas-access-token`, clube, identificação e valor da cobrança. Eventos repetidos não repetem a baixa. `PAYMENT_CONFIRMED` não dá baixa: o sistema aguarda o recebimento.

Uma emissão que sofre timeout fica pendente de conciliação. A aplicação consulta `externalReference` e evita reenviar a criação às cegas. Use **Conciliar com o Asaas** para localizar cobranças e atualizar recebimentos. Se uma criação inconclusiva não for encontrada, a aplicação mantém o bloqueio de reemissão até a análise da tesouraria.

Cancelamentos externos são tentados durante a operação. Falhas ficam na fila e são mostradas à tesouraria. A conciliação reprocessa essa fila; enquanto o provedor não confirmar, a fatura externa pode continuar pagável. Pagamento recebido após cancelamento é preservado e gera um aviso para atendimento. Estornos, disputas e reversões não são automatizados. Não dê baixa manual em uma cobrança já vinculada ao provedor: aguarde o webhook ou concilie.

Referências oficiais utilizadas: [criar cobrança](https://docs.asaas.com/reference/criar-nova-cobranca), [webhooks](https://docs.asaas.com/docs/sobre-os-webhooks), [excluir cobrança](https://docs.asaas.com/reference/excluir-cobranca).

## Avisos e rotinas

A central recebe avisos de cadastro, contrato, resposta da presidência, inscrição, cancelamento e recebimento. A preferência de divulgações controla os comunicados promocionais; avisos operacionais continuam na central. E-mail e WhatsApp têm escolhas separadas, inicialmente desativadas, e fila de processamento. Veja [configuração e relatório de comunicação](COMUNICACAO_RENOVACAO.md). Push não está implementado.

Execute as rotinas com o ambiente virtual ativo:

```powershell
.\.venv\Scripts\python.exe manage.py jobs
```

Essa execução primeiro renova contratos vencidos autorizados, depois gera mensalidades avulsas do mês para associados ativos sem parcela contratual naquela competência e publica lembretes de cobranças que vencem em três dias. Repetir não duplica contratos, cobranças ou lembretes. O comando não envia mensagens externas. O comando pode ser executado por um agendador do servidor; nenhum agendamento é criado automaticamente.

Para processar separadamente a fila de e-mail/WhatsApp do clube 1:

```powershell
.\.venv\Scripts\python.exe manage.py deliveries --club 1 --limit 50
```

Com provedores configurados e canais autorizados, esse comando pode enviar mensagens reais. No modo Arquivo, o e-mail apenas grava `.eml` na instalação local.

## Banco e backup

A inicialização aplica migrações versionadas. A primeira expansão faz uma cópia em `instance/backup-antes-modulos-v1.sqlite`, preserva os IDs e valida as chaves estrangeiras. Não apague o banco para atualizar.

Para gerar uma nova cópia consistente, inclusive com o servidor aberto:

```powershell
.\.venv\Scripts\python.exe manage.py backup
```

O resultado fica em `instance/backups/`, com data e hora. O comando verifica a integridade e recusa sobrescrever arquivos existentes. A restauração deve ser feita com o servidor parado: guarde o banco atual e copie o backup escolhido como `instance/clubes.sqlite`. Preserve também `session.key` ao mover a instalação; mudar essa chave invalida sessões e códigos emitidos. Os testes verificam integridade e recuperação dos registros a partir de uma cópia.

## Validação

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
dotnet build mobile/Clubes.App/Clubes.App.csproj --no-restore
```

Os testes cobrem os fluxos anteriores e os novos módulos: migração, isolamento, permissões, expiração/revogação do QR, agenda, vagas, contratos, parcelas, avisos, gateway, timeout, webhooks e backup. A compilação Android usa o CoreCLR experimental já configurado no projeto. A validação do gateway com uma conta real e a execução no aparelho precisam ser feitas no ambiente de implantação.

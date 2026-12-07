# Guia do app do sócio

Inicie o servidor com `iniciar.cmd` e abra `iniciar-app.cmd` no Windows. No mesmo computador, use `http://127.0.0.1:8000`. As contas fictícias estão no README; a senha inicial fica somente em `instance/acesso-demo.txt`.

## Caminhos na tela inicial

| Acesso | O que fazer |
| --- | --- |
| Meu cadastro e contato do clube | Atualizar os dados pessoais e consultar os contatos do clube. A mudança do e-mail exige a senha atual. CPF, categoria e aprovação são administrados pela equipe. |
| Meus dependentes | Cadastrar, editar e desvincular dependentes. O desligamento bloqueia novos acessos sem apagar o histórico da portaria. |
| Reservas e agenda | Escolher um espaço, consultar a ocupação por dia, conferir regras e enviar um pedido. Acompanhar e cancelar pedidos dentro do prazo permitido. |
| Eventos e inscrições | Pesquisar eventos, conferir público, vagas, descrição, taxa e prazo de cancelamento; inscrever participantes e acompanhar as inscrições. |
| Meu financeiro | Consultar mensalidades, parcelas e taxas juntas; filtrar por situação, pesquisar e consultar comprovantes textuais dos pagamentos registrados. |
| Minha carteirinha | Exibir e copiar o código de acesso do titular ou dependente. O código exige conexão e vale 90 segundos. |
| Meus contratos | Consultar propostas, registrar aceite e escolher a autorização de renovação automática. |
| Avisos | Ler comunicados, marcar leitura e escolher canais de comunicação. |
| Atendimento à presidência | Enviar solicitações e acompanhar respostas. |
| Minha conta e aparência | Alterar senha e escolher tema claro, escuro ou do sistema. |

O resumo inicial reúne valores em aberto e vencidos, reservas futuras, dependentes ativos, propostas e avisos não lidos. Ao voltar das telas, os dados são consultados novamente. Use **Atualizar** para refletir decisões feitas no site durante a apresentação.

A agenda mostra ocupação de reservas aprovadas e eventos; pedidos pendentes ainda não bloqueiam o espaço. O servidor confere disponibilidade e regras novamente ao receber e aprovar a solicitação.

## Atualização e validação

A migração 5 acrescenta a situação ativa dos dependentes, preservando os registros anteriores. A inicialização cria `instance/backup-antes-area-socio-v5.sqlite` antes dessa alteração. Não apague o banco para atualizar.

A etapa foi validada com 44 testes automatizados, compilação Windows e Android e conferência das telas no Windows em modo escuro. O Android compilou com o aviso do CoreCLR experimental; esta etapa não incluiu execução no aparelho.

Pagamentos reais por Asaas e envios externos por SMTP/WhatsApp dependem das credenciais e configurações da instalação. Os comprovantes textuais refletem o pagamento registrado no sistema. Para apresentar o fluxo app e site, siga [Roteiro de apresentação](ROTEIRO_APRESENTACAO.md).

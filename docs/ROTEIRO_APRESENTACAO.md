# Roteiro de apresentação ao professor

## Preparação

- O servidor precisa estar rodando em `http://127.0.0.1:8000`. Abra `iniciar.cmd` caso ele esteja parado e mantenha o processo aberto.
- Abra o app Windows por `iniciar-app.cmd`. O endereço do servidor no app deve ser `http://127.0.0.1:8000`.
- Use o **Clube das Cataratas (CDC)** durante todo o roteiro principal, para manter os registros no mesmo clube.
- A senha inicial das contas fictícias está em `instance/acesso-demo.txt`. Não a coloque no repositório nem a use para dados reais.
- Use datas futuras e diferentes entre reservas e eventos. Confira antes se a agenda está livre.
- No app, role a janela para encontrar os botões que ficam abaixo da área visível. Use **Atualizar** depois de uma decisão feita no site. Nas telas dos módulos, use o **Atualizar** da própria tela.
- As abas comuns do mesmo navegador compartilham a conta. Para trocar entre presidente, tesoureiro e administrador, saia e entre novamente. O login do app é independente do navegador.

| Onde | Conta | Papel |
| --- | --- | --- |
| App | `socio@cdc.test` | Associado fundador, Alex Demo |
| Site | `presidente@cdc.test` | Aprova pedidos e administra o CDC |
| Site | `tesoureiro@cdc.test` | Financeiro do CDC |
| Site, opcional | `admin@clubes.test` | Administração de todos os clubes |

## Abertura — 1 minuto

No site, mostre a página inicial, os filtros por Foz do Iguaçu e Guaíra e os contatos de um clube. Volte ao Clube das Cataratas.

Fala sugerida: “O sistema atende vários clubes. A equipe administra pelo site, e o associado usa um aplicativo .NET MAUI. As duas interfaces consultam o mesmo servidor Flask e o mesmo banco SQLite.”

## Roteiro principal — aproximadamente 12 a 15 minutos

### 1. Perfil do associado — app

Entre com `socio@cdc.test`. Mostre o nome Alex Demo, a categoria Fundador, o direito a voto e o resumo do financeiro em aberto e vencido, das reservas e dos avisos. Abra **Meu cadastro e contato do clube** para mostrar os dados pessoais e os canais do clube. A alteração do e-mail exige a senha atual; CPF, categoria e situação não podem ser alterados pelo titular.

Explique: “O associado vê apenas os próprios dados. Os módulos administrativos ficam no site e dependem do perfil da equipe.”

### 2. Reserva com aprovação — app → site → app

1. No app, abra **Reservas e agenda**.
2. Escolha o espaço e consulte **Consultar agenda dos espaços**. Use a finalidade “Confraternização da turma” e uma data futura, por exemplo das 14h às 16h.
3. Envie o pedido e mostre a situação pendente.
4. No site, entre como presidente e abra **Meu painel → Salão social**.
5. Localize o pedido e clique em **Aprovar**.
6. No app, toque em **Atualizar** e mostre a situação aprovada.
7. Se houver tempo, consulte a agenda no site e explique que pedidos sobrepostos no mesmo espaço são bloqueados.

Fala sugerida: “O pedido nasce no aplicativo, a decisão é tomada no site e o resultado aparece no app. São os mesmos registros, com permissões diferentes.”

A tela **Reservas e agenda** permite escolher qualquer espaço disponível do clube. A consulta mostra regras, taxa, capacidade e horários ocupados, sem expor nomes ou finalidades das reservas de outros associados.

### 3. Atendimento — app → site → app

1. No app, volte ao início e abra **Atendimento à presidência**.
2. Envie uma solicitação: “Quais são as regras para utilizar o salão?”.
3. No site, como presidente, abra **Mensagens** e responda: “A utilização depende da aprovação da reserva e do cumprimento das regras do clube.”.
4. Atualize a tela do app e leia a resposta.

Explique que a resposta fica associada à solicitação e disponível ao titular.

### 4. Financeiro — site → app

1. No site, saia da presidência e entre como `tesoureiro@cdc.test`.
2. Abra **Mensalidades** e mostre a cobrança avulsa do Alex Demo.
3. Se necessário, use **Gerar mensalidades do mês**. Gerar novamente não duplica a mesma competência.
4. No app, abra **Meu financeiro** e mostre a cobrança em aberto.
5. No site, clique em **Registrar pagamento** nessa cobrança.
6. Atualize o app e mostre a situação paga e a data da baixa. Use os filtros e abra o comprovante textual do pagamento. O financeiro também reúne parcelas contratuais e taxas, sem incluir cobranças canceladas nos totais.

Explique: “Este recebimento é uma demonstração de baixa manual. A integração Asaas está implementada para parcelas e taxas, mas depende de conta e credenciais reais.”

Se a cobrança já estiver paga por uma apresentação anterior, escolha uma competência ainda não lançada para o associado e repita o fluxo. Use valores e dados fictícios.

### 5. Carteirinha, dependentes e portaria — app → site

1. No app, se quiser demonstrar dependentes, abra **Meus dependentes** e cadastre um dependente fictício. Mostre **Editar ou desvincular**: o desligamento invalida o acesso futuro e mantém o histórico da portaria.
2. Abra **Minha carteirinha**.
3. Mostre o QR do titular e, se cadastrado, o do dependente.
4. No site, volte a entrar como presidente e abra **Abrir módulos do clube → Portaria**.
5. Atualize a carteirinha no app, copie o código de acesso e cole no formulário da portaria dentro dos 90 segundos de validade.
6. Mostre a liberação e o registro da leitura.

Explique: “O servidor valida o clube, o cadastro, o dependente, a validade do código e as regras financeiras. Renovar o QR invalida códigos antigos.”

Use o código textual para demonstrar, pois leitura por câmera ainda não está implementada. Se expirar enquanto você explica, atualize e copie novamente. Uma leitura expirada pode ser mostrada como exemplo de bloqueio correto.

### 6. Contrato de adesão — site → app → site → app

1. No site, como presidente, abra **Abrir módulos do clube → Contratos → Criar proposta de adesão**.
2. Escolha Alex Demo. Use valor de demonstração, termos claros e primeiro vencimento no mês seguinte, para evitar a competência da mensalidade avulsa já existente.
3. Disponibilize a proposta.
4. No app, abra **Meus contratos** e atualize.
5. Leia os termos, mostre a escolha opcional de renovação automática e registre o aceite.
6. No site, atualize os contratos e clique em **Aprovar e gerar parcelas**.
7. No app, atualize **Contratos** e abra **Meu financeiro**, na tela inicial, para mostrar as parcelas.
8. No site, abra a versão para impressão do contrato, se houver tempo.

Explique: “O aceite do associado vem antes da aprovação da presidência. A aprovação gera as competências contratuais e preserva cobranças já emitidas. A renovação automática exige autorização explícita e é aplicada pela rotina de manutenção.”

Se já houver contrato em proposta, aceito ou aprovado, continue o fluxo existente. Não encerre contratos apenas para repetir a demonstração. Para uma apresentação totalmente nova, use um novo associado fictício.

## Complementos, se houver mais tempo

### Eventos e inscrições — 2 minutos

- No site, como presidente: **Meu painel → Eventos**. Publique “Encontro de associados”, com data futura, início e término, 10 vagas e taxa zero. Escolha um horário que não conflite com a reserva anterior.
- No app: **Eventos e inscrições**. Inscreva duas pessoas.
- No site: **Abrir módulos do clube → Eventos e inscrições**. Atualize e mostre 2 de 10 vagas ocupadas.
- Explique que taxas de inscrição geram cobranças e que o cancelamento respeita o prazo configurado.

### Avisos e preferências — 1 minuto

- Como presidente, abra **Abrir módulos do clube → Avisos** e publique “Bem-vindos ao encontro”.
- No app, abra **Avisos** dentro dos módulos e atualize. Mostre a mensagem e **Marcar como lido**.
- Mostre as preferências de divulgações, e-mail e WhatsApp.
- No site, abra o relatório de comunicação e explique os motivos de não envio. Os canais externos começam desativados pelo associado. No modo Arquivo, e-mail gera apenas `.eml`.
- Não configure provedores nem processe mensagens reais durante a apresentação. A central do sistema já demonstra o fluxo completo de publicação e leitura.

### Vários clubes e permissões — 1 minuto

- No site, entre como `admin@clubes.test`.
- Em **Meu painel**, alterne entre CDC e outro clube.
- Mostre que os registros do CDC não aparecem no outro clube.
- Em **Gestão do clube**, mostre o cadastro da equipe e o perfil Portaria. A portaria tem acesso à validação, sem acesso ao financeiro.

### Novo cadastro, se o professor pedir

- Saia do app e toque em **Solicitar associação**. Use dados fictícios, e-mail ainda não usado e uma senha de pelo menos oito caracteres.
- Escolha o Clube das Cataratas e envie o cadastro.
- Entre com a nova conta no app para mostrar **Aguardando aprovação**.
- No site, como presidente: **Sócios → Analisar cadastro**. Aprove o candidato e escolha a categoria.
- No app, atualize para mostrar a liberação. Mantenha a nova conta durante os próximos fluxos, para não confundir os registros com os do Alex Demo.

## Encerramento e perguntas comuns

Fala sugerida: “O foco do projeto é integrar o atendimento do associado à gestão do clube, com separação de perfis, isolamento entre clubes e persistência dos registros.”

| Pergunta | Resposta curta |
| --- | --- |
| Onde ficam os dados? | No banco SQLite do servidor local, em `instance/clubes.sqlite`. Fechar e abrir preserva os registros. |
| O app é uma página web? | É um app .NET MAUI com telas nativas, que consulta a API Flask. |
| O site e o app têm bancos separados? | Não. Ambos usam os dados do mesmo servidor. |
| Já funciona sem internet? | O servidor pode rodar na rede local, mas app e portaria precisam alcançá-lo. A geração offline do QR não está pronta. |
| O pagamento foi real? | A demonstração usa baixa manual. Asaas depende da configuração da conta e validação no ambiente real. |
| O WhatsApp foi enviado? | Só há envio externo com provedor configurado, autorização do associado e processamento da fila. “Aceito pelo provedor” não confirma leitura. |
| A renovação acontece sozinha agora? | A lógica está pronta; sua execução depende da rotina `manage.py jobs` ou de um agendador da instalação. Nenhum agendamento foi criado automaticamente. |
| Como foi validado? | Há 44 testes automatizados e compilação para Windows e Android. Integrações externas foram testadas com respostas simuladas. |

Se tiver apenas cinco minutos, apresente: abertura, reserva, resposta da presidência e baixa de mensalidade. Esses fluxos mostram claramente a integração entre app e site.

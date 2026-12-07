import sqlite3
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from app import create_app
from database import db
from features import signer
from payments import GatewayError
import test_fluxos


class ModulosDoClube(unittest.TestCase):
    setUp = test_fluxos.FluxosDoClube.setUp
    post = test_fluxos.FluxosDoClube.post
    login = test_fluxos.FluxosDoClube.login
    scalar = test_fluxos.FluxosDoClube.scalar

    def action(self, action, cid=1, **data):
        return self.post(f'/gestao?clube={cid}', action=action, **data)

    def member_id(self):
        return self.scalar("SELECT id FROM users WHERE email='socio@cdc.test'")

    def future(self, days=40):
        return (date.today()+timedelta(days=days)).isoformat()

    def api(self):
        client=self.app.test_client()
        token=client.get('/api/inicio').json['csrf']
        login=client.post('/api/entrar',json=dict(email='socio@cdc.test',password=self.password),headers={'X-CSRF-Token':token})
        return client,{'X-CSRF-Token':login.json['csrf']}

    def test_todas_as_telas_e_permissoes(self):
        for email in ('admin@clubes.test','presidente@cdc.test','tesoureiro@cdc.test','socio@cdc.test'):
            self.login(email)
            for module in ('carteirinha','espacos','inscricoes','contratos','financeiro','avisos','portaria','diretoria','historico','regras'):
                response=self.client.get('/gestao?modulo='+module)
                self.assertEqual(response.status_code,200,(email,module))
        self.login('socio@cdc.test')
        self.assertEqual(self.action('comunicado',title='X',body='Y').status_code,403)
        self.login('tesoureiro@cdc.test')
        self.assertEqual(self.action('portaria',code='falso').status_code,403)
        self.login('presidente@csq.test')
        self.assertNotIn('Alex Demo',self.client.get('/gestao?clube=1&modulo=contratos').get_data(as_text=True))

    def test_qr_revogacao_status_expiracao_e_portaria(self):
        member,headers=self.api()
        card=member.get('/api/recursos').json['cards'][0]
        self.login('presidente@cdc.test')
        response=self.action('portaria',code=card['code'])
        self.assertIn('Acesso liberado',response.get_data(as_text=True))
        self.assertEqual(self.scalar('SELECT allowed FROM gate_logs ORDER BY id DESC LIMIT 1'),1)
        member.post('/api/recursos/renovar-qr',json={},headers=headers)
        self.action('portaria',code=card['code'])
        self.assertEqual(self.scalar('SELECT allowed FROM gate_logs ORDER BY id DESC LIMIT 1'),0)
        fresh=member.get('/api/recursos').json['cards'][0]['code']
        self.login('presidente@csq.test')
        self.action('portaria',cid=3,code=fresh)
        self.assertEqual(self.scalar('SELECT allowed FROM gate_logs ORDER BY id DESC LIMIT 1'),0)
        self.login('presidente@cdc.test')
        with patch('itsdangerous.timed.TimestampSigner.get_timestamp',return_value=1):
            with self.app.app_context():
                expired=signer().dumps(dict(member=self.member_id(),club=1,dependent=0,version=2))
        self.action('portaria',code=expired)
        self.assertEqual(self.scalar('SELECT allowed FROM gate_logs ORDER BY id DESC LIMIT 1'),0)
        self.post('/painel/1/socio',id=str(self.member_id()),category='Fundador',status='suspenso')
        self.action('portaria',code=fresh)
        self.assertEqual(self.scalar('SELECT allowed FROM gate_logs ORDER BY id DESC LIMIT 1'),0)
        self.assertEqual(member.get('/api/recursos').json['cards'],[])

    def test_espacos_independentes_taxa_e_cancelamento(self):
        self.login('presidente@cdc.test')
        self.action('espaco',name='Quiosque',kind='Quiosque',capacity='10',fee='25,50',cancel_hours='24',min_hours='0',max_days='365')
        sid=self.scalar("SELECT id FROM spaces WHERE name='Quiosque'")
        first=self.scalar('SELECT min(id) FROM spaces WHERE club=1')
        self.login('socio@cdc.test')
        day=self.future()
        for space in (sid,first):
            self.post('/painel/1/reserva',space=str(space),purpose='Festa',starts=day+'T12:00',ends=day+'T18:00')
        self.login('presidente@cdc.test')
        self.post('/painel/1/decidir',id='1',status='Aprovada')
        self.post('/painel/1/decidir',id='2',status='Aprovada')
        self.assertEqual(self.scalar("SELECT count(*) FROM bookings WHERE status='Aprovada'"),2)
        self.assertEqual(self.scalar('SELECT amount FROM charges WHERE booking=1'),2550)
        self.login('socio@cdc.test')
        self.post('/painel/1/cancelar',id='1')
        self.assertEqual(self.scalar('SELECT status FROM charges WHERE booking=1'),'Cancelada')
        other=self.scalar('SELECT min(id) FROM spaces WHERE club=3')
        self.assertEqual(self.post('/painel/1/reserva',space=str(other),purpose='Outro',starts=day+'T12:00',ends=day+'T18:00').status_code,404)

    def test_evento_ocupa_agenda_e_vagas_sao_limitadas(self):
        self.login('presidente@cdc.test')
        sid=self.scalar('SELECT min(id) FROM spaces WHERE club=1')
        day=self.future()
        self.post('/painel/1/evento',name='Festival',starts=day+'T12:00',ends=day+'T18:00',space=str(sid),capacity='2',fee='10',cancel_hours='0',audience='Associados',target='Sócios')
        eid=self.scalar("SELECT id FROM events WHERE name='Festival'")
        self.login('socio@cdc.test')
        response=self.post('/painel/1/reserva',space=str(sid),purpose='Conflito',starts=day+'T13:00',ends=day+'T14:00')
        self.assertIn('evento ocupando',response.get_data(as_text=True))
        self.assertIn('Não há vagas',self.action('inscrever',id=str(eid),people='3').get_data(as_text=True))
        self.action('inscrever',id=str(eid),people='2')
        self.assertEqual(self.scalar('SELECT sum(people) FROM event_signups'),2)
        self.assertEqual(self.scalar('SELECT amount FROM charges WHERE registration IS NOT NULL'),2000)
        self.assertIn('já tem uma inscrição',self.action('inscrever',id=str(eid),people='1').get_data(as_text=True))
        self.login('presidente@cdc.test')
        self.action('cancelar-evento',id=str(eid))
        self.assertEqual(self.scalar('SELECT status FROM charges WHERE registration IS NOT NULL'),'Cancelada')
        self.assertEqual(self.scalar('SELECT status FROM event_signups'),'Cancelada')
        self.assertNotIn('Festival',self.client.get('/clubes/1').get_data(as_text=True))

    def test_contrato_aceite_aprovacao_parcelas_e_encerramento(self):
        self.login('presidente@cdc.test')
        mid=self.member_id()
        self.action('contrato',member=str(mid),amount='75,50',first_due=self.future(),terms='Termos de teste')
        contract=self.scalar('SELECT id FROM contracts')
        self.assertIn('Somente contratos aceitos',self.action('aprovar-contrato',id=str(contract),decision='Aprovado').get_data(as_text=True))
        self.login('socio@cdc.test')
        self.action('aceitar-contrato',id=str(contract),agree='sim')
        self.assertEqual(self.scalar('SELECT status FROM contracts'),'Aceito')
        self.login('presidente@cdc.test')
        self.action('aprovar-contrato',id=str(contract),decision='Aprovado')
        self.assertEqual(self.scalar('SELECT count(*) FROM charges WHERE contract IS NOT NULL'),12)
        self.action('aprovar-contrato',id=str(contract),decision='Aprovado')
        self.assertEqual(self.scalar('SELECT count(*) FROM charges'),12)
        self.assertEqual(self.client.get(f'/contratos/{contract}').status_code,200)
        self.login('presidente@csq.test')
        self.assertEqual(self.client.get(f'/contratos/{contract}').status_code,403)
        self.login('tesoureiro@cdc.test')
        self.post('/painel/1/gerar',period=self.future()[:7])
        self.assertEqual(self.scalar("SELECT count(*) FROM dues WHERE period='"+self.future()[:7]+"'"),0)
        charge=self.scalar('SELECT min(id) FROM charges')
        self.action('baixa',id=str(charge))
        self.assertEqual(self.scalar(f'SELECT status FROM charges WHERE id={charge}'),'Paga')
        self.login('presidente@cdc.test')
        self.action('encerrar-contrato',id=str(contract))
        self.assertEqual(self.scalar("SELECT count(*) FROM charges WHERE status='Cancelada'"),11)
        self.assertEqual(self.scalar(f'SELECT status FROM charges WHERE id={charge}'),'Paga')

    def test_avisos_preferencias_leitura_e_isolamento(self):
        member,headers=self.api()
        self.assertEqual(member.post('/api/recursos/preferencias',json={'promotions':'0'}).status_code,400)
        member.post('/api/recursos/preferencias',json={'promotions':'0'},headers=headers)
        self.login('presidente@cdc.test')
        self.action('comunicado',title='Promoção',body='Mensagem opcional')
        self.assertEqual(self.scalar('SELECT count(*) FROM notices'),0)
        self.post('/painel/1/socio',id=str(self.member_id()),category='Fundador',status='ativo')
        notices=member.get('/api/recursos').json['notices']
        self.assertEqual(len(notices),1)
        self.assertIsNone(notices[0]['read_at'])
        member.post('/api/recursos/lido',json={'id':str(notices[0]['id'])},headers=headers)
        self.assertIsNotNone(member.get('/api/recursos').json['notices'][0]['read_at'])
        self.assertEqual(member.post('/api/recursos/baixa',json={'id':'1'},headers=headers).status_code,403)
        self.assertEqual(member.post('/api/recursos/lido',json={'id':'999'},headers=headers).status_code,404)

    def test_inadimplencia_bloqueia_reserva_e_portaria(self):
        mid=self.member_id()
        with self.app.app_context(),db():
            db().execute("INSERT INTO charges(club,member,description,amount,due) VALUES(1,?,'Antiga',1000,'2000-01-01')",(mid,))
        self.login('admin@clubes.test')
        self.action('regras',due_day='10',tolerance='0',block_debt='1')
        self.login('socio@cdc.test')
        day=self.future()
        self.assertIn('cobranças vencidas',self.post('/painel/1/reserva',purpose='Teste',starts=day+'T12:00',ends=day+'T18:00').get_data(as_text=True))
        member,_=self.api()
        card=member.get('/api/recursos').json['cards'][0]
        self.login('presidente@cdc.test')
        self.action('portaria',code=card['code'])
        self.assertEqual(self.scalar('SELECT allowed FROM gate_logs ORDER BY id DESC LIMIT 1'),0)

    def test_portaria_nao_acessa_financeiro_e_mandatos_nao_sobrepoem(self):
        self.login('admin@clubes.test')
        self.post('/painel/1/equipe',name='Porteiro',email='porteiro@cdc.test',password=self.password,role='portaria')
        self.login('porteiro@cdc.test')
        self.assertIn('Validação de acesso',self.client.get('/painel',follow_redirects=True).get_data(as_text=True))
        self.assertEqual(self.post('/painel/1/gerar',period='2040-01').status_code,403)
        self.action('portaria',code='invalido')
        self.assertEqual(self.scalar('SELECT count(*) FROM gate_logs'),1)
        self.login('presidente@cdc.test')
        self.action('mandato',name='Presidente',position='Presidente',starts='2030-01-01',ends='2032-01-01')
        self.assertIn('Já há um mandato',self.action('mandato',name='Outro',position='Presidente',starts='2031-01-01',ends='2033-01-01').get_data(as_text=True))
        self.assertEqual(self.scalar('SELECT count(*) FROM mandates'),1)

    def test_migracao_preserva_banco_antigo_e_reinicializacao(self):
        # Recria a definição antiga, mantendo as referências dos registros existentes.
        folder=Path(self.app.instance_path)
        with self.app.app_context():
            con=db()
            con.execute('PRAGMA foreign_keys=OFF')
            definition=con.execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()[0]
            definition=definition.replace('CREATE TABLE users','CREATE TABLE users_old').replace(",'portaria'",'')
            con.execute(definition)
            con.execute('INSERT INTO users_old SELECT * FROM users')
            con.execute('DROP TABLE users')
            con.execute('ALTER TABLE users_old RENAME TO users')
            con.execute('PRAGMA user_version=0')
            con.commit()
        rebuilt=create_app(str(folder))
        with rebuilt.app_context():
            self.assertIsNone(db().execute('PRAGMA foreign_key_check').fetchone())
            self.assertEqual(db().execute("SELECT count(*) FROM users WHERE email='socio@cdc.test'").fetchone()[0],1)
            self.assertIn("'portaria'",db().execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()[0])
            self.assertEqual(db().execute('SELECT count(*) FROM spaces').fetchone()[0],4)
        self.assertTrue((folder/'backup-antes-modulos-v1.sqlite').exists())
        create_app(str(folder))

    def gateway_charge(self):
        with self.app.app_context(),db():
            mid=self.member_id()
            did=db().execute("INSERT INTO charges(club,member,description,amount,due) VALUES(1,?,'Taxa teste',2550,?)",(mid,self.future())).lastrowid
            db().execute("INSERT INTO gateway_customers(member,provider_id) VALUES(?,'cus_teste')",(mid,))
        return did

    def test_gateway_emissao_sem_duplicar_e_webhook_autenticado(self):
        did=self.gateway_charge()
        member,headers=self.api()
        response=dict(id='pay_teste',invoiceUrl='https://sandbox.asaas.com/i/teste')
        with patch.dict('os.environ',{'ASAAS_API_KEY_1':'teste','ASAAS_WEBHOOK_TOKEN_1':'segredo-teste'}):
            with patch('payments.gateway_request',side_effect=[{'data':[]},response]) as remote:
                result=member.post('/api/recursos/emitir-pagamento',json={'id':str(did),'method':'PIX'},headers=headers)
                self.assertEqual(result.status_code,200)
                self.assertEqual(remote.call_count,2)
            with patch('payments.gateway_request') as remote:
                member.post('/api/recursos/emitir-pagamento',json={'id':str(did),'method':'PIX'},headers=headers)
                remote.assert_not_called()
            payload=dict(id='evt_teste',event='PAYMENT_RECEIVED',payment=dict(id='pay_teste',value=25.5))
            self.assertEqual(self.client.post('/webhooks/asaas/1',json=payload).status_code,401)
            self.assertEqual(self.client.post('/webhooks/asaas/1',json=payload,headers={'asaas-access-token':'segredo-teste'}).status_code,200)
            self.client.post('/webhooks/asaas/1',json=payload,headers={'asaas-access-token':'segredo-teste'})
            self.assertEqual(self.scalar('SELECT count(*) FROM gateway_events'),1)
            self.assertEqual(self.scalar('SELECT count(*) FROM notices'),1)
            self.assertEqual(self.scalar(f'SELECT status FROM charges WHERE id={did}'),'Paga')
            payload['id']='evt_errado'
            payload['payment']['value']=10
            self.assertEqual(self.client.post('/webhooks/asaas/1',json=payload,headers={'asaas-access-token':'segredo-teste'}).status_code,400)
            self.assertEqual(self.scalar('SELECT count(*) FROM gateway_events'),1)

    def test_gateway_timeout_nao_repete_criacao(self):
        did=self.gateway_charge()
        member,headers=self.api()
        with patch.dict('os.environ',{'ASAAS_API_KEY_1':'teste'}):
            with patch('payments.gateway_request',side_effect=[{'data':[]},GatewayError('Sem confirmação',True)]):
                self.assertEqual(member.post('/api/recursos/emitir-pagamento',json={'id':str(did),'method':'BOLETO'},headers=headers).status_code,200)
            self.assertEqual(self.scalar('SELECT state FROM gateway_payments'),'unknown')
            with patch('payments.gateway_request',return_value={'data':[]}) as remote:
                result=member.post('/api/recursos/emitir-pagamento',json={'id':str(did),'method':'BOLETO'},headers=headers)
                self.assertIn('Nenhuma nova cobrança',result.json['message'])
                self.assertEqual(remote.call_count,1)
                self.assertEqual(remote.call_args.args[1],'GET')

    def test_gateway_cancelamento_falha_fica_pendente_e_reprocessa(self):
        did=self.gateway_charge()
        with self.app.app_context(),db():
            db().execute("INSERT INTO gateway_payments(charge,club,provider_id,state,method,updated) VALUES(?,1,'pay_cancelar','issued','PIX','2026-01-01')",(did,))
        self.login('tesoureiro@cdc.test')
        self.assertIn('vinculada ao provedor',self.action('baixa',id=str(did)).get_data(as_text=True))
        with patch.dict('os.environ',{'ASAAS_API_KEY_1':'teste'}):
            with patch('payments.gateway_request',side_effect=GatewayError('Indisponível',True)):
                response=self.action('isentar',id=str(did))
                self.assertIn('cancelamentos pendentes',response.get_data(as_text=True))
            self.assertEqual(self.scalar('SELECT count(*) FROM gateway_cancellations'),1)
            with patch('payments.gateway_request',side_effect=[{'status':'PENDING'},{'deleted':True}]):
                self.action('conciliar')
            self.assertEqual(self.scalar('SELECT count(*) FROM gateway_cancellations'),0)
            self.assertEqual(self.scalar('SELECT state FROM gateway_payments'),'cancelled')

    def test_gateway_pagamento_tardio_preservado_e_isolamento(self):
        did=self.gateway_charge()
        with self.app.app_context(),db():
            db().execute("INSERT INTO gateway_payments(charge,club,provider_id,state,method,updated) VALUES(?,1,'pay_tardio','issued','PIX','2026-01-01')",(did,))
            db().execute("UPDATE charges SET status='Cancelada' WHERE id=?",(did,))
        payload=dict(id='evt_tardio',event='PAYMENT_RECEIVED',payment=dict(id='pay_tardio',value=25.5))
        with patch.dict('os.environ',{'ASAAS_WEBHOOK_TOKEN_1':'segredo1','ASAAS_WEBHOOK_TOKEN_3':'segredo3'}):
            self.assertEqual(self.client.post('/webhooks/asaas/3',json=payload,headers={'asaas-access-token':'segredo3'}).status_code,409)
            self.assertEqual(self.client.post('/webhooks/asaas/1',json=payload,headers={'asaas-access-token':'segredo1'}).status_code,200)
        self.assertEqual(self.scalar(f'SELECT status FROM charges WHERE id={did}'),'Paga')
        self.assertIn('após cancelamento',self.scalar('SELECT body FROM notices'))

    def test_rotinas_idempotentes_backup_e_exportacao(self):
        from maintenance import run_jobs,backup_database
        from contextlib import closing
        with self.app.app_context(),db():
            db().execute("INSERT INTO charges(club,member,description,amount,due) VALUES(1,?,'Lembrete',1000,?)",(self.member_id(),(date.today()+timedelta(days=3)).isoformat()))
        with self.app.app_context():
            first=run_jobs()
            second=run_jobs()
            self.assertEqual(first['reminders'],1)
            self.assertEqual(second['reminders'],0)
            self.assertEqual(second['generated'],0)
        destination=Path(self.app.instance_path)/'backup-verificado.sqlite'
        backup_database(self.app.config['DATABASE'],destination)
        with closing(sqlite3.connect(destination)) as backup:
            self.assertEqual(backup.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(backup.execute('SELECT count(*) FROM charges').fetchone()[0],1)
        with self.assertRaises(ValueError):
            backup_database(self.app.config['DATABASE'],destination)
        restored=Path(self.app.instance_path)/'recuperado'
        backup_database(destination,restored/'clubes.sqlite')
        recovered=create_app(str(restored.resolve()))
        with recovered.app_context():
            self.assertEqual(db().execute('SELECT count(*) FROM charges').fetchone()[0],1)
            self.assertIsNone(db().execute('PRAGMA foreign_key_check').fetchone())
        self.login('socio@cdc.test')
        self.assertEqual(self.client.get('/financeiro/exportar').status_code,403)
        self.login('tesoureiro@cdc.test')
        self.assertIn('Lembrete',self.client.get('/financeiro/exportar').get_data(as_text=True))
        self.login('tesoureiro@csq.test')
        self.assertNotIn('Lembrete',self.client.get('/financeiro/exportar?clube=1').get_data(as_text=True))

import io
import json
import smtplib
import ssl
import unittest
from datetime import date,datetime,timedelta
from pathlib import Path
from unittest.mock import MagicMock,patch
from urllib.error import URLError

from communications import (prepare_queue,process_queue,publish_notice,retry_failed)
from contracts_service import add_months,create_installments
from database import db
from maintenance import run_jobs
import test_fluxos


class ComunicacaoERenovacao(unittest.TestCase):
    post=test_fluxos.FluxosDoClube.post
    login=test_fluxos.FluxosDoClube.login
    scalar=test_fluxos.FluxosDoClube.scalar

    def setUp(self):
        test_fluxos.FluxosDoClube.setUp(self)
        # Never let developer-machine provider credentials affect these tests.
        environment=patch.dict('os.environ',{},clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.mid=self.scalar("SELECT id FROM users WHERE email='socio@cdc.test'")
        with self.app.app_context(),db():
            db().execute("UPDATE users SET phone='(45) 3000-0001' WHERE id=?",(self.mid,))
        tls=patch('communications.ssl.create_default_context')
        tls.start()
        self.addCleanup(tls.stop)

    def prefs(self,email=1,whatsapp=0,promotions=1):
        with self.app.app_context(),db():
            db().execute('INSERT INTO preferences(member,promotions,email_enabled,whatsapp_enabled) VALUES(?,?,?,?) ON CONFLICT(member) DO UPDATE SET promotions=excluded.promotions,email_enabled=excluded.email_enabled,whatsapp_enabled=excluded.whatsapp_enabled',(self.mid,promotions,email,whatsapp))

    def notice(self,title='Teste',body='Mensagem de teste',promotional=False):
        with self.app.app_context(),db():
            return publish_notice(1,self.mid,title,body,promotional)

    def process(self,cid=1):
        with self.app.app_context():
            return process_queue(cid)

    def test_canais_exigem_escolha_e_nao_enviam_avisos_anteriores(self):
        self.notice()
        self.assertEqual(self.scalar("SELECT count(*) FROM deliveries WHERE state='skipped'"),2)
        self.login('socio@cdc.test')
        self.post('/gestao',action='preferencias',promotions='1',email_enabled='1',whatsapp_enabled='0')
        self.assertEqual(self.scalar('SELECT email_enabled FROM preferences'),1)
        with patch('communications.send_email') as sender:
            self.process()
            sender.assert_not_called()
        self.notice('Novo aviso')
        self.assertEqual(self.scalar("SELECT count(*) FROM deliveries WHERE state='pending'"),1)

    def test_arquivo_local_idempotente_e_sem_smtp(self):
        self.prefs()
        self.notice(body='Olá, associado. Conteúdo com acentuação.')
        with patch('communications.smtplib.SMTP') as smtp:
            first=self.process()
            second=self.process()
            smtp.assert_not_called()
        self.assertEqual(first['file'],1)
        self.assertEqual(second['file'],0)
        files=list((Path(self.app.instance_path)/'mail-outbox'/'clube-1').glob('*.eml'))
        self.assertEqual(len(files),1)
        from email import policy
        from email.parser import BytesParser
        message=BytesParser(policy=policy.default).parsebytes(files[0].read_bytes())
        self.assertIn('acentuação',message.get_body().get_content())
        self.assertEqual(message['To'],'socio@cdc.test')
        self.assertEqual(self.scalar("SELECT attempts FROM deliveries WHERE channel='email'"),1)

    def test_cancelar_canal_ou_alterar_contato_impede_envio_da_fila(self):
        self.prefs()
        self.notice()
        self.prefs(email=0)
        self.assertEqual(self.process()['skipped'],1)
        self.prefs()
        self.notice('Outro aviso')
        with self.app.app_context(),db():
            db().execute("UPDATE users SET email='outro@example.test' WHERE id=?",(self.mid,))
        with patch('communications.send_email') as sender:
            self.assertEqual(self.process()['skipped'],1)
            sender.assert_not_called()
        self.assertIn('Contato alterado',self.scalar("SELECT reason FROM deliveries WHERE channel='email' ORDER BY id DESC LIMIT 1"))

    def test_smtp_tls_sem_repeticao_e_timeout_inconclusivo(self):
        self.prefs()
        config={'CLUBES_EMAIL_MODE':'smtp','SMTP_HOST_1':'smtp.example.test','SMTP_FROM_1':'clube@example.test','SMTP_USER_1':'usuario','SMTP_PASSWORD_1':'segredo'}
        with patch.dict('os.environ',config):
            self.notice()
            smtp=MagicMock()
            with patch('communications.smtplib.SMTP') as factory:
                factory.return_value.__enter__.return_value=smtp
                self.assertEqual(self.process()['accepted'],1)
                self.process()
                self.assertEqual(smtp.send_message.call_count,1)
                smtp.starttls.assert_called_once()
                smtp.login.assert_called_once_with('usuario','segredo')
            self.notice('Envio sem confirmação')
            with patch('communications.smtplib.SMTP') as factory:
                factory.return_value.__enter__.return_value=smtp
                smtp.send_message.side_effect=smtplib.SMTPServerDisconnected('não expor credenciais')
                self.assertEqual(self.process()['unknown'],1)
            with self.app.app_context(),db():
                self.assertEqual(retry_failed(1),0)
            with patch('communications.smtplib.SMTP') as factory:
                self.process()
                factory.assert_not_called()

    def test_whatsapp_modelo_e_optin_com_resposta_simulada(self):
        self.prefs(email=0,whatsapp=1)
        config={'WHATSAPP_GRAPH_VERSION':'v23.0','WHATSAPP_TOKEN_1':'token-teste','WHATSAPP_PHONE_ID_1':'12345','WHATSAPP_UTILITY_TEMPLATE_1':'aviso_clube'}
        with patch.dict('os.environ',config):
            self.notice()
            response=MagicMock()
            response.__enter__.return_value=io.BytesIO(json.dumps({'messages':[{'id':'wamid.teste'}]}).encode())
            with patch('communications.urlopen',return_value=response) as remote:
                self.assertEqual(self.process()['accepted'],1)
                self.process()
                self.assertEqual(remote.call_count,1)
                request=remote.call_args.args[0]
                payload=json.loads(request.data)
                self.assertEqual(payload['to'],'554530000001')
                self.assertEqual(payload['template']['name'],'aviso_clube')
                self.assertEqual(len(payload['template']['components'][0]['parameters']),3)
            self.notice('Timeout WhatsApp')
            with patch('communications.urlopen',side_effect=URLError('timeout')):
                self.assertEqual(self.process()['unknown'],1)
            with self.app.app_context(),db():
                self.assertEqual(retry_failed(1),0)

    def test_falhas_configuracao_e_cadastro_no_relatorio(self):
        self.prefs(email=0,whatsapp=1)
        self.notice()
        self.assertEqual(self.scalar("SELECT state FROM deliveries WHERE channel='whatsapp'"),'blocked')
        self.login('presidente@cdc.test')
        report=self.client.get('/gestao?modulo=avisos').get_data(as_text=True)
        self.assertIn('Aguardando configuração',report)
        self.login('presidente@csq.test')
        self.assertNotIn('Alex Demo',self.client.get('/gestao?clube=1&modulo=avisos').get_data(as_text=True))
        self.login('socio@cdc.test')
        self.assertEqual(self.post('/gestao',action='processar-entregas').status_code,403)
        self.assertEqual(self.post('/gestao',action='repetir-entregas').status_code,403)
        with self.app.app_context(),db():
            db().execute("UPDATE users SET phone='inválido' WHERE id=?",(self.mid,))
        self.notice('Sem telefone')
        self.assertEqual(self.scalar("SELECT state FROM deliveries WHERE channel='whatsapp' ORDER BY id DESC LIMIT 1"),'skipped')

    def test_processamento_interrompido_nao_repete_e_preparacao_nao_duplica(self):
        self.prefs()
        self.notice()
        with self.app.app_context(),db():
            self.assertEqual(prepare_queue(1),0)
            db().execute("UPDATE deliveries SET state='processing',updated='2000-01-01T00:00:00' WHERE channel='email'")
        with patch('communications.send_email') as sender:
            self.process()
            sender.assert_not_called()
        self.assertEqual(self.scalar("SELECT state FROM deliveries WHERE channel='email'"),'unknown')

    def contract(self,auto=1,ends=None,status='Aprovado',consent=True):
        first=add_months(date.today(),-12)
        ends=ends or date.today().isoformat()
        with self.app.app_context(),db():
            db().execute('DELETE FROM dues WHERE member=?',(self.mid,))
            cid=db().execute('INSERT INTO contracts(club,member,status,amount,first_due,terms,created,accepted,approved,ends,auto_renew,renewal_consent) VALUES(1,?,?,?,?,?,?,?,?,?,?,?)',
                     (self.mid,status,7550,first.isoformat(),'Termos originais','2025-01-01T12:00:00','2025-01-01T12:00:00','2025-01-02T12:00:00',ends,auto,'2025-01-01T12:00:00' if consent else None)).lastrowid
            create_installments(dict(db().execute('SELECT * FROM contracts WHERE id=?',(cid,)).fetchone()))
        return cid

    def test_renovacao_automatica_unica_com_mesmo_valor_e_historico(self):
        old=self.contract()
        with self.app.app_context():
            result=run_jobs()
            repeated=run_jobs()
        self.assertEqual(result['renewed'],1)
        self.assertEqual(repeated['renewed'],0)
        self.assertEqual(result['generated'],0)
        self.assertEqual(self.scalar('SELECT count(*) FROM contracts'),2)
        self.assertEqual(self.scalar(f'SELECT status FROM contracts WHERE id={old}'),'Encerrado')
        self.assertEqual(self.scalar(f'SELECT count(*) FROM charges WHERE contract=(SELECT id FROM contracts WHERE renewed_from={old})'),12)
        self.assertEqual(self.scalar('SELECT amount FROM contracts WHERE renewed_from IS NOT NULL'),7550)
        self.assertEqual(self.scalar('SELECT terms FROM contracts WHERE renewed_from IS NOT NULL'),'Termos originais')
        self.assertEqual(self.scalar("SELECT count(*) FROM audit WHERE action='renovacao-automatica'"),1)
        self.login('socio@cdc.test')
        self.assertIn('Renovação do contrato',self.client.get('/gestao?modulo=contratos').get_data(as_text=True))

    def test_renovacao_exige_consentimento_status_e_respeita_cancelamento(self):
        old=self.contract(auto=1,consent=False)
        with self.app.app_context():
            self.assertEqual(run_jobs()['renewed'],0)
        with self.app.app_context(),db():
            db().execute("UPDATE contracts SET renewal_consent='2025-01-01T12:00:00',auto_renew=0 WHERE id=?",(old,))
        with self.app.app_context():
            self.assertEqual(run_jobs()['renewed'],0)
        with self.app.app_context(),db():
            db().execute('UPDATE contracts SET auto_renew=1 WHERE id=?',(old,))
            db().execute("UPDATE users SET status='suspenso' WHERE id=?",(self.mid,))
        with self.app.app_context():
            self.assertEqual(run_jobs()['renewed'],0)

    def test_associado_altera_renovacao_e_equipe_nao_pode_autorizar(self):
        future=(date.today()+timedelta(days=30)).isoformat()
        old=self.contract(auto=0,ends=future)
        self.login('socio@cdc.test')
        response=self.post('/gestao',action='renovacao',id=str(old),auto_renew='1')
        self.assertIn('Confirme a renovação',response.get_data(as_text=True))
        self.assertEqual(self.scalar('SELECT auto_renew FROM contracts'),0)
        self.post('/gestao',action='renovacao',id=str(old),auto_renew='1',agree='sim')
        self.assertEqual(self.scalar('SELECT auto_renew FROM contracts'),1)
        self.post('/gestao',action='renovacao',id=str(old),auto_renew='0')
        self.assertEqual(self.scalar('SELECT auto_renew FROM contracts'),0)
        self.login('presidente@cdc.test')
        self.assertEqual(self.post('/gestao',action='renovacao',id=str(old),auto_renew='1',agree='sim').status_code,403)

    def test_renovacao_atrasada_nao_gera_vencimentos_retroativos(self):
        self.contract(ends=(date.today()-timedelta(days=100)).isoformat())
        with self.app.app_context():
            self.assertEqual(run_jobs()['renewed'],1)
        self.assertEqual(self.scalar('SELECT first_due FROM contracts WHERE renewed_from IS NOT NULL'),date.today().isoformat())
        self.assertEqual(self.scalar('SELECT min(due) FROM charges WHERE contract IN (SELECT id FROM contracts WHERE renewed_from IS NOT NULL)'),date.today().isoformat())

    def test_envio_inconclusivo_so_reentra_apos_conferencia_autorizada(self):
        self.prefs()
        self.notice()
        with self.app.app_context(),db():
            db().execute("UPDATE deliveries SET state='unknown' WHERE channel='email'")
        delivery=self.scalar("SELECT id FROM deliveries WHERE channel='email'")
        self.login('presidente@csq.test')
        self.assertEqual(self.post('/gestao',action='conferir-entrega',id=str(delivery),reviewed='nao-enviado').status_code,404)
        self.login('socio@cdc.test')
        self.assertEqual(self.post('/gestao',action='conferir-entrega',id=str(delivery),reviewed='nao-enviado').status_code,403)
        self.login('presidente@cdc.test')
        self.post('/gestao',action='conferir-entrega',id=str(delivery))
        self.assertEqual(self.scalar(f'SELECT state FROM deliveries WHERE id={delivery}'),'unknown')
        self.post('/gestao',action='conferir-entrega',id=str(delivery),reviewed='nao-enviado')
        self.assertEqual(self.scalar(f'SELECT state FROM deliveries WHERE id={delivery}'),'pending')
        self.assertEqual(self.scalar("SELECT count(*) FROM audit WHERE action='conferir-entrega'"),1)

    def test_certificado_tls_indisponivel_bloqueia_sem_reduzir_seguranca(self):
        self.prefs()
        with patch.dict('os.environ',{'CLUBES_EMAIL_MODE':'smtp','SMTP_HOST_1':'smtp.example.test','SMTP_FROM_1':'clube@example.test'}):
            self.notice()
            with patch('communications.ssl.create_default_context',side_effect=ssl.SSLError('certificado inválido')):
                with patch('communications.smtplib.SMTP') as smtp:
                    self.assertEqual(self.process()['blocked'],1)
                    smtp.assert_not_called()

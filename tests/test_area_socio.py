import json
import unittest
from datetime import date,timedelta

from database import db
import test_fluxos


class AreaCompletaDoSocio(unittest.TestCase):
    setUp=test_fluxos.FluxosDoClube.setUp
    post=test_fluxos.FluxosDoClube.post
    login=test_fluxos.FluxosDoClube.login
    scalar=test_fluxos.FluxosDoClube.scalar

    def mobile(self):
        client=self.app.test_client()
        token=client.get('/api/inicio').json['csrf']
        response=client.post('/api/entrar',json={'email':'socio@cdc.test','password':self.password},headers={'X-CSRF-Token':token})
        return client,{'X-CSRF-Token':response.json['csrf']}

    def mid(self):
        return self.scalar("SELECT id FROM users WHERE email='socio@cdc.test'")

    def test_perfil_so_do_titular_e_sem_campos_privilegiados(self):
        self.assertEqual(self.client.get('/api/conta').status_code,401)
        client,headers=self.mobile()
        account=client.get('/api/conta').json
        self.assertEqual(account['profile']['email'],'socio@cdc.test')
        self.assertNotIn('password',account['profile'])
        self.assertNotIn('role',account['profile'])
        response=client.post('/api/conta/perfil',json={'name':'Alex Atualizado','phone':'4500000000','address':'Rua Nova','uf':'pr'},headers=headers)
        self.assertEqual(response.status_code,200)
        self.assertEqual(client.get('/api/conta').json['profile']['name'],'Alex Atualizado')
        self.assertEqual(client.get('/api/painel').json['name'],'Alex Atualizado')
        self.assertEqual(client.get('/api/conta').json['profile']['uf'],'PR')
        self.assertEqual(client.post('/api/conta/perfil',json={'role':'super'},headers=headers).status_code,400)
        self.assertEqual(self.scalar("SELECT role FROM users WHERE email='socio@cdc.test'"),'associado')
        self.login('presidente@cdc.test')
        self.assertEqual(self.client.get('/api/conta').status_code,403)
        self.assertIn('Alex Atualizado',self.client.get('/painel?aba=socios').get_data(as_text=True))

    def test_alteracao_email_exige_senha_e_respeita_unicidade(self):
        client,headers=self.mobile()
        self.assertEqual(client.post('/api/conta/perfil',json={'email':'novo@example.test'},headers=headers).status_code,400)
        self.assertEqual(client.post('/api/conta/perfil',json={'email':'novo@example.test','current_password':'errada'},headers=headers).status_code,400)
        result=client.post('/api/conta/perfil',json={'name':'Não salvar','email':'presidente@cdc.test','current_password':self.password},headers=headers)
        self.assertEqual(result.status_code,409)
        self.assertEqual(client.get('/api/conta').json['profile']['name'],'Alex Demo')
        self.assertEqual(self.scalar("SELECT count(*) FROM audit WHERE action='perfil-atualizado'"),0)
        self.assertEqual(client.post('/api/conta/perfil',json={'email':'novo@example.test','current_password':self.password},headers=headers).status_code,200)
        self.assertEqual(client.get('/api/conta').json['profile']['email'],'novo@example.test')
        history=self.scalar("SELECT details FROM audit WHERE action='perfil-atualizado'")
        self.assertNotIn(self.password,history)
        self.assertEqual(json.loads(history)['email']['depois'],'novo@example.test')

    def test_validacao_perfil_e_csrf(self):
        client,headers=self.mobile()
        for data in ({'name':''},{'birth':'2999-01-01'},{'birth':'2026-99-99'},{'uf':'ZZ'},{'email':'sem-arroba'},{'name':'a'*201}):
            self.assertEqual(client.post('/api/conta/perfil',json=data,headers=headers).status_code,400,data)
        self.assertEqual(client.post('/api/conta/perfil',json={'name':'Sem token'}).status_code,400)
        self.assertEqual(client.post('/api/conta/perfil',json={'name':123},headers=headers).status_code,400)
        self.assertEqual(client.get('/api/conta').json['profile']['name'],'Alex Demo')

    def test_dependente_edicao_revogacao_preserva_portaria(self):
        client,headers=self.mobile()
        form={'name':'Dependente','birth':'2015-01-01','relation':'Filho'}
        self.assertEqual(client.post('/api/conta/dependentes',json=form,headers=headers).status_code,200)
        dep=client.get('/api/conta').json['dependents'][0]
        self.assertEqual(client.post('/api/conta/dependentes',json={**form,'id':str(dep['id']),'name':'Nome corrigido'},headers=headers).status_code,200)
        self.assertEqual(client.get('/api/painel').json['dependents'][0]['name'],'Nome corrigido')
        card=next(c for c in client.get('/api/recursos').json['cards'] if c['id']==dep['id'])
        self.login('presidente@cdc.test')
        self.post('/gestao?modulo=portaria',action='portaria',code=card['code'])
        self.assertEqual(self.scalar('SELECT allowed FROM gate_logs ORDER BY id DESC LIMIT 1'),1)
        self.assertEqual(client.post(f"/api/conta/dependentes/{dep['id']}/remover",json={},headers=headers).status_code,200)
        self.assertEqual(client.get('/api/conta').json['dependents'],[])
        self.assertEqual(client.get('/api/painel').json['dependents'],[])
        self.assertEqual(len(client.get('/api/recursos').json['cards']),1)
        self.assertEqual(self.scalar('SELECT dependent FROM gate_logs WHERE id=1'),dep['id'])
        self.post('/gestao?modulo=portaria',action='portaria',code=card['code'])
        self.assertEqual(self.scalar('SELECT allowed FROM gate_logs ORDER BY id DESC LIMIT 1'),0)
        self.assertEqual(client.post(f"/api/conta/dependentes/{dep['id']}/remover",json={},headers=headers).status_code,404)

    def test_dependente_de_outro_titular_nao_pode_ser_modificado(self):
        client,headers=self.mobile()
        with self.app.app_context(),db():
            did=db().execute("INSERT INTO dependents(member,name,birth,relation) VALUES(1,'Outro','2010-01-01','Filho')").lastrowid
        self.assertEqual(client.post('/api/conta/dependentes',json={'id':str(did),'name':'Indevido','birth':'2010-01-01','relation':'Filho'},headers=headers).status_code,404)
        self.assertEqual(client.post(f'/api/conta/dependentes/{did}/remover',json={},headers=headers).status_code,404)
        self.assertEqual(self.scalar(f'SELECT name FROM dependents WHERE id={did}'),'Outro')

    def test_resumo_financeiro_consolidado_sem_canceladas(self):
        mid=self.mid()
        with self.app.app_context(),db():
            db().execute('DELETE FROM dues WHERE member=?',(mid,))
            db().execute("INSERT INTO dues(member,period,amount) VALUES(?,'2000-01',1234)",(mid,))
            db().execute("INSERT INTO dues(member,period,amount,paid) VALUES(?,'2000-02',2000,'2000-02-10')",(mid,))
            for amount,due,status in ((3000,'2000-01-10','Aberta'),(4000,'2099-01-10','Aberta'),(5000,'2000-01-10','Paga'),(6000,'2000-01-10','Cancelada')):
                db().execute('INSERT INTO charges(club,member,description,amount,due,status) VALUES(1,?,?,?, ?,?)',(mid,'Taxa',amount,due,status))
            db().execute('UPDATE club_rules SET block_debt=1 WHERE club=1')
        client,_=self.mobile()
        summary=client.get('/api/resumo').json
        self.assertEqual(summary['openAmount'],8234)
        self.assertEqual(summary['paidAmount'],7000)
        self.assertEqual(summary['overdueAmount'],4234)
        self.assertTrue(summary['blockedReservations'])

    def test_agenda_respeita_clube_meia_noite_e_privacidade(self):
        mid=self.mid()
        day=(date.today()+timedelta(days=10)).isoformat()
        previous=(date.today()+timedelta(days=9)).isoformat()
        with self.app.app_context(),db():
            sid=db().execute('SELECT min(id) FROM spaces WHERE club=1').fetchone()[0]
            foreign=db().execute('SELECT min(id) FROM spaces WHERE club=3').fetchone()[0]
            for start,end in ((previous+'T12:00',day+'T00:00'),(day+'T12:00',day+'T14:00')):
                db().execute("INSERT INTO bookings(club,member,space,purpose,starts,ends,status) VALUES(1,?,?,'Finalidade privada',?,?,'Aprovada')",(mid,sid,start,end))
            db().execute("INSERT INTO events(club,name,starts,ends,audience,target,space) VALUES(1,'Evento',?,?,'Associados','Sócios',?)",(day+'T16:00',day+'T18:00',sid))
        client,_=self.mobile()
        response=client.get(f'/api/agenda?space={sid}&data={day}')
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json['entries']),2)
        self.assertNotIn('Finalidade privada',response.get_data(as_text=True))
        self.assertEqual(client.get(f'/api/agenda?space={foreign}&data={day}').status_code,404)
        self.assertEqual(client.get(f'/api/agenda?space={sid}&data=inválida').status_code,400)

    def test_inativo_so_edita_perfil_e_logout_invalida_sessao(self):
        mid=self.mid()
        client,headers=self.mobile()
        with self.app.app_context(),db():
            db().execute("UPDATE users SET status='pendente' WHERE id=?",(mid,))
        self.assertEqual(client.post('/api/conta/perfil',json={'phone':'4500000000'},headers=headers).status_code,200)
        self.assertEqual(client.post('/api/conta/dependentes',json={'name':'Dep','birth':'2010-01-01','relation':'Filho'},headers=headers).status_code,403)
        self.assertEqual(client.get('/api/resumo').json['openAmount'],0)
        self.assertEqual(client.post('/api/sair',json={},headers=headers).status_code,200)
        self.assertEqual(client.get('/api/conta').status_code,401)
        self.assertEqual(client.get('/api/resumo').status_code,401)

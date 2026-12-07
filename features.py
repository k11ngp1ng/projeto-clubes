"""Módulos de associação, portaria, agenda, contratos e comunicação."""
import base64
import calendar
import io
import sqlite3
import os
from datetime import date, datetime, timedelta
import csv
from decimal import Decimal, InvalidOperation

import qrcode
import qrcode.image.svg
from flask import Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.exceptions import HTTPException

from database import db
from payments import payments, issue, configured, flush_cancellations, GatewayError
from communications import publish_notice, prepare_queue, retry_failed, process_queue, channel_configuration
from contracts_service import add_months, create_installments

features = Blueprint('features', __name__)
MANAGERS = ('super', 'presidente')
FINANCE = ('super', 'tesoureiro')


class Invalid(ValueError):
    pass


def now():
    return datetime.now().isoformat(timespec='seconds')


def fetch(sql, args=()):
    return [dict(r) for r in db().execute(sql, args).fetchall()]


def item(sql, args=()):
    row = db().execute(sql, args).fetchone()
    if row is None:
        abort(404)
    return dict(row)


def values():
    if request.is_json:
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or any(not isinstance(v, str) for v in data.values()):
            raise Invalid('Envie campos de texto em um objeto JSON.')
        return data
    return request.form


def text_field(key, limit=200, default=None):
    value = values().get(key, default)
    if value is None or not str(value).strip() or len(str(value)) > limit:
        raise Invalid('Preencha os campos obrigatórios e confira o tamanho do texto.')
    return str(value).strip()


def integer(key, minimum=0, maximum=100000, default=None):
    try:
        value = int(text_field(key, default=default))
        if minimum <= value <= maximum:
            return value
    except ValueError:
        pass
    raise Invalid('Informe um número válido para ' + key + '.')


def money(key, default=None):
    try:
        amount = Decimal(text_field(key, default=default).replace(',', '.'))
        if amount.is_finite() and 0 <= amount <= 999999 and amount*100 == int(amount*100):
            return int(amount*100)
    except (InvalidOperation, ValueError):
        pass
    raise Invalid('Informe um valor com até duas casas decimais.')


def iso_date(key):
    try:
        return date.fromisoformat(text_field(key)).isoformat()
    except ValueError:
        raise Invalid('Informe uma data válida.')


def audit(cid, action, target='', details=''):
    db().execute('INSERT INTO audit(club,actor,action,target,created,details) VALUES(?,?,?,?,?,?)',
                 (cid, g.user['id'] if g.user else None, action, str(target), now(), details))


def notify(cid, mid, title, body, promotional=False):
    return publish_notice(cid,mid,title,body,promotional)


def rules(cid):
    return item('SELECT * FROM club_rules WHERE club=?', (cid,))


def overdue(cid, mid):
    settings = rules(cid)
    cutoff = (date.today()-timedelta(days=settings['tolerance'])).isoformat()
    if db().execute("SELECT 1 FROM charges WHERE club=? AND member=? AND status='Aberta' AND due<?", (cid,mid,cutoff)).fetchone():
        return True
    for row in fetch('SELECT period FROM dues WHERE member=? AND paid IS NULL', (mid,)):
        year, month = map(int, row['period'].split('-'))
        due = date(year,month,min(settings['due_day'],calendar.monthrange(year,month)[1]))
        if due.isoformat() < cutoff:
            return True
    return False


def check_debt(cid, mid):
    if rules(cid)['block_debt'] and overdue(cid, mid):
        raise Invalid('Há cobranças vencidas além da tolerância. Procure a tesouraria para reservar.')


def ensure_defaults(cid):
    db().execute("INSERT OR IGNORE INTO spaces(club,name,kind,capacity,cancel_hours) VALUES(?,'Salão social','Salão',100,0)", (cid,))
    db().execute('INSERT OR IGNORE INTO club_rules(club) VALUES(?)', (cid,))


def space_for(cid, value=None):
    if value:
        return item('SELECT * FROM spaces WHERE id=? AND club=? AND active=1', (value,cid))
    return item('SELECT * FROM spaces WHERE club=? AND active=1 ORDER BY id LIMIT 1', (cid,))


def check_schedule(cid, sid, start, end):
    if db().execute("SELECT 1 FROM bookings WHERE club=? AND space=? AND status='Aprovada' AND starts<? AND ends>?", (cid,sid,end,start)).fetchone():
        raise Invalid('O espaço já está reservado nesse período.')
    if db().execute('SELECT 1 FROM events WHERE club=? AND space=? AND cancelled=0 AND starts<? AND ends>?', (cid,sid,end,start)).fetchone():
        raise Invalid('Existe um evento ocupando o espaço nesse período.')


def booking_charge(booking):
    space = space_for(booking['club'], booking['space'])
    if space['fee']:
        db().execute("INSERT OR IGNORE INTO charges(club,member,description,amount,due,booking) VALUES(?,?,?,?,?,?)",
                     (booking['club'], booking['member'], 'Reserva · '+space['name'],space['fee'],booking['starts'][:10],booking['id']))


def cancel_booking_charge(bid):
    db().execute("UPDATE charges SET status='Cancelada' WHERE booking=? AND status='Aberta'", (bid,))


def signer():
    return URLSafeTimedSerializer(current_app.secret_key, salt='clubes-carteirinha-v1')


def cards(mid):
    member = item('SELECT id,club,name,status,category FROM users WHERE id=?', (mid,))
    if member['status'] != 'ativo':
        return []
    version = db().execute('SELECT version FROM card_versions WHERE member=?', (mid,)).fetchone()
    people = [dict(id=0,name=member['name'],relation='Titular')]+fetch('SELECT id,name,relation FROM dependents WHERE member=? AND active=1', (mid,))
    for person in people:
        code = signer().dumps(dict(member=mid,club=member['club'],dependent=person['id'],version=version[0] if version else 1))
        output = io.BytesIO()
        qrcode.make(code, image_factory=qrcode.image.svg.SvgPathImage, box_size=5, border=4).save(output)
        person.update(code=code, qr='data:image/svg+xml;base64,'+base64.b64encode(output.getvalue()).decode(),
                      number=f'{mid:06d}', expires=90)
    return people


def scope():
    if not g.user:
        abort(401)
    cid = request.args.get('clube', type=int) if g.user['role']=='super' else g.user['club']
    if not cid:
        cid = item('SELECT min(id) AS id FROM clubs')['id']
    return item('SELECT * FROM clubs WHERE id=?', (cid,))


def context(club):
    cid, uid, role = club['id'],g.user['id'],g.user['role']
    manager, finance, member = role in MANAGERS,role in FINANCE,role=='associado'
    active = g.user['status']=='ativo'
    if not active and not member:
        abort(403)
    result = dict(club=club,manager=manager,finance=finance,member=member,active=active,
                  gate=role in (*MANAGERS,'portaria'),cards=[],spaces=[],contracts=[],charges=[],notices=[],
                  logs=[],history=[],members=[],events=[],registrations=[],mandates=[],agenda=[],deliveries=[],preferences={'promotions':1,'email_enabled':0,'whatsapp_enabled':0},rules={},
                  gateway_enabled=configured(cid),gateway_sandbox=os.environ.get('ASAAS_ENV')!='production',pending_payments=0)
    if member:
        result['contracts'] = fetch('SELECT c.*,u.name FROM contracts c JOIN users u ON u.id=c.member WHERE c.club=? AND c.member=? ORDER BY c.id DESC', (cid,uid))
        result['notices'] = fetch('SELECT * FROM notices WHERE club=? AND member=? ORDER BY id DESC LIMIT 100', (cid,uid))
        pref = fetch('SELECT * FROM preferences WHERE member=?', (uid,))
        if pref:
            result['preferences']=pref[0]
    if not active:
        return result
    if member:
        result['cards']=cards(uid)
        result['registrations']=fetch('SELECT r.*,e.name,e.starts FROM event_signups r JOIN events e ON e.id=r.event WHERE e.club=? AND r.member=? ORDER BY e.starts', (cid,uid))
    if manager or member:
        result['spaces']=fetch('SELECT * FROM spaces WHERE club=? AND active=1 ORDER BY name', (cid,))
        result['agenda']=fetch("SELECT b.starts,b.ends,s.name AS space_name,'Reserva confirmada' AS label FROM bookings b JOIN spaces s ON s.id=b.space WHERE b.club=? AND b.status='Aprovada' AND b.ends>=? UNION ALL SELECT e.starts,e.ends,s.name,e.name FROM events e JOIN spaces s ON s.id=e.space WHERE e.club=? AND e.cancelled=0 AND e.ends>=? ORDER BY starts",(cid,now()[:16],cid,now()[:16]))
        result['events']=fetch("SELECT e.*,s.name AS space_name,(SELECT COALESCE(sum(people),0) FROM event_signups r WHERE r.event=e.id AND r.status='Confirmada') AS occupied FROM events e LEFT JOIN spaces s ON s.id=e.space WHERE e.club=? AND e.cancelled=0 AND e.starts>=? ORDER BY e.starts", (cid,now()[:16]))
        result['mandates']=fetch('SELECT * FROM mandates WHERE club=? ORDER BY starts DESC', (cid,))
    if manager:
        result['members']=fetch("SELECT id,name,status,category FROM users WHERE club=? AND role='associado' ORDER BY name", (cid,))
        result['contracts']=fetch('SELECT c.*,u.name FROM contracts c JOIN users u ON u.id=c.member WHERE c.club=? ORDER BY c.id DESC', (cid,))
        result['history']=fetch('SELECT a.*,u.name FROM audit a LEFT JOIN users u ON u.id=a.actor WHERE a.club=? ORDER BY a.id DESC LIMIT 100', (cid,))
        result['deliveries']=fetch('SELECT d.id,d.channel,d.state,d.reason,d.attempts,d.updated,n.title,u.name FROM deliveries d JOIN notices n ON n.id=d.notice JOIN users u ON u.id=n.member WHERE n.club=? ORDER BY d.id DESC LIMIT 100',(cid,))
        result['email_channel']=channel_configuration(cid,'email')[1]
        result['whatsapp_channel']=channel_configuration(cid,'whatsapp')[1]
    if finance or member:
        result['charges']=fetch('SELECT c.*,u.name,p.invoice,p.state AS gateway_state FROM charges c JOIN users u ON u.id=c.member LEFT JOIN gateway_payments p ON p.charge=c.id WHERE c.club=? AND (? OR c.member=?) ORDER BY c.due,c.id', (cid,finance,uid))
    if finance:
        result['members']=fetch("SELECT u.id,u.name,u.status,u.category,c.provider_id FROM users u LEFT JOIN gateway_customers c ON c.member=u.id WHERE u.club=? AND u.role='associado' ORDER BY u.name",(cid,))
        result['pending_payments']=db().execute('SELECT count(*) FROM gateway_cancellations q JOIN gateway_payments p ON p.charge=q.charge WHERE p.club=?',(cid,)).fetchone()[0]
    if result['gate']:
        result['logs']=fetch('SELECT l.*,u.name,d.name AS dependent_name FROM gate_logs l LEFT JOIN users u ON u.id=l.member LEFT JOIN dependents d ON d.id=l.dependent WHERE l.club=? ORDER BY l.id DESC LIMIT 50', (cid,))
    if role=='super':
        result['rules']=rules(cid)
    return result


ACCESS = {
 'espaco': MANAGERS, 'contrato': MANAGERS, 'aprovar-contrato': MANAGERS, 'encerrar-contrato': MANAGERS,
 'aceitar-contrato': ('associado',), 'comunicado': MANAGERS, 'lido': ('associado',),
 'preferencias': ('associado',), 'portaria': (*MANAGERS,'portaria'), 'renovar-qr': (*MANAGERS,'associado'),
 'baixa': FINANCE, 'isentar': FINANCE, 'regras': ('super',), 'inscrever': ('associado',),
 'cancelar-inscricao': ('associado',), 'cancelar-evento': MANAGERS, 'mandato': MANAGERS,
 'pagador': FINANCE, 'emitir-pagamento': (*FINANCE,'associado'), 'conciliar': FINANCE,
 'renovacao': ('associado',), 'preparar-entregas': MANAGERS, 'repetir-entregas': MANAGERS,
 'conferir-entrega': MANAGERS,
}


def act(action, club):
    cid, uid = club['id'], g.user['id']
    if action not in ACCESS or g.user['role'] not in ACCESS[action]:
        abort(403)
    if g.user['status']!='ativo' and action not in ('aceitar-contrato','lido','preferencias'):
        abort(403)
    result = 'Alteração salva.'
    target = values().get('id','')
    if action=='espaco':
        data=(text_field('name'),text_field('kind'),integer('capacity',1),money('fee', '0'),integer('cancel_hours',0,720,'24'),integer('min_hours',0,720,'0'),integer('max_days',1,730,'365'))
        if target:
            before=item('SELECT * FROM spaces WHERE id=? AND club=?',(target,cid))
            db().execute('UPDATE spaces SET name=?,kind=?,capacity=?,fee=?,cancel_hours=?,min_hours=?,max_days=? WHERE id=? AND club=?',(*data,target,cid))
            audit(cid,'dados-espaco',target,str({key:(before[key],value) for key,value in zip(('name','kind','capacity','fee','cancel_hours','min_hours','max_days'),data) if before[key]!=value}))
        else:
            db().execute('INSERT INTO spaces(club,name,kind,capacity,fee,cancel_hours,min_hours,max_days) VALUES(?,?,?,?,?,?,?,?)', (cid,*data))
        result='Espaço salvo.'
    elif action=='renovar-qr':
        mid = text_field('member', default=str(uid)) if g.user['role'] in MANAGERS else uid
        item("SELECT id FROM users WHERE id=? AND club=? AND role='associado'", (mid,cid))
        db().execute('INSERT INTO card_versions(member,version) VALUES(?,2) ON CONFLICT(member) DO UPDATE SET version=version+1', (mid,))
        target=mid
        result='QR renovado. Os códigos anteriores foram revogados.'
    elif action=='portaria':
        allowed, reason, mid, dep = False,'QR inválido ou expirado.',None,None
        try:
            payload=signer().loads(text_field('code',2000), max_age=90)
            if not isinstance(payload,dict):
                raise BadSignature('formato')
            person=item("SELECT * FROM users WHERE id=? AND club=? AND role='associado'", (payload.get('member'),cid)) if payload.get('club')==cid else None
            if person:
                mid=person['id']
                dep=payload.get('dependent') or None
                version=db().execute('SELECT version FROM card_versions WHERE member=?',(mid,)).fetchone()
                valid_dep=not dep or db().execute('SELECT 1 FROM dependents WHERE id=? AND member=? AND active=1',(dep,mid)).fetchone()
                if not valid_dep:
                    dep=None
                if payload.get('version')==(version[0] if version else 1) and valid_dep:
                    debt=overdue(cid,mid)
                    allowed=person['status']=='ativo' and not (debt and rules(cid)['block_debt'])
                    reason=('Acesso liberado. Atenção: há pendência financeira.' if debt else 'Acesso liberado.') if allowed else 'Acesso bloqueado: cadastro inativo ou pendência financeira.'
        except (BadSignature, SignatureExpired):
            pass
        except HTTPException as error:
            if error.code!=404:
                raise
        db().execute('INSERT INTO gate_logs(club,member,dependent,operator,created,allowed,reason) VALUES(?,?,?,?,?,?,?)',(cid,mid,dep,uid,now(),int(allowed),reason))
        result=reason
    elif action=='contrato':
        mid=text_field('member')
        item("SELECT id FROM users WHERE id=? AND club=? AND role='associado'",(mid,cid))
        if db().execute("SELECT 1 FROM contracts WHERE member=? AND status IN ('Proposta','Aceito','Aprovado')",(mid,)).fetchone():
            raise Invalid('Encerre o contrato anterior antes de emitir uma nova proposta.')
        first=iso_date('first_due')
        if first<date.today().isoformat():
            raise Invalid('O primeiro vencimento deve ser hoje ou uma data futura.')
        amount=money('amount')
        terms=text_field('terms',6000)
        target=db().execute("INSERT INTO contracts(club,member,status,amount,first_due,terms,created) VALUES(?,?,'Proposta',?,?,?,?)",(cid,mid,amount,first,terms,now())).lastrowid
        notify(cid,mid,'Proposta de adesão','Consulte o contrato e registre seu aceite para a análise da presidência.')
        result='Proposta criada e disponível para o associado.'
    elif action=='aceitar-contrato':
        contract=item('SELECT * FROM contracts WHERE id=? AND club=? AND member=?',(text_field('id'),cid,uid))
        if contract['status']!='Proposta' or values().get('agree')!='sim':
            raise Invalid('Leia o contrato e confirme que concorda com os termos.')
        auto_renew=integer('auto_renew',0,1,'0')
        db().execute("UPDATE contracts SET status='Aceito',accepted=?,accepted_ip=?,auto_renew=?,renewal_consent=? WHERE id=?",(now(),request.remote_addr,auto_renew,now() if auto_renew else None,contract['id']))
        result='Aceite registrado. Aguardando a presidência.'
    elif action=='renovacao':
        contract=item('SELECT * FROM contracts WHERE id=? AND club=? AND member=?',(text_field('id'),cid,uid))
        if contract['status']!='Aprovado':
            raise Invalid('Altere a renovação no contrato vigente aprovado.')
        enabled=integer('auto_renew',0,1)
        if enabled and (not contract['ends'] or contract['ends']<=date.today().isoformat()):
            raise Invalid('Para contrato já vencido, solicite uma nova proposta à presidência.')
        if enabled and values().get('agree')!='sim':
            raise Invalid('Confirme a renovação por mais 12 meses com o mesmo valor e termos.')
        db().execute('UPDATE contracts SET auto_renew=?,renewal_consent=? WHERE id=?',(enabled,now() if enabled else None,contract['id']))
        result='Renovação automática '+('autorizada.' if enabled else 'desativada. Nenhuma nova renovação será gerada para este contrato.')
    elif action=='aprovar-contrato':
        contract=item('SELECT * FROM contracts WHERE id=? AND club=?',(text_field('id'),cid))
        if contract['status']!='Aceito':
            raise Invalid('Somente contratos aceitos pelo associado podem ser analisados.')
        decision=text_field('decision')
        if decision not in ('Aprovado','Recusado'):
            raise Invalid('Selecione uma decisão válida.')
        first=date.fromisoformat(contract['first_due'])
        end=add_months(first,12)
        if decision=='Aprovado':
            create_installments(contract)
            db().execute("UPDATE users SET status='ativo',category=CASE WHEN category IN ('Associado','Fundador') THEN category ELSE 'Associado' END WHERE id=?",(contract['member'],))
        db().execute('UPDATE contracts SET status=?,approved=?,ends=? WHERE id=?',(decision,now(),end.isoformat(),contract['id']))
        notify(cid,contract['member'],'Contrato '+decision.lower(),'Consulte os detalhes e as parcelas na área de contratos.')
        result='Contrato '+decision.lower()+'.'
    elif action=='encerrar-contrato':
        contract=item('SELECT * FROM contracts WHERE id=? AND club=?',(text_field('id'),cid))
        if contract['status'] not in ('Proposta','Aceito','Aprovado'):
            raise Invalid('Este contrato já foi encerrado.')
        db().execute("UPDATE contracts SET status='Encerrado',auto_renew=0 WHERE id=?",(contract['id'],))
        db().execute("UPDATE charges SET status='Cancelada' WHERE contract=? AND due>? AND status='Aberta'",(contract['id'],date.today().isoformat()))
        notify(cid,contract['member'],'Contrato encerrado','Parcelas futuras em aberto foram canceladas. Valores vencidos permanecem devidos.')
        result='Contrato encerrado; parcelas futuras em aberto canceladas.'
    elif action in ('baixa','isentar'):
        charge=item('SELECT * FROM charges WHERE id=? AND club=?',(text_field('id'),cid))
        if charge['status']!='Aberta':
            raise Invalid('Esta cobrança já foi processada.')
        if action=='baixa' and db().execute("SELECT 1 FROM gateway_payments WHERE charge=? AND state IN ('issued','unknown')",(charge['id'],)).fetchone():
            raise Invalid('Esta cobrança está vinculada ao provedor. Aguarde o webhook ou concilie o recebimento no Asaas.')
        status='Paga' if action=='baixa' else 'Cancelada'
        db().execute('UPDATE charges SET status=?,paid=? WHERE id=?',(status,now() if action=='baixa' else None,charge['id']))
        notify(cid,charge['member'],'Cobrança '+status.lower(),charge['description'])
        result='Cobrança '+status.lower()+'.'
    elif action=='comunicado':
        title,body=text_field('title'),text_field('body',4000)
        count=0
        for person in fetch("SELECT id FROM users WHERE club=? AND role='associado' AND status='ativo'",(cid,)):
            notify(cid,person['id'],title,body,True)
            count+=1
        result=f'Comunicado publicado para até {count} associado(s), respeitando as preferências.'
    elif action=='lido':
        notice=item('SELECT id FROM notices WHERE id=? AND club=? AND member=?',(text_field('id'),cid,uid))
        db().execute('UPDATE notices SET read_at=COALESCE(read_at,?) WHERE id=?',(now(),notice['id']))
    elif action=='preferencias':
        promotions=integer('promotions',0,1)
        previous=db().execute('SELECT * FROM preferences WHERE member=?',(uid,)).fetchone()
        email_enabled=integer('email_enabled',0,1,str(previous['email_enabled']) if previous else '0')
        whatsapp_enabled=integer('whatsapp_enabled',0,1,str(previous['whatsapp_enabled']) if previous else '0')
        prepare_queue(cid)
        db().execute('INSERT INTO preferences(member,promotions,email_enabled,whatsapp_enabled) VALUES(?,?,?,?) ON CONFLICT(member) DO UPDATE SET promotions=excluded.promotions,email_enabled=excluded.email_enabled,whatsapp_enabled=excluded.whatsapp_enabled',(uid,promotions,email_enabled,whatsapp_enabled))
        audit(cid,'preferencias-canais',uid,f'promocoes={promotions}; email={email_enabled}; whatsapp={whatsapp_enabled}')
    elif action=='preparar-entregas':
        result=f'Avisos analisados para a fila: {prepare_queue(cid)}. Nenhuma mensagem enviada nesta etapa.'
    elif action=='repetir-entregas':
        result=f'Falhas recolocadas na fila: {retry_failed(cid)}. Envios sem confirmação não foram repetidos.'
    elif action=='conferir-entrega':
        delivery=item('SELECT d.id,d.state FROM deliveries d JOIN notices n ON n.id=d.notice WHERE d.id=? AND n.club=?',(text_field('id'),cid))
        if delivery['state']!='unknown' or values().get('reviewed')!='nao-enviado':
            raise Invalid('Confira no provedor e confirme que a mensagem não foi enviada antes de liberar nova tentativa.')
        db().execute("UPDATE deliveries SET state='pending',reason='Equipe confirmou no provedor que não houve envio',updated=? WHERE id=?",(now(),delivery['id']))
        result='Conferência registrada no histórico. Nova tentativa liberada na fila.'
    elif action=='regras':
        db().execute('UPDATE club_rules SET due_day=?,tolerance=?,block_debt=? WHERE club=?',(integer('due_day',1,28),integer('tolerance',0,90),integer('block_debt',0,1),cid))
    elif action=='inscrever':
        event=item('SELECT * FROM events WHERE id=? AND club=? AND cancelled=0',(text_field('id'),cid))
        if event['starts']<=now()[:16]:
            raise Invalid('As inscrições deste evento já encerraram.')
        check_debt(cid,uid)
        people=integer('people',1,100000)
        existing=db().execute('SELECT * FROM event_signups WHERE event=? AND member=?',(event['id'],uid)).fetchone()
        if existing and existing['status']=='Confirmada':
            raise Invalid('Você já tem uma inscrição confirmada neste evento.')
        occupied=db().execute("SELECT COALESCE(sum(people),0) FROM event_signups WHERE event=? AND status='Confirmada'",(event['id'],)).fetchone()[0]
        if occupied+people>event['capacity']:
            raise Invalid('Não há vagas suficientes para este grupo.')
        if existing and db().execute("SELECT 1 FROM charges WHERE registration=? AND status='Paga'",(existing['id'],)).fetchone():
            raise Invalid('Uma inscrição anterior já foi paga. Procure a tesouraria para reutilizar o pagamento.')
        db().execute("INSERT INTO event_signups(event,member,people) VALUES(?,?,?) ON CONFLICT(event,member) DO UPDATE SET people=excluded.people,status='Confirmada'",(event['id'],uid,people))
        registration=item('SELECT id FROM event_signups WHERE event=? AND member=?',(event['id'],uid))['id']
        if event['fee']:
            db().execute("INSERT INTO charges(club,member,description,amount,due,registration) VALUES(?,?,?,?,?,?) ON CONFLICT(registration) DO UPDATE SET status='Aberta',paid=NULL,amount=excluded.amount",(cid,uid,'Evento · '+event['name'],event['fee']*people,event['starts'][:10],registration))
        notify(cid,uid,'Inscrição confirmada',event['name'])
        result='Inscrição confirmada.'
    elif action=='cancelar-inscricao':
        registration=item('SELECT r.*,e.starts,e.cancel_hours FROM event_signups r JOIN events e ON e.id=r.event WHERE r.id=? AND e.club=? AND r.member=?',(text_field('id'),cid,uid))
        if registration['status']!='Confirmada' or datetime.fromisoformat(registration['starts'])-datetime.now()<timedelta(hours=registration['cancel_hours']):
            raise Invalid('A inscrição está encerrada ou o prazo de cancelamento terminou.')
        db().execute("UPDATE event_signups SET status='Cancelada' WHERE id=?",(registration['id'],))
        db().execute("UPDATE charges SET status='Cancelada' WHERE registration=? AND status='Aberta'",(registration['id'],))
        result='Inscrição cancelada. Pagamentos já realizados devem ser tratados com a tesouraria.'
    elif action=='cancelar-evento':
        event=item('SELECT * FROM events WHERE id=? AND club=? AND cancelled=0',(text_field('id'),cid))
        db().execute('UPDATE events SET cancelled=1 WHERE id=?',(event['id'],))
        for registration in fetch("SELECT * FROM event_signups WHERE event=? AND status='Confirmada'",(event['id'],)):
            notify(cid,registration['member'],'Evento cancelado',event['name']+'. Se já pagou, procure a tesouraria.')
        db().execute("UPDATE charges SET status='Cancelada' WHERE registration IN (SELECT id FROM event_signups WHERE event=?) AND status='Aberta'",(event['id'],))
        db().execute("UPDATE event_signups SET status='Cancelada' WHERE event=?",(event['id'],))
        result='Evento cancelado. A agenda foi liberada.'
    elif action=='mandato':
        start,end=iso_date('starts'),iso_date('ends')
        position=text_field('position')
        if end<=start:
            raise Invalid('O término deve ser posterior ao início.')
        if position=='Presidente' and db().execute("SELECT 1 FROM mandates WHERE club=? AND position='Presidente' AND starts<? AND ends>?",(cid,end,start)).fetchone():
            raise Invalid('Já há um mandato de presidente nesse período.')
        db().execute('INSERT INTO mandates(club,name,position,starts,ends) VALUES(?,?,?,?,?)',(cid,text_field('name'),position,start,end))
    elif action=='pagador':
        mid=text_field('member')
        item("SELECT id FROM users WHERE id=? AND club=? AND role='associado'",(mid,cid))
        provider=text_field('provider_id')
        import re
        if not re.fullmatch(r'cus_[A-Za-z0-9_]+',provider):
            raise Invalid('Informe o identificador cus_ do pagador cadastrado no Asaas deste clube.')
        db().execute('INSERT INTO gateway_customers(member,provider_id) VALUES(?,?) ON CONFLICT(member) DO UPDATE SET provider_id=excluded.provider_id',(mid,provider))
        result='Pagador vinculado.'
    elif action=='emitir-pagamento':
        charge=item('SELECT * FROM charges WHERE id=? AND club=? AND (? OR member=?)',(text_field('id'),cid,g.user['role'] in FINANCE,uid))
        try:
            result=issue(charge,text_field('method'))
        except GatewayError as error:
            raise Invalid(str(error)) from None
    elif action=='conciliar':
        from payments import reconcile
        result=reconcile(cid)
    if action in ('isentar','cancelar-inscricao','cancelar-evento','encerrar-contrato'):
        if flush_cancellations(cid):
            result+=' Há cancelamentos pendentes no provedor. A tesouraria deve conciliar antes de considerar o encerramento concluído.'
    audit(cid,action,target)
    return result


@features.route('/gestao', methods=['GET','POST'])
def hub():
    if not g.user:
        return redirect(url_for('login'))
    club=scope()
    if request.method=='POST':
        try:
            action=text_field('action')
            if action=='processar-entregas':
                if g.user['role'] not in MANAGERS or g.user['status']!='ativo':
                    abort(403)
                # Claim and commit each delivery before I/O; never hold the hub transaction open over a send.
                summary=process_queue(club['id'],20)
                with db():
                    audit(club['id'],action,details=str(summary))
                message=f"Fila processada: {summary['file']} arquivo(s) local(is), {summary['accepted']} aceito(s) por provedor, {summary['unknown']} sem confirmação. Consulte o relatório."
            else:
                with db():
                    db().execute('BEGIN IMMEDIATE')
                    message=act(action,club)
            flash(message)
        except Invalid as error:
            flash(str(error),'erro')
        except sqlite3.IntegrityError:
            flash('Registro duplicado. Confira os dados.','erro')
        return redirect(url_for('features.hub',clube=club['id'],modulo=request.args.get('modulo','carteirinha')))
    return render_template('features.html',**context(club))


@features.get('/api/recursos')
def api_resources():
    if not g.user or g.user['role']!='associado':
        abort(401 if not g.user else 403)
    return context(scope())


@features.post('/api/recursos/<action>')
def api_action(action):
    if not g.user or g.user['role']!='associado':
        abort(401 if not g.user else 403)
    try:
        with db():
            db().execute('BEGIN IMMEDIATE')
            message=act(action,scope())
        return {'message':message}
    except Invalid as error:
        return {'message':str(error)},400


@features.errorhandler(HTTPException)
def http_error(error):
    if request.path.startswith('/api/'):
        return {'message':error.description},error.code
    return render_template('error.html',code=error.code,message=error.description),error.code


@features.get('/contratos/<int:contract_id>')
def contract_document(contract_id):
    if not g.user:
        abort(401)
    contract=item('SELECT c.*,u.name,u.cpf,b.name AS club_name FROM contracts c JOIN users u ON u.id=c.member JOIN clubs b ON b.id=c.club WHERE c.id=?',(contract_id,))
    if g.user['role']!='super' and (g.user['club']!=contract['club'] or (g.user['role'] not in MANAGERS and g.user['id']!=contract['member'])):
        abort(403)
    return render_template('contract.html',contract=contract)


@features.get('/financeiro/exportar')
def finance_export():
    club=scope()
    if g.user['status']!='ativo' or g.user['role'] not in FINANCE:
        abort(403)
    cid=club['id']
    entries=fetch("SELECT u.name,d.period AS description,d.amount,CASE WHEN d.paid IS NULL THEN 'Aberta' ELSE 'Paga' END AS status,d.paid FROM dues d JOIN users u ON u.id=d.member WHERE u.club=? UNION ALL SELECT u.name,c.description,c.amount,c.status,c.paid FROM charges c JOIN users u ON u.id=c.member WHERE c.club=?",(cid,cid))
    stream=io.StringIO(newline='')
    writer=csv.writer(stream,delimiter=';')
    writer.writerow(('Associado','Descrição / competência','Valor (R$)','Situação','Recebido em'))
    def safe(value):
        value=str(value or '')
        return "'"+value if value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')) else value
    for entry in entries:
        writer.writerow((safe(entry['name']),safe(entry['description']),f"{entry['amount']/100:.2f}".replace('.',','),entry['status'],entry['paid'] or ''))
    return Response('\ufeff'+stream.getvalue(),content_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="financeiro-clube-{cid}.csv"'})


def install(app):
    from member_services import member_services
    app.register_blueprint(features)
    app.register_blueprint(payments)
    app.register_blueprint(member_services)
    @app.after_request
    def private_headers(response):
        if g.get('user') or request.path.startswith('/api/'):
            response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='same-origin'
        return response

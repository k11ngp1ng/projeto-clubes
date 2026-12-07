"""Serviços do associado: cadastro próprio, dependentes, resumo e agenda."""
import calendar
import json
import re
import sqlite3
from datetime import date,datetime,timedelta

from flask import Blueprint,abort,g,request,session
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash

from communications import prepare_queue
from database import db
from features import (Invalid,audit,fetch,item,notify,rules,overdue,text_field,values)

member_services=Blueprint('member_services',__name__,url_prefix='/api')
PROFILE_FIELDS=('name','email','cpf','address','district','city','uf','phone','sex','civil','birth','interests','category','status')
EDITABLE=('name','email','address','district','city','uf','phone','sex','civil','birth','interests')
STATES=set('AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split())


def member(active=False):
    if not g.user:
        abort(401,'Entre novamente para continuar.')
    if g.user['role']!='associado' or (active and g.user['status']!='ativo'):
        abort(403,'Este recurso exige um cadastro de associado aprovado.')
    return g.user


def own_dependents(uid):
    return fetch('SELECT id,name,birth,relation FROM dependents WHERE member=? AND active=1 ORDER BY name',(uid,))


@member_services.get('/conta')
def account():
    person=member()
    return {'profile':{key:person[key] or '' for key in PROFILE_FIELDS},
            'memberNumber':f'{person["id"]:06d}',
            'club':item('SELECT id,name,initials,address,district,city,uf,phone,email FROM clubs WHERE id=?',(person['club'],)),
            'dependents':own_dependents(person['id']) if person['status']=='ativo' else []}


@member_services.post('/conta/perfil')
def update_profile():
    person=member()
    data=values()
    if set(data)-set(EDITABLE)-{'current_password'}:
        raise Invalid('Envie apenas os campos do seu cadastro pessoal.')
    updated={key:person[key] for key in EDITABLE}
    for key in EDITABLE:
        if key in data:
            value=data[key].strip()
            if len(value)>(300 if key=='interests' else 200):
                raise Invalid('Confira o tamanho dos campos do cadastro.')
            updated[key]=value or None
    if not updated['name']:
        raise Invalid('Informe seu nome.')
    updated['email']=(updated['email'] or '').lower()
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',updated['email']):
        raise Invalid('Informe um e-mail válido.')
    if updated['email'].casefold()!=person['email'].casefold():
        if not check_password_hash(person['password'],data.get('current_password','')):
            raise Invalid('Para alterar o e-mail de entrada, confirme sua senha atual.')
    if updated['uf']:
        updated['uf']=updated['uf'].upper()
        if updated['uf'] not in STATES:
            raise Invalid('Escolha uma UF válida.')
    if updated['birth']:
        try:
            birthday=date.fromisoformat(updated['birth'])
            if birthday>date.today():
                raise ValueError
            updated['birth']=birthday.isoformat()
        except ValueError:
            raise Invalid('Informe um nascimento válido, até a data de hoje.') from None
    changes={key:{'antes':person[key],'depois':value} for key,value in updated.items() if person[key]!=value}
    if not changes:
        return {'message':'Seu cadastro já está atualizado.'}
    try:
        with db():
            db().execute('BEGIN IMMEDIATE')
            prepare_queue(person['club'])
            assignments=','.join(key+'=?' for key in EDITABLE)
            db().execute('UPDATE users SET '+assignments+' WHERE id=?',(*updated.values(),person['id']))
            audit(person['club'],'perfil-atualizado',person['id'],json.dumps(changes,ensure_ascii=False))
            notify(person['club'],person['id'],'Seu cadastro foi atualizado','Confira seus dados na área Minha conta. Se alterou o e-mail, use o novo endereço no próximo acesso.')
    except sqlite3.IntegrityError:
        return {'message':'Este e-mail já está cadastrado. Escolha outro endereço.'},409
    return {'message':'Dados pessoais atualizados.'}


@member_services.post('/conta/dependentes')
def save_dependent():
    person=member(True)
    name,relation=text_field('name'),text_field('relation')
    try:
        birthday=date.fromisoformat(text_field('birth'))
        if birthday>date.today():
            raise ValueError
    except ValueError:
        raise Invalid('Informe um nascimento válido para o dependente.') from None
    with db():
        db().execute('BEGIN IMMEDIATE')
        identifier=values().get('id','')
        if identifier:
            previous=item('SELECT * FROM dependents WHERE id=? AND member=? AND active=1',(identifier,person['id']))
            db().execute('UPDATE dependents SET name=?,birth=?,relation=? WHERE id=?',(name,birthday.isoformat(),relation,identifier))
            details=json.dumps({key:{'antes':previous[key],'depois':value} for key,value in zip(('name','birth','relation'),(name,birthday.isoformat(),relation)) if previous[key]!=value},ensure_ascii=False)
        else:
            identifier=db().execute('INSERT INTO dependents(member,name,birth,relation) VALUES(?,?,?,?)',(person['id'],name,birthday.isoformat(),relation)).lastrowid
            details='Dependente incluído pelo titular'
        audit(person['club'],'dependente-salvo',identifier,details)
    return {'message':'Dependente salvo.'}


@member_services.post('/conta/dependentes/<int:identifier>/remover')
def remove_dependent(identifier):
    person=member(True)
    with db():
        db().execute('BEGIN IMMEDIATE')
        item('SELECT id FROM dependents WHERE id=? AND member=? AND active=1',(identifier,person['id']))
        # Keep the row referenced by historical gate readings, but reject future access.
        db().execute('UPDATE dependents SET active=0 WHERE id=?',(identifier,))
        audit(person['club'],'dependente-desvinculado',identifier)
    return {'message':'Dependente desvinculado. A carteirinha dele deixou de autorizar acesso.'}


@member_services.get('/resumo')
def summary():
    person=member()
    uid,cid=person['id'],person['club']
    result=dict(openAmount=0,paidAmount=0,overdueAmount=0,unreadNotices=0,activeBookings=0,
                activeDependents=0,pendingContracts=0,blockedReservations=False,dueDay=10)
    result['unreadNotices']=item('SELECT count(*) AS value FROM notices WHERE club=? AND member=? AND read_at IS NULL',(cid,uid))['value']
    result['pendingContracts']=item("SELECT count(*) AS value FROM contracts WHERE club=? AND member=? AND status='Proposta'",(cid,uid))['value']
    if person['status']!='ativo':
        return result
    settings=rules(cid)
    result['dueDay']=settings['due_day']
    result['blockedReservations']=bool(settings['block_debt'] and overdue(cid,uid))
    today=date.today()
    for due in fetch('SELECT period,amount,paid FROM dues WHERE member=?',(uid,)):
        result['paidAmount' if due['paid'] else 'openAmount']+=due['amount']
        year,month=map(int,due['period'].split('-'))
        if not due['paid'] and date(year,month,min(settings['due_day'],calendar.monthrange(year,month)[1]))<today:
            result['overdueAmount']+=due['amount']
    for charge in fetch('SELECT amount,status,due FROM charges WHERE club=? AND member=?',(cid,uid)):
        if charge['status']=='Paga':
            result['paidAmount']+=charge['amount']
        elif charge['status']=='Aberta':
            result['openAmount']+=charge['amount']
            if charge['due']<today.isoformat():
                result['overdueAmount']+=charge['amount']
    result['activeBookings']=item("SELECT count(*) AS value FROM bookings WHERE club=? AND member=? AND status IN ('Pendente','Aprovada') AND ends>=?",(cid,uid,datetime.now().isoformat(timespec='minutes')))['value']
    result['activeDependents']=len(own_dependents(uid))
    return result


@member_services.get('/agenda')
def agenda():
    person=member(True)
    space=item('SELECT id,name FROM spaces WHERE id=? AND club=? AND active=1',(request.args.get('space'),person['club']))
    try:
        day=date.fromisoformat(request.args.get('data',''))
        end=(day+timedelta(days=1)).isoformat()+'T00:00'
    except (ValueError,OverflowError):
        raise Invalid('Escolha uma data válida para consultar a agenda.') from None
    lower=day.isoformat()+'T00:00'
    entries=fetch("SELECT b.starts,b.ends,'Reserva confirmada' AS label FROM bookings b WHERE b.club=? AND b.space=? AND b.status='Aprovada' AND b.starts<? AND b.ends>? UNION ALL SELECT e.starts,e.ends,e.name FROM events e WHERE e.club=? AND e.space=? AND e.cancelled=0 AND e.starts<? AND e.ends>? ORDER BY starts",(person['club'],space['id'],end,lower,person['club'],space['id'],end,lower))
    return {'spaceId':space['id'],'spaceName':space['name'],'date':day.isoformat(),'entries':entries}


@member_services.post('/sair')
def logout():
    member()
    session.clear()
    return {'message':'Sessão encerrada.'}


@member_services.errorhandler(Invalid)
def invalid(error):
    return {'message':str(error)},400


@member_services.errorhandler(HTTPException)
def http_error(error):
    return {'message':error.description},error.code

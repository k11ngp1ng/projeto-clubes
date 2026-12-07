"""Integração opcional Asaas. Nunca simula confirmação de pagamento."""
import hmac
import json
import os
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from flask import Blueprint, abort, request

from database import db

payments = Blueprint('payments',__name__)


class GatewayError(ValueError):
    def __init__(self,message,uncertain=False):
        super().__init__(message)
        self.uncertain=uncertain


def configured(cid):
    return bool(os.environ.get(f'ASAAS_API_KEY_{cid}'))


def gateway_request(cid,method,path,data=None):
    key=os.environ.get(f'ASAAS_API_KEY_{cid}')
    if not key:
        raise GatewayError('Asaas não configurado para este clube. Procure a tesouraria.')
    base='https://api.asaas.com/v3' if os.environ.get('ASAAS_ENV')=='production' else 'https://api-sandbox.asaas.com/v3'
    req=Request(base+path,method=method,data=json.dumps(data).encode() if data is not None else None,
                headers={'access_token':key,'Content-Type':'application/json','User-Agent':'ProjetoClubes/1.0'})
    try:
        with urlopen(req,timeout=12) as response:
            return json.load(response)
    except HTTPError as error:
        raise GatewayError('O provedor recusou a operação. Confira os dados na conta Asaas.',error.code>=500) from None
    except (URLError,TimeoutError,OSError,ValueError):
        raise GatewayError('O provedor não confirmou a operação. Consulte a conciliação antes de tentar novamente.',True) from None


def issue(charge,method):
    cid=charge['club']
    if method not in ('PIX','BOLETO'):
        raise GatewayError('Escolha Pix ou boleto.')
    if charge['status']!='Aberta' or charge['amount']<=0:
        raise GatewayError('Somente cobranças em aberto com valor positivo podem ser emitidas.')
    customer=db().execute('SELECT provider_id FROM gateway_customers WHERE member=?',(charge['member'],)).fetchone()
    if not customer:
        raise GatewayError('A tesouraria precisa vincular o cadastro do pagador no Asaas antes de emitir.')
    if not configured(cid):
        raise GatewayError('Asaas não configurado para este clube.')
    existing=db().execute('SELECT * FROM gateway_payments WHERE charge=?',(charge['id'],)).fetchone()
    if existing and existing['provider_id']:
        return 'A cobrança já foi emitida. Abra a fatura disponível nesta tela.'
    reference=f'clubes:{cid}:charge:{charge["id"]}'
    try:
        found=gateway_request(cid,'GET','/payments?'+urlencode({'externalReference':reference,'limit':10}))
        matches=found.get('data',[])
        if len(matches)>1:
            return 'Mais de uma cobrança encontrada no provedor. A tesouraria deve conciliar antes de prosseguir.'
        if matches:
            payment=matches[0]
        elif existing and existing['state']=='unknown':
            return 'A emissão anterior ficou sem confirmação. Nenhuma nova cobrança foi criada; solicite conciliação à tesouraria.'
        else:
            db().execute("INSERT INTO gateway_payments(charge,club,state,method,updated) VALUES(?,?,'unknown',?,?) ON CONFLICT(charge) DO UPDATE SET state='unknown',updated=excluded.updated",(charge['id'],cid,method,datetime.now().isoformat()))
            payment=gateway_request(cid,'POST','/payments',dict(customer=customer[0],billingType=method,value=charge['amount']/100,
                        dueDate=charge['due'],description=charge['description'],externalReference=reference))
        provider_id=payment.get('id','')
        if not re.fullmatch(r'pay_[A-Za-z0-9_]+',provider_id):
            raise GatewayError('Resposta inconclusiva do provedor. Consulte a conciliação.',True)
        invoice=payment.get('invoiceUrl','')
        parsed=urlparse(invoice)
        if parsed.scheme!='https' or not ((parsed.hostname or '').endswith('.asaas.com') or parsed.hostname=='asaas.com'):
            # Do not publish links outside the provider's known domain.
            invoice=''
        db().execute("INSERT INTO gateway_payments(charge,club,provider_id,invoice,state,method,updated) VALUES(?,?,?,?,'issued',?,?) ON CONFLICT(charge) DO UPDATE SET provider_id=excluded.provider_id,invoice=excluded.invoice,state='issued',updated=excluded.updated",(charge['id'],cid,provider_id,invoice,method,datetime.now().isoformat()))
        return 'Cobrança emitida. Abra a fatura do provedor para consultar o Pix ou boleto.'
    except GatewayError as error:
        if not error.uncertain:
            db().execute("UPDATE gateway_payments SET state='error' WHERE charge=? AND provider_id IS NULL",(charge['id'],))
        # Return instead of raising: preserve the unknown state after an ambiguous timeout.
        return str(error)


def flush_cancellations(cid):
    if not configured(cid):
        return 0
    pending=db().execute('SELECT p.* FROM gateway_cancellations q JOIN gateway_payments p ON p.charge=q.charge WHERE p.club=? LIMIT 20',(cid,)).fetchall()
    for payment in pending:
        if not payment['provider_id']:
            continue
        try:
            remote=gateway_request(cid,'GET','/payments/'+payment['provider_id'])
            if remote.get('status')=='RECEIVED':
                # A late payment cannot be treated as an unpaid cancellation.
                db().execute("UPDATE charges SET status='Paga',paid=? WHERE id=?",(datetime.now().isoformat(),payment['charge']))
                db().execute('DELETE FROM gateway_cancellations WHERE charge=?',(payment['charge'],))
                continue
            if remote.get('status')=='CONFIRMED':
                continue
            if not remote.get('deleted'):
                gateway_request(cid,'DELETE','/payments/'+payment['provider_id'])
            db().execute("UPDATE gateway_payments SET state='cancelled' WHERE charge=?",(payment['charge'],))
            db().execute('DELETE FROM gateway_cancellations WHERE charge=?',(payment['charge'],))
        except GatewayError:
            continue
    return db().execute('SELECT count(*) FROM gateway_cancellations q JOIN gateway_payments p ON p.charge=q.charge WHERE p.club=?',(cid,)).fetchone()[0]


def reconcile(cid):
    records=db().execute("SELECT c.*,p.provider_id,p.method,p.state FROM charges c JOIN gateway_payments p ON p.charge=c.id WHERE c.club=? AND (c.status='Aberta' OR p.state='unknown') LIMIT 50",(cid,)).fetchall()
    updated=0
    for charge in records:
        if not charge['provider_id']:
            issue(charge,charge['method'])
            continue
        try:
            payment=gateway_request(cid,'GET','/payments/'+charge['provider_id'])
            if payment.get('status')=='RECEIVED' and Decimal(str(payment.get('value')))*100==charge['amount']:
                db().execute("UPDATE charges SET status='Paga',paid=COALESCE(paid,?) WHERE id=?",(datetime.now().isoformat(),charge['id']))
                updated+=1
        except (GatewayError,InvalidOperation):
            continue
    pending=flush_cancellations(cid)
    return f'Conciliação concluída: {updated} recebimento(s) atualizado(s), {pending} cancelamento(s) ainda pendente(s).'


@payments.post('/webhooks/asaas/<int:cid>')
def webhook(cid):
    secret=os.environ.get(f'ASAAS_WEBHOOK_TOKEN_{cid}','')
    if not secret or not hmac.compare_digest(secret.encode(),request.headers.get('asaas-access-token','').encode()):
        abort(401)
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict) or not isinstance(payload.get('id'),str) or not isinstance(payload.get('payment'),dict):
        abort(400)
    event_id=payload['id']
    if len(event_id)>200:
        abort(400)
    payment=payload['payment']
    if not isinstance(payment.get('id'),str):
        abort(400)
    with db():
        db().execute('BEGIN IMMEDIATE')
        charge=db().execute('SELECT c.* FROM charges c JOIN gateway_payments p ON p.charge=c.id WHERE p.club=? AND p.provider_id=?',(cid,payment['id'])).fetchone()
        if not charge:
            # Retry later: the creation transaction may still be completing.
            return {'message':'Cobrança ainda não conciliada.'},409
        if db().execute('SELECT 1 FROM gateway_events WHERE club=? AND event_id=?',(cid,event_id)).fetchone():
            return {'message':'Evento já processado.'}
        event=payload.get('event')
        if event=='PAYMENT_RECEIVED':
            try:
                amount=Decimal(str(payment.get('value')))*100
            except InvalidOperation:
                abort(400)
            if not amount.is_finite() or amount!=charge['amount']:
                abort(400)
            previous=charge['status']
            db().execute("UPDATE charges SET status='Paga',paid=COALESCE(paid,?) WHERE id=?",(datetime.now().isoformat(),charge['id']))
            if previous!='Paga':
                db().execute('INSERT INTO notices(club,member,title,body,created) VALUES(?,?,?,?,?)',
                             (cid,charge['member'],'Pagamento recebido',charge['description']+(' · Recebido após cancelamento; procure a tesouraria.' if previous=='Cancelada' else ''),datetime.now().isoformat()))
        elif event=='PAYMENT_DELETED' and charge['status']=='Aberta':
            db().execute("UPDATE charges SET status='Cancelada' WHERE id=?",(charge['id'],))
            db().execute("UPDATE gateway_payments SET state='cancelled' WHERE charge=?",(charge['id'],))
            db().execute('DELETE FROM gateway_cancellations WHERE charge=?',(charge['id'],))
        db().execute('INSERT INTO gateway_events(club,event_id,created) VALUES(?,?,?)',(cid,event_id,datetime.now().isoformat()))
    return {'message':'Evento processado.'}

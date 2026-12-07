"""Fila local de comunicação; provedores são chamados apenas pelo processador explícito."""
import json
import os
import re
import smtplib
import ssl
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import current_app

from database import db


def timestamp():
    return datetime.now().isoformat(timespec='seconds')


def setting(name, cid, default=''):
    return os.environ.get(f'{name}_{cid}', default)


def phone_number(raw):
    number=re.sub(r'\D','',raw or '')
    if len(number) in (10,11):
        number='55'+number
    if re.fullmatch(r'[1-9][0-9]{10,14}',number):
        return number
    return ''


def valid_email(raw):
    return bool(re.fullmatch(r'[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+',raw or ''))


def channel_configuration(cid,channel,promotional=False):
    if channel=='email':
        mode=os.environ.get('CLUBES_EMAIL_MODE','file')
        if mode=='file':
            return True,'Arquivo .eml local (sem envio externo)'
        if mode=='smtp' and setting('SMTP_HOST',cid) and valid_email(setting('SMTP_FROM',cid)):
            return True,'SMTP configurado'
        return False,'Canal de e-mail desativado ou não configurado'
    template_key='WHATSAPP_MARKETING_TEMPLATE' if promotional else 'WHATSAPP_UTILITY_TEMPLATE'
    version=os.environ.get('WHATSAPP_GRAPH_VERSION','')
    enabled=(setting('WHATSAPP_TOKEN',cid) and re.fullmatch(r'[0-9]+',setting('WHATSAPP_PHONE_ID',cid))
             and re.fullmatch(r'v[0-9]+\.0',version)
             and re.fullmatch(r'[a-z0-9_]{1,512}',setting(template_key,cid)))
    return bool(enabled),'WhatsApp configurado' if enabled else 'WhatsApp ou modelo deste tipo de aviso não configurado'


def queue_notice(notice_id):
    record=db().execute('SELECT n.*,u.email,u.phone,u.status FROM notices n JOIN users u ON u.id=n.member WHERE n.id=?',(notice_id,)).fetchone()
    pref=db().execute('SELECT * FROM preferences WHERE member=?',(record['member'],)).fetchone()
    for channel in ('email','whatsapp'):
        recipient=record['email'] if channel=='email' else phone_number(record['phone'])
        opted_in=bool(pref and pref[channel+'_enabled'])
        state,reason='pending','Aguardando processamento'
        if not opted_in or (record['promotional'] and not pref['promotions']):
            state,reason='skipped','Canal desativado pelo associado'
        elif record['status'] not in ('ativo','pendente') or (record['promotional'] and record['status']!='ativo'):
            state,reason='skipped','Cadastro sem acesso para este aviso'
        elif not recipient or (channel=='email' and not valid_email(recipient)):
            state,reason='skipped','Contato ausente ou inválido'
        elif not channel_configuration(record['club'],channel,bool(record['promotional']))[0]:
            state,reason='blocked',channel_configuration(record['club'],channel,bool(record['promotional']))[1]
        db().execute('INSERT OR IGNORE INTO deliveries(notice,channel,recipient,state,reason,created,updated) VALUES(?,?,?,?,?,?,?)',
                     (notice_id,channel,recipient or '',state,reason,timestamp(),timestamp()))


def prepare_queue(cid=None):
    # Call before changing preferences: older notices keep their original channel decision.
    records=db().execute('SELECT id FROM notices n WHERE (? IS NULL OR club=?) AND (SELECT count(*) FROM deliveries d WHERE d.notice=n.id)<2',(cid,cid)).fetchall()
    for row in records:
        queue_notice(row['id'])
    return len(records)


def publish_notice(cid,mid,title,body,promotional=False):
    if promotional:
        pref=db().execute('SELECT promotions FROM preferences WHERE member=?',(mid,)).fetchone()
        if pref and not pref[0]:
            return None
    notice_id=db().execute('INSERT INTO notices(club,member,title,body,created,promotional) VALUES(?,?,?,?,?,?)',
                           (cid,mid,title,body,timestamp(),int(promotional))).lastrowid
    queue_notice(notice_id)
    return notice_id


class DeliveryFailure(Exception):
    def __init__(self,reason,uncertain=False,blocked=False):
        super().__init__(reason)
        self.uncertain,self.blocked=uncertain,blocked


def send_email(record):
    cid=record['club']
    mode=os.environ.get('CLUBES_EMAIL_MODE','file')
    message=EmailMessage()
    message['From']=setting('SMTP_FROM',cid,f'clube-{cid}@demo.invalid')
    message['To']=record['recipient']
    message['Subject']=' '.join(record['title'].splitlines())
    message['Date']=format_datetime(datetime.fromisoformat(record['notice_created']))
    message['Message-ID']=f'<clubes-delivery-{record["id"]}@local.invalid>'
    message.set_content(record['body'])
    if mode=='file':
        folder=Path(current_app.instance_path)/'mail-outbox'/f'clube-{cid}'
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/f'aviso-{record["id"]}.eml'
        content=message.as_bytes()
        try:
            with path.open('xb') as output:
                output.write(content)
        except FileExistsError:
            if path.read_bytes()!=content:
                raise DeliveryFailure('Arquivo local existente precisa de conferência antes de repetir') from None
        return 'file','Arquivo .eml gerado; mensagem não enviada',path.name
    if mode!='smtp':
        raise DeliveryFailure('E-mail desativado',blocked=True)
    try:
        port=int(setting('SMTP_PORT',cid,'587'))
        if not 1<=port<=65535:
            raise ValueError
    except ValueError:
        raise DeliveryFailure('Porta SMTP inválida',blocked=True) from None
    # SMTP_SSL on 465; all other ports require STARTTLS. No plaintext fallback.
    try:
        tls_context=ssl.create_default_context()
    except (ssl.SSLError,OSError):
        raise DeliveryFailure('Certificados TLS indisponíveis. Confira a instalação do servidor de e-mail',blocked=True) from None
    factory=smtplib.SMTP_SSL if port==465 else smtplib.SMTP
    try:
        options={'timeout':12}
        if port==465:
            options['context']=tls_context
        with factory(setting('SMTP_HOST',cid),port,**options) as smtp:
            if port!=465:
                smtp.starttls(context=tls_context)
            username=setting('SMTP_USER',cid)
            if username:
                smtp.login(username,setting('SMTP_PASSWORD',cid))
            smtp.send_message(message)
        return 'accepted','Aceito pelo servidor SMTP; entrega ao destinatário não confirmada',str(message['Message-ID'])
    except (smtplib.SMTPAuthenticationError,smtplib.SMTPRecipientsRefused,smtplib.SMTPSenderRefused,smtplib.SMTPDataError,smtplib.SMTPNotSupportedError):
        raise DeliveryFailure('SMTP recusou autenticação, destinatário ou mensagem. Confira a configuração') from None
    except (smtplib.SMTPException,OSError):
        raise DeliveryFailure('SMTP sem confirmação. Verifique no provedor antes de repetir',uncertain=True) from None


def send_whatsapp(record):
    cid=record['club']
    template_key='WHATSAPP_MARKETING_TEMPLATE' if record['promotional'] else 'WHATSAPP_UTILITY_TEMPLATE'
    preview=record['body'] if len(record['body'])<=550 else record['body'][:500]+'… Consulte a central de avisos.'
    parts=[record['name'][:60],record['title'][:100],preview]
    payload={'messaging_product':'whatsapp','to':record['recipient'],'type':'template',
             'template':{'name':setting(template_key,cid),'language':{'code':setting('WHATSAPP_LANGUAGE',cid,'pt_BR')},
                         'components':[{'type':'body','parameters':[{'type':'text','text':' '.join(value.split())} for value in parts]}]}}
    version=os.environ['WHATSAPP_GRAPH_VERSION']
    url=f'https://graph.facebook.com/{version}/{setting("WHATSAPP_PHONE_ID",cid)}/messages'
    req=Request(url,method='POST',data=json.dumps(payload).encode(),headers={
        'Authorization':'Bearer '+setting('WHATSAPP_TOKEN',cid),'Content-Type':'application/json'})
    try:
        with urlopen(req,timeout=12) as response:
            data=json.load(response)
        identifier=data['messages'][0]['id']
        if not isinstance(identifier,str) or not identifier:
            raise ValueError
        return 'accepted','Aceito pela Meta; entrega e leitura não confirmadas',identifier[:300]
    except HTTPError as error:
        raise DeliveryFailure('Meta recusou a solicitação. Confira token, modelo e conta',uncertain=error.code>=500) from None
    except (URLError,OSError,ValueError,KeyError,IndexError,TypeError):
        raise DeliveryFailure('WhatsApp sem confirmação. Verifique no provedor antes de repetir',uncertain=True) from None


def process_queue(cid=None,limit=50):
    if not isinstance(limit,int) or not 1<=limit<=200:
        raise ValueError('Limite de processamento deve estar entre 1 e 200.')
    with db():
        prepare_queue(cid)
        cutoff=(datetime.now()-timedelta(minutes=10)).isoformat(timespec='seconds')
        db().execute("UPDATE deliveries SET state='unknown',reason='Processamento interrompido. Confira o provedor antes de repetir',updated=? WHERE state='processing' AND updated<? AND notice IN (SELECT id FROM notices WHERE ? IS NULL OR club=?)",(timestamp(),cutoff,cid,cid))
    ids=db().execute("SELECT d.id FROM deliveries d JOIN notices n ON n.id=d.notice WHERE d.state='pending' AND (? IS NULL OR n.club=?) ORDER BY d.id LIMIT ?",(cid,cid,limit)).fetchall()
    result={'file':0,'accepted':0,'skipped':0,'blocked':0,'error':0,'unknown':0}
    for row in ids:
        with db():
            claimed=db().execute("UPDATE deliveries SET state='processing',attempts=attempts+1,updated=? WHERE id=? AND state='pending'",(timestamp(),row['id'])).rowcount
        if not claimed:
            continue
        record=dict(db().execute('SELECT d.*,n.club,n.member,n.title,n.body,n.promotional,n.created AS notice_created,u.name,u.email,u.phone,u.status FROM deliveries d JOIN notices n ON n.id=d.notice JOIN users u ON u.id=n.member WHERE d.id=?',(row['id'],)).fetchone())
        pref=db().execute('SELECT * FROM preferences WHERE member=?',(record['member'],)).fetchone()
        current_recipient=record['email'] if record['channel']=='email' else phone_number(record['phone'])
        state,reason,provider_id='skipped','Canal desativado ou cadastro sem acesso',None
        allowed=(pref and pref[record['channel']+'_enabled'] and (not record['promotional'] or pref['promotions'])
                 and record['status'] in ('ativo','pendente') and (not record['promotional'] or record['status']=='ativo'))
        if allowed and current_recipient!=record['recipient']:
            reason='Contato alterado após a criação do aviso; envio cancelado'
        elif allowed:
            enabled,reason=channel_configuration(record['club'],record['channel'],bool(record['promotional']))
            state='blocked'
            if enabled:
                try:
                    state,reason,provider_id=send_email(record) if record['channel']=='email' else send_whatsapp(record)
                except DeliveryFailure as error:
                    state='unknown' if error.uncertain else 'blocked' if error.blocked else 'error'
                    reason=str(error)
                except (ValueError,TypeError):
                    state,reason='error','Confira os dados e a configuração do canal'
                except OSError:
                    state,reason='error','Não foi possível gravar a mensagem local'
        with db():
            db().execute('UPDATE deliveries SET state=?,reason=?,provider_id=?,updated=? WHERE id=? AND state=\'processing\'',(state,reason,provider_id,timestamp(),row['id']))
        result[state]+=1
    return result


def retry_failed(cid):
    return db().execute("UPDATE deliveries SET state='pending',reason='Nova tentativa solicitada pela equipe',updated=? WHERE state IN ('blocked','error') AND notice IN (SELECT id FROM notices WHERE club=?)",(timestamp(),cid)).rowcount

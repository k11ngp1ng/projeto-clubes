"""Parcelas e renovação com consentimento explícito, sem chamadas ao gateway."""
import calendar
import json
from datetime import date, datetime

from communications import publish_notice
from database import db


def add_months(day,count):
    month=day.year*12+day.month-1+count
    year,month=divmod(month,12)
    return date(year,month+1,min(day.day,calendar.monthrange(year,month+1)[1]))


def create_installments(contract):
    first=date.fromisoformat(contract['first_due'])
    for index in range(12):
        due=add_months(first,index).isoformat()
        legacy=db().execute('SELECT 1 FROM dues WHERE member=? AND period=?',(contract['member'],due[:7])).fetchone()
        if not legacy:
            db().execute('INSERT OR IGNORE INTO charges(club,member,description,amount,due,contract,installment) VALUES(?,?,?,?,?,?,?)',
                         (contract['club'],contract['member'],f'Contrato #{contract["id"]} · {index+1}/12',contract['amount'],due,contract['id'],index+1))


def renew_expired(today=None):
    # The caller holds BEGIN IMMEDIATE, shared with monthly generation.
    today=today or date.today()
    candidates=db().execute("SELECT c.* FROM contracts c JOIN users u ON u.id=c.member WHERE c.status='Aprovado' AND c.auto_renew=1 AND c.renewal_consent IS NOT NULL AND c.ends<=? AND u.status='ativo' ORDER BY c.id",(today.isoformat(),)).fetchall()
    renewed=0
    for old in candidates:
        if db().execute('SELECT 1 FROM contracts WHERE renewed_from=?',(old['id'],)).fetchone():
            continue
        if db().execute("SELECT 1 FROM contracts WHERE member=? AND id!=? AND status IN ('Proposta','Aceito','Aprovado')",(old['member'],old['id'])).fetchone():
            continue
        # Do not charge retroactively for time when the routine was unavailable.
        first=max(date.fromisoformat(old['ends']),today)
        end=add_months(first,12).isoformat()
        stamp=datetime.now().isoformat(timespec='seconds')
        new_id=db().execute("INSERT INTO contracts(club,member,status,amount,first_due,terms,created,accepted,approved,ends,auto_renew,renewal_consent,renewed_from) VALUES(?,?,'Aprovado',?,?,?,?,?,?,?,1,?,?)",
             (old['club'],old['member'],old['amount'],first.isoformat(),old['terms'],stamp,old['renewal_consent'],stamp,end,old['renewal_consent'],old['id'])).lastrowid
        db().execute("UPDATE contracts SET status='Encerrado',auto_renew=0 WHERE id=?",(old['id'],))
        new=dict(db().execute('SELECT * FROM contracts WHERE id=?',(new_id,)).fetchone())
        create_installments(new)
        db().execute('INSERT INTO audit(club,actor,action,target,created,details) VALUES(?,NULL,?,?,?,?)',
                     (old['club'],'renovacao-automatica',str(new_id),stamp,json.dumps({'anterior':old['id'],'consentimento':old['renewal_consent'],'valor_centavos':old['amount']},ensure_ascii=False)))
        publish_notice(old['club'],old['member'],'Contrato renovado automaticamente',f'Contrato #{new_id}, com o mesmo valor e termos aceitos. Consulte a nova vigência e as parcelas na área de contratos.')
        renewed+=1
    return renewed

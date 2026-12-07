"""Rotinas idempotentes e backup verificado para a instalação local."""
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from database import db
from communications import publish_notice as notify
from contracts_service import renew_expired


def backup_database(source, destination):
    source, destination=Path(source).resolve(),Path(destination).resolve()
    if not source.is_file() or source==destination or destination.exists():
        raise ValueError('Informe um banco existente e um destino novo para o backup.')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as origin:
        with closing(sqlite3.connect(destination)) as target:
            origin.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise RuntimeError('O backup não passou na verificação de integridade.')
    return destination


def run_jobs():
    period=date.today().strftime('%Y-%m')
    upcoming=(date.today()+timedelta(days=3)).isoformat()
    generated=reminders=0
    with db():
        db().execute('BEGIN IMMEDIATE')
        renewed=renew_expired()
        for club in db().execute('SELECT id,fee FROM clubs').fetchall():
            generated+=db().execute("""INSERT INTO dues(member,period,amount)
                SELECT id,?,? FROM users WHERE club=? AND role='associado' AND status='ativo'
                AND NOT EXISTS(SELECT 1 FROM charges c WHERE c.member=users.id AND c.contract IS NOT NULL AND substr(c.due,1,7)=? AND c.status!='Cancelada')
                ON CONFLICT(member,period) DO NOTHING""",(period,club['fee'],club['id'],period)).rowcount
            due=db().execute("SELECT * FROM charges WHERE club=? AND due=? AND status='Aberta'",(club['id'],upcoming)).fetchall()
            for charge in due:
                key='charge-reminder:'+str(charge['id'])
                if db().execute('INSERT OR IGNORE INTO reminder_keys(member,key) VALUES(?,?)',(charge['member'],key)).rowcount:
                    notify(club['id'],charge['member'],'Cobrança vencendo em 3 dias',charge['description']+' · '+charge['due'])
                    reminders+=1
            rules=db().execute('SELECT due_day FROM club_rules WHERE club=?',(club['id'],)).fetchone()
            target=date.fromisoformat(upcoming)
            if target.day==rules['due_day']:
                for due in db().execute("SELECT d.id,d.member FROM dues d JOIN users u ON u.id=d.member WHERE u.club=? AND d.period=? AND d.paid IS NULL",(club['id'],target.strftime('%Y-%m'))).fetchall():
                    if db().execute('INSERT OR IGNORE INTO reminder_keys(member,key) VALUES(?,?)',(due['member'],'due-reminder:'+str(due['id']))).rowcount:
                        notify(club['id'],due['member'],'Mensalidade vencendo em 3 dias',target.strftime('%m/%Y'))
                        reminders+=1
    return {'generated':generated,'reminders':reminders,'renewed':renewed}

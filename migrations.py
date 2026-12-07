"""Migração aditiva, com cópia do banco anterior e verificação de referências."""
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path


def upgrade(con, folder):
    if con.execute('PRAGMA user_version').fetchone()[0] >= 1:
        upgrade_payments(con)
        upgrade_jobs(con)
        upgrade_communications(con, folder)
        upgrade_members(con, folder)
        return
    if con.execute('SELECT 1 FROM clubs LIMIT 1').fetchone():
        with closing(sqlite3.connect(folder / 'backup-antes-modulos-v1.sqlite')) as backup:
            con.backup(backup)
    definition = con.execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()[0]
    con.execute('PRAGMA foreign_keys=OFF')
    try:
        with con:
            con.execute('BEGIN IMMEDIATE')
            if "'portaria'" not in definition:
                definition = re.sub(r'CREATE TABLE\s+(?:"users"|users)', 'CREATE TABLE users_migration', definition, count=1)
                definition = definition.replace("'associado'", "'associado','portaria'")
                con.execute(definition)
                con.execute('INSERT INTO users_migration SELECT * FROM users')
                con.execute('DROP TABLE users')
                con.execute('ALTER TABLE users_migration RENAME TO users')
            # Execute statements separately: executescript would commit this transaction.
            for statement in Path(__file__).with_name('extended.sql').read_text(encoding='utf-8').split(';'):
                if statement.strip():
                    con.execute(statement)
            additions = {
                'bookings': [('space', 'INTEGER REFERENCES spaces')],
                'events': [('ends', 'TEXT'), ('space', 'INTEGER REFERENCES spaces'),
                           ('capacity', 'INTEGER NOT NULL DEFAULT 100'), ('fee', 'INTEGER NOT NULL DEFAULT 0'),
                           ('cancel_hours', 'INTEGER NOT NULL DEFAULT 24'), ('cancelled', 'INTEGER NOT NULL DEFAULT 0'),
                           ('description', "TEXT NOT NULL DEFAULT ''")],
            }
            for table, columns in additions.items():
                current = {row[1] for row in con.execute(f'PRAGMA table_info({table})')}
                for name, sql in columns:
                    if name not in current:
                        con.execute(f'ALTER TABLE {table} ADD COLUMN {name} {sql}')
            for club in con.execute('SELECT id FROM clubs').fetchall():
                con.execute("INSERT OR IGNORE INTO spaces(club,name,kind,capacity,cancel_hours) VALUES(?,'Salão social','Salão',100,0)", (club[0],))
                con.execute('INSERT OR IGNORE INTO club_rules(club) VALUES(?)', (club[0],))
            con.execute('UPDATE bookings SET space=(SELECT id FROM spaces WHERE spaces.club=bookings.club ORDER BY id LIMIT 1) WHERE space IS NULL')
            for event in con.execute('SELECT id,starts FROM events WHERE ends IS NULL').fetchall():
                end = (datetime.fromisoformat(event[1]) + timedelta(hours=3)).isoformat(timespec='minutes')
                con.execute('UPDATE events SET ends=? WHERE id=?', (end,event[0]))
            if con.execute('PRAGMA foreign_key_check').fetchone():
                raise RuntimeError('A migração encontrou uma referência inválida. Banco anterior preservado no backup.')
            con.execute('PRAGMA user_version=1')
    finally:
        con.execute('PRAGMA foreign_keys=ON')
    upgrade_payments(con)
    upgrade_jobs(con)
    upgrade_communications(con, folder)
    upgrade_members(con, folder)


def upgrade_payments(con):
    if con.execute('PRAGMA user_version').fetchone()[0] >= 2:
        return
    # The script includes a trigger body, so it is executed as a transaction script.
    con.executescript('BEGIN IMMEDIATE;\n'+Path(__file__).with_name('payments.sql').read_text(encoding='utf-8')+'\nPRAGMA user_version=2;\nCOMMIT;')


def upgrade_jobs(con):
    if con.execute('PRAGMA user_version').fetchone()[0]>=3:
        return
    with con:
        con.execute('CREATE TABLE IF NOT EXISTS reminder_keys(member INTEGER NOT NULL REFERENCES users,key TEXT NOT NULL,PRIMARY KEY(member,key))')
        con.execute('PRAGMA user_version=3')


def upgrade_communications(con, folder):
    if con.execute('PRAGMA user_version').fetchone()[0]>=4:
        return
    backup_path=folder/'backup-antes-comunicacao-v4.sqlite'
    if not backup_path.exists():
        with closing(sqlite3.connect(backup_path)) as backup:
            con.backup(backup)
    with con:
        con.execute('BEGIN IMMEDIATE')
        additions={
            'contracts': [('auto_renew','INTEGER NOT NULL DEFAULT 0'),('renewal_consent','TEXT'),
                          ('renewed_from','INTEGER REFERENCES contracts')],
            'preferences': [('email_enabled','INTEGER NOT NULL DEFAULT 0'),('whatsapp_enabled','INTEGER NOT NULL DEFAULT 0')],
        }
        for table,columns in additions.items():
            existing={row[1] for row in con.execute(f'PRAGMA table_info({table})')}
            for name,definition in columns:
                if name not in existing:
                    con.execute(f'ALTER TABLE {table} ADD COLUMN {name} {definition}')
        con.execute('CREATE UNIQUE INDEX IF NOT EXISTS contracts_renewed_from ON contracts(renewed_from) WHERE renewed_from IS NOT NULL')
        con.execute("""CREATE TABLE IF NOT EXISTS deliveries (
            id INTEGER PRIMARY KEY, notice INTEGER NOT NULL REFERENCES notices,
            channel TEXT NOT NULL CHECK(channel IN ('email','whatsapp')),
            recipient TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','processing','file','accepted','skipped','blocked','error','unknown')),
            reason TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0,
            created TEXT NOT NULL, updated TEXT NOT NULL, provider_id TEXT,
            UNIQUE(notice,channel))""")
        con.execute('CREATE INDEX IF NOT EXISTS deliveries_pending ON deliveries(state,id)')
        if con.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('Referência inválida ao atualizar comunicação e renovação.')
        con.execute('PRAGMA user_version=4')


def upgrade_members(con, folder):
    if con.execute('PRAGMA user_version').fetchone()[0]>=5:
        return
    backup_path=folder/'backup-antes-area-socio-v5.sqlite'
    if not backup_path.exists():
        with closing(sqlite3.connect(backup_path)) as backup:
            con.backup(backup)
    with con:
        con.execute('BEGIN IMMEDIATE')
        columns={row[1] for row in con.execute('PRAGMA table_info(dependents)')}
        if 'active' not in columns:
            con.execute('ALTER TABLE dependents ADD COLUMN active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))')
        con.execute('PRAGMA user_version=5')

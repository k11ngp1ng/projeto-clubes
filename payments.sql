CREATE TABLE IF NOT EXISTS gateway_customers (
 member INTEGER PRIMARY KEY REFERENCES users, provider_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gateway_payments (
 charge INTEGER PRIMARY KEY REFERENCES charges, club INTEGER NOT NULL REFERENCES clubs,
 provider_id TEXT UNIQUE, invoice TEXT, state TEXT NOT NULL DEFAULT 'new', method TEXT NOT NULL,
 updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gateway_events (
 club INTEGER NOT NULL REFERENCES clubs, event_id TEXT NOT NULL, created TEXT NOT NULL,
 PRIMARY KEY(club,event_id)
);
CREATE TABLE IF NOT EXISTS gateway_cancellations (
 charge INTEGER PRIMARY KEY REFERENCES charges, created TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS queue_payment_cancellation AFTER UPDATE OF status ON charges
WHEN NEW.status='Cancelada' AND OLD.status!='Cancelada'
BEGIN
 INSERT OR IGNORE INTO gateway_cancellations(charge,created)
 SELECT NEW.id,datetime('now') WHERE EXISTS(SELECT 1 FROM gateway_payments WHERE charge=NEW.id);
END;

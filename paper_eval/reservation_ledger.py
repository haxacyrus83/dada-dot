"""Research fixture ledger only: durable atomic reservations, no trading or production activation."""
import sqlite3,json
from decimal import Decimal as D
from datetime import datetime,timezone
from evaluator import Risk,ZERO,dec
class FixtureLedger:
    def __init__(self,path):
        self.db=sqlite3.connect(path,timeout=10,isolation_level=None)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS exposure(cohort TEXT,portfolio TEXT,trade_id TEXT,groups_json TEXT,amount TEXT,status TEXT,details TEXT,PRIMARY KEY(cohort,portfolio,trade_id));
        CREATE TABLE IF NOT EXISTS halts(cohort TEXT,portfolio TEXT,reason TEXT,PRIMARY KEY(cohort,portfolio,reason));
        """)
    def close(self):self.db.close()
    def reserve(self,cohort,portfolio,trade_id,groups,amount,risk,*,day_start,peak,details):
        """Atomically reserve a synthetic paper fixture; no real/approved profile."""
        if not isinstance(details,dict) or details.get('test_only') is not True:raise ValueError('FIXTURE_ONLY')
        if portfolio not in ('DADA','ASTRA','CONSENSUS') or not all(isinstance(s,str) and s for s in (cohort,trade_id)):raise ValueError('INVALID_SCOPE')
        if not isinstance(groups,(tuple,list)) or not groups or any(not isinstance(g,str) or not g for g in groups):raise ValueError('GROUP_UNKNOWN')
        groups=sorted(set(groups));amount=dec(amount);day_start=dec(day_start);peak=dec(peak)
        risk.validate()
        if min(amount,day_start,peak)<=ZERO or peak<risk.equity:raise ValueError('RISK_INVALID')
        scope=(cohort,portfolio);k=(*scope,trade_id)
        details_json=json.dumps(details,sort_keys=True,separators=(',',':'))
        gj=json.dumps(groups,separators=(',',':'))
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old=self.db.execute('SELECT groups_json,amount,status,details FROM exposure WHERE cohort=? AND portfolio=? AND trade_id=?',k).fetchone()
            if old:
                if old[0]!=gj or dec(old[1])!=amount or old[3]!=details_json:raise ValueError('CONFLICTING_TRADE_ID')
                self.db.commit();return 'DUPLICATE'
            if risk.equity<=day_start*(1-risk.daily_loss):self.db.execute('INSERT OR IGNORE INTO halts VALUES(?,?,?)',(*scope,'DAILY'))
            if risk.equity<=peak*(1-risk.drawdown):self.db.execute('INSERT OR IGNORE INTO halts VALUES(?,?,?)',(*scope,'DRAWDOWN'))
            if self.db.execute('SELECT 1 FROM halts WHERE cohort=? AND portfolio=?',scope).fetchone():
                self.db.commit();return 'RISK_HALTED'
            rs=self.db.execute("SELECT groups_json,amount,status FROM exposure WHERE cohort=? AND portfolio=? AND status IN ('OPEN','UNCERTAIN')",scope).fetchall()
            if any(row[2]=='UNCERTAIN' for row in rs):
                self.db.commit();return 'RECONCILIATION_REQUIRED'
            total=sum((dec(row[1]) for row in rs),ZERO)
            caps=[risk.equity*risk.per_setup,risk.equity*risk.max_open-total,risk.equity-day_start*(1-risk.daily_loss)-total,risk.equity-peak*(1-risk.drawdown)-total]
            for g in groups:caps.append(risk.equity*risk.max_group-sum((dec(row[1]) for row in rs if g in json.loads(row[0])),ZERO))
            if amount>max(ZERO,min(caps)):
                self.db.commit();return 'RISK_TOO_SMALL'
            self.db.execute('INSERT INTO exposure VALUES(?,?,?,?,?,?,?)',(*k,gj,str(amount),'OPEN',details_json))
            self.db.commit();return 'RESERVED'
        except BaseException:self.db.rollback();raise
    def mark_uncertain(self,cohort,portfolio,trade_id):
        # Exposure and original details remain unchanged. No blind release on recovery.
        with self.db:
            n=self.db.execute("UPDATE exposure SET status='UNCERTAIN' WHERE cohort=? AND portfolio=? AND trade_id=? AND status='OPEN'",(cohort,portfolio,trade_id)).rowcount
        return n==1
    def rows(self,cohort,portfolio):
        return [dict(trade_id=r[0],amount=r[1],status=r[2],details=json.loads(r[3])) for r in self.db.execute('SELECT trade_id,amount,status,details FROM exposure WHERE cohort=? AND portfolio=? ORDER BY trade_id',(cohort,portfolio))]

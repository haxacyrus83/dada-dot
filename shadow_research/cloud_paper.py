#!/usr/bin/env python3
"""Public offline synthetic paper evaluator. No network, broker, wallet, or real/demo order API."""
from __future__ import annotations
import argparse, contextlib, datetime as dt, gzip, hashlib, json, math, sqlite3, sys
from pathlib import Path
UTC=dt.timezone.utc
HERE=Path(__file__).resolve().parent
DB=HERE/'cloud_paper.sqlite3'
NATIVE={'EURUSD':'EURUSD','XAUUSD':'XAUUSD','BTCUSD':'BTCUSD','US30':'US30','BRENT':'BRENT','WTI':'WTI','DXY':'DXY'}
MAX_GAP=20.0
def now():return dt.datetime.now(UTC)
def iso(t=None):return (t or now()).isoformat()
def stamp(x):
    v=dt.datetime.fromisoformat(x.replace('Z','+00:00'))
    if v.tzinfo is None:raise ValueError('UTC offset required')
    return v.astimezone(UTC)
def secs(a,b):return (stamp(a)-stamp(b)).total_seconds()
def dump(x):return json.dumps(x,ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(',',':'))
def con(path=DB):
    c=sqlite3.connect(path,timeout=10);c.row_factory=sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript('''CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,val TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS transfers(hash TEXT PRIMARY KEY,received TEXT,nframes INT,first_seq INT,last_seq INT,source TEXT);
    CREATE TABLE IF NOT EXISTS frames(seq INTEGER PRIMARY KEY,captured TEXT,payload TEXT,received TEXT);
    CREATE TABLE IF NOT EXISTS quotes(seq INTEGER,market TEXT,captured TEXT,quote_utc TEXT,bid REAL,ask REAL,PRIMARY KEY(seq,market));
    CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,payload TEXT,received TEXT);
    CREATE TABLE IF NOT EXISTS decisions(id TEXT PRIMARY KEY,payload TEXT,received TEXT);
    CREATE TABLE IF NOT EXISTS signals(id TEXT PRIMARY KEY,received TEXT,payload TEXT);
    CREATE TABLE IF NOT EXISTS paper(id TEXT PRIMARY KEY,market TEXT,state TEXT,last_sample TEXT,last_seq INT,entered TEXT,entry REAL,closed TEXT,exit REAL,reason TEXT,after_spread_bps REAL,known_fee_bps REAL);''')
    c.execute("INSERT OR IGNORE INTO meta VALUES('started',?)",(iso(),));c.commit();return c
def start(c):return c.execute("SELECT val FROM meta WHERE key='started'").fetchone()[0]
def same_insert(c,table,key,payload,received):
    old=c.execute(f'SELECT payload FROM {table} WHERE id=?',(key,)).fetchone()
    p=dump(payload)
    if old:
        if old[0]!=p:raise ValueError('immutable record conflict '+key)
        return
    c.execute(f'INSERT INTO {table}(id,payload,received) VALUES(?,?,?)',(key,p,received))
def valid_quote(q,k,captured):
    try:
        b,a=float(q['bid']),float(q['ask'])
        return q['symbol']==NATIVE[k] and q['source']=='SYNTHETIC_OFFLINE_FIXTURE' and q['status']=='synthetic' and 0<b<=a and math.isfinite(b) and math.isfinite(a) and -3<=secs(captured,q['quote_utc'])<=15
    except (ValueError,TypeError,KeyError):return False
def valid_signal(x):
    try:
        side=x['direction'];sid=x['signal_id']
        return x['symbol'] in NATIVE and sid.startswith('DADA-') and 'TEST' not in sid.upper() and side in ('BUY','SELL','WAIT') and (side=='WAIT' or (x['order_type'] in ('MARKET',side+'_LIMIT',side+'_STOP') and all(type(x.get(k)) in (int,float) and math.isfinite(x[k]) and x[k]>0 for k in ('entry','sl','tp')) and (x['sl']<x['entry']<x['tp'] if side=='BUY' else x['tp']<x['entry']<x['sl'])))
    except (ValueError,TypeError,KeyError):return False
def ingest(c,b):
    if b.get('schema')!='DADA_CLOUD_FEED_V1' or b.get('source')!='DaDa-DoT-synthetic-only':raise ValueError('unknown source/schema')
    tx=iso();blob=dump(b);h=hashlib.sha256(blob.encode()).hexdigest()
    if c.execute('SELECT 1 FROM transfers WHERE hash=?',(h,)).fetchone():return dict(status='duplicate',sha256=h)
    c.execute('BEGIN IMMEDIATE')
    try:
        highest=c.execute('SELECT COALESCE(MAX(seq),0) FROM frames').fetchone()[0]
        for f in sorted(b.get('frames',[]),key=lambda q:q['seq']):
            seq=f['seq'];captured=f['captured_utc'];stamp(captured)
            if type(seq) is not int or seq<1 or secs(captured,tx)>10:raise ValueError('invalid frame')
            row=c.execute('SELECT payload FROM frames WHERE seq=?',(seq,)).fetchone()
            if row:
                if row[0]!=dump(f):raise ValueError('sequence conflict')
                continue
            if seq!=highest+1:raise ValueError('non-contiguous transfer; request missing sequence first')
            c.execute('INSERT INTO frames VALUES(?,?,?,?)',(seq,captured,dump(f),tx));highest=seq
            for k,q in f.get('quotes',{}).items():
                if k in NATIVE and valid_quote(q,k,captured):
                    c.execute('INSERT INTO quotes VALUES(?,?,?,?,?,?)',(seq,k,captured,q['quote_utc'],float(q['bid']),float(q['ask'])))
        for e in b.get('events',[]):
            if e.get('market_key') not in NATIVE or e.get('symbol')!=NATIVE[e['market_key']] or e.get('type')!='CROSS':continue
            stamp(e['utc']);same_insert(c,'events',e['event_id'],e,tx)
        for d in b.get('decisions',[]):
            if d.get('market') not in NATIVE or d.get('decision') not in ('WAIT','BUY','SELL','RETIRED','STALE'):continue
            same_insert(c,'decisions',d['id'],d,tx)
        for s in b.get('signals',[]):
            # Explicitly sanitized export of local display-only records.
            x=s['payload'];received=s['received'];stamp(received);stamp(x['expiry'])
            if s.get('delivery')!='Display only' or not valid_signal(x):continue
            sid=x['signal_id'];old=c.execute('SELECT payload,received FROM signals WHERE id=?',(sid,)).fetchone()
            if old:
                if old[0]!=dump(x) or old[1]!=received:raise ValueError('signal conflict')
                continue
            c.execute('INSERT INTO signals VALUES(?,?,?)',(sid,received,dump(x)))
            if x['direction']!='WAIT' and secs(received,start(c))>=0:
                c.execute('INSERT INTO paper(id,market,state,last_sample,last_seq) VALUES(?,?,?,?,0)',(sid,x['symbol'],'PENDING_SAMPLE',received))
        n=len(b.get('frames',[]));seqs=[f['seq'] for f in b.get('frames',[])]
        c.execute('INSERT INTO transfers VALUES(?,?,?,?,?,?)',(h,tx,n,min(seqs) if seqs else None,max(seqs) if seqs else None,b['source']))
        evaluate(c)
        c.commit()
    except Exception:c.rollback();raise
    return dict(status='accepted',sha256=h,received_utc=tx,nframes=n,last_seq=max(seqs) if seqs else None)
def finish(c,sid,state,when,p=None,reason=None,bps=None,fee=None):
    c.execute('UPDATE paper SET state=?,closed=?,exit=?,reason=?,after_spread_bps=?,known_fee_bps=? WHERE id=?',(state,when,p,reason,bps,fee,sid))
def evaluate(c):
    # Only use a contiguous forward sequence. Sparse/delayed upload is distinguished from missing observations.
    # Batches must be delivered in sequence; gaps invalidate paper candidates instead of inferring fills.
    newest=c.execute('SELECT MAX(captured) FROM frames').fetchone()[0]
    for row in c.execute("SELECT p.*,s.payload,s.received FROM paper p JOIN signals s USING(id) WHERE state IN ('PENDING_SAMPLE','OPEN_SAMPLE')").fetchall():
        r=dict(row);x=json.loads(r['payload']);sid=r['id'];side=x['direction']
        qs=c.execute('SELECT * FROM quotes WHERE market=? AND seq>? AND captured>=? ORDER BY seq',(r['market'],r['last_seq'],r['received'])).fetchall()
        for q in qs:
            t=q['captured'];b,a=q['bid'],q['ask']
            if secs(q['quote_utc'],r['received'])<0:continue
            if secs(t,r['last_sample'])<0:continue
            if secs(t,r['last_sample'])>MAX_GAP:
                finish(c,sid,'UNCERTAIN',t,reason='missing observations >20s');r['state']='UNCERTAIN';break
            c.execute('UPDATE paper SET last_sample=?,last_seq=? WHERE id=?',(t,q['seq'],sid));r.update(last_sample=t,last_seq=q['seq'])
            due=secs(t,x['expiry'])>=0
            if r['state']=='PENDING_SAMPLE':
                if due:finish(c,sid,'EXPIRED_UNFILLED',t,reason='no observed crossing before expiry');r['state']='EXPIRED_UNFILLED';break
                p=a if side=='BUY' else b;e=x['entry'];ty=x['order_type']
                if not (ty=='MARKET' or (ty=='BUY_LIMIT' and p<=e) or (ty=='SELL_LIMIT' and p>=e) or (ty=='BUY_STOP' and p>=e) or (ty=='SELL_STOP' and p<=e)):continue
                entry=e if ty.endswith('_LIMIT') else p
                c.execute("UPDATE paper SET state='OPEN_SAMPLE',entered=?,entry=? WHERE id=?",(t,entry,sid));r.update(state='OPEN_SAMPLE',entry=entry)
            mark=b if side=='BUY' else a
            stop=mark<=x['sl'] if side=='BUY' else mark>=x['sl']
            target=mark>=x['tp'] if side=='BUY' else mark<=x['tp']
            if stop or target or due:
                p=mark if stop or not target else x['tp']
                bps=(p-r['entry'])*(1 if side=='BUY' else -1)/r['entry']*10000
                fee=25/r['entry']*10000 if r['market']=='BTCUSD' else 0
                finish(c,sid,'CLOSED_SAMPLE',t,p,'SL' if stop else 'TP' if target else 'PAPER_TIME_EXIT',bps,fee);r['state']='CLOSED_SAMPLE';break
        if r['state'] in ('PENDING_SAMPLE','OPEN_SAMPLE') and newest and secs(newest,r['last_sample'])>MAX_GAP:finish(c,sid,'UNCERTAIN',newest,reason='feed gap; no evidence of fill/exit')
def report(c):
    latest=c.execute('SELECT * FROM frames ORDER BY seq DESC LIMIT 1').fetchone()
    tx=c.execute('SELECT * FROM transfers ORDER BY rowid DESC LIMIT 1').fetchone()
    paper=[dict(r) for r in c.execute('SELECT * FROM paper ORDER BY id')]
    return dict(service='DaDa Cloud Paper Demo',mode='PAPER_ONLY_BATCH_REPLAY',started_utc=start(c),updated_utc=iso(),transfers=c.execute('SELECT COUNT(*) FROM transfers').fetchone()[0],
                frame_count=c.execute('SELECT COUNT(*) FROM frames').fetchone()[0],quote_count=c.execute('SELECT COUNT(*) FROM quotes').fetchone()[0],events=c.execute('SELECT COUNT(*) FROM events').fetchone()[0],decisions=c.execute('SELECT COUNT(*) FROM decisions').fetchone()[0],
                last_seq=latest['seq'] if latest else 0,last_captured_utc=latest['captured'] if latest else None,feed_age_s=secs(iso(),latest['captured']) if latest else None,
                last_transfer=dict(tx) if tx else None,per_market={k:c.execute('SELECT COUNT(*) FROM quotes WHERE market=?',(k,)).fetchone()[0] for k in NATIVE},
                paper=paper,paper_count=len(paper),note='Cloud batch replay of observed local bid/ask only. Not a real-time stream, MT5 account or native broker order. No invented outcomes during gaps. No claim of profit.')
def main():
    a=argparse.ArgumentParser();a.add_argument('mode',choices=['init','ingest','status']);a.add_argument('--file');args=a.parse_args()
    with contextlib.closing(con()) as c:
        if args.mode=='ingest':
            p=Path(args.file)
            with (gzip.open(p,'rt',encoding='utf8') if p.suffix=='.gz' else p.open(encoding='utf8')) as f:b=json.load(f)
            print(dump(ingest(c,b)))
            # The cloud shadow trigger detector only reads committed observed frames.
            # No external event delivery or order actions are connected.
            import cloud_triggers
            if 'rule_snapshot' in b or cloud_triggers.DB.exists():
                with contextlib.closing(cloud_triggers.con()) as tc:
                    if 'rule_snapshot' in b:cloud_triggers.install(tc,b['rule_snapshot'])
                    cloud_triggers.scan(tc)
                    tr=cloud_triggers.report(tc)
                    (HERE/'trigger_status.json').write_text(json.dumps(tr,indent=2),encoding='utf8')
                    print(dump(dict(cloud_triggers_configured=tr['configured'],states=tr['states'],events=len(tr['events']),wake_route=tr['wake_route'])))
        r=report(c);(HERE/'status.json').write_text(json.dumps(r,indent=2),encoding='utf8');print(dump(r))
if __name__=='__main__':main()


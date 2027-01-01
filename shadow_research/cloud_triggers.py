#!/usr/bin/env python3
"""Observation-only 14-level shadow trigger evaluator, no email/order/wake API."""
from __future__ import annotations
import argparse, contextlib, datetime as dt, gzip, hashlib, json, math, sqlite3
from pathlib import Path
UTC=dt.timezone.utc
HERE=Path(__file__).resolve().parent
DB=HERE/'cloud_triggers.sqlite3'
FEED=HERE/'cloud_paper.sqlite3'
NATIVE={'EURUSD':'EURUSD','XAUUSD':'XAUUSD','BTCUSD':'BTCUSD','US30':'US30','BRENT':'BRENT','WTI':'WTI','DXY':'DXY'}
MAX_GAP=15
def stamp(x):
    t=dt.datetime.fromisoformat(x.replace('Z','+00:00'))
    if t.tzinfo is None:raise ValueError('UTC offset required')
    return t.astimezone(UTC)
def iso(t=None):return (t or dt.datetime.now(UTC)).isoformat()
def seconds(a,b):return (stamp(a)-stamp(b)).total_seconds()
def dump(x):return json.dumps(x,ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(',',':'))
def con(path=DB):
    c=sqlite3.connect(path,timeout=10);c.row_factory=sqlite3.Row;c.execute('PRAGMA journal_mode=WAL')
    c.executescript('''CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,val TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS rules(id TEXT PRIMARY KEY,market TEXT,dir TEXT,symbol TEXT,revision TEXT,lower REAL,upper REAL,level REAL,start TEXT,expires TEXT,retired TEXT,status TEXT,previous REAL,last_seen TEXT,last_quote TEXT);
    CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,rule_id TEXT UNIQUE,market TEXT,direction TEXT,threshold REAL,observed_utc TEXT,quote_utc TEXT,previous REAL,price REAL,detected_utc TEXT,feed_seq INT,delivery TEXT);''')
    c.execute("INSERT OR IGNORE INTO meta VALUES('cursor','0')");c.commit();return c
def install(c,snapshot):
    copied=stamp(snapshot['copied_utc']);markets=snapshot['markets']
    if set(markets)!=set(NATIVE):raise ValueError('must supply 7 canonical markets')
    filt=[]
    for k,x in markets.items():
        lo,hi=float(x['lower']),float(x['upper'])
        if x['symbol']!=NATIVE[k] or not (math.isfinite(lo) and math.isfinite(hi) and 0<lo<hi):raise ValueError('bad native market/levels')
        revision=x['revision']
        if not isinstance(revision,str) or not revision.startswith('MP-'):raise ValueError('invalid revision')
        effective=max(copied,stamp(x['analysis_utc']))
        expiry=stamp(x['valid_until_utc'])
        filt.append((k,x,lo,hi,revision,iso(effective),iso(expiry)))
    c.execute('BEGIN IMMEDIATE')
    try:
        for k,x,lo,hi,rev,effective,expiry in filt:
            active=c.execute("SELECT id,revision,start FROM rules WHERE market=? AND retired IS NULL",(k,)).fetchall()
            if active and any(seconds(effective,r['start'])<0 for r in active):
                continue # older mirrored config cannot undo new rule
            if active and all(r['revision']==rev for r in active):continue
            if c.execute('SELECT 1 FROM rules WHERE market=? AND revision=?',(k,rev)).fetchone():continue # never resurrect prior revision
            c.execute('UPDATE rules SET retired=? WHERE market=? AND retired IS NULL',(effective,k))
            for direction,level in (('UP',hi),('DOWN',lo)):
                rid=f'CLOUD-{rev}-{x["symbol"]}-{direction}'
                c.execute('INSERT INTO rules VALUES(?,?,?,?,?,?,?,?,?,?,NULL,?,NULL,NULL,NULL)',(rid,k,direction,x['symbol'],rev,lo,hi,level,effective,expiry,'waiting_baseline'))
        c.commit()
    except Exception:c.rollback();raise
def cursor(c):return int(c.execute("SELECT val FROM meta WHERE key='cursor'").fetchone()[0])
def step(c,frame,quotes):
    """frame from the installed cloud sampled bid/ask database. Observation time only."""
    t=frame['captured'];seq=frame['seq']
    active=c.execute("SELECT * FROM rules WHERE start<=? AND (retired IS NULL OR retired>?) AND expires>? AND status!='fired'",(t,t,t)).fetchall()
    for r in active:
        q=quotes.get(r['market'])
        if q is None or seconds(t,q['quote_utc'])>15 or seconds(t,q['quote_utc'])< -3:
            c.execute("UPDATE rules SET status='waiting_fresh',previous=NULL,last_seen=NULL,last_quote=NULL WHERE id=?",(r['id'],));continue
        b=q['bid'];qt=q['quote_utc']
        if r['last_quote'] and seconds(qt,r['last_quote'])<=0:
            continue # repeat quote; don't invent a crossing
        gap=r['last_seen'] is None or seconds(t,r['last_seen'])>MAX_GAP
        inside=r['lower']<b<r['upper']
        if gap or r['status']!='armed':
            c.execute('UPDATE rules SET status=?,previous=?,last_seen=?,last_quote=? WHERE id=?',('armed' if inside else 'outside_baseline',b,t,qt,r['id']));continue
        prevail=r['previous']
        cross=(prevail<r['level']<=b if r['dir']=='UP' else prevail>r['level']>=b)
        if cross:
            event='CLOUD-'+hashlib.sha256((r['id']+'|'+str(seq)).encode()).hexdigest()[:32]
            c.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(event,r['id'],r['market'],r['dir'],r['level'],t,qt,prevail,b,iso(),seq,'LOCAL_SHADOW_ONLY'))
            c.execute("UPDATE rules SET status='fired',previous=?,last_seen=?,last_quote=? WHERE id=?",(b,t,qt,r['id']))
        else:c.execute('UPDATE rules SET previous=?,last_seen=?,last_quote=? WHERE id=?',(b,t,qt,r['id']))
def scan(c,feed=FEED):
    cn=sqlite3.connect(feed.resolve().as_uri()+'?mode=ro',uri=True,timeout=8);cn.row_factory=sqlite3.Row
    try:
        n=0
        c.execute('BEGIN IMMEDIATE')
        for f in cn.execute('SELECT seq,captured FROM frames WHERE seq>? ORDER BY seq',(cursor(c),)):
            q={x['market']:x for x in cn.execute('SELECT * FROM quotes WHERE seq=?',(f['seq'],))}
            step(c,f,q);c.execute("UPDATE meta SET val=? WHERE key='cursor'",(str(f['seq']),));n+=1
        c.commit();return n
    except Exception:c.rollback();raise
    finally:cn.close()
def report(c):
    active=[dict(r) for r in c.execute('SELECT * FROM rules WHERE retired IS NULL ORDER BY market,dir')]
    t=iso()
    for r in active:
        r['expired_now']=seconds(t,r['expires'])>=0
        if r['last_seen'] is None or seconds(t,r['last_seen'])>MAX_GAP:r['feed_current']=False
        else:r['feed_current']=True
    ev=[dict(r) for r in c.execute('SELECT * FROM events ORDER BY feed_seq')]
    for e in ev:e['observed_to_cloud_detection_s']=seconds(e['detected_utc'],e['observed_utc'])
    return dict(mode='CLOUD_SHADOW_BATCH',updated_utc=t,cursor=cursor(c),configured=len(active),
      states={k:sum(r['status']==k for r in active) for k in ('waiting_baseline','outside_baseline','armed','fired','waiting_fresh')},
      expired=sum(r['expired_now'] for r in active),current_feed_rules=sum(r['feed_current'] for r in active),
      active=active,events=ev,wake_route='NO_DIRECT_WAKE_CONFIGURED',notice='Sampled cloud-batch observations, independent of email. No live trigger claims while feed batches are delayed. A separate supported event channel must wake DaDa; nothing here contacts an external service or executes orders.')
def main():
    a=argparse.ArgumentParser();a.add_argument('mode',choices=['install','scan','status']);a.add_argument('--file');args=a.parse_args()
    with contextlib.closing(con()) as c:
        if args.mode=='install':
            p=Path(args.file)
            with (gzip.open(p,'rt',encoding='utf8') if p.suffix=='.gz' else p.open(encoding='utf8')) as f:b=json.load(f)
            install(c,b['rule_snapshot'] if 'rule_snapshot' in b else b)
        if args.mode!='status':scan(c)
        r=report(c);(HERE/'trigger_status.json').write_text(json.dumps(r,indent=2),encoding='utf8');print(dump(r))
if __name__=='__main__':main()


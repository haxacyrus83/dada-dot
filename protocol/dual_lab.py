"""Public offline research protocol. No network, broker, signal routing or orders."""
import hashlib, hmac, json, re, secrets, sqlite3
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from pathlib import Path

SYMBOLS={"EUR/USD","XAU/USD","BTC/USD","USA30.IDX","BRENT.CMD","LIGHT.CMD","DOLLAR.IDX"}
MARKETS={"EURUSD","XAUUSD","BTCUSD","US30","BRENT","WTI","DXY"}
ROLES={"DADA","ASTRA"}
def canonical(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(x): return hashlib.sha256(canonical(x)).hexdigest()
def utc(x):
    d=datetime.fromisoformat(x.replace("Z","+00:00"))
    if d.tzinfo is None or d.utcoffset()!=timedelta(0): raise ValueError("UTC required")
    return d
def stamp(d): return d.astimezone(timezone.utc).isoformat()
def validate_frame(frame):
    if set(frame)!={"observed_utc","q","read_ms"} or set(frame["q"])!=SYMBOLS: raise ValueError("exact seven symbols required")
    utc(frame["observed_utc"])
    if type(frame["read_ms"]) not in (int,float) or not 0<=frame["read_ms"]<=5000: raise ValueError("read duration")
    for pair in frame["q"].values():
        if not isinstance(pair,list) or len(pair)!=2 or not all(isinstance(v,str) and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,12})?",v) for v in pair): raise ValueError("quote format")
        a,b=map(Decimal,pair)
        if not 0<a<=b: raise ValueError("quote invalid")
def validate_decision(d):
    if set(d)!={"market","decision","reason","strategy_version","entry","sl","tp","analyzed_at_utc","valid_until_utc","data_quality","trigger_id","invalidation"} or d["market"] not in MARKETS: raise ValueError("decision schema")
    if d["decision"]!="WAIT" or any(d[x] is not None for x in ("entry","sl","tp")): raise ValueError("reference-only snapshot allows WAIT only")
    if not isinstance(d["reason"],str) or not 1<=len(d["reason"])<=1800 or not isinstance(d["strategy_version"],str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}",d["strategy_version"]): raise ValueError("decision metadata")
    a,b=utc(d["analyzed_at_utc"]),utc(d["valid_until_utc"])
    if not a<b<=a+timedelta(seconds=900): raise ValueError("invalid analysis validity interval")
    if d["data_quality"]!="WEB_SNAPSHOT_REFERENCE_ONLY" or d["trigger_id"] is not None or d["invalidation"] is not None: raise ValueError("reference-only quality/trigger metadata")
def commitment(round_id,role,decisions,nonce):
    if role not in ROLES or not isinstance(nonce,str) or not re.fullmatch(r"[0-9a-f]{64}",nonce): raise ValueError("role/nonce")
    if not isinstance(decisions,list) or len(decisions)!=7: raise ValueError("seven decisions required")
    for x in decisions: validate_decision(x)
    if {x["market"] for x in decisions}!=MARKETS: raise ValueError("duplicate or missing market")
    return digest({"protocol":"MP-DUAL-3","round":round_id,"role":role,"nonce":nonce,"decisions":sorted(decisions,key=lambda x:x["market"])})
class Lab:
    def __init__(self,path,clock=lambda:datetime.now(timezone.utc)):
        self.db=sqlite3.connect(path,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.clock=clock
        self.db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS roles(role TEXT PRIMARY KEY, keyhash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS rounds(id TEXT PRIMARY KEY, packet TEXT NOT NULL, created TEXT NOT NULL, commit_until TEXT NOT NULL, reveal_until TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS commits(round_id TEXT REFERENCES rounds(id), role TEXT REFERENCES roles(role), hash TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(round_id,role));
        CREATE TABLE IF NOT EXISTS reveals(round_id TEXT,role TEXT, payload TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(round_id,role),FOREIGN KEY(round_id,role) REFERENCES commits(round_id,role));
        CREATE TABLE IF NOT EXISTS consensus_market_votes(round_id TEXT REFERENCES rounds(id), market TEXT NOT NULL, role TEXT REFERENCES roles(role), payload TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(round_id,market,role));
        CREATE TABLE IF NOT EXISTS consensus_markets(round_id TEXT REFERENCES rounds(id), market TEXT NOT NULL, payload TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(round_id,market));
        """)
    def provision_local_test_roles(self):
        # Local test harness only; never use caller-supplied role names as identity.
        if self.db.execute("SELECT COUNT(*) FROM roles").fetchone()[0]: raise ValueError("already provisioned")
        keys={role:secrets.token_hex(32) for role in sorted(ROLES)}
        with self.db:
            self.db.executemany("INSERT INTO roles VALUES(?,?)",[(r,hashlib.sha256(k.encode()).hexdigest()) for r,k in keys.items()])
        return keys
    def role(self,key):
        if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{64}",key): raise PermissionError("invalid credential")
        h=hashlib.sha256(key.encode()).hexdigest()
        for row in self.db.execute("SELECT * FROM roles"):
            if hmac.compare_digest(row["keyhash"],h): return row["role"]
        raise PermissionError("unknown credential")
    def _time(self): return self.clock()
    def freeze(self,frames,commit_seconds=300,reveal_seconds=300):
        if not 1<=len(frames)<=20 or not 1<=commit_seconds<=900 or not 1<=reveal_seconds<=900: raise ValueError("bounded round")
        previous=None
        now=self._time()
        for f in frames:
            validate_frame(f); t=utc(f["observed_utc"])
            if t>now or previous is not None and t<=previous: raise ValueError("future or unordered frames")
            previous=t
        packet={"source":"SYNTHETIC_OFFLINE_FIXTURE","quality":"WEB_SNAPSHOT_REFERENCE_ONLY","mode":"PAPER_PROTOCOL_ONLY","frames":frames,"raw_tick_time":None,"continuous_feed_verified":False}
        rid="MP-DUAL-"+digest(packet)[:32]
        self.db.execute("INSERT INTO rounds VALUES(?,?,?,?,?)",(rid,canonical(packet).decode(),stamp(now),stamp(now+timedelta(seconds=commit_seconds)),stamp(now+timedelta(seconds=commit_seconds+reveal_seconds))))
        return rid
    def _round(self,rid):
        r=self.db.execute("SELECT * FROM rounds WHERE id=?",(rid,)).fetchone()
        if not r: raise ValueError("unknown round")
        return r
    def phase(self,rid):
        r=self._round(rid); now=self._time()
        count=self.db.execute("SELECT COUNT(*) FROM commits WHERE round_id=?",(rid,)).fetchone()[0]
        revealed=self.db.execute("SELECT COUNT(*) FROM reveals WHERE round_id=?",(rid,)).fetchone()[0]
        if revealed==2 or now>=utc(r["reveal_until"]): return "CLOSED"
        if count==2 or now>=utc(r["commit_until"]): return "REVEAL"
        return "COMMIT"
    def packet(self,key,rid):
        self.role(key); r=self._round(rid)
        return {"round_id":rid,"packet":json.loads(r["packet"]),"commit_until":r["commit_until"],"reveal_until":r["reveal_until"],"phase":self.phase(rid)}
    def commit(self,key,rid,h):
        role=self.role(key)
        if not isinstance(h,str) or not re.fullmatch(r"[0-9a-f]{64}",h): raise ValueError("hash")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.phase(rid)!="COMMIT": raise ValueError("commit phase closed")
            self.db.execute("INSERT INTO commits VALUES(?,?,?,?)",(rid,role,h,stamp(self._time())))
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK"); raise
    def reveal(self,key,rid,decisions,nonce):
        role=self.role(key); expected=commitment(rid,role,decisions,nonce)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.phase(rid)!="REVEAL": raise ValueError("not reveal phase")
            row=self.db.execute("SELECT hash,at FROM commits WHERE round_id=? AND role=?",(rid,role)).fetchone()
            if not row or not hmac.compare_digest(row["hash"],expected): raise ValueError("commitment mismatch")
            r=self._round(rid)
            for d in decisions:
                if not utc(r["created"])<=utc(d["analyzed_at_utc"])<=utc(row["at"]): raise ValueError("analysis time outside round-to-commit interval")
                if utc(d["valid_until_utc"])>utc(r["reveal_until"]): raise ValueError("validity exceeds reveal deadline")
            self.db.execute("INSERT INTO reveals VALUES(?,?,?,?)",(rid,role,canonical(decisions).decode(),stamp(self._time())))
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK"); raise
    def results(self,key,rid):
        self.role(key); phase=self.phase(rid)
        reveals=self.db.execute("SELECT role,payload,at FROM reveals WHERE round_id=?",(rid,)).fetchall()
        # Even the first reveal is sealed until both reveal or the reveal deadline.
        if len(reveals)!=2 and phase!="CLOSED": return {"round_id":rid,"phase":phase,"results_visible":False}
        rows={r["role"]:{"status":"REVEALED","decisions":json.loads(r["payload"]),"revealed_utc":r["at"]} for r in reveals}
        for role in ROLES: rows.setdefault(role,{"status":"NO_RESPONSE"})
        return {"round_id":rid,"phase":"CLOSED","results_visible":True,"analysts":rows}
    def record_consensus(self,key,rid,market,reason):
        result=self.results(key,rid)
        if not result["results_visible"]: raise ValueError("results sealed")
        if any(result["analysts"][r]["status"]!="REVEALED" for r in ROLES): raise ValueError("both original analyses required")
        if market not in MARKETS: raise ValueError("unknown market")
        if self._time()>=utc(self._round(rid)["reveal_until"])+timedelta(seconds=900): raise ValueError("consultation deadline expired")
        if not isinstance(reason,str) or not 1<=len(reason)<=1800: raise ValueError("reason required")
        role=self.role(key)
        p={"round_id":rid,"market":market,"decision":"WAIT","entry":None,"sl":None,"tp":None,"reason":reason,"mode":"PAPER_PROTOCOL_ONLY","order_access":False}
        payload=canonical(p).decode()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT INTO consensus_market_votes VALUES(?,?,?,?,?)",(rid,market,role,payload,stamp(self._time())))
            votes=self.db.execute("SELECT payload FROM consensus_market_votes WHERE round_id=? AND market=?",(rid,market)).fetchall()
            if len(votes)==2 and votes[0]["payload"]==votes[1]["payload"]:
                self.db.execute("INSERT INTO consensus_markets VALUES(?,?,?,?)",(rid,market,payload,stamp(self._time())))
                outcome={"status":"JOINT_APPROVAL","consensus":p}
            elif len(votes)==2:
                outcome={"status":"DISAGREEMENT","consensus":None}
            else:
                outcome={"status":"AWAITING_PEER","consensus":None}
            self.db.execute("COMMIT");return outcome
        except Exception:
            self.db.execute("ROLLBACK");raise

    def consensus_status(self,key,rid):
        r=self.results(key,rid)
        if not r["results_visible"]: return {"round_id":rid,"results_visible":False}
        out={}
        for market in sorted(MARKETS):
            result=self.db.execute("SELECT payload,at FROM consensus_markets WHERE round_id=? AND market=?",(rid,market)).fetchone()
            votes=self.db.execute("SELECT role,payload FROM consensus_market_votes WHERE round_id=? AND market=?",(rid,market)).fetchall()
            if result: out[market]={"status":"JOINT_APPROVAL","consensus":json.loads(result["payload"]),"at":result["at"]}
            elif len(votes)==2: out[market]={"status":"DISAGREEMENT","consensus":None}
            elif votes: out[market]={"status":"AWAITING_PEER","consensus":None}
            else: out[market]={"status":"NO_CONSENSUS","consensus":None}
        return {"round_id":rid,"results_visible":True,"markets":out}

"""Private Spotware DEMO QUOTE-only spot stream, independently of dashboard."""
import argparse, datetime as dt, json, os, pathlib, signal, socket, time
from fix_price import Session, PREFIX, parse, snapshot, load_secret, utc, catalogue
BASE=pathlib.Path(__file__).resolve().parent
MARKETS={"1":("EURUSD","EURUSD"),"41":("XAUUSD","XAUUSD"),"22395":("BTCUSD","BTCUSD"),
"21500":("US30","US 30"),"21499":("US500","US 500"),"21501":("NAS100","US TECH 100"),
"10091":("BRENT","XBRUSD"),"10092":("WTI","XTIUSD")}
MAX_LOG=8*1024*1024
stop=False
def halt(*args):
    global stop
    stop=True
class QuoteSession(Session):
    def __init__(self):
        super().__init__(); self.last_received=time.monotonic()
    def read(self,deadline):
        while not stop and time.monotonic()<deadline:
            if len(self.buf)>=len(PREFIX):
                msg,self.buf=parse(self.buf)
                if msg is not None:
                    d=dict(msg)
                    if d.get("49","").upper()!="CSERVER" or d.get("50","").upper()!="QUOTE" or d.get("56")!=__import__("fix_price").SENDER: raise ValueError("unexpected quote session identity")
                    n=int(d["34"])
                    if n!=self.recvseq+1: raise ValueError("FIX message gap")
                    self.recvseq=n; self.last_received=time.monotonic()
                    if d["35"]=="1": self.send("0",[(112,d["112"])]); continue
                    return msg
            elif self.buf and not PREFIX.startswith(self.buf): raise ValueError("invalid partial prefix")
            try:
                b=self.sock.recv(65536)
                if not b: raise ConnectionError("server closed")
                self.buf+=b
            except socket.timeout: continue
        raise TimeoutError("receive deadline")
def atomic(path,data):
    temp=path.with_suffix(".tmp")
    with temp.open("w",encoding="utf-8") as f: json.dump(data,f,sort_keys=True,separators=(",",":"))
    os.replace(temp,path)
def log_quote(q):
    p=BASE/"quotes.jsonl"
    if p.exists() and p.stat().st_size>=MAX_LOG: os.replace(p,BASE/"quotes.previous.jsonl")
    with p.open("a",encoding="utf-8") as f: f.write(json.dumps(q,separators=(",",":"))+"\n")
def parse_fix_time(v):
    try:
        return dt.datetime.strptime(v,"%Y%m%d-%H:%M:%S.%f").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return dt.datetime.strptime(v,"%Y%m%d-%H:%M:%S").replace(tzinfo=dt.timezone.utc)
def convert(f,previous):
    q=snapshot(f)
    if not q or q["symbol_id"] not in MARKETS: return None
    d=dict(f); q["market"],q["provider_symbol"]=MARKETS[q["symbol_id"]]; q["sequence"]=int(d["34"])
    server=parse_fix_time(q["server_sending_utc"]); receipt=dt.datetime.fromisoformat(q["receipt_utc"])
    q["server_sending_utc"]=server.isoformat()
    q["transport_delay_ms"]=round((receipt-server).total_seconds()*1000,3)
    q["transport_clock_within_10s"]=abs(q["transport_delay_ms"])<=10000
    q["observation_type"]="INITIAL_SNAPSHOT" if previous is None else "POST_SUBSCRIPTION_UPDATE"
    q["value_changed"]=bool(previous and (q["bid"],q["ask"])!=(previous["bid"],previous["ask"]))
    q["freshness"]="PRICE_CHANGED_OBSERVED" if q["value_changed"] and q["transport_clock_within_10s"] else "UNVERIFIED_MARKET_FRESHNESS"
    return q
def emit(state,quotes,counts,errors,started):
    now=utc()
    rows={}
    for sid,(market,name) in MARKETS.items():
        q=quotes.get(sid)
        row={"market":market,"provider_symbol":name,"symbol_id":sid,"received_count":counts.get(sid,0),"status":"NO_QUOTE"}
        if q:
            row.update(q)
            row["age_seconds"]=round(max(0,(now-dt.datetime.fromisoformat(q["receipt_utc"])).total_seconds()),3)
            row["status"]="DISCONNECTED" if state!="CONNECTED" else "STALE_OBSERVATION" if row["age_seconds"]>15 else q["freshness"]
        elif sid in errors: row["status"]=errors[sid]
        rows[market]=row
    rows["DXY"]={"market":"DXY","status":"MISSING_LOCAL_MT4_SOURCE"}
    data={"source":"SPOTWARE_DEMO_FIX_QUOTE","mode":"READ_ONLY","order_access":False,"state":state,
          "session_started_utc":started,"generated_utc":now.isoformat(),
          "mapped_markets":len(MARKETS),"observed_markets":len(quotes),"total_quotes":sum(counts.values()),"markets":rows}
    atomic(BASE/"snapshot.json",data)
    return data
def connect_and_stream(end):
    s=QuoteSession(); quotes={}; counts={}; errors={}; started=utc().isoformat()
    try:
        s.connect(load_secret())
        s.send("x",[(320,"catalogue-check"),(559,0)])
        fields=s.read(time.monotonic()+15)
        if dict(fields).get("35")!="y" or dict(fields).get("560")!="0": raise RuntimeError("symbol catalogue not available")
        names=catalogue(fields)
        if any(names.get(sid)!=name for sid,(_,name) in MARKETS.items()): raise RuntimeError("account symbol catalogue mismatch")
        emit("CONNECTED",quotes,counts,errors,started)
        for sid in MARKETS:
            s.send("V",[(262,"mp-"+sid),(263,1),(264,1),(265,1),(146,1),(55,sid),(267,2),(269,0),(269,1)])
        next_hb=time.monotonic()+20
        next_emit=0
        while not stop and time.monotonic()<end:
            now=time.monotonic()
            if now>=next_hb: s.send("0"); next_hb=now+20
            if now-s.last_received>75: raise ConnectionError("heartbeat expired")
            try:
                f=s.read(min(end,now+1))
                d=dict(f); typ=d["35"]
                if typ in ("3","5","j","2","4"): raise ConnectionError("FIX session interruption")
                if typ=="Y":
                    rid=d.get("262","")
                    sid=rid.removeprefix("mp-")
                    if sid in MARKETS: errors[sid]="SUBSCRIPTION_REJECTED"; quotes.pop(sid,None)
                elif typ=="W":
                    sid=d.get("55")
                    q=convert(f,quotes.get(sid))
                    if q:
                        q["session_started_utc"]=started; quotes[sid]=q; counts[sid]=counts.get(sid,0)+1
                        errors.pop(sid,None); log_quote(q)
                    elif sid in MARKETS: quotes.pop(sid,None); errors[sid]="INVALID_OR_INCOMPLETE_QUOTE"
                elif typ=="X":
                    # Spot W is verified. Refuse ambiguous incremental-depth data rather than reconstruct a false pair.
                    for k,v in f:
                        if k=="55" and v in MARKETS: quotes.pop(v,None); errors[v]="UNSUPPORTED_INCREMENTAL"
            except TimeoutError: pass
            if time.monotonic()>=next_emit:
                emit("CONNECTED",quotes,counts,errors,started); next_emit=time.monotonic()+1
        data=emit("CONNECTED",quotes,counts,errors,started)
        print(json.dumps({"status":"BOUNDED_QUOTE_PROBE_COMPLETE","observed_markets":data["observed_markets"],
        "total_quotes":data["total_quotes"],"markets":data["markets"]}),flush=True)
        return True
    finally:
        s.close()
        emit("STOPPED" if stop or time.monotonic()>=end else "DISCONNECTED",quotes,counts,errors,started)
def selftest():
    f=[("35","W"),("34","1"),("52","20270101-12:00:00.000"),("55","1"),("269","0"),("270","1.1"),("269","1"),("270","1.2")]
    q=convert(f,None); assert q["observation_type"]=="INITIAL_SNAPSHOT" and not q["value_changed"]
    q2=convert(f,q); assert q2["observation_type"]=="POST_SUBSCRIPTION_UPDATE" and not q2["value_changed"]
    g=[(k,("1.11" if k=="270" and v=="1.1" else v)) for k,v in f]
    assert convert(g,q)["value_changed"]
    assert convert([x for x in f if x!=("270","1.2")],None) is None
    assert len(MARKETS)==8 and all(x[0]!="DXY" for x in MARKETS.values())
    assert parse_fix_time("20270101-12:00:00").tzinfo==dt.timezone.utc
    print("6 STREAM SELFTESTS PASSED")
def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM,halt); signal.signal(signal.SIGINT,halt)
    a=argparse.ArgumentParser(); a.add_argument("--seconds",type=int,default=0); a.add_argument("--selftest",action="store_true"); args=a.parse_args()
    if args.selftest: selftest(); return
    if args.seconds<0 or args.seconds>600: raise ValueError("invalid bounded duration")
    end=time.monotonic()+args.seconds if args.seconds else float("inf"); backoff=5
    while not stop and time.monotonic()<end:
        try:
            if connect_and_stream(end): break
        except PermissionError:
            print(json.dumps({"status":"AUTH_REJECTED","order_access":False}),flush=True); break
        except Exception as e:
            print(json.dumps({"status":"STREAM_DISCONNECTED","error_class":type(e).__name__}),flush=True)
            if args.seconds: break
            for _ in range(backoff):
                if stop: break
                time.sleep(1)
            backoff=min(60,backoff*2)
if __name__=="__main__": main()


"""Owner-private HTTPS snapshot relay. No broker credentials, no order access."""
import argparse, datetime as dt, getpass, json, os, pathlib, stat, sys, time, urllib.error, urllib.request, urllib.parse
BASE=pathlib.Path(__file__).resolve().parent
SECRET=BASE/"relay.secret"
def endpoint():
    origin=os.environ.get("DADADOT_PRIVATE_SITE_ORIGIN","")
    u=urllib.parse.urlsplit(origin)
    if u.scheme!="https" or not u.hostname or not u.hostname.endswith(".chatgpt.site") or u.username or u.password or u.port or u.path not in ("","/") or u.query or u.fragment:
        raise ValueError("set a verified owner-private ChatGPT Site origin")
    return origin.rstrip("/")+"/api/snapshot"
MARKETS={"EURUSD","XAUUSD","BTCUSD","US30","US500","NAS100","BRENT","WTI","DXY"}
TOP=("source","mode","order_access","state","generated_utc","session_started_utc","observed_markets","total_quotes")
ROW=("market","provider_symbol","bid","ask","receipt_utc","server_sending_utc","status","received_count","sequence","observation_type","value_changed")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k): return None
def configure():
    # Input arrives exclusively from the authenticated administrative SSH channel.
    p=(getpass.getpass("Owner-private Site service token (hidden): ").encode("ascii") if sys.stdin.isatty() else sys.stdin.buffer.read(16385).strip())
    if not 16<=len(p)<=16384 or any(c<33 or c>126 for c in p): raise ValueError("invalid credential format")
    tmp=BASE/("relay.secret."+str(os.getpid()))
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f: f.write(p)
    os.replace(tmp,SECRET)
    print("PRIVATE_SITE_SERVICE_ACCESS_SAVED_0600")
def secret():
    st=SECRET.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_mode&0o077 or st.st_uid!=os.getuid(): raise ValueError("unsafe credential file")
    return SECRET.read_text(encoding="ascii")
def project(d):
    if d.get("source")!="SPOTWARE_DEMO_FIX_QUOTE" or d.get("mode")!="READ_ONLY" or d.get("order_access") is not False or set(d.get("markets",{}))!=MARKETS: raise ValueError("wrong source or scope")
    o={k:d[k] for k in TOP}
    o["markets"]={m:{k:r[k] for k in ROW if k in r} for m,r in d["markets"].items()}
    if o["markets"]["DXY"].get("bid") is not None or o["markets"]["DXY"].get("ask") is not None: raise ValueError("unapproved DXY source")
    return o
def send_once():
    d=project(json.loads((BASE/"snapshot.json").read_text()))
    age=(dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(d["generated_utc"])).total_seconds()
    if not -10<=age<=90: raise ValueError("source snapshot stale")
    payload=json.dumps(d,separators=(",",":"),allow_nan=False).encode()
    if len(payload)>32768: raise ValueError("packet too large")
    req=urllib.request.Request(endpoint(),data=payload,method="POST",headers={"Content-Type":"application/json","OAI-Sites-Authorization":"Bearer "+secret()})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=12) as res:
        reply=json.loads(res.read(4096))
        if res.status!=200 or reply.get("status") not in {"ACCEPTED","IGNORED_OLD_OR_DUPLICATE"}: raise RuntimeError("unconfirmed ingress")
        data={"http_status":res.status,"source_generated_utc":d["generated_utc"],"observed_markets":d["observed_markets"],"site_status":reply["status"],"cloud_received_utc":reply.get("cloud_received_utc"),"order_access":False}
        tmp=BASE/"relay_status.tmp"; tmp.write_text(json.dumps(data));os.replace(tmp,BASE/"relay_status.json")
        print(json.dumps(data),flush=True)
def main():
    os.umask(0o077)
    a=argparse.ArgumentParser();a.add_argument("action",choices=["configure","once","run","selftest"]);args=a.parse_args()
    if args.action=="configure": configure(); return
    if args.action=="selftest":
        d=dict(source="SPOTWARE_DEMO_FIX_QUOTE",mode="READ_ONLY",order_access=False,state="CONNECTED",generated_utc="2027-01-01T00:00:00+00:00",session_started_utc="2027-01-01T00:00:00+00:00",observed_markets=0,total_quotes=0,markets={m:{"market":m,"status":"NO_QUOTE","secret":"discard-me"} for m in MARKETS},secret="discard-me")
        assert "secret" not in project(d) and all("secret" not in r for r in project(d)["markets"].values())
        try: project(dict(d,order_access=True));raise AssertionError
        except ValueError: pass
        print("2 RELAY TESTS PASSED");return
    interval=10
    while True:
        try:
            send_once();interval=10
            if args.action=="once":return
        except urllib.error.HTTPError as e:
            print(json.dumps({"status":"RELAY_REJECTED","http_status":e.code}),flush=True)
            if args.action=="once" or e.code in (401,403): sys.exit(1 if args.action=="once" else 0)
            interval=min(120,max(15,interval*2))
        except Exception as e:
            print(json.dumps({"status":"RELAY_UNAVAILABLE","error_class":type(e).__name__}),flush=True)
            if args.action=="once":sys.exit(1)
            interval=min(120,max(15,interval*2))
        time.sleep(interval)
if __name__=="__main__": main()


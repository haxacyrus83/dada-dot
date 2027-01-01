"""Private cTrader DEMO QUOTE-only connectivity probe. No order types or trade socket."""
import argparse, datetime as dt, decimal, getpass, json, os, pathlib, re, socket, ssl, stat, sys, time, warnings
HOST="demo.cfixapi.com"
PORT=5211
ACCOUNT=os.environ.get("DADADOT_DEMO_ACCOUNT","")
SENDER="demo.ctrader."+ACCOUNT
BASE=pathlib.Path(__file__).resolve().parent
SECRET=BASE/"quote.secret"
SOH=b"\x01"
PREFIX=b"8=FIX.4.4\x019="
ALLOWED={"A","0","1","5","V","x"}
def utc(): return dt.datetime.now(dt.timezone.utc)
def stamp(): return utc().strftime("%Y%m%d-%H:%M:%S.%f")[:-3]
def encode(fields):
    body=b"".join(str(k).encode()+b"="+str(v).encode("ascii")+SOH for k,v in fields)
    if any(SOH in str(v).encode() for _,v in fields): raise ValueError("invalid field")
    frame=PREFIX+str(len(body)).encode()+SOH+body
    return frame+b"10="+f"{sum(frame)%256:03}".encode()+SOH
def parse(buf):
    if not buf.startswith(PREFIX): raise ValueError("invalid FIX header")
    end=buf.find(SOH,len(PREFIX))
    if end<0: return None,buf
    length=int(buf[len(PREFIX):end])
    if not 0<length<2_000_000: raise ValueError("invalid body length")
    cut=end+1+length
    if len(buf)<cut+7: return None,buf
    trailer=buf[cut:cut+7]
    if trailer!=b"10="+f"{sum(buf[:cut])%256:03}".encode()+SOH: raise ValueError("invalid FIX checksum")
    fields=[tuple(i.decode("ascii").split("=",1)) for i in buf[end+1:cut].split(SOH) if i]
    return fields,buf[cut+7:]
def save_secret():
    if not sys.stdin.isatty(): raise ValueError("interactive terminal required")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        p=getpass.getpass("Enter NEW Spotware DEMO account password (not Gmail): ")
        p2=getpass.getpass("Repeat password: ")
    if p!=p2 or not p or not p.isascii() or any(ord(c)<32 or ord(c)>126 for c in p): raise ValueError("password mismatch or invalid FIX characters")
    temp=BASE/("quote.secret."+str(os.getpid()))
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="ascii") as f: f.write(p)
    os.replace(temp,SECRET)
    print(json.dumps({"status":"DEMO_FIX_SECRET_SAVED","permissions":"0600","scope":"QUOTE_ONLY","order_access":False}))
def load_secret():
    s=SECRET.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_mode & 0o077 or s.st_uid!=os.getuid(): raise ValueError("unsafe credential file")
    return SECRET.read_text(encoding="ascii")
class Session:
    def __init__(self): self.seq=0; self.recvseq=0; self.buf=b""; self.sock=None
    def send(self,t,extra=()):
        if t not in ALLOWED: raise ValueError("forbidden message type")
        self.seq+=1
        self.sock.sendall(encode([(35,t),(49,SENDER),(56,"CSERVER"),(34,self.seq),(52,stamp()),(57,"QUOTE"),(50,"QUOTE"),*extra]))
    def read(self,deadline):
        while time.monotonic()<deadline:
            if len(self.buf):
                msg,self.buf=parse(self.buf)
                if msg is not None:
                    d=dict(msg)
                    if d.get("49","").upper()!="CSERVER" or d.get("50","").upper()!="QUOTE" or d.get("56")!=SENDER:
                        raise ValueError("unexpected session identity")
                    n=int(d["34"])
                    if n!=self.recvseq+1: raise ValueError("noncontiguous sequence")
                    self.recvseq=n
                    if d["35"]=="1": self.send("0",[(112,d["112"])]); continue
                    return msg
            try:
                b=self.sock.recv(65536)
                if not b: raise ConnectionError("server closed")
                self.buf+=b
            except socket.timeout: continue
        raise TimeoutError("no response before deadline")
    def connect(self,password):
        if not ACCOUNT.isdecimal() or not 1<=len(ACCOUNT)<=18: raise ValueError("set a numeric Spotware DEMO account in DADADOT_DEMO_ACCOUNT")
        ctx=ssl.create_default_context()
        ctx.minimum_version=ssl.TLSVersion.TLSv1_2
        self.sock=ctx.wrap_socket(socket.create_connection((HOST,PORT),timeout=10),server_hostname=HOST)
        self.sock.settimeout(1)
        self.send("A",[(98,0),(108,30),(141,"Y"),(553,ACCOUNT),(554,password)])
        r=dict(self.read(time.monotonic()+15))
        if r.get("35")!="A": raise PermissionError("FIX logon rejected")
        return {"status":"FIX_QUOTE_LOGON_OK","tls":self.sock.version(),"order_access":False}
    def close(self):
        if self.sock:
            try: self.send("5")
            except Exception: pass
            self.sock.close()
def catalogue(fields):
    out={}; sym=None
    for k,v in fields:
        if k=="55": sym=v
        elif k=="1007" and sym is not None:
            out[sym]=v; sym=None
    return out
def snapshot(fields):
    d=dict(fields)
    if d.get("35")!="W": return None
    values={}; side=None
    for k,v in fields:
        if k=="269": side=v
        elif k=="270" and side in ("0","1"):
            if side in values: return None
            values[side]=decimal.Decimal(v); side=None
    if set(values)!={"0","1"} or not all(v.is_finite() and v>0 for v in values.values()) or values["0"]>values["1"]: return None
    return {"symbol_id":d.get("55"),"bid":str(values["0"]),"ask":str(values["1"]),"server_sending_utc":d.get("52"),"receipt_utc":utc().isoformat(),"kind":"FIX_SNAPSHOT","freshness":"UNVERIFIED","order_access":False}
def probe():
    if not ACCOUNT.isdecimal() or not 1<=len(ACCOUNT)<=18: raise ValueError("set a numeric Spotware DEMO account in DADADOT_DEMO_ACCOUNT")
    s=Session()
    try:
        print(json.dumps(s.connect(load_secret())),flush=True)
        s.send("V",[(262,"EURUSD-probe"),(263,1),(264,1),(265,1),(146,1),(55,1),(267,2),(269,0),(269,1)])
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            f=s.read(deadline); d=dict(f)
            if d.get("35") in ("3","5","j","Y"): raise RuntimeError("market data request rejected")
            q=snapshot(f)
            if q and q["symbol_id"]=="1":
                q["market"]="EURUSD"; print(json.dumps(q),flush=True); break
        s.send("x",[(320,"catalogue-probe"),(559,0)])
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            f=s.read(deadline); d=dict(f)
            if d.get("35")=="y":
                if d.get("560")!="0": print(json.dumps({"status":"CATALOGUE_UNAVAILABLE"})); break
                names=catalogue(f)
                # Print instrument identities only; no account or credential data.
                print(json.dumps({"status":"CATALOGUE_RECEIVED","symbols":names})); break
            if d.get("35") in ("3","5","j","Y"):
                print(json.dumps({"status":"CATALOGUE_UNAVAILABLE"})); break
    finally: s.close()
def selftest():
    field=[(35,"W"),(55,"1"),(268,2),(269,0),(270,"1.1000"),(269,1),(270,"1.1001")]
    b=encode(field)
    f,rem=parse(b+b); assert rem==b and snapshot(f)["bid"]=="1.1000"
    assert parse(b[:-2])[0] is None
    try: parse(b[:-4]+b"999"+SOH); raise AssertionError("bad checksum accepted")
    except ValueError: pass
    assert snapshot([("35","W"),("55","1"),("269","0"),("270","2"),("269","1"),("270","1")]) is None
    assert catalogue([("55","1"),("1007","EURUSD"),("55","2"),("1007","GBPUSD")])=={"1":"EURUSD","2":"GBPUSD"}
    try: Session().send("D"); raise AssertionError("order allowed")
    except ValueError: pass
    assert HOST=="demo.cfixapi.com" and PORT==5211 and SENDER.startswith("demo.")
    print("7 SELFTESTS PASSED; QUOTE_ONLY")
if __name__=="__main__":
    a=argparse.ArgumentParser(); a.add_argument("action",choices=["configure","probe","selftest"]); args=a.parse_args()
    try: {"configure":save_secret,"probe":probe,"selftest":selftest}[args.action]()
    except Exception as e:
        print(json.dumps({"status":"FAILED","error_class":type(e).__name__,"detail":str(e) if isinstance(e,(TimeoutError,PermissionError,ValueError,RuntimeError)) else "connection or session failure"}),file=sys.stderr)
        sys.exit(1)


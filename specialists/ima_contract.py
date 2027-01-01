"""DaDa IMA contract. Public synthetic demo validator; no native model is invoked."""
import hashlib,json,datetime as dt,math
VERSION='IMA-PUBLIC-RESEARCH-1'
MARKETS={'EURUSD','XAUUSD','BTCUSD','US30','US500','NAS100','BRENT','WTI','DXY_BROKER'}
CHOICES={'OBSERVE_UP','OBSERVE_DOWN','WAIT'}
CARD_HASHES={'IMA-EXAMPLE-001': '67e0a0d604bfafd260f46eced3862d1f927cb892c8d9e1ffcdca5bff8436eef9'}
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def hash_(x):return hashlib.sha256(canonical(x).encode()).hexdigest()
def utc(x=None):
 d=dt.datetime.now(dt.timezone.utc) if x is None else dt.datetime.fromisoformat(x.replace('Z','+00:00'))
 if d.tzinfo is None:raise ValueError('UTC offset required')
 return d.astimezone(dt.timezone.utc)
def intermarket_metrics(m, all_points):
 def clean(points):
  if len(points)>121 or any(len(z)!=2 or not isinstance(z[0],int) or not isinstance(z[1],(int,float)) or not math.isfinite(z[1]) or z[1]<=0 for z in points) or any(b[0]-a[0]!=60 for a,b in zip(points,points[1:])):raise ValueError('invalid contiguous close series')
  return dict(points)
 a=clean(all_points[m]);out={}
 if not a:return {'state':'INSUFFICIENT_ALIGNED_CLOSES','peers':{}}
 end=max(a);times=list(range(end-3600,end+1,60))
 def logret(x):return [math.log(x[t]/x[t-60])*10000 for t in times[1:]]
 def correl(x,y):
  mx=sum(x)/len(x);my=sum(y)/len(y);dx=[v-mx for v in x];dy=[v-my for v in y];d=math.sqrt(sum(v*v for v in dx)*sum(v*v for v in dy))
  return max(-1,min(1,sum(i*j for i,j in zip(dx,dy))/d)) if d>0 else None
 if not all(t in a for t in times):return {'state':'INSUFFICIENT_ALIGNED_CLOSES','peers':{}}
 ar=logret(a)
 for peer in sorted(all_points):
  if peer==m:continue
  b=clean(all_points[peer])
  if not b or max(b)!=end or not all(t in b for t in times):continue
  br=logret(b);out[peer]={'n':60,'correlation60':correl(ar,br),'peer_return15_bps':sum(br[-15:]),'peer_return60_bps':sum(br)}
 return {'state':'READY_CHART_ONLY' if out else 'INSUFFICIENT_ALIGNED_CLOSES','own_return15_bps':sum(ar[-15:]),'own_return60_bps':sum(ar),'end_epoch':end+60,'peers':out,'historical_model_applied':False}
def same(a,b):
 if isinstance(a,float):return isinstance(b,(float,int)) and math.isclose(a,b,abs_tol=1e-10,rel_tol=1e-10)
 if isinstance(a,dict):return isinstance(b,dict) and set(a)==set(b) and all(same(v,b[k]) for k,v in a.items())
 return a==b
def validate_packet(p):
 a=dict(p);h=a.pop('packet_hash')
 if hash_(a)!=h:raise ValueError('packet hash')
 if a['schema']!=VERSION or a['agent']!='DaDa IMA' or a['mode']!='PAPER_RESEARCH_ONLY' or a['order_access'] is not False or a.get('data_source')!='SYNTHETIC_OFFLINE_FIXTURE':raise ValueError('scope')
 if a['knowledge_version']!='IMA-PUBLIC-DEMO-1' or a['knowledge_sha256']!='7f6e980a59e9e8443678e2aceaad49a10c88eaeb8cf780199edc6f47ac263fa2':raise ValueError('unapproved knowledge version')
 if set(a['markets'])!=MARKETS:raise ValueError('market universe')
 cap=utc(a['captured_utc']);prepared=utc(a['prepared_utc'])
 if prepared<cap or (prepared-cap).total_seconds()>180:raise ValueError('stale packet')
 for m,v in a['markets'].items():
  if not v['knowledge'] or any(c['status']!='REFERENCE_REVIEW_REQUIRED' or not c['source_ids'] or CARD_HASHES.get(c['id'])!=hash_(c) for c in v['knowledge']):raise ValueError('card provenance')
  if 'aligned_points' not in v or len(v['aligned_points'])>121:raise ValueError('aligned evidence length')
  actual=intermarket_metrics(m,{k:w['aligned_points'] for k,w in a['markets'].items()})
  if not same(actual,v.get('intermarket',{})):raise ValueError('intermarket metric mismatch')
  if any(t+60>cap.timestamp() for t,_ in v['aligned_points']):raise ValueError('future candle')
  if any(e['agent']!='DaDa IMA' or utc(e['recorded_utc'])>cap for e in v['experience']):raise ValueError('cross-role or future memory')
 return h
def validate_result(p,r,now=None):
 h=validate_packet(p)
 if set(r)!={'agent','packet_hash','model_origin','results'} or r['agent']!='DaDa IMA' or r['packet_hash']!=h or r['model_origin']!='SYNTHETIC_OFFLINE_RESEARCH':raise ValueError('result binding')
 if not isinstance(r['results'],dict) or set(r['results'])!=MARKETS:raise ValueError('all nine decisions required')
 when=utc(now)
 if not 0<=(when-utc(p['captured_utc'])).total_seconds()<=180:raise ValueError('decision expired')
 for m,z in r['results'].items():
  if set(z)!={'decision','reason','invalidation','card_ids','experience_ids'} or z['decision'] not in CHOICES or not 1<=len(z['reason'])<=1200 or not 1<=len(z['invalidation'])<=400:raise ValueError('decision shape')
  v=p['markets'][m];ids={x['id'] for x in v['knowledge']};ex={x['id'] for x in v['experience']}
  if not z['card_ids'] or not set(z['card_ids'])<=ids or not set(z['experience_ids'])<=ex:raise ValueError('citation not in evidence')
  # Hypotheses are direction-of-price research labels. No entry, stop, target, order or P&L.
  if z['decision']!='WAIT' and (v['state']!='READY' or v['intermarket']['state']!='READY_CHART_ONLY' or v['reference_close'] is None or v['quote_age_s'] is None or not 0<=v['quote_age_s']<=15 or v['spread_atr'] is None or v['spread_atr']>.35):raise ValueError('quality or cost unsuitable for directional virtual hypothesis')
 if sum(z['decision']!='WAIT' for z in r['results'].values())>1:raise ValueError('one virtual hypothesis per round')
 return {'status':'VALIDATED_SYNTHETIC_RESEARCH','packet_hash':h,'result_hash':hash_(r),'validated_utc':when.isoformat(),'order_access':False,'model_called_by_runtime':False}

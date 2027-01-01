"""DaDa VRM contract. Public synthetic demo validator; no native model is invoked."""
import hashlib,json,datetime as dt,math
VERSION='VRM-PUBLIC-RESEARCH-1'
MARKETS={'EURUSD','XAUUSD','BTCUSD','US30','US500','NAS100','BRENT','WTI','DXY_BROKER'}
CHOICES={'OBSERVE_UP','OBSERVE_DOWN','WAIT'}
CARD_HASHES={'VRM-EXAMPLE-001': '0ea4b970205877c3baf3adb2f3a10c96665f4a71119d41701cdfafe4295a7885'}
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def hash_(x):return hashlib.sha256(canonical(x).encode()).hexdigest()
def utc(x=None):
 d=dt.datetime.now(dt.timezone.utc) if x is None else dt.datetime.fromisoformat(x.replace('Z','+00:00'))
 if d.tzinfo is None:raise ValueError('UTC offset required')
 return d.astimezone(dt.timezone.utc)
def regime_metrics(points):
 if len(points)<61 or any(len(x)!=2 or not isinstance(x[0],int) or not math.isfinite(x[1]) or x[1]<=0 for x in points) or any(b[0]-a[0]!=60 for a,b in zip(points,points[1:])):
  return {'state':'INSUFFICIENT_CONTIGUOUS_CHART_CLOSES'}
 r=[math.log(b[1]/a[1]) for a,b in zip(points,points[1:])]
 def rv(z):return 10000*math.sqrt(sum(t*t for t in z))
 def ef(z):
  s=sum(abs(t) for t in z)
  return abs(sum(z))/s if s else 0
 def state(z):
  e=ef(z);n=sum(z)
  return 'TREND_UP' if e>=.45 and n>0 else 'TREND_DOWN' if e>=.45 and n<0 else 'RANGE' if e<=.15 else 'MIXED'
 v=rv(r[-60:]);short=rv(r[-15:]);prior=rv(r[-120:-60]) if len(r)>=120 else None
 return {'state':'READY_CHART_ONLY','n_returns':len(r),'last_close_epoch':points[-1][0]+60,'rv5_bps':rv(r[-5:]),'rv15_bps':short,'rv60_bps':v,'rv_previous60_bps':prior,'rv15_vs_60_ratio':2*short/v if v>0 else None,'rv60_vs_previous_ratio':v/prior if prior and prior>0 else None,'er15':ef(r[-15:]),'er60':ef(r[-60:]),'net15_bps':10000*sum(r[-15:]),'net60_bps':10000*sum(r[-60:]),'regime15':state(r[-15:]),'regime60':state(r[-60:]),'historical_hour_threshold_applied':False}

def validate_packet(p):
 a=dict(p);h=a.pop('packet_hash')
 if hash_(a)!=h:raise ValueError('packet hash')
 if a['schema']!=VERSION or a['agent']!='DaDa VRM' or a['mode']!='PAPER_RESEARCH_ONLY' or a['order_access'] is not False or a.get('data_source')!='SYNTHETIC_OFFLINE_FIXTURE':raise ValueError('scope')
 if a['knowledge_version']!='VRM-PUBLIC-DEMO-1' or a['knowledge_sha256']!='9a47fbd01239542c925451d47980dccdef0710d6010448c1d9e31c47561f7ec0':raise ValueError('unapproved knowledge version')
 if set(a['markets'])!=MARKETS:raise ValueError('market universe')
 cap=utc(a['captured_utc']);prepared=utc(a['prepared_utc'])
 if prepared<cap or (prepared-cap).total_seconds()>180:raise ValueError('stale packet')
 for m,v in a['markets'].items():
  if not v['knowledge'] or any(c['status']!='REFERENCE_REVIEW_REQUIRED' or not c['source_ids'] or CARD_HASHES.get(c['id'])!=hash_(c) for c in v['knowledge']):raise ValueError('card provenance')
  if 'regime_points' not in v or len(v['regime_points'])>121:raise ValueError('regime evidence length')
  actual=regime_metrics(v['regime_points']);reported=v.get('regime',{})
  if set(actual)!=set(reported):raise ValueError('regime metric shape')
  for key,value in actual.items():
   observed=reported[key]
   if isinstance(value,float):
    if not isinstance(observed,(float,int)) or not math.isclose(value,observed,rel_tol=1e-10,abs_tol=1e-10):raise ValueError('regime metric evidence mismatch')
   elif observed!=value:raise ValueError('regime metric evidence mismatch')
  if any(t+60>cap.timestamp() for t,_ in v['regime_points']):raise ValueError('future candle')
  if any(e['agent']!='DaDa VRM' or utc(e['recorded_utc'])>cap for e in v['experience']):raise ValueError('cross-role or future memory')
 return h
def validate_result(p,r,now=None):
 h=validate_packet(p)
 if set(r)!={'agent','packet_hash','model_origin','results'} or r['agent']!='DaDa VRM' or r['packet_hash']!=h or r['model_origin']!='SYNTHETIC_OFFLINE_RESEARCH':raise ValueError('result binding')
 if not isinstance(r['results'],dict) or set(r['results'])!=MARKETS:raise ValueError('all nine decisions required')
 when=utc(now)
 if not 0<=(when-utc(p['captured_utc'])).total_seconds()<=180:raise ValueError('decision expired')
 for m,z in r['results'].items():
  if set(z)!={'decision','reason','invalidation','card_ids','experience_ids'} or z['decision'] not in CHOICES or not 1<=len(z['reason'])<=1200 or not 1<=len(z['invalidation'])<=400:raise ValueError('decision shape')
  v=p['markets'][m];ids={x['id'] for x in v['knowledge']};ex={x['id'] for x in v['experience']}
  if not z['card_ids'] or not set(z['card_ids'])<=ids or not set(z['experience_ids'])<=ex:raise ValueError('citation not in evidence')
  # Hypotheses are direction-of-price research labels. No entry, stop, target, order or P&L.
  if z['decision']!='WAIT' and (v['state']!='READY' or v['regime']['state']!='READY_CHART_ONLY' or v['reference_close'] is None or v['quote_age_s'] is None or not 0<=v['quote_age_s']<=15 or v['spread_atr'] is None or v['spread_atr']>.35):raise ValueError('quality or cost unsuitable for directional virtual hypothesis')
 if sum(z['decision']!='WAIT' for z in r['results'].values())>1:raise ValueError('one virtual hypothesis per round')
 return {'status':'VALIDATED_SYNTHETIC_RESEARCH','packet_hash':h,'result_hash':hash_(r),'validated_utc':when.isoformat(),'order_access':False,'model_called_by_runtime':False}

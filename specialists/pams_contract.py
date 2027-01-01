"""DaDa PAMS contract. Public synthetic demo validator; no native model is invoked."""
import hashlib,json,datetime as dt,math
VERSION='PAMS-PUBLIC-RESEARCH-1'
MARKETS={'EURUSD','XAUUSD','BTCUSD','US30','US500','NAS100','BRENT','WTI','DXY_BROKER'}
CHOICES={'OBSERVE_UP','OBSERVE_DOWN','WAIT'}
CARD_HASHES={'PAMS-EXAMPLE-001': '0374def54b8436a29f790dec273afb312792a307f919606a234c516251351606'}
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def hash_(x):return hashlib.sha256(canonical(x).encode()).hexdigest()
def utc(x=None):
 d=dt.datetime.now(dt.timezone.utc) if x is None else dt.datetime.fromisoformat(x.replace('Z','+00:00'))
 if d.tzinfo is None:raise ValueError('UTC offset required')
 return d.astimezone(dt.timezone.utc)
def validate_packet(p):
 a=dict(p);h=a.pop('packet_hash')
 if hash_(a)!=h:raise ValueError('packet hash')
 if a['schema']!=VERSION or a['agent']!='DaDa PAMS' or a['mode']!='PAPER_RESEARCH_ONLY' or a['order_access'] is not False or a.get('data_source')!='SYNTHETIC_OFFLINE_FIXTURE':raise ValueError('scope')
 if a['knowledge_version']!='PAMS-PUBLIC-DEMO-1' or a['knowledge_sha256']!='623e2a5f4c554981859326be1a353e0d5bd885dbb3b48e3dba22fee6c3e0b757':raise ValueError('unapproved knowledge version')
 if set(a['markets'])!=MARKETS:raise ValueError('market universe')
 cap=utc(a['captured_utc']);prepared=utc(a['prepared_utc'])
 if prepared<cap or (prepared-cap).total_seconds()>180:raise ValueError('stale packet')
 for m,v in a['markets'].items():
  if not v['knowledge'] or any(c['status']!='REFERENCE_REVIEW_REQUIRED' or not c['not_order'] or not c['sources'] or CARD_HASHES.get(c['id'])!=hash_(c) for c in v['knowledge']):raise ValueError('card provenance')
  if any(e['agent']!='DaDa PAMS' or utc(e['recorded_utc'])>cap for e in v['experience']):raise ValueError('cross-role or future memory')
 return h
def validate_result(p,r,now=None):
 h=validate_packet(p)
 if set(r)!={'agent','packet_hash','model_origin','results'} or r['agent']!='DaDa PAMS' or r['packet_hash']!=h or r['model_origin']!='SYNTHETIC_OFFLINE_RESEARCH':raise ValueError('result binding')
 if not isinstance(r['results'],dict) or set(r['results'])!=MARKETS:raise ValueError('all nine decisions required')
 when=utc(now)
 if not 0<=(when-utc(p['captured_utc'])).total_seconds()<=180:raise ValueError('decision expired')
 for m,z in r['results'].items():
  if set(z)!={'decision','reason','invalidation','card_ids','experience_ids'} or z['decision'] not in CHOICES or not 1<=len(z['reason'])<=1200 or not 1<=len(z['invalidation'])<=400:raise ValueError('decision shape')
  v=p['markets'][m];ids={x['id'] for x in v['knowledge']};ex={x['id'] for x in v['experience']}
  if not z['card_ids'] or not set(z['card_ids'])<=ids or not set(z['experience_ids'])<=ex:raise ValueError('citation not in evidence')
  # Hypotheses are direction-of-price research labels. No entry, stop, target, order or P&L.
  if z['decision']!='WAIT' and (v['state']!='READY' or v['reference_close'] is None or v['quote_age_s'] is None or not 0<=v['quote_age_s']<=15 or v['spread_atr'] is None or v['spread_atr']>.35):raise ValueError('quality or cost unsuitable for directional virtual hypothesis')
 if sum(z['decision']!='WAIT' for z in r['results'].values())>1:raise ValueError('one virtual hypothesis per round')
 return {'status':'VALIDATED_SYNTHETIC_RESEARCH','packet_hash':h,'result_hash':hash_(r),'validated_utc':when.isoformat(),'order_access':False,'model_called_by_runtime':False}


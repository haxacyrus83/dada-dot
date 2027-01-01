"""Offline research metrics, derived from the specialist prototype. No model or order access."""
import math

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

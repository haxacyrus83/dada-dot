"""Offline research metrics, derived from the specialist prototype. No model or order access."""
import math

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

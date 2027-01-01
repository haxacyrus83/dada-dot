"""MP-PAPER-EVAL-1: deterministic, offline research valuation. No broker/network access.
This prototype has no approved production risk profile. Test fixtures never count as results."""
from dataclasses import dataclass
from decimal import Decimal as D, ROUND_FLOOR
from datetime import datetime, timedelta, timezone
from typing import Optional
ZERO=D(0)
SCHEMA='MP-PAPER-EVAL-1'
def dec(x): 
    v=D(str(x))
    if not v.is_finite():raise ValueError('nonfinite')
    return v
def utc(t):
    if not isinstance(t,datetime) or t.utcoffset()!=timedelta(0):raise ValueError('UTC required')
    return t
@dataclass(frozen=True)
class Instrument:
    market:str
    multiplier:D
    fx:D
    step:D
    commission_per_unit_side:D
    slippage_abs:D
    financing_per_unit:D
    def validate(self):
        for v in (self.multiplier,self.fx,self.step,self.commission_per_unit_side,self.slippage_abs,self.financing_per_unit):
            if not isinstance(v,D) or not v.is_finite() or v<ZERO:raise ValueError('COST_UNKNOWN')
        if min(self.multiplier,self.fx,self.step)<=ZERO:raise ValueError('COST_UNKNOWN')
@dataclass(frozen=True)
class Risk:
    equity:D
    per_setup:D
    max_open:D
    max_group:D
    daily_loss:D
    drawdown:D
    approved:bool=False
    def validate(self):
        if self.approved is not True:raise ValueError('RISK_UNAPPROVED')
        if not all(isinstance(v,D) and v.is_finite() and v>ZERO for v in (self.equity,self.per_setup,self.max_open,self.max_group,self.daily_loss,self.drawdown)):raise ValueError('RISK_INVALID')
        if not (self.per_setup<=self.max_group<=self.max_open<=D(1) and self.daily_loss<=D(1) and self.drawdown<=D(1)):raise ValueError('RISK_INVALID')
@dataclass(frozen=True)
class Quote:
    market:str
    at:datetime
    bid:D
    ask:D
    quality:str='VERIFIED_TICK'
    def validate(self):
        utc(self.at)
        if self.quality not in ('VERIFIED_TICK','SYNTHETIC_TEST_ONLY'):raise ValueError('DATA_UNSUITABLE')
        if not all(isinstance(v,D) and v.is_finite() and v>ZERO for v in (self.bid,self.ask)) or self.ask<self.bid:raise ValueError('DATA_UNSUITABLE')
@dataclass(frozen=True)
class Plan:
    portfolio:str
    market:str
    side:str
    kind:str
    available_at:datetime
    valid_until:datetime
    stop:D
    target:D
    level:Optional[D]=None
    def validate(self):
        if self.portfolio not in ('DADA','ASTRA','CONSENSUS') or self.side not in ('BUY','SELL') or self.kind not in ('MARKET','LIMIT','STOP'):raise ValueError('INVALID_PLAN')
        utc(self.available_at);utc(self.valid_until)
        if self.valid_until<=self.available_at:raise ValueError('INVALID_PLAN')
        if not all(isinstance(v,D) and v.is_finite() and v>ZERO for v in (self.stop,self.target)):raise ValueError('INVALID_PLAN')
        if not (self.stop<self.target if self.side=='BUY' else self.stop>self.target):raise ValueError('INVALID_PLAN')
        if self.kind!='MARKET' and (not isinstance(self.level,D) or not self.level.is_finite() or self.level<=ZERO):raise ValueError('INVALID_PLAN')
def evaluator(plan, quotes, instrument, risk, *, open_risk=D(0),group_risk=D(0),daily_loss=D(0),drawdown=D(0),max_gap=timedelta(seconds=20),test_mode=False,coverage_until=None):
    """Eligible quote strictly later than analysis/consensus publication. Tick-only, no bar-path assumption.
    Costs denominated in simulated account currency and per unit of volume.
    Explicit fixed financing per unit is a versioned test/config input, not an actual broker swap estimator."""
    def out(status,**kw):return {'schema':SCHEMA,'status':status,'portfolio':plan.portfolio,'market':plan.market,'test_only':test_mode is True,**kw}
    try:
        plan.validate()
        if risk is None:return out('RISK_UNAPPROVED')
        risk.validate()
        # v0.2 is a fixture-only evaluator; there is no approved production profile.
        if test_mode is not True:return out('RISK_UNAPPROVED')
        if instrument is None:return out('COST_UNKNOWN')
        instrument.validate()
        if instrument.market!=plan.market:return out('COST_UNKNOWN')
        if not all(isinstance(v,D) and v.is_finite() and v>=ZERO for v in (open_risk,group_risk,daily_loss,drawdown)):return out('RISK_INVALID')
        if daily_loss>=risk.daily_loss or drawdown>=risk.drawdown:return out('RISK_HALTED')
        daily_capacity=risk.equity-risk.equity/(1-daily_loss)*(1-risk.daily_loss)-open_risk
        dd_capacity=risk.equity-risk.equity/(1-drawdown)*(1-risk.drawdown)-open_risk
        remaining=min(risk.equity*risk.per_setup,risk.equity*risk.max_open-open_risk,risk.equity*risk.max_group-group_risk,daily_capacity,dd_capacity)
        if remaining<=ZERO:return out('RISK_HALTED')
        if group_risk>open_risk:return out('RISK_INVALID')
        if not isinstance(max_gap,timedelta) or max_gap<=timedelta(0):return out('INVALID_INPUT')
        qs=list(quotes);prev=None;eligible_prev=plan.available_at;entry=None;qsize=None;initial_risk=None;mae=D(0);last_valid=None
        def exposure():
            return dict(entry_utc=entry_at.isoformat(),entry=str(entry),quantity=str(qsize),initial_risk=str(initial_risk),reserved_risk=str(initial_risk),observed_mae=str(mae),last_valid_quote={'at':last_valid.at.isoformat(),'bid':str(last_valid.bid),'ask':str(last_valid.ask)}) if entry is not None else {}
        def uncertain(at):
            return out('UNCERTAIN',reason='GAP',gap_start=eligible_prev.isoformat(),gap_observed_at=at.isoformat(),recovery_status='RECONCILIATION_REQUIRED',**exposure())
        c=instrument.commission_per_unit_side;slip=instrument.slippage_abs;unit=instrument.multiplier*instrument.fx;finance=instrument.financing_per_unit
        for q in qs:
            q.validate()
            if q.market!=plan.market or (q.quality=='SYNTHETIC_TEST_ONLY')!=test_mode:return out('DATA_UNSUITABLE')
            if prev is not None and q.at<=prev:return out('DATA_UNSUITABLE')
            prev=q.at
            if q.at<=plan.available_at:continue
            # Eligible gap clock starts at publication. The end of validity is exclusive.
            # A post-expiry quote can certify expiry only if the unobserved eligible interval is within the SLA.
            if entry is None and q.at>=plan.valid_until:
                if plan.valid_until-eligible_prev>max_gap:return uncertain(q.at)
                return out('EXPIRED')
            if q.at-eligible_prev>max_gap:return uncertain(q.at)
            eligible_prev=q.at
            last_valid=q
            if entry is None:
                p=q.ask if plan.side=='BUY' else q.bid
                eligible=plan.kind=='MARKET' or (p<=plan.level if (plan.kind=='LIMIT')==(plan.side=='BUY') else p>=plan.level)
                if not eligible:continue
                entry=p+slip if plan.side=='BUY' else p-slip
                if plan.kind=='LIMIT':entry=min(entry,plan.level) if plan.side=='BUY' else max(entry,plan.level)
                executable=q.bid if plan.side=='BUY' else q.ask
                if not (plan.stop<entry<plan.target if plan.side=='BUY' else plan.target<entry<plan.stop):return out('INVALIDATED',reason='ENTRY_OUTSIDE_PLAN')
                if (executable<=plan.stop if plan.side=='BUY' else executable>=plan.stop):return out('INVALIDATED',reason='STOP_ALREADY_BREACHED')
                stop_exec=plan.stop-slip if plan.side=='BUY' else plan.stop+slip
                per=abs(entry-stop_exec)*unit+2*c+finance
                if per<=ZERO:return out('RISK_INVALID')
                qsize=(remaining/per/instrument.step).to_integral_value(rounding=ROUND_FLOOR)*instrument.step
                if qsize<=ZERO:return out('RISK_TOO_SMALL')
                initial_risk=per*qsize;entry_at=q.at
                immediate_exit=executable-slip if plan.side=='BUY' else executable+slip
                immediate_net=(immediate_exit-entry)*(D(1) if plan.side=='BUY' else D(-1))*qsize*unit-qsize*(2*c+finance)
                mae=min(mae,immediate_net);continue
            executable=q.bid if plan.side=='BUY' else q.ask
            hypothetical_exit=executable-slip if plan.side=='BUY' else executable+slip
            gross=(hypothetical_exit-entry)*(D(1) if plan.side=='BUY' else D(-1))*qsize*unit
            net=gross-qsize*(2*c+finance)
            mae=min(mae,net)
            stop=executable<=plan.stop if plan.side=='BUY' else executable>=plan.stop
            target=executable>=plan.target if plan.side=='BUY' else executable<=plan.target
            if stop or target:
                return out('CLOSED',entry_utc=entry_at.isoformat(),exit_utc=q.at.isoformat(),entry=str(entry),exit=str(hypothetical_exit),quantity=str(qsize),gross_pnl=str(gross),fees=str(qsize*2*c),financing=str(qsize*finance),net_pnl=str(net),initial_risk=str(initial_risk),r=str(net/initial_risk),reason='STOP' if stop else 'TARGET',observed_mae=str(mae))
        if coverage_until is not None:
            utc(coverage_until)
            if prev is not None and coverage_until<prev:return out('DATA_UNSUITABLE')
            end=min(coverage_until,plan.valid_until) if entry is None else coverage_until
            if end-eligible_prev>max_gap:return uncertain(end)
            if entry is None and coverage_until>=plan.valid_until:return out('EXPIRED')
        return out('OPEN' if entry is not None else 'PENDING',**exposure())
    except ValueError as e:return out(str(e) if str(e) in ('COST_UNKNOWN','RISK_INVALID','RISK_UNAPPROVED','DATA_UNSUITABLE','INVALID_PLAN') else 'INVALID_INPUT')
def aggregate(trades,equity_path=None,*,test_mode=False):
    # No verified production ledger or approved profile is wired. Hard fail closed.
    # The structural aggregation tests use explicitly labeled fixtures only.
    if test_mode is not True: return {'closed':0,'net_pnl':None,'expectancy_r':None,'win_rate':None,'profit_factor':None,'profit_factor_status':'NO_TRADES','max_drawdown':None,'ranking_enabled':False,'evaluation_enabled':False}
    rows=[]; seen={}; scope=None
    for x in trades:
        if x.get('status')!='CLOSED' or x.get('test_only') is not True or x.get('provenance')!='SYNTHETIC_TEST_ONLY' or x.get('coverage_complete') is not True or x.get('costs_complete') is not True:continue
        if x.get('portfolio') not in ('DADA','ASTRA','CONSENSUS') or not all(isinstance(x.get(k),str) and x[k] for k in ('cohort','trade_id','profile_sha256')):continue
        if len(x['profile_sha256'])!=64 or any(c not in '0123456789abcdef' for c in x['profile_sha256']):continue
        this=(x['cohort'],x['portfolio'],x['profile_sha256'])
        if scope is None:scope=this
        if scope!=this:raise ValueError('MIXED_PORTFOLIO_OR_COHORT')
        key=(*this,x['trade_id'])
        if key in seen:
            if x!=seen[key]:raise ValueError('CONFLICTING_TRADE_ID')
            continue
        seen[key]=x;rows.append(x)
    if not rows:return {'closed':0,'net_pnl':None,'expectancy_r':None,'win_rate':None,'profit_factor':None,'profit_factor_status':'NO_TRADES','max_drawdown':None,'ranking_enabled':False,'test_only':True}
    net=[dec(x['net_pnl']) for x in rows];r=[dec(x['r']) for x in rows];profits=sum((x for x in net if x>0),ZERO);losses=-sum((x for x in net if x<0),ZERO)
    dd=None
    if equity_path is not None:
        vals=list(map(dec,equity_path))
        if vals and vals[0]>ZERO:
            peak=vals[0];dd=ZERO
            for v in vals:peak=max(peak,v);dd=max(dd,(peak-v)/peak)
    return {'closed':len(rows),'net_pnl':str(sum(net)),'expectancy_r':str(sum(r)/len(r)),'win_rate':str(D(sum(x>0 for x in net))/len(net)),'profit_factor':str(profits/losses) if losses else None,'profit_factor_status':'DEFINED' if losses else 'NO_LOSSES','max_drawdown':str(dd) if dd is not None else None,'ranking_enabled':False,'test_only':True}

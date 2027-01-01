import unittest,tempfile,concurrent.futures
from pathlib import Path
from dataclasses import replace
from test_evaluator import sim,q,plan,R,I,T,D,aggregate,evaluator
from datetime import timedelta
from reservation_ledger import FixtureLedger
W=[q(1,'100','101'),q(2,'105','106')]
class Extra(unittest.TestCase):
 def test_nonfixture_disabled(self):self.assertEqual(evaluator(plan(),[],I,R)['status'],'RISK_UNAPPROVED')
 def test_expiry_exclusive(self):self.assertEqual(sim(plan('BUY','LIMIT','100'),[q(15,'101','102'),q(30,'99.5','100')])['status'],'EXPIRED')
 def test_watermark_missing(self):self.assertEqual(sim(plan('BUY','LIMIT','100'),[q(1,'101','102')],coverage_until=T+timedelta(seconds=30))['status'],'UNCERTAIN')
 def test_watermark_after_open(self):
  x=sim(plan(),W[:1],coverage_until=T+timedelta(seconds=30));self.assertEqual(x['status'],'UNCERTAIN');self.assertEqual(x['reserved_risk'],x['initial_risk']);self.assertEqual(x['last_valid_quote']['bid'],'100')
 def test_open_exposure(self):
  x=sim(plan(),W[:1]);self.assertEqual(x['status'],'OPEN');self.assertEqual(x['entry'],'101.1');self.assertIsNotNone(x['quantity'])
 def test_daily_budget(self):self.assertEqual(sim(plan(),W,daily_loss=D('.0149'))['status'],'RISK_TOO_SMALL')
 def test_dd_budget(self):self.assertEqual(sim(plan(),W,drawdown=D('.0499'))['status'],'RISK_TOO_SMALL')
 def test_group_invalid(self):self.assertEqual(sim(plan(),W,group_risk=D(1))['status'],'RISK_INVALID')
 def row(self,**kw):return dict(status='CLOSED',test_only=True,provenance='SYNTHETIC_TEST_ONLY',portfolio='DADA',cohort='fixture-only-test',profile_sha256='a'*64,trade_id='fixture',coverage_complete=True,costs_complete=True,net_pnl='1',r='1')|kw
 def test_origin_unknown(self):self.assertEqual(aggregate([self.row(provenance='UNKNOWN')],test_mode=True)['closed'],0)
 def test_coverage_unknown(self):self.assertEqual(aggregate([self.row(coverage_complete=False)],test_mode=True)['closed'],0)
 def test_duplicate(self):self.assertEqual(aggregate([self.row(),self.row()],test_mode=True)['closed'],1)
 def test_conflict(self):
  with self.assertRaisesRegex(ValueError,'CONFLICTING'):aggregate([self.row(),self.row(net_pnl='2')],test_mode=True)
 def test_separation(self):
  with self.assertRaisesRegex(ValueError,'MIXED'):aggregate([self.row(),self.row(portfolio='ASTRA')],test_mode=True)
 def test_cohort(self):
  with self.assertRaisesRegex(ValueError,'MIXED'):aggregate([self.row(),self.row(cohort='other')],test_mode=True)
 def test_atomic_recovery(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'fixture.sqlite';seed=FixtureLedger(p);seed.close()
   risk=replace(R,max_group=D('.0025'))
   payload={'test_only':True,'entry':'101.1','entry_utc':T.isoformat(),'quantity':'7'}
   def attempt(i):
    l=FixtureLedger(p)
    try:return l.reserve('fixture','DADA',str(i),['overlap'],D(20),risk,day_start=D(10000),peak=D(10000),details=payload)
    finally:l.close()
   with concurrent.futures.ThreadPoolExecutor(2) as pool:r=list(pool.map(attempt,[1,2]))
   self.assertEqual(sorted(r),['RESERVED','RISK_TOO_SMALL'])
   l=FixtureLedger(p);rows=l.rows('fixture','DADA');self.assertEqual(len(rows),1)
   key=rows[0]['trade_id'];self.assertTrue(l.mark_uncertain('fixture','DADA',key));l.close()
   l=FixtureLedger(p);row=l.rows('fixture','DADA')[0];self.assertEqual(row['status'],'UNCERTAIN');self.assertEqual(row['amount'],'20');self.assertEqual(row['details'],payload)
   self.assertEqual(l.reserve('fixture','DADA','3',['other'],D(1),risk,day_start=D(10000),peak=D(10000),details=payload),'RECONCILIATION_REQUIRED')
   self.assertEqual(l.reserve('fixture','ASTRA','3',['other'],D(1),risk,day_start=D(10000),peak=D(10000),details=payload),'RESERVED');l.close()
 def test_production_aggregation_blocked(self):
  self.assertEqual(aggregate([self.row(test_only=False,provenance='VERIFIED_PAPER_LEDGER')])['closed'],0)
  self.assertFalse(aggregate([])['evaluation_enabled'])
 def test_daily_latch(self):
  with tempfile.TemporaryDirectory() as d:
   l=FixtureLedger(Path(d)/'fixture.sqlite')
   arg=dict(day_start=D(10000),peak=D(10000),details={'test_only':True})
   self.assertEqual(l.reserve('fixture','DADA','1',['g'],D(1),replace(R,equity=D(9850)),**arg),'RISK_HALTED')
   self.assertEqual(l.reserve('fixture','DADA','2',['g'],D(1),R,**arg),'RISK_HALTED');l.close()
if __name__=='__main__':unittest.main(verbosity=2)

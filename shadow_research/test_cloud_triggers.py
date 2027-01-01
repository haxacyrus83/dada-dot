import tempfile,unittest,datetime as dt
from pathlib import Path
import cloud_triggers as t
class TestTrigger(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.c=t.con(Path(self.temp.name)/'trig.db');self.base=dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=100)
        t.install(self.c,self.cfg())
    def tearDown(self):self.c.close();self.temp.cleanup()
    def ts(self,n):return t.iso(self.base+dt.timedelta(seconds=n))
    def cfg(self,rev='MP-TEST-A',n=0):
        return dict(copied_utc=self.ts(n),markets={k:dict(symbol=v,lower=90,upper=110,revision=rev,analysis_utc=self.ts(n),valid_until_utc=self.ts(300)) for k,v in t.NATIVE.items()})
    def frame(self,seq,n,b,market='EURUSD',quote_n=None):
        t.step(self.c,dict(seq=seq,captured=self.ts(n)),{market:dict(bid=b,quote_utc=self.ts(n if quote_n is None else quote_n))})
    def records(self):return [dict(x) for x in self.c.execute('SELECT * FROM events')]
    def test_exact_fourteen(self):self.assertEqual(t.report(self.c)['configured'],14)
    def test_upper_cross_dedup(self):
        self.frame(1,1,100);self.frame(2,2,110);self.frame(3,3,111)
        self.assertEqual(len(self.records()),1);self.assertEqual(self.records()[0]['direction'],'UP')
    def test_lower_cross(self):
        self.frame(1,1,100);self.frame(2,2,90)
        self.assertEqual(self.records()[0]['direction'],'DOWN')
    def test_outside_start_no_false_cross(self):
        self.frame(1,1,112);self.frame(2,2,114);self.assertEqual(len(self.records()),0)
        self.frame(3,3,100);self.frame(4,4,110);self.assertEqual(len(self.records()),1)
    def test_gap_resets(self):
        self.frame(1,1,100);self.frame(2,20,110);self.assertEqual(len(self.records()),0)
    def test_repeat_quote_no_cross(self):
        self.frame(1,1,100);self.frame(2,2,112,quote_n=1);self.assertEqual(len(self.records()),0)
    def test_no_retroactive_revision(self):
        self.frame(1,1,100);self.c.commit()
        t.install(self.c,self.cfg('MP-TEST-B',20))
        self.frame(2,19,110);self.assertEqual(self.records(),[]) # gap invalidated
        self.frame(3,21,112);self.assertEqual(self.records(),[])
        self.frame(4,22,100);self.frame(5,23,110)
        self.assertEqual(len(self.records()),1);self.assertIn('MP-TEST-B',self.records()[0]['rule_id'])
    def test_repeated_config_preserves_state(self):
        self.frame(1,1,100);self.frame(2,2,110);self.c.commit()
        t.install(self.c,self.cfg(n=3));self.frame(3,4,100);self.frame(4,5,110);self.assertEqual(len(self.records()),1)
if __name__=='__main__':unittest.main(verbosity=2)


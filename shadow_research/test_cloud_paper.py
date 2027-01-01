import tempfile,unittest,datetime as dt
from pathlib import Path
import cloud_paper as p
class CloudTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.c=p.con(Path(self.t.name)/'test.sqlite3'); self.base=p.now()-dt.timedelta(seconds=5)
        self.c.execute("UPDATE meta SET val=? WHERE key='started'",(p.iso(self.base-dt.timedelta(seconds=2)),));self.c.commit()
    def tearDown(self):self.c.close();self.t.cleanup()
    def ts(self,x):return p.iso(self.base+dt.timedelta(seconds=x))
    def frame(self,seq,x,bid,ask):
        return dict(seq=seq,captured_utc=self.ts(x),quotes={'EURUSD':dict(symbol='EURUSD',source='SYNTHETIC_OFFLINE_FIXTURE',status='synthetic',bid=bid,ask=ask,quote_utc=self.ts(x))})
    def packet(self,frames,signal=True):
        sig=dict(signal_id='DADA-SYNTHETIC',symbol='EURUSD',direction='BUY',order_type='BUY_LIMIT',entry=100,sl=90,tp=110,expiry=self.ts(120))
        return dict(schema='DADA_CLOUD_FEED_V1',source='DaDa-DoT-synthetic-only',frames=frames,events=[],decisions=[],signals=[dict(payload=sig,received=self.ts(0),delivery='Display only')] if signal else [])
    def test_limit_target_delayed_transfer(self):
        p.ingest(self.c,self.packet([self.frame(1,1,100,101),self.frame(2,2,98,99),self.frame(3,3,111,112)]))
        r=p.report(self.c)['paper'][0];self.assertEqual(r['state'],'CLOSED_SAMPLE');self.assertEqual(r['entry'],100);self.assertEqual(r['exit'],110)
    def test_duplicate_transfer(self):
        x=self.packet([self.frame(1,1,98,99)])
        p.ingest(self.c,x);self.assertEqual(p.ingest(self.c,x)['status'],'duplicate')
        self.assertEqual(p.report(self.c)['frame_count'],1)
    def test_does_not_import_other_route(self):
        x=self.packet([self.frame(1,1,98,99)]);x['signals'][0]['delivery']='Verified'
        p.ingest(self.c,x);self.assertEqual(p.report(self.c)['paper_count'],0)
    def test_missing_gap_uncertain(self):
        x=self.packet([self.frame(1,1,98,99)])
        p.ingest(self.c,x);self.assertEqual(p.report(self.c)['paper'][0]['state'],'OPEN_SAMPLE')
        # 25-second missing quote; set test origin earlier so later frame is not future.
        self.base-=dt.timedelta(seconds=40)
        # use first capture's actual times plus 25s, but current wall time guard requires old times;
        # direct independent evaluation test uses controlled time in DB.
        row=self.c.execute('SELECT last_sample FROM paper').fetchone()[0]
        later=p.iso(p.stamp(row)+dt.timedelta(seconds=25))
        self.c.execute('INSERT INTO quotes VALUES(?,?,?,?,?,?)',(2,'EURUSD',later,later,112,113));self.c.execute('INSERT INTO frames VALUES(?,?,?,?)',(2,later,'{}',p.iso()));p.evaluate(self.c)
        self.assertEqual(p.report(self.c)['paper'][0]['state'],'UNCERTAIN')
    def test_quote_rejects_stale_inverted(self):
        q=dict(symbol='EURUSD',source='SYNTHETIC_OFFLINE_FIXTURE',status='synthetic',bid=2,ask=1,quote_utc=self.ts(0));self.assertFalse(p.valid_quote(q,'EURUSD',self.ts(0)))
        q.update(bid=1,ask=2);self.assertFalse(p.valid_quote(q,'EURUSD',self.ts(21)))
if __name__=='__main__':unittest.main(verbosity=2)


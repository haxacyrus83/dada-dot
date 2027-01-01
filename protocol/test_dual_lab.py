import json,secrets,sqlite3,tempfile,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from dual_lab import Lab,MARKETS,commitment,validate_frame,digest
BASE=Path(__file__).resolve().parent/'shared_reference_packet.json'
EXPECTED_PACKET_SHA='19496d1f5f24ae522ced4297688a3914414b8d5abaf6e2e5a086b6952cfc834e'
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.now=datetime(2026,12,30,5,20,tzinfo=timezone.utc)
        self.lab=Lab(Path(self.tmp.name)/'test.sqlite',clock=lambda:self.now)
        self.keys=self.lab.provision_local_test_roles()
        self.bundle=json.loads(BASE.read_text())
        self.assertEqual(digest(self.bundle["packet"]),EXPECTED_PACKET_SHA)
        self.assertEqual(self.bundle["packet_sha256"],EXPECTED_PACKET_SHA)
        self.assertEqual(self.bundle["frame_id"],"MP-DUAL-"+EXPECTED_PACKET_SHA[:32])
        self.frames=self.bundle["packet"]["frames"]
        self.round=self.lab.freeze(self.frames,10,10)
        self.d=[dict(market=m,decision='WAIT',reason='TEST ONLY: synthetic reference',strategy_version='test',entry=None,sl=None,tp=None,analyzed_at_utc=self.now.isoformat(),valid_until_utc=(self.now+timedelta(seconds=20)).isoformat(),data_quality='WEB_SNAPSHOT_REFERENCE_ONLY',trigger_id=None,invalidation=None) for m in sorted(MARKETS)]
        self.n={r:secrets.token_hex(32) for r in self.keys}
    def tearDown(self): self.lab.db.close();self.tmp.cleanup()
    def c(self,r): self.lab.commit(self.keys[r],self.round,commitment(self.round,r,self.d,self.n[r]))
    def rv(self,r): self.lab.reveal(self.keys[r],self.round,self.d,self.n[r])
    def test_same_frame(self):
        self.assertEqual(self.lab.packet(self.keys['DADA'],self.round),self.lab.packet(self.keys['ASTRA'],self.round))
        self.assertEqual(len(self.frames),20)
    def test_unknown_key(self):
        with self.assertRaises(PermissionError):self.lab.packet('0'*64,self.round)
    def test_no_reprovision(self):
        with self.assertRaises(ValueError):self.lab.provision_local_test_roles()
    def test_no_overwrite(self):
        self.c('DADA')
        with self.assertRaises(sqlite3.IntegrityError):self.c('DADA')
    def test_no_early_reveal(self):
        self.c('DADA')
        with self.assertRaises(ValueError):self.rv('DADA')
    def test_sealed_first(self):
        self.c('DADA');self.c('ASTRA');self.rv('DADA')
        self.assertFalse(self.lab.results(self.keys['ASTRA'],self.round)['results_visible'])
    def test_two_reveals(self):
        self.c('DADA');self.c('ASTRA');self.rv('DADA');self.rv('ASTRA')
        self.assertEqual(set(self.lab.results(self.keys['DADA'],self.round)['analysts']),{'DADA','ASTRA'})
    def test_nonce_mismatch(self):
        self.c('DADA');self.c('ASTRA')
        with self.assertRaises(ValueError):self.lab.reveal(self.keys['DADA'],self.round,self.d,'0'*64)
    def test_role_bound(self):
        self.lab.commit(self.keys['ASTRA'],self.round,commitment(self.round,'DADA',self.d,self.n['DADA']))
        self.c('DADA')
        with self.assertRaises(ValueError):self.lab.reveal(self.keys['ASTRA'],self.round,self.d,self.n['DADA'])
    def test_reference_only(self):
        self.d[0]['decision']='BUY'
        with self.assertRaises(ValueError):self.c('DADA')
    def test_duplicate_market(self):
        self.d[0]['market']=self.d[1]['market']
        with self.assertRaises(ValueError):self.c('DADA')
    def test_deadline(self):
        self.c('DADA');self.now+=timedelta(seconds=11)
        with self.assertRaises(ValueError):self.c('ASTRA')
        self.rv('DADA');self.assertFalse(self.lab.results(self.keys['ASTRA'],self.round)['results_visible'])
        self.now+=timedelta(seconds=10)
        self.assertEqual(self.lab.results(self.keys['DADA'],self.round)['analysts']['ASTRA']['status'],'NO_RESPONSE')
    def test_no_consensus_before_reveal(self):
        with self.assertRaises(ValueError):self.lab.record_consensus(self.keys['DADA'],self.round,'EURUSD','test')
    def test_consensus_separate(self):
        self.c('DADA');self.c('ASTRA');self.rv('DADA');self.rv('ASTRA')
        self.assertEqual(self.lab.record_consensus(self.keys['DADA'],self.round,'EURUSD','test only')['status'],'AWAITING_PEER')
        self.assertEqual(self.lab.record_consensus(self.keys['ASTRA'],self.round,'EURUSD','test only')['status'],'JOINT_APPROVAL')
        with self.assertRaises(sqlite3.IntegrityError):self.lab.record_consensus(self.keys['ASTRA'],self.round,'EURUSD','other')
    def test_consensus_disagreement(self):
        self.c('DADA');self.c('ASTRA');self.rv('DADA');self.rv('ASTRA')
        self.lab.record_consensus(self.keys['DADA'],self.round,'EURUSD','one')
        self.assertEqual(self.lab.record_consensus(self.keys['ASTRA'],self.round,'EURUSD','two')['status'],'DISAGREEMENT')
        self.assertEqual(self.lab.db.execute('SELECT COUNT(*) FROM consensus_markets').fetchone()[0],0)
    def test_bad_frame(self):
        f=json.loads(json.dumps(self.frames[0]));f['q'].pop('EUR/USD')
        with self.assertRaises(ValueError):validate_frame(f)
    def test_duplicate_frame(self):
        with self.assertRaises(ValueError):self.lab.freeze([self.frames[0],self.frames[0]])
    def test_per_market_consensus(self):
        self.c('DADA');self.c('ASTRA');self.rv('DADA');self.rv('ASTRA')
        for market in MARKETS:
            self.lab.record_consensus(self.keys['DADA'],self.round,market,'test only '+market)
            self.lab.record_consensus(self.keys['ASTRA'],self.round,market,'test only '+market)
        out=self.lab.consensus_status(self.keys['DADA'],self.round)
        self.assertEqual(len(out['markets']),7)
        self.assertTrue(all(v['status']=='JOINT_APPROVAL' for v in out['markets'].values()))
    def test_consensus_isolation(self):
        self.c('DADA');self.c('ASTRA');self.rv('DADA');self.rv('ASTRA')
        self.lab.record_consensus(self.keys['DADA'],self.round,'EURUSD','test')
        self.lab.record_consensus(self.keys['ASTRA'],self.round,'XAUUSD','test')
        self.assertEqual(self.lab.consensus_status(self.keys['DADA'],self.round)['markets']['EURUSD']['status'],'AWAITING_PEER')
        self.assertEqual(self.lab.consensus_status(self.keys['DADA'],self.round)['markets']['BTCUSD']['status'],'NO_CONSENSUS')
    def test_no_missing_analyst_consensus(self):
        self.c('DADA');self.now+=timedelta(seconds=11);self.rv('DADA');self.now+=timedelta(seconds=10)
        with self.assertRaises(ValueError):self.lab.record_consensus(self.keys['DADA'],self.round,'EURUSD','test')
    def test_consultation_deadline(self):
        self.c('DADA');self.c('ASTRA');self.rv('DADA');self.rv('ASTRA');self.now+=timedelta(seconds=921)
        with self.assertRaises(ValueError):self.lab.record_consensus(self.keys['DADA'],self.round,'EURUSD','test')
    def test_invalid_consensus_market(self):
        self.c('DADA');self.c('ASTRA');self.rv('DADA');self.rv('ASTRA')
        with self.assertRaises(ValueError):self.lab.record_consensus(self.keys['DADA'],self.round,'X','test')
    def test_phase_agrees_after_reveal(self):
        self.c('DADA');self.c('ASTRA');self.rv('DADA')
        self.assertEqual(self.lab.phase(self.round),'REVEAL')
        self.rv('ASTRA')
        self.assertEqual(self.lab.phase(self.round),'CLOSED')
        self.assertEqual(self.lab.results(self.keys['DADA'],self.round)['phase'],'CLOSED')
    def test_bundled_packet_integrity(self):
        self.assertEqual(digest(self.bundle['packet']),EXPECTED_PACKET_SHA)
        self.assertEqual(self.bundle['quote_count'],140)
        self.assertEqual(self.bundle['frame_count'],20)
    def test_analysis_before_round_rejected(self):
        self.d[0]['analyzed_at_utc']=(self.now-timedelta(seconds=1)).isoformat()
        self.c('DADA');self.c('ASTRA')
        with self.assertRaises(ValueError):self.rv('DADA')
    def test_analysis_after_commit_rejected(self):
        self.d[0]['analyzed_at_utc']=(self.now+timedelta(seconds=1)).isoformat()
        self.c('DADA');self.c('ASTRA')
        with self.assertRaises(ValueError):self.rv('DADA')
    def test_validity_after_round_rejected(self):
        self.d[0]['valid_until_utc']=(self.now+timedelta(seconds=21)).isoformat()
        self.c('DADA');self.c('ASTRA')
        with self.assertRaises(ValueError):self.rv('DADA')
    def test_fake_trigger_rejected(self):
        self.d[0]['trigger_id']='TRIGGER-FABRICATED'
        with self.assertRaises(ValueError):self.c('DADA')
    def test_false_quality_rejected(self):
        self.d[0]['data_quality']='LIVE_TICK'
        with self.assertRaises(ValueError):self.c('DADA')
if __name__=='__main__':unittest.main()

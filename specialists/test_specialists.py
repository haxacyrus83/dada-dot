import copy, datetime as dt, json, importlib, unittest
from pathlib import Path

HERE=Path(__file__).parent
NOW=dt.datetime(2020,1,1,12,tzinfo=dt.timezone.utc)

def fixture(role):
    m=importlib.import_module(role+'_contract')
    k=json.loads((HERE/(role+'_knowledge.json')).read_text())
    cap=NOW.isoformat()
    v={'knowledge':k['cards'],'experience':[],'state':'READY','reference_close':100,'quote_age_s':0,'spread_atr':0.1}
    markets={s:copy.deepcopy(v) for s in m.MARKETS}
    if role=='vrm':
        for v in markets.values():
            v['regime_points']=[];v['regime']=m.regime_metrics([])
    if role=='ima':
        for s,v in markets.items():
            v['aligned_points']=[];v['intermarket']=m.intermarket_metrics(s,{x:[] for x in markets})
    p={'schema':m.VERSION,'agent':'DaDa '+role.upper(),'mode':'PAPER_RESEARCH_ONLY','order_access':False,'data_source':'SYNTHETIC_OFFLINE_FIXTURE','knowledge_version':k['version'],'knowledge_sha256':m.hash_(k),'captured_utc':cap,'prepared_utc':cap,'markets':markets}
    p['packet_hash']=m.hash_(p)
    r={'agent':p['agent'],'packet_hash':p['packet_hash'],'model_origin':'SYNTHETIC_OFFLINE_RESEARCH','results':{s:{'decision':'WAIT','reason':'Synthetic test only','invalidation':'No live data','card_ids':[k['cards'][0]['id']],'experience_ids':[]} for s in markets}}
    return m,p,r

class TestSpecialists(unittest.TestCase):
    def test_wait(self):
        for role in ('pams','msl','vrm','ima'):
            with self.subTest(role=role):
                m,p,r=fixture(role)
                self.assertEqual(m.validate_result(p,r,NOW.isoformat())['status'],'VALIDATED_SYNTHETIC_RESEARCH')
    def test_tampered_card(self):
        for role in ('pams','msl','vrm','ima'):
            with self.subTest(role=role):
                m,p,r=fixture(role);p['markets']['EURUSD']['knowledge'][0]['description']='changed';p.pop('packet_hash');p['packet_hash']=m.hash_(p)
                with self.assertRaises(ValueError):m.validate_packet(p)
    def test_wrong_source(self):
        for role in ('pams','msl','vrm','ima'):
            with self.subTest(role=role):
                m,p,r=fixture(role);p['data_source']='LIVE';p.pop('packet_hash');p['packet_hash']=m.hash_(p)
                with self.assertRaises(ValueError):m.validate_packet(p)
    def test_future_memory(self):
        for role in ('pams','msl','vrm','ima'):
            with self.subTest(role=role):
                m,p,r=fixture(role);p['markets']['EURUSD']['experience']=[{'agent':p['agent'],'recorded_utc':(NOW+dt.timedelta(seconds=1)).isoformat()}];p.pop('packet_hash');p['packet_hash']=m.hash_(p)
                with self.assertRaises(ValueError):m.validate_packet(p)
    def test_expired_result(self):
        for role in ('pams','msl','vrm','ima'):
            with self.subTest(role=role):
                m,p,r=fixture(role)
                with self.assertRaises(ValueError):m.validate_result(p,r,(NOW+dt.timedelta(seconds=181)).isoformat())

import math, unittest
from vrm import regime_metrics
from ima import intermarket_metrics

class TestMetrics(unittest.TestCase):
    def setUp(self):
        self.points = [[i*60,100*math.exp(i*.0001+math.sin(i)*.0001)] for i in range(121)]
    def test_regime_ready(self):
        out=regime_metrics(self.points)
        self.assertEqual(out['state'],'READY_CHART_ONLY')
        self.assertGreater(out['rv60_bps'],0)
        self.assertFalse(out['historical_hour_threshold_applied'])
    def test_regime_gap(self):
        self.assertEqual(regime_metrics(self.points[:30]+self.points[31:])['state'],'INSUFFICIENT_CONTIGUOUS_CHART_CLOSES')
    def test_aligned_identical(self):
        out=intermarket_metrics('A',{'A':self.points,'B':self.points})
        self.assertAlmostEqual(out['peers']['B']['correlation60'],1)
        self.assertFalse(out['historical_model_applied'])
    def test_unaligned(self):
        self.assertEqual(intermarket_metrics('A',{'A':self.points,'B':self.points[:-1]})['state'],'INSUFFICIENT_ALIGNED_CLOSES')
    def test_gap_rejected(self):
        with self.assertRaises(ValueError):
            intermarket_metrics('A',{'A':self.points,'B':self.points[:30]+self.points[31:]})

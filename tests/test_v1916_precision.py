#!/usr/bin/env python3
"""ECC TDD Verification Suite for V1.9.16 Precision Indicators & Non-Regression."""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build_ranking as br


class TestPrecisionIndicators(unittest.TestCase):
    def test_clv_strong_close_and_upper_shadow(self):
        self.assertAlmostEqual(br.calc_clv(110.0, 100.0, 109.0), 0.9, places=3)
        self.assertAlmostEqual(br.calc_clv(110.0, 100.0, 101.0), 0.1, places=3)
        # Edge case: flat bar high == low
        self.assertAlmostEqual(br.calc_clv(100.0, 100.0, 100.0), 0.5, places=3)

    def test_vcp_ratio_contraction_vs_expansion(self):
        # 15 wide days (TR=4.0) followed by 5 tight days (TR=1.0) -> ATR5=1.0, ATR20=3.25 -> ratio ~0.308
        tr_tight = [4.0] * 15 + [1.0] * 5
        self.assertLess(br.calc_vcp_ratio(tr_tight), 0.85)
        # Expansion: 15 tight days followed by 5 wide days
        tr_wide = [1.0] * 15 + [4.0] * 5
        self.assertGreater(br.calc_vcp_ratio(tr_wide), 1.0)
        # Edge case: short series
        self.assertEqual(br.calc_vcp_ratio([1.0] * 5), 1.0)

    def test_bias20_calculation_and_zero_guard(self):
        self.assertAlmostEqual(br.calc_bias20(105.0, 100.0), 5.0, places=2)
        self.assertAlmostEqual(br.calc_bias20(120.0, 100.0), 20.0, places=2)
        self.assertEqual(br.calc_bias20(100.0, 0.0), 0.0)
        self.assertEqual(br.calc_bias20(100.0, None), 0.0)

    def test_precision_score_rewards_quality_and_penalizes_traps(self):
        quality = {
            'close': 104.0, 'MA20': 100.0, 'MA60': 95.0,
            'volume_ratio': 1.6, 'clv': 0.85, 'vcp_ratio': 0.75,
            'bias20': 4.0, 'breakout': '放量突破20日高點'
        }
        fake_breakout_trap = {
            'close': 118.0, 'MA20': 100.0, 'MA60': 95.0,
            'volume_ratio': 4.5, 'clv': 0.15, 'vcp_ratio': 1.5,
            'bias20': 18.0, 'breakout': '放量突破20日高點'
        }
        q_score = br.compute_precision_score(quality, rs20=12.0, regime_score=70.0)
        t_score = br.compute_precision_score(fake_breakout_trap, rs20=2.0, regime_score=30.0)
        self.assertGreaterEqual(q_score, 85)
        self.assertLessEqual(t_score, 30)

    def test_regime_adaptation_bearish_vs_bullish(self):
        chasing = {
            'close': 110.0, 'MA20': 100.0, 'MA60': 95.0,
            'volume_ratio': 1.5, 'clv': 0.75, 'vcp_ratio': 0.9,
            'bias20': 10.0, 'breakout': '放量突破20日高點'
        }
        bull_score = br.compute_precision_score(chasing, rs20=6.0, regime_score=75.0)
        bear_score = br.compute_precision_score(chasing, rs20=6.0, regime_score=30.0)
        self.assertGreater(bull_score, bear_score)


if __name__ == '__main__':
    unittest.main(verbosity=2)

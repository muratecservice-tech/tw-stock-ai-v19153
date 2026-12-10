#!/usr/bin/env python3
"""ECC TDD Verification Suite for V1.9.17 TWSE T86 Institutional Chip Filter."""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cloud_update_institutional as cui
import build_ranking as br


class TestInstitutionalChipFilter(unittest.TestCase):
    def test_parse_t86_payload_dynamic_headers(self):
        sample = {
            "stat": "OK",
            "fields": [
                "證券代號", "證券名稱",
                "外陸資買進股數(不含外資自營商)", "外陸資賣出股數(不含外資自營商)",
                "外陸資買賣超股數(不含外資自營商)",
                "外資自營商買進股數", "外資自營商賣出股數", "外資自營商買賣超股數",
                "投信買進股數", "投信賣出股數", "投信買賣超股數",
                "自營商買賣超股數", "三大法人買賣超股數"
            ],
            "data": [
                ["2330", "台積電", "0", "0", "5,000,000", "0", "0", "-500,000", "0", "0", "1,200,000", "300,000", "6,000,000"],
                ["0050", "元大台灣50", "0", "0", "1,000,000", "0", "0", "0", "0", "0", "0", "0", "1,000,000"],
                ["2603", "長榮", "0", "0", "-2,000,000", "0", "0", "0", "0", "0", "800,000", "-100,000", "-1,300,000"],
            ]
        }
        parsed = cui.parse_t86_payload(sample)
        # 0050 ETF should be excluded (starts with '0')
        self.assertNotIn("0050", parsed)
        self.assertEqual(parsed["2330"]["foreign_net"], 4_500_000)
        self.assertEqual(parsed["2330"]["trust_net"], 1_200_000)
        self.assertEqual(parsed["2330"]["total_net"], 6_000_000)
        self.assertEqual(parsed["2603"]["foreign_net"], -2_000_000)
        self.assertEqual(parsed["2603"]["trust_net"], 800_000)

    def test_rolling_5d_and_trust_streak(self):
        hist = {
            "2026-12-05": {"2330": {"foreign_net": 1000, "trust_net": -500, "dealer_net": 0, "total_net": 500}},
            "2026-12-08": {"2330": {"foreign_net": 2000, "trust_net": 1000, "dealer_net": 0, "total_net": 3000}},
            "2026-12-09": {"2330": {"foreign_net": 3000, "trust_net": 2000, "dealer_net": 0, "total_net": 5000}},
        }
        summary = cui.compute_rolling_summary(hist, "2026-12-09")
        self.assertEqual(summary["2330"]["trust_streak"], 2)
        self.assertEqual(summary["2330"]["foreign_streak"], 3)
        self.assertEqual(summary["2330"]["trust_net_5d"], 2500)

    def test_precision_score_with_and_without_chip(self):
        base_m = {
            'close': 103.0, 'MA20': 100.0, 'MA60': 96.0,
            'volume_ratio': 1.4, 'clv': 0.72, 'vcp_ratio': 0.80,
            'bias20': 3.0, 'breakout': '尚未突破20日高點'
        }
        no_chip = br.compute_precision_score(base_m, rs20=6.0, regime_score=50.0, inst=None)
        strong_chip = br.compute_precision_score(
            base_m, rs20=6.0, regime_score=50.0,
            inst={'trust_streak': 3, 'trust_net_5d': 500_000, 'buy_vol_ratio': 15.0}
        )
        dump_chip = br.compute_precision_score(
            base_m, rs20=6.0, regime_score=50.0,
            inst={'trust_streak': 0, 'trust_net_5d': -200_000, 'buy_vol_ratio': -20.0}
        )
        self.assertGreater(strong_chip, no_chip)
        self.assertLess(dump_chip, no_chip)


if __name__ == '__main__':
    unittest.main(verbosity=2)

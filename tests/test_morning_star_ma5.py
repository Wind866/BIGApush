"""启明星策略 MA5 / 量比口径回归测试。

为什么单独钉这个：`rolling` 和 `shift` 都是「向后看」的算子，位置 i 的窗口是
[i-k+1, i]。而本策略的数据是倒序（idx0=最新），在倒序上直接算，位置 0 前面没有
数据，`ma5` 必然是 NaN，`_is_morning_star_pattern` 里 `pd.isna(ma5)` 就恒真，
「收盘价突破 5 日线」永不成立 —— 整个策略一条信号都出不来。`volume_ratio` 同理
（`shift(1)` 在位置 0 取不到「昨天」），信号里的量比会显示成 nan。

这一点在本仓库被改错过两次（先误判为 bug、后又误撤回修复），所以用真实数值钉死：
最新行 MA5 必须等于最近 5 个交易日收盘均值，且教科书式启明星形态必须能出信号。

注意：本文件需要 pandas。ci.yml 的依赖安装里已包含 pandas，否则这些断言会被
跳过 —— 那样策略层等于零覆盖，正是这个 bug 能连续漏过两次的原因。
"""
from __future__ import annotations

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    import pandas as pd

    HAVE_PANDAS = True
except Exception:  # pragma: no cover
    HAVE_PANDAS = False


@unittest.skipUnless(HAVE_PANDAS, "需要 pandas（ci.yml 已安装）")
class MorningStarMa5Test(unittest.TestCase):
    ROWS = [
        # date,        open,  close, volume
        ("2026-11-20", 10.05, 11.00, 3_000_000),  # 最新：长阳（第三根）
        ("2026-11-19", 10.00, 10.05, 1_000_000),  # 小实体（第二根）
        ("2026-11-18", 11.00, 10.00, 1_200_000),  # 长阴（第一根）
        ("2026-11-17", 11.30, 11.40, 1_100_000),
        ("2026-11-16", 11.45, 11.50, 1_050_000),
        ("2026-11-13", 11.55, 11.60, 1_000_000),
        ("2026-11-12", 11.60, 11.70, 980_000),
        ("2026-11-11", 11.70, 11.80, 970_000),
        ("2026-11-10", 11.80, 11.90, 960_000),
        ("2026-11-07", 11.90, 12.00, 950_000),
    ]

    def _frame(self):
        df = pd.DataFrame(self.ROWS, columns=["date", "open", "close", "volume"])
        df["high"] = df[["open", "close"]].max(axis=1) * 1.01
        df["low"] = df[["open", "close"]].min(axis=1) * 0.99
        df["date"] = pd.to_datetime(df["date"])
        df["market_cap"] = 5e9
        return df

    def test_latest_ma5_equals_true_mean(self):
        from strategy.morning_star import MorningStarStrategy

        df = self._frame()
        ind = MorningStarStrategy().calculate_indicators(df.copy())
        true_ma5 = df["close"].iloc[:5].mean()  # 倒序：前 5 行即最近 5 个交易日
        self.assertFalse(
            pd.isna(ind["ma5"].iloc[0]),
            "最新行 MA5 为 NaN：rolling 又算在倒序数据上了，该策略会永远不出信号",
        )
        self.assertAlmostEqual(float(ind["ma5"].iloc[0]), float(true_ma5), places=6)

    def test_volume_ratio_not_nan_on_latest(self):
        from strategy.morning_star import MorningStarStrategy

        df = self._frame()
        ind = MorningStarStrategy().calculate_indicators(df.copy())
        self.assertFalse(
            pd.isna(ind["volume_ratio"].iloc[0]),
            "最新行量比为 NaN：shift(1) 在倒序数据的位置 0 取不到「昨天」",
        )
        self.assertAlmostEqual(float(ind["volume_ratio"].iloc[0]), 3.0, places=6)

    def test_textbook_morning_star_yields_signal(self):
        from strategy.morning_star import MorningStarStrategy

        signals = MorningStarStrategy().select_stocks(self._frame(), "测试股")
        self.assertEqual(len(signals), 1, f"教科书式启明星形态应出 1 条信号，实际 {len(signals)}")
        self.assertAlmostEqual(float(signals[0]["close"]), 11.0, places=2)
        self.assertAlmostEqual(float(signals[0]["volume_ratio"]), 3.0, places=2)

    def test_ascending_input_still_correct(self):
        """防御分支：入参为正序时 MA5 也必须正确。"""
        from strategy.morning_star import MorningStarStrategy

        df = self._frame().sort_values("date").reset_index(drop=True)
        ind = MorningStarStrategy().calculate_indicators(df.copy())
        self.assertAlmostEqual(
            float(ind["ma5"].iloc[-1]), float(df["close"].tail(5).mean()), places=6
        )


if __name__ == "__main__":
    unittest.main()

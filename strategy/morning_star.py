"""
启明星策略 - 三根K线底部反转形态

指标定义：
1. 第一根K线：长阴线（收盘价 < 开盘价，实体长度 > 0.03）
   - 表示下跌趋势

2. 第二根K线：小实体K线（开盘价和收盘价接近）
   - 可以是阳线或阴线，但实体很小
   - 表示市场犹豫

3. 第三根K线：长阳线（收盘价 > 开盘价，实体长度 > 阈值）
   - 必须突破5日均线
   - 表示反转上升

选股条件：
- 三根K线按顺序出现
- 第一根K线是长阴线（实体 > 0.03）
- 第二根K线是小实体
- 第三根K线是长阳线且满足突破条件（突破5日均线）
"""
import pandas as pd
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from strategy.base_strategy import BaseStrategy
from utils.market_cap import to_yi  # 市值统一口径：元 → 亿元，未知返回 None


class MorningStarStrategy(BaseStrategy):
    """启明星策略 - 三根K线底部反转形态"""

    def __init__(self, params=None):
        # 默认参数
        default_params = {
            'lookback_days': 3,         # 回溯天数（只需检查最近3天）
            'small_body_ratio': 0.3,    # 第二根K线实体与第一根K线实体的比例阈值
            'long_candle_ratio': 0.5,   # 第三根K线实体与第一根K线实体的最小比例（已弃用）
            'volume_ratio': 1.5,        # 第三根K线成交量与第二根K线的比例
            'first_body_threshold': 0.03,# 第一根K线（长阴线）实体最小百分比（3%）
            'third_candle_rise_pct': 5,  # 第三根K线（长阳线）最低涨幅百分比（%）
        }

        # 合并用户参数
        if params:
            default_params.update(params)

        super().__init__("启明星策略", default_params)

    def calculate_indicators(self, df) -> pd.DataFrame:
        """
        计算启明星策略所需的指标
        """
        result = df.copy()

        # 计算K线实体大小（百分比幅度）
        # 实体 = |close - open| / open，表示涨跌幅
        result['body_size'] = abs(result['close'] - result['open']) / result['open']

        # 计算K线方向（1=阳线，-1=阴线）
        result['candle_direction'] = (result['close'] > result['open']).astype(int) * 2 - 1

        # 成交量比例与 5 日均线
        #
        # ⚠️ rolling 和 shift 都是「向后看」的算子：位置 i 的窗口是 [i-k+1, i]。
        # 本策略的数据是倒序（idx0=最新，见 select_stocks 里的 iloc[0:3]），
        # 在倒序上直接算，位置 0 前面没有数据，结果必然是 NaN：
        #   - ma5 为 NaN  → _is_morning_star_pattern 里 pd.isna(ma5) 恒真
        #     → 「收盘价突破 5 日线」永不成立 → 该策略永远不出信号；
        #   - volume_ratio 为 NaN → 信号里的量比显示为 nan。
        # 故先按时间正序计算，再按位置翻回，保持返回顺序与入参一致。
        # 用 to_numpy() 赋值而非带索引的 Series：倒序视图的索引标签也是反的，
        # 直接赋值会按标签对齐而错位。
        descending = True
        if len(result) >= 2:
            try:
                descending = str(result['date'].iloc[0]) >= str(result['date'].iloc[-1])
            except (KeyError, IndexError):
                descending = True

        if descending:
            chron_close = result['close'].iloc[::-1]
            chron_volume = result['volume'].iloc[::-1]
            result['ma5'] = chron_close.rolling(window=5).mean().iloc[::-1].to_numpy()
            result['volume_ratio'] = (chron_volume / chron_volume.shift(1)).iloc[::-1].to_numpy()
        else:
            result['ma5'] = result['close'].rolling(window=5).mean().to_numpy()
            result['volume_ratio'] = (result['volume'] / result['volume'].shift(1)).to_numpy()

        # 填充缺失值
        # 注意：进入本函数的 df 是**倒序**（idx0=最新，见 select_stocks 里的 iloc[0:3]），
        # 所以 ffill() 的方向是「用更新的一行去填更早的一行」，属于未来数据。
        # 之所以保留：本策略只读最新 3 行，而这几行的指标都能直接算出（NaN 只出现在
        # 最早的 4 行，即尾部），填充不影响判定结果；但不要据此认为 ffill 在这里是安全的，
        # 也不要改成 bfill（倒序下 bfill 才是「用历史填未来」，可正序调用时又反过来）。
        result = result.ffill()

        # 市值由数据层（腾讯行情）提供，取不到就保持缺失。
        # 原来这里用 close * 2e8 编一个假市值（等于假设总股本 2 亿股），
        # 会让市值分档 / 小盘筛选建立在虚构数据上。

        return result

    def get_selection_criteria(self):
        """
        获取选股条件描述
        :return: 选股条件描述列表
        """
        criteria = []

        # 条件1：第一根K线（长阴线）
        first_body_threshold = self.params.get('first_body_threshold', 0.03)
        criteria.append(f"1. 第一根K线（长阴线）：收盘价 < 开盘价，实体长度 > {first_body_threshold}，表示下跌趋势")

        # 条件2：第二根K线（小实体）
        small_body_ratio = self.params['small_body_ratio'] * 100
        criteria.append(f"2. 第二根K线（小实体）：实体长度 <= 第一根K线实体的{small_body_ratio:.0f}%，可以是阳线或阴线，表示市场犹豫")

        # 条件3：第三根K线（长阳线）
        volume_ratio = self.params['volume_ratio']
        rise_pct = self.params.get('third_candle_rise_pct', 5)
        criteria.append(f"3. 第三根K线（长阳线）：收盘价 > 开盘价，涨幅 > {rise_pct}%，收盘价突破5日均线，成交量 >= 第二根K线成交量的{volume_ratio:.1f}倍，表示反转上升")

        return criteria

    def select_stocks(self, df, stock_name='') -> list:
        """
        选股逻辑 - 识别启明星形态
        只检查最新的三根K线（今天、昨天、前天）
        """
        if df.empty or len(df) < 3:
            return []

        # 快速预检查：过滤退市/异常股票
        if stock_name:
            if '退' in stock_name or '未知' in stock_name or '已退' in stock_name:
                return []
            if stock_name.startswith('ST') or stock_name.startswith('*ST'):
                return []

        # 计算技术指标（包括MA5等）
        df = self.calculate_indicators(df.copy())

        # 获取最新一天的数据
        latest = df.iloc[0]
        latest_date = latest['date']

        # 快速检查：最新一天是否有有效交易
        if latest['volume'] <= 0 or pd.isna(latest['close']):
            return []

        # 只需检查最新三根K线（今天、昨天、前天）
        # df数据是倒序排列（最新在前）
        first_candle = df.iloc[0]      # 最新K线（第三根/阳线）
        second_candle = df.iloc[1]     # 第二根K线
        third_candle = df.iloc[2]      # 第一根K线（最旧/阴线）

        # 快速检查：第三根K线涨幅是否达到阈值
        # 只做快速过滤，详细条件在 _is_morning_star_pattern 中逐条验证
        rise_pct = self.params.get('third_candle_rise_pct', 5)
        third_candle_change = (first_candle['close'] - first_candle['open']) / first_candle['open'] * 100
        if third_candle_change <= rise_pct:
            return []

        # 检查是否满足启明星形态
        if self._is_morning_star_pattern(first_candle, second_candle, third_candle):
            # 关键日期：最新K线（确认日）的日期
            key_date = first_candle['date']
            key_date_str = key_date.strftime('%Y-%m-%d') if hasattr(key_date, 'strftime') else str(key_date)[:10]

            # 构建选股信号
            # 取不到就是未知（展示为「—」），不再猜一个假市值
            market_cap_val = latest.get('market_cap')

            signal_info = {
                'date': latest_date,
                'close': round(latest['close'], 2),
                'volume_ratio': round(latest.get('volume_ratio', 1.0), 2),
                'market_cap': to_yi(market_cap_val),
                'reasons': ['启明星形态'],
                'key_date': key_date_str,
                'key_date_type': '启明星确认日',
                'pattern_date': first_candle['date'],
                'pattern_details': {
                    'first_candle_date': third_candle['date'],
                    'first_candle_close': round(third_candle['close'], 2),
                    'first_candle_open': round(third_candle['open'], 2),
                    'second_candle_date': second_candle['date'],
                    'second_candle_close': round(second_candle['close'], 2),
                    'second_candle_open': round(second_candle['open'], 2),
                    'third_candle_date': first_candle['date'],
                    'third_candle_close': round(first_candle['close'], 2),
                    'third_candle_open': round(first_candle['open'], 2),
                }
            }
            return [signal_info]

        return []

    def _is_morning_star_pattern(self, first_candle, second_candle, third_candle) -> bool:
        """
        检查是否满足启明星形态
        验证顺序：第三根K线 → 第一根K线 → 第二根K线
        """
        # 第三根K线（最新）：阳线
        # 启明星形态的确认是第三根必须是阳线，表示反转
        third_is_bullish = first_candle['close'] > first_candle['open']
        if not third_is_bullish:
            return False

        # 第三根阳线涨幅达到阈值
        rise_pct = self.params.get('third_candle_rise_pct', 5)
        third_candle_change = (first_candle['close'] - first_candle['open']) / first_candle['open'] * 100
        if third_candle_change <= rise_pct:
            return False

        # 第三根K线必须突破5日均线
        ma5 = first_candle.get('ma5')
        if pd.isna(ma5) or first_candle['close'] <= ma5:
            return False

        # 第一根K线（最旧）：长阴线，实体百分比 > 1%
        # 启明星形态的核心是第一根必须是长阴线，表示下跌趋势
        first_body_threshold = self.params.get('first_body_threshold', 0.03)
        # 计算实体百分比：|close - open| / open
        first_body = abs(third_candle['close'] - third_candle['open']) / third_candle['open']
        first_is_bearish = third_candle['close'] < third_candle['open']

        if not first_is_bearish or first_body < first_body_threshold:
            return False

        # 第二根K线：小实体
        # 表示市场犹豫阶段
        second_body = abs(second_candle['close'] - second_candle['open']) / second_candle['open']
        small_body_threshold = first_body * self.params['small_body_ratio']

        if second_body > small_body_threshold:
            return False

        # 成交量检查：第三根K线成交量 >= 第二根的1.5倍
        volume_ratio = first_candle['volume'] / second_candle['volume'] if second_candle['volume'] > 0 else 0
        if volume_ratio < self.params['volume_ratio']:
            return False

        return True

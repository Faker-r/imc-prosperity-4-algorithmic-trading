from datamodel import OrderDepth, UserId, TradingState, Order
from typing import List, Dict
import json
import math


class Trader:

    POSITION_LIMIT = 80

    def bid(self):
        return 15

    def run(self, state: TradingState):
        result: Dict[str, List[Order]] = {}

        # ── Restore persisted state ──────────────────────────────
        trader_state = {}
        if state.traderData:
            try:
                trader_state = json.loads(state.traderData)
            except Exception:
                trader_state = {}

        # ── INTARIAN_PEPPER_ROOT: Trend-following (buy & hold) ───
        if "INTARIAN_PEPPER_ROOT" in state.order_depths:
            result["INTARIAN_PEPPER_ROOT"] = self.trade_pepper_root(
                state, trader_state
            )

        # ── ASH_COATED_OSMIUM: Market-making (mean reversion) ────
        if "ASH_COATED_OSMIUM" in state.order_depths:
            result["ASH_COATED_OSMIUM"] = self.trade_osmium(
                state, trader_state
            )

        # ── Persist state ────────────────────────────────────────
        trader_data_str = json.dumps(trader_state)
        conversions = 0
        return result, conversions, trader_data_str

    # ══════════════════════════════════════════════════════════════
    #  INTARIAN_PEPPER_ROOT — steady uptrend (~+0.001 per ts)
    #  Strategy: accumulate max long, ride the trend
    # ══════════════════════════════════════════════════════════════
    def trade_pepper_root(self, state: TradingState, ts: dict) -> List[Order]:
        product = "INTARIAN_PEPPER_ROOT"
        orders: List[Order] = []
        od: OrderDepth = state.order_depths[product]
        position = state.position.get(product, 0)

        best_bid = max(od.buy_orders.keys()) if od.buy_orders else None
        best_ask = min(od.sell_orders.keys()) if od.sell_orders else None

        # Fair value: use mid price (the trend is priced in by the bots)
        if best_bid is not None and best_ask is not None:
            mid = (best_bid + best_ask) / 2
        elif best_bid is not None:
            mid = best_bid
        elif best_ask is not None:
            mid = best_ask
        else:
            return orders

        # Track EMA for fair value
        ema_key = "pepper_ema"
        alpha = 0.3
        if ema_key in ts:
            ema = ts[ema_key] * (1 - alpha) + mid * alpha
        else:
            ema = mid
        ts[ema_key] = ema

        # Since the price trends UP, we want to be maximally LONG
        # Aggressive buying: take all sell orders at or below fair value + small buffer
        # The trend is ~0.1 per tick, so we're willing to pay slightly above mid
        fair = ema + 1  # bias up because of uptrend

        room_to_buy = self.POSITION_LIMIT - position

        # 1) Take (lift) sell orders up to our fair value
        if room_to_buy > 0 and od.sell_orders:
            for ask_price in sorted(od.sell_orders.keys()):
                if ask_price <= fair:
                    available = -od.sell_orders[ask_price]  # volumes are negative
                    qty = min(available, room_to_buy)
                    if qty > 0:
                        orders.append(Order(product, ask_price, qty))
                        room_to_buy -= qty
                else:
                    break
                if room_to_buy <= 0:
                    break

        # 2) Place passive buy order to accumulate remaining
        if room_to_buy > 0 and best_bid is not None:
            # Join at best_bid + 1 to get priority (penny the bid)
            buy_price = best_bid + 1
            orders.append(Order(product, buy_price, room_to_buy))

        # We generally do NOT sell pepper root because the trend is up.
        # Only sell if we somehow went over limit (shouldn't happen) or
        # if there's an extreme deviation above fair value (rare).

        return orders

    # ══════════════════════════════════════════════════════════════
    #  ASH_COATED_OSMIUM — mean-reverting around ~10,000
    #  Strategy: market-make + mean-revert around fair value
    # ══════════════════════════════════════════════════════════════
    def trade_osmium(self, state: TradingState, ts: dict) -> List[Order]:
        product = "ASH_COATED_OSMIUM"
        orders: List[Order] = []
        od: OrderDepth = state.order_depths[product]
        position = state.position.get(product, 0)

        best_bid = max(od.buy_orders.keys()) if od.buy_orders else None
        best_ask = min(od.sell_orders.keys()) if od.sell_orders else None

        if best_bid is not None and best_ask is not None:
            mid = (best_bid + best_ask) / 2
        elif best_bid is not None:
            mid = best_bid
        elif best_ask is not None:
            mid = best_ask
        else:
            return orders

        # EMA for adaptive fair value
        ema_key = "osmium_ema"
        alpha = 0.15
        if ema_key in ts:
            ema = ts[ema_key] * (1 - alpha) + mid * alpha
        else:
            ema = mid
        ts[ema_key] = ema

        fair = round(ema)  # fair value integer

        # ─── Phase 1: take (aggress) mispriced orders ──────────
        buy_orders: List[Order] = []
        sell_orders: List[Order] = []
        room_to_buy = self.POSITION_LIMIT - position
        room_to_sell = self.POSITION_LIMIT + position

        # Buy (hit) sell orders strictly below fair value
        if od.sell_orders:
            for ask_price in sorted(od.sell_orders.keys()):
                if ask_price < fair and room_to_buy > 0:
                    available = -od.sell_orders[ask_price]
                    qty = min(available, room_to_buy)
                    if qty > 0:
                        buy_orders.append(Order(product, ask_price, qty))
                        room_to_buy -= qty
                else:
                    break

        # Sell (hit) buy orders strictly above fair value
        if od.buy_orders:
            for bid_price in sorted(od.buy_orders.keys(), reverse=True):
                if bid_price > fair and room_to_sell > 0:
                    available = od.buy_orders[bid_price]
                    qty = min(available, room_to_sell)
                    if qty > 0:
                        sell_orders.append(Order(product, bid_price, -qty))
                        room_to_sell -= qty
                else:
                    break

        # ─── Phase 2: passive market-making orders ─────────────
        # Skew quotes based on current position to reduce inventory risk
        skew = -int(position * 0.1)

        spread_half = 2  # base half-spread

        buy_price = fair - spread_half + skew
        sell_price = fair + spread_half + skew

        # Make sure buy < sell
        if buy_price >= sell_price:
            buy_price = fair - 1
            sell_price = fair + 1

        if room_to_buy > 0:
            buy_orders.append(Order(product, buy_price, room_to_buy))
        if room_to_sell > 0:
            sell_orders.append(Order(product, sell_price, -room_to_sell))

        orders = buy_orders + sell_orders
        return orders
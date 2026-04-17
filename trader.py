from datamodel import OrderDepth, UserId, TradingState, Order, Listing, Observation, ProsperityEncoder, Symbol, Trade, TradingState
from typing import List, Dict, Any
import json
import math


class Logger:
    def __init__(self) -> None:
        self.logs = ""
        self.max_log_length = 3750

    def print(self, *objects: Any, sep: str = " ", end: str = "\n") -> None:
        self.logs += sep.join(map(str, objects)) + end

    def flush(self, state: TradingState, orders: dict[Symbol, list[Order]], conversions: int, trader_data: str) -> None:
        base_length = len(
            self.to_json(
                [
                    self.compress_state(state, ""),
                    self.compress_orders(orders),
                    conversions,
                    "",
                    "",
                ]
            )
        )

        # We truncate state.traderData, trader_data, and self.logs to the same max. length to fit the log limit
        max_item_length = (self.max_log_length - base_length) // 3

        print(
            self.to_json(
                [
                    self.compress_state(state, self.truncate(state.traderData, max_item_length)),
                    self.compress_orders(orders),
                    conversions,
                    self.truncate(trader_data, max_item_length),
                    self.truncate(self.logs, max_item_length),
                ]
            )
        )

        self.logs = ""

    def compress_state(self, state: TradingState, trader_data: str) -> list[Any]:
        return [
            state.timestamp,
            trader_data,
            self.compress_listings(state.listings),
            self.compress_order_depths(state.order_depths),
            self.compress_trades(state.own_trades),
            self.compress_trades(state.market_trades),
            state.position,
            self.compress_observations(state.observations),
        ]

    def compress_listings(self, listings: dict[Symbol, Listing]) -> list[list[Any]]:
        compressed = []
        for listing in listings.values():
            compressed.append([listing.symbol, listing.product, listing.denomination])

        return compressed

    def compress_order_depths(self, order_depths: dict[Symbol, OrderDepth]) -> dict[Symbol, list[Any]]:
        compressed = {}
        for symbol, order_depth in order_depths.items():
            compressed[symbol] = [order_depth.buy_orders, order_depth.sell_orders]

        return compressed

    def compress_trades(self, trades: dict[Symbol, list[Trade]]) -> list[list[Any]]:
        compressed = []
        for arr in trades.values():
            for trade in arr:
                compressed.append(
                    [
                        trade.symbol,
                        trade.price,
                        trade.quantity,
                        trade.buyer,
                        trade.seller,
                        trade.timestamp,
                    ]
                )

        return compressed

    def compress_observations(self, observations: Observation) -> list[Any]:
        conversion_observations = {}
        for product, observation in observations.conversionObservations.items():
            conversion_observations[product] = [
                observation.bidPrice,
                observation.askPrice,
                observation.transportFees,
                observation.exportTariff,
                observation.importTariff,
                observation.sugarPrice,
                observation.sunlightIndex,
            ]

        return [observations.plainValueObservations, conversion_observations]

    def compress_orders(self, orders: dict[Symbol, list[Order]]) -> list[list[Any]]:
        compressed = []
        for arr in orders.values():
            for order in arr:
                compressed.append([order.symbol, order.price, order.quantity])

        return compressed

    def to_json(self, value: Any) -> str:
        return json.dumps(value, cls=ProsperityEncoder, separators=(",", ":"))

    def truncate(self, value: str, max_length: int) -> str:
        lo, hi = 0, min(len(value), max_length)
        out = ""

        while lo <= hi:
            mid = (lo + hi) // 2

            candidate = value[:mid]
            if len(candidate) < len(value):
                candidate += "..."

            encoded_candidate = json.dumps(candidate)

            if len(encoded_candidate) <= max_length:
                out = candidate
                lo = mid + 1
            else:
                hi = mid - 1

        return out

logger = Logger()


class Trader:

    POSITION_LIMIT = 80

    def bid(self):
        return 15

    def run(self, state: TradingState):
        trader_data = ""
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
        logger.flush(state, result, conversions, trader_data_str)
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

        room_to_buy = self.POSITION_LIMIT - position

        # Price trends UP ~1000/day. Buy as fast as possible.
        # Sanity cap: skip outlier asks (> 1.5x best_bid) to avoid catastrophic fills.
        # 1) Take ALL reasonably-priced sell orders in the book immediately
        if room_to_buy > 0 and od.sell_orders:
            for ask_price in sorted(od.sell_orders.keys()):
                if best_bid is not None and ask_price > best_bid * 1.5:
                    break  # outlier ask — stop sweeping
                available = -od.sell_orders[ask_price]  # volumes are negative
                qty = min(available, room_to_buy)
                if qty > 0:
                    orders.append(Order(product, ask_price, qty))
                    room_to_buy -= qty
                if room_to_buy <= 0:
                    break

        # 2) Place aggressive passive buy to fill remaining ASAP
        if room_to_buy > 0:
            # Bid above best_bid to get filled first; if no bid, use best_ask-1
            if best_bid is not None:
                buy_price = best_bid + 2  # penny aggressively
            elif best_ask is not None:
                buy_price = best_ask - 1
            else:
                return orders
            orders.append(Order(product, buy_price, room_to_buy))

        # Never sell — the trend is always up.
        return orders

    # ══════════════════════════════════════════════════════════════
    #  ASH_COATED_OSMIUM — mean-reverting around ~10,000
    #  Strategy: penny-the-book MM + aggress mispriced orders
    # ══════════════════════════════════════════════════════════════
    def trade_osmium(self, state: TradingState, ts: dict) -> List[Order]:
        product = "ASH_COATED_OSMIUM"
        od: OrderDepth = state.order_depths[product]
        position = state.position.get(product, 0)

        best_bid = max(od.buy_orders.keys()) if od.buy_orders else None
        best_ask = min(od.sell_orders.keys()) if od.sell_orders else None

        if best_bid is None and best_ask is None:
            return []

        # Mid price
        if best_bid is not None and best_ask is not None:
            mid = (best_bid + best_ask) / 2
        elif best_bid is not None:
            mid = best_bid
        else:
            mid = best_ask

        # EMA fair value — used for aggressing mispriced orders
        ema_key = "osmium_ema"
        alpha = 0.25  # faster response than before
        if ema_key in ts:
            ema = ts[ema_key] * (1 - alpha) + mid * alpha
        else:
            ema = mid
        ts[ema_key] = ema
        fair = round(ema)

        buy_orders: List[Order] = []
        sell_orders: List[Order] = []
        room_to_buy = self.POSITION_LIMIT - position
        room_to_sell = self.POSITION_LIMIT + position

        # ─── Phase 1: aggress mispriced orders ─────────────────
        # Require a minimum edge vs EMA fair to guard against EMA lag /
        # adverse selection — do NOT buy at fair, only strictly below.
        AGGRESS_EDGE = 1  # ticks of edge required to aggress

        # Buy any sell orders sufficiently below fair value
        if od.sell_orders:
            for ask_price in sorted(od.sell_orders.keys()):
                if ask_price <= fair - AGGRESS_EDGE and room_to_buy > 0:
                    available = -od.sell_orders[ask_price]
                    qty = min(available, room_to_buy)
                    if qty > 0:
                        buy_orders.append(Order(product, ask_price, qty))
                        room_to_buy -= qty
                else:
                    break

        # Sell any buy orders sufficiently above fair value
        if od.buy_orders:
            for bid_price in sorted(od.buy_orders.keys(), reverse=True):
                if bid_price >= fair + AGGRESS_EDGE and room_to_sell > 0:
                    available = od.buy_orders[bid_price]
                    qty = min(available, room_to_sell)
                    if qty > 0:
                        sell_orders.append(Order(product, bid_price, -qty))
                        room_to_sell -= qty
                else:
                    break

        # ─── Phase 2: penny the book (passive market-making) ──
        # Sit 1 tick inside best bid/ask, but only post if far enough
        # from fair to avoid adverse selection on tight spreads
        MIN_EDGE = 4  # minimum ticks from fair value

        if best_bid is not None:
            buy_price = best_bid + 1
        else:
            buy_price = fair - 8

        if best_ask is not None:
            sell_price = best_ask - 1
        else:
            sell_price = fair + 8

        # Only post if penny price is far enough from fair
        # When spread is tight, skip passive orders entirely
        if room_to_buy > 0 and buy_price <= fair - MIN_EDGE:
            buy_orders.append(Order(product, buy_price, room_to_buy))

        if room_to_sell > 0 and sell_price >= fair + MIN_EDGE:
            sell_orders.append(Order(product, sell_price, -room_to_sell))

        return buy_orders + sell_orders

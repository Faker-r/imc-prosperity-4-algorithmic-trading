from datamodel import Listing, Observation, Order, OrderDepth, ProsperityEncoder, Symbol, Trade, TradingState
from typing import List, Any
import json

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
    def process_osmium_orders(self, state: TradingState, result):
        product = "ASH_COATED_OSMIUM"
        order_depth = state.order_depths.get(product, OrderDepth())
        orders: List[Order] = []

        position = state.position.get(product, 0)

        if len(order_depth.sell_orders) != 0:
            best_ask, _ = min(list(order_depth.sell_orders.items()))
            ask_price = best_ask - 1
        else:
            ask_price = 10009

            # position limit is 80
        ask_vol = 80 + position
        
        logger.print("SELL", str(-ask_vol) + "x", ask_price)
        orders.append(Order(product, ask_price, -ask_vol))

        if len(order_depth.buy_orders) != 0:
            best_bid, best_bid_amount = max(list(order_depth.buy_orders.items()))
            bid_price = best_bid + 1
        else:
            bid_price = 9991

            # position limit is 80
        bid_vol = 80 - position
        
        logger.print("BUY", str(bid_vol) + "x", bid_price)
        orders.append(Order(product, bid_price, bid_vol))


        result[product] = orders

    def process_pepper_root_orders(self, state: TradingState, result):
        '''
        Strategy:
        It consistently goes up, and has a lot of buy orders that are perfectly priced. 
        Just use those as the guideline. 

        TODO: Buy a bunch at the start. I should always be willing to have maxed position because it goes up permanently. 
        Keep position = 60? 

        
        '''

        product = "INTARIAN_PEPPER_ROOT"
        order_depth = state.order_depths.get(product, OrderDepth())
        orders: List[Order] = []

        position = state.position.get(product, 0)

        # TODO: execute on the orders that cross the spread 

        if len(order_depth.buy_orders) != 0:
            best_bid, best_bid_amount = max(list(order_depth.buy_orders.items()))

            bid_price = best_bid + 7
            ask_price = best_bid + 17
        else:
            result[product] = orders
            return

            # position limit is 80
        ask_vol = 80 + position
        
        logger.print("SELL", str(-ask_vol) + "x", ask_price)
        orders.append(Order(product, ask_price, -ask_vol))


            # position limit is 80
        bid_vol = 80 - position
        
        logger.print("BUY", str(bid_vol) + "x", bid_price)
        orders.append(Order(product, bid_price, bid_vol))


        result[product] = orders

     

    
    def run(self, state: TradingState):
        """Only method required. It takes all buy and sell orders for all
        symbols as an input, and outputs a list of orders to be sent."""

        logger.print("traderData: " + state.traderData)
        logger.print("Observations: " + str(state.observations))

        # Orders to be placed on exchange matching engine
        result = {}

        self.process_osmium_orders(state, result)
        self.process_pepper_root_orders(state, result)



        # for product in state.order_depths:
        #     order_depth: OrderDepth = state.order_depths[product]
        #     orders: List[Order] = []
        #     acceptable_price = 10  # Participant should calculate this value
        #     logger.print("Acceptable price : " + str(acceptable_price))
        #     logger.print("Buy Order depth : " + str(len(order_depth.buy_orders)) + ", Sell order depth : " + str(len(order_depth.sell_orders)))
    
        #     if len(order_depth.sell_orders) != 0:
        #         best_ask, best_ask_amount = list(order_depth.sell_orders.items())[0]

        #         if int(best_ask) < acceptable_price:
        #             logger.print("BUY", str(-best_ask_amount) + "x", best_ask)
        #             orders.append(Order(product, best_ask, -best_ask_amount))
    
        #     if len(order_depth.buy_orders) != 0:
        #         best_bid, best_bid_amount = list(order_depth.buy_orders.items())[0]
        #         if int(best_bid) > acceptable_price:
        #             logger.print("SELL", str(best_bid_amount) + "x", best_bid)
        #             orders.append(Order(product, best_bid, -best_bid_amount))
            
        #     result[product] = orders
    
        # String value holding Trader state data required. 
        # It will be delivered as TradingState.traderData on next execution.
        traderData = "SAMPLE" 
        
        # Sample conversion request. Check more details below. 
        conversions = 1

        logger.flush(state, result, conversions, traderData)

        return result, conversions, traderData
    
    # def bid(self):
    #     return 15
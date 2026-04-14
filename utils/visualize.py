#!/usr/bin/env python3
"""Visualize IMC Prosperity 4 Round 1 trading data."""

import glob
import os
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "historical_data", "ROUND1")


def load_prices(data_dir):
    frames = []
    for f in sorted(glob.glob(os.path.join(data_dir, "prices_round_1_day_*.csv"))):
        frames.append(pd.read_csv(f, sep=";"))
    return pd.concat(frames, ignore_index=True)


def load_trades(data_dir):
    frames = []
    for f in sorted(glob.glob(os.path.join(data_dir, "trades_round_1_day_*.csv"))):
        df = pd.read_csv(f, sep=";")
        day = int(f.split("day_")[1].replace(".csv", ""))
        df["day"] = day
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def resample_product(df, bin_size=10000):
    """Bin timestamps and take the mean to reduce noise. Drops rows with missing bid/ask."""
    df = df.dropna(subset=["bid_price_1", "ask_price_1"]).copy()
    df["time_bin"] = (df["timestamp"] // bin_size) * bin_size
    numeric_cols = [c for c in df.select_dtypes(include="number").columns if c != "time_bin"]
    return df.groupby("time_bin")[numeric_cols].mean().reset_index()


def plot_product(prices, trades, product, axes):
    """Plot a single product: mid price with bid/ask band, spread, and trades."""
    p = prices[prices["product"] == product].copy()
    t = trades[trades["symbol"] == product].copy()

    ax_price, ax_spread, ax_trades = axes
    days = sorted(p["day"].unique())
    colors = {"day_-2": "#1f77b4", "day_-1": "#ff7f0e", "day_0": "#2ca02c"}
    color_list = [colors.get(f"day_{d}", f"C{i}") for i, d in enumerate(days)]

    # --- 1) Mid price with bid/ask shaded band ---
    for day, color in zip(days, color_list):
        d = resample_product(p[p["day"] == day])
        ts = d["time_bin"].values

        # Only shade bid/ask where both exist
        mask = d["bid_price_1"].notna() & d["ask_price_1"].notna()
        ax_price.fill_between(ts[mask], d["bid_price_1"].values[mask],
                              d["ask_price_1"].values[mask], alpha=0.2, color=color)
        ax_price.plot(ts, d["mid_price"], color=color, label=f"Day {day}", linewidth=1.2)

    ax_price.set_ylabel("Price")
    ax_price.set_title(f"{product}\nMid Price (shaded = bid/ask range)")
    ax_price.legend(fontsize=8)
    ax_price.grid(True, alpha=0.3)

    # --- 2) Bid-ask spread ---
    for day, color in zip(days, color_list):
        d = resample_product(p[p["day"] == day])
        spread = d["ask_price_1"] - d["bid_price_1"]
        ax_spread.plot(d["time_bin"].values, spread, color=color,
                       label=f"Day {day}", linewidth=1.0, alpha=0.8)

    ax_spread.set_ylabel("Spread")
    ax_spread.set_title("Bid-Ask Spread")
    ax_spread.legend(fontsize=8)
    ax_spread.grid(True, alpha=0.3)

    # --- 3) Trades scatter on top of mid price ---
    for day, color in zip(days, color_list):
        d = resample_product(p[p["day"] == day])
        ax_trades.plot(d["time_bin"].values, d["mid_price"], color=color,
                       linewidth=0.8, alpha=0.4)
        td = t[t["day"] == day]
        ax_trades.scatter(td["timestamp"], td["price"], s=td["quantity"] * 5,
                          color=color, alpha=0.7, edgecolors="k", linewidths=0.3,
                          label=f"Day {day}")

    ax_trades.set_ylabel("Trade Price")
    ax_trades.set_xlabel("Timestamp")
    ax_trades.set_title("Trades (size = quantity) vs Mid Price")
    ax_trades.legend(fontsize=8)
    ax_trades.grid(True, alpha=0.3)


def main():
    prices = load_prices(DATA_DIR)
    trades = load_trades(DATA_DIR)
    products = sorted(prices["product"].unique())

    fig, all_axes = plt.subplots(len(products), 3, figsize=(18, 5 * len(products)))
    if len(products) == 1:
        all_axes = [all_axes]

    for row, product in enumerate(products):
        plot_product(prices, trades, product, all_axes[row])

    fig.suptitle("IMC Prosperity 4 — Round 1 Market Data", fontsize=16, fontweight="bold")
    plt.tight_layout(rect=[0, 0, 1, 0.97])
    out = os.path.join(os.path.dirname(__file__), "..", "round1_overview.png")
    plt.savefig(out, dpi=150, bbox_inches="tight")
    print(f"Saved {out}")
    plt.show()


if __name__ == "__main__":
    main()

from dataclasses import dataclass
from typing import List, Dict, Any

@dataclass
class Outcome:
    name: str
    yes_bid: float
    yes_ask: float
    no_bid: float
    no_ask: float

def display_opps(results: Dict[str, Any]) -> None:
    """格式化打印套利机会"""
    def _print_side(title: str, opps: List[Dict[str, Any]]) -> None:
        print(title)
        if not opps:
            print("  (no opportunities)")
            return
        for opp in opps:
            print(f"{opp['entry_outcome']}  gap={opp['gap']:.4f}  cost={opp['total_cost']:.4f}")
            for leg in opp["legs"]:
                print(f"  - {leg['type']:6} | {leg['side']:3} | {leg['outcome']} @ {leg['price']}")

    _print_side("ALL BUY YES opportunities:", results.get("all_buy_yes", []))
    print()
    _print_side("ALL BUY NO opportunities:", results.get("all_buy_no", []))

def find_tri_arb(outcomes: List[Outcome], auto_display: bool = True) -> Dict[str, Any]:
    """
    返回两类套利机会：
    - all_buy_yes: 入口腿列表
    - all_buy_no:  入口腿列表
    每个入口腿给出 cost、gap、具体腿的明细
    """
    n = len(outcomes)
    results = {
        "all_buy_yes": [],
        "all_buy_no": []
    }

    # ---------- ALL BUY YES ----------
    # 合约价格单位是“分”(0-100)，因此兑付也应使用 100 作为基准
    payoff_yes = 100.0
    sum_yes_ask = sum(o.yes_ask for o in outcomes)

    for k, o in enumerate(outcomes):
        cost_yes_k = o.yes_bid + (sum_yes_ask - o.yes_ask)
        gap = payoff_yes - cost_yes_k
        if gap > 0:
            legs = []
            # 入口腿：用 bid 买入 Yes_k
            legs.append({
                "type": "entry",
                "side": "YES",
                "outcome": o.name,
                "price": o.yes_bid
            })
            # 其余腿：用 ask 买入 Yes_i
            for i, other in enumerate(outcomes):
                if i == k:
                    continue
                legs.append({
                    "type": "hedge",
                    "side": "YES",
                    "outcome": other.name,
                    "price": other.yes_ask
                })

            results["all_buy_yes"].append({
                "entry_index": k,
                "entry_outcome": o.name,
                "total_cost": cost_yes_k,
                "payoff": payoff_yes,
                "gap": gap,
                "legs": legs
            })

    # ---------- ALL BUY NO ----------
    # 买入所有 No 腿，兑付是 (n-1) 张合约，每张兑付 100
    payoff_no = 100.0 * float(n - 1)
    sum_no_ask = sum(o.no_ask for o in outcomes)

    for k, o in enumerate(outcomes):
        cost_no_k = o.no_bid + (sum_no_ask - o.no_ask)
        gap = payoff_no - cost_no_k
        if gap > 0:
            legs = []
            # 入口腿：用 bid 买入 No_k
            legs.append({
                "type": "entry",
                "side": "NO",
                "outcome": o.name,
                "price": o.no_bid
            })
            # 其余腿：用 ask 买入 No_i
            for i, other in enumerate(outcomes):
                if i == k:
                    continue
                legs.append({
                    "type": "hedge",
                    "side": "NO",
                    "outcome": other.name,
                    "price": other.no_ask
                })

            results["all_buy_no"].append({
                "entry_index": k,
                "entry_outcome": o.name,
                "total_cost": cost_no_k,
                "payoff": payoff_no,
                "gap": gap,
                "legs": legs
            })

    if auto_display:
        display_opps(results)

    return results

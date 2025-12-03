import json
import os
import ssl
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode
from urllib.request import Request, urlopen, build_opener, ProxyHandler

try:
    import httpx  # type: ignore
except Exception:
    httpx = None

from core import Outcome

# 尝试导入 GammaMarketClient（用于 gamma-api，多数字段与 clob 不同）
try:
    from gamma import GammaMarketClient  # type: ignore
except Exception:
    GammaMarketClient = None  # 未安装依赖时回退 clob 接口

# 官方 clob 市场列表接口，支持通过环境变量覆盖
DEFAULT_MARKET_URL = "https://clob.polymarket.com/markets"
# 使用 curl UA，可避开部分代理/网关策略
DEFAULT_HEADERS = {
    "User-Agent": "curl/8.4.0",
    "Accept": "*/*",
}


def _to_price(raw: Any) -> float:
    """将 API 返回的价格转为 0-100 基准"""
    if raw is None:
        return None
    price = float(raw)
    return price * 100 if price <= 1 else price


def fetch_markets(
    *,
    limit: int = 500,
    offset: int = 0,
    status: str = "open",
    active: bool = True,
    with_orders: bool = False,
) -> List[Dict[str, Any]]:
    """
    从 Polymarket clob 接口拉取市场列表。
    允许通过环境变量 POLYMARKET_API_URL 覆盖默认地址。
    """
    base = os.getenv("POLYMARKET_API_URL", DEFAULT_MARKET_URL)
    params = {"limit": limit}
    if offset:
        params["offset"] = offset
    if status:
        params["status"] = status
    if active is not None:
        params["active"] = "true" if active else "false"
    if with_orders:
        # 部分接口支持 with_orders 或 withOrders，二者取其一
        params["withOrders"] = "true"

    url = f"{base}?{urlencode(params)}"
    proxies = _get_proxies() or None

    # 优先用 httpx，代理兼容性更好；若未安装或失败则回退 urllib
    if httpx is not None:
        try:
            resp = httpx.get(url, headers=DEFAULT_HEADERS, proxies=proxies, timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            data = None
    else:
        data = None

    if data is None:
        req = Request(url, headers=DEFAULT_HEADERS)
        opener = _build_proxy_opener()
        with (opener.open(req, timeout=15) if opener else urlopen(req, timeout=15)) as resp:
            data = json.loads(resp.read())

    markets: List[Dict[str, Any]] = []
    if isinstance(data, list):
        markets = data
    elif isinstance(data, dict):
        markets = (
            data.get("markets")
            or data.get("data")
            or data.get("results")
            or (data if {"id", "question"} <= set(data.keys()) else [])
        )

    markets = markets or []
    # 剔除已过期/已结算的市场
    markets = [m for m in markets if _is_market_active(m)]
    return markets


def fetch_markets_gamma(limit: int = 500, offset: int = 0) -> List[Dict[str, Any]]:
    """
    使用 Gamma API 拉取市场（需网络可达 gamma-api.polymarket.com）。
    若未安装 GammaMarketClient 依赖，返回空列表。
    """
    if GammaMarketClient is None:
        return []
    client = GammaMarketClient()
    params = {
        "active": True,
        "closed": False,
        "archived": False,
        "limit": limit,
        "offset": offset,
        "enableOrderBook": True,
    }
    proxies = _get_proxies() or None
    try:
        if proxies is None:
            markets = client.get_markets(
                querystring_params=params, parse_pydantic=False
            )
        else:
            # httpx 可能不存在，降级用 client 内部逻辑（不一定支持代理）
            if httpx is not None:
                resp = httpx.get(
                    client.gamma_markets_endpoint,
                    params=params,
                    proxies=proxies,
                    timeout=15,
                )
                resp.raise_for_status()
                markets = resp.json()
            else:
                markets = client.get_markets(querystring_params=params, parse_pydantic=False)
    except Exception:
        return []
    markets = markets or []
    markets = [m for m in markets if _is_market_active(m)]
    return markets


def _extract_best_prices(market: Dict[str, Any]) -> Dict[str, List[float]]:
    """
    从 market 中抽取 best bid/ask 数组，兼容常见字段。
    返回 {"bids": [...], "asks": [...]}
    """
    bids = market.get("bestBids") or market.get("best_bids") or market.get("bids") or []
    asks = market.get("bestAsks") or market.get("best_asks") or market.get("asks") or []

    # gamma markets 的 outcomePrices 是字符串化的数组（通常是 ask/估值）
    outcome_prices = market.get("outcomePrices")
    if (not bids or not asks) and outcome_prices:
        if isinstance(outcome_prices, str):
            try:
                outcome_prices = json.loads(outcome_prices)
            except Exception:
                outcome_prices = None
        if isinstance(outcome_prices, list) and outcome_prices:
            asks = outcome_prices
            # 若没有 bid，近似用 ask 补 bid
            if not bids:
                bids = outcome_prices

    # orderbook 结构兼容（若 API 返回 orderbook 各 outcome 的挂单列表）
    orderbook = market.get("orderbook") or market.get("order_book")
    if (not bids or not asks) and isinstance(orderbook, dict):
        ob_bids = orderbook.get("bids") or {}
        ob_asks = orderbook.get("asks") or {}
        if isinstance(ob_bids, dict) and isinstance(ob_asks, dict):
            # outcome -> 订单列表；取价格最高/最低
            bids = [
                max((float(o.get("price", 0)) for o in orders), default=None)
                for _, orders in ob_bids.items()
            ]
            asks = [
                min((float(o.get("price", 0)) for o in orders if "price" in o), default=None)
                for _, orders in ob_asks.items()
            ]

    # 统一为 0-100 价格
    bids = [_to_price(p) for p in bids]
    asks = [_to_price(p) for p in asks]
    return {"bids": bids, "asks": asks}


def outcomes_from_market(market: Dict[str, Any]) -> List[Outcome]:
    """
    将单个 market 转为 Outcome 列表。
    目前假设 market.outcomes 的顺序与 bid/ask 数组一致。
    如果只有 Yes 价格，这里通过 100-price 近似推导 No。
    """
    names: List[str] = market.get("outcomes") or []
    if not names:
        question = market.get("question") or market.get("slug") or market.get("id") or "unknown"
        names = [str(question)]

    prices = _extract_best_prices(market)
    bids, asks = prices["bids"], prices["asks"]

    outcomes: List[Outcome] = []
    for idx, name in enumerate(names):
        yes_bid = bids[idx] if idx < len(bids) else None
        yes_ask = asks[idx] if idx < len(asks) else None
        if yes_bid is None or yes_ask is None:
            continue
        # 若 API 未直接给出 No 价格，用互补方式近似
        no_bid = 100.0 - yes_ask
        no_ask = 100.0 - yes_bid
        outcomes.append(
            Outcome(
                name=name,
                yes_bid=yes_bid,
                yes_ask=yes_ask,
                no_bid=no_bid,
                no_ask=no_ask,
            )
        )
    return outcomes


def _parse_ts(value: Any) -> Optional[datetime]:
    """将时间字段解析为 UTC datetime"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:  # 毫秒时间戳
            ts = ts / 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    if isinstance(value, str):
        try:
            # 兼容 ISO 字符串
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except Exception:
            return None
    return None


def _get_proxies() -> Dict[str, str]:
    """
    从环境变量读取代理，兼容 http_proxy/https_proxy/HTTP_PROXY/HTTPS_PROXY/all_proxy。
    """
    proxies: Dict[str, str] = {}
    for scheme in ("http", "https"):
        env_val = (
            os.getenv(f"{scheme}_proxy")
            or os.getenv(f"{scheme.upper()}_PROXY")
            or os.getenv("all_proxy")
            or os.getenv("ALL_PROXY")
        )
        if env_val:
            proxies[scheme] = env_val
    return proxies


def _build_proxy_opener():
    """若环境变量提供代理，则返回带 ProxyHandler 的 opener；否则返回 None。"""
    proxies = _get_proxies()
    if proxies:
        return build_opener(ProxyHandler(proxies))
    return None


def _is_market_active(market: Dict[str, Any]) -> bool:
    """
    粗略过滤：
    - active 为 False 或 closed/resolved 等字段为真则剔除
    - end/close 时间早于当前也剔除
    """
    if market.get("active") is False:
        return False
    status = str(market.get("status", "")).lower()
    if status and status not in {"open", "trading", "active"}:
        return False
    if any(market.get(k) is True for k in ["closed", "resolved", "isResolved"]):
        return False

    now = datetime.now(timezone.utc)
    time_keys = [
        "endDate",
        "end_date",
        "closeTime",
        "close_time",
        "closesAt",
        "closes_at",
        "end_time",
    ]
    for key in time_keys:
        dt = _parse_ts(market.get(key))
        if dt and dt < now:
            return False
    return True


def group_by_event(markets: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """
    将 markets 按 event/condition 分组。
    返回 {event_id: {"name": 问题标题, "outcomes": [Outcome, ...]}}
    """
    grouped: Dict[str, Dict[str, Any]] = {}
    for m in markets:
        event_id = (
            m.get("conditionId")
            or m.get("condition_id")
            or m.get("event_id")
            or m.get("questionId")
            or m.get("id")
            or "unknown"
        )
        entry = grouped.setdefault(
            event_id,
            {
                "name": m.get("question") or m.get("title") or m.get("slug") or "",
                "outcomes": [],
            },
        )
        entry["outcomes"].extend(outcomes_from_market(m))
    return grouped

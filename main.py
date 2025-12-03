import os
import sys
import traceback

from core import Outcome, display_opps, find_tri_arb
from pm_client import fetch_markets, fetch_markets_gamma, group_by_event, _get_proxies


def run_sample():
    """本地样例，方便无网时验证打印格式"""
    outcomes = [
        Outcome("50+ bps decrease", yes_bid=0.5, yes_ask=0.6,  no_bid=99.4, no_ask=99.5),
        Outcome("25 bps decrease", yes_bid=92,  yes_ask=93,   no_bid=7,    no_ask=8),
        Outcome("No change",       yes_bid=6,   yes_ask=7,    no_bid=93,   no_ask=94),
        Outcome("25+ bps increase",yes_bid=0.2, yes_ask=0.3,  no_bid=99.7, no_ask=99.8),
    ]
    res = find_tri_arb(outcomes, auto_display=False)
    display_opps(res)


def ensure_local_proxy():
    """
    优先使用已有环境变量；若设置了 PROXY_URL 则自动套用。
    若未设置代理且也未指定 PROXY_URL，则不做默认填充，避免误连无效端口。
    """
    if any(
        os.getenv(k)
        for k in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"]
    ):
        return
    proxy_url = os.getenv("PROXY_URL")
    if proxy_url:
        os.environ["http_proxy"] = proxy_url
        os.environ["https_proxy"] = proxy_url
        os.environ["HTTP_PROXY"] = proxy_url
        os.environ["HTTPS_PROXY"] = proxy_url
        os.environ.setdefault("ALL_PROXY", proxy_url)
        print(f"未检测到代理设置，自动启用 PROXY_URL={proxy_url}")


def run_live_scan(limit: int = 300):
    """从 Polymarket API 拉取市场并按 event 扫描套利机会（自动翻页）"""
    offset = 0
    page = 1
    printed_any = False
    use_gamma = os.getenv("USE_GAMMA_API", "").lower() in {"1", "true", "yes"}

    while True:
        if use_gamma:
            markets = fetch_markets_gamma(limit=limit, offset=offset)
        else:
            markets = fetch_markets(limit=limit, offset=offset, status="open", active=True, with_orders=False)
        if not markets:
            source = "gamma" if use_gamma else "clob"
            print(f"[page {page}] 无返回市场数据（source={source}）")
            # 如果 gamma 无数据且未强制使用，尝试 clob 作为兜底
            if use_gamma:
                use_gamma = False
                print("切换到 clob 接口重试……")
                continue
            break

        grouped = group_by_event(markets)
        for event_id, event in grouped.items():
            title = event.get("name", "") or ""
            if len(event["outcomes"]) < 2:
                print(f"\n=== Event {event_id} | {title}")
                print("  (outcomes < 2，跳过计算)")
                printed_any = True
                continue

            print(f"\n=== Event {event_id} | {title}")
            res = find_tri_arb(event["outcomes"], auto_display=False)
            display_opps(res)
            printed_any = True

        if len(markets) < limit:
            break
        offset += limit
        page += 1

    if not printed_any:
        print("未找到活跃市场，或没有套利机会。")


if __name__ == "__main__":
    try:
        ensure_local_proxy()
        print("当前代理设置：", _get_proxies())
        use_sample = os.getenv("USE_SAMPLE_DATA", "").lower() in {"1", "true", "yes"}
        if use_sample:
            run_sample()
        else:
            run_live_scan()
    except Exception as exc:
        print("扫描 Polymarket 失败，回退到本地样例。\n错误：", exc, file=sys.stderr)
        traceback.print_exc()
        run_sample()

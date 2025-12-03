from core import Outcome, find_tri_arb
outcomes = [
    Outcome("50+ bps decrease", yes_bid=0.5, yes_ask=0.6,  no_bid=99.4, no_ask=99.5),
    Outcome("25 bps decrease", yes_bid=92,  yes_ask=93,   no_bid=7,    no_ask=8),
    Outcome("No change",       yes_bid=6,   yes_ask=7,    no_bid=93,   no_ask=94),
    Outcome("25+ bps increase",yes_bid=0.2, yes_ask=0.3,  no_bid=99.7, no_ask=99.8),
]

# 调用 find_tri_arb 默认会打印机会；如需仅拿数据可传 auto_display=False
res = find_tri_arb(outcomes)

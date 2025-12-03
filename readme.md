**项目说明**

- 读取 Polymarket 市场（clob 或 gamma），按事件求解「全买 Yes / 全买 No」的三腿套利机会。
- 输出每个入口腿的 gap、总成本与对冲腿明细，便于快速下单或验证。
- 依赖：Python 3（可选 `httpx`、`gamma-market-client` 用于更友好的请求与 gamma API）。

**用法**

- 默认实时拉取市场：`python main.py`
- 离线本地样例：`USE_SAMPLE_DATA=1 python main.py`
- 使用 gamma 接口：`USE_GAMMA_API=1 python main.py`
- 代理：设置 `PROXY_URL` 自动填充 `http(s)_proxy`，或自行配置 `http_proxy`/`https_proxy`。
- 自定义 clob 地址：`POLYMARKET_API_URL=https://... python main.py`

**Polymarket Snapshot**

- Outcome table:

  | Outcome              | Yes Ask | Yes Bid | No Ask | No Bid |
  |----------------------|--------:|--------:|-------:|-------:|
  | 50+ bps decrease     |  0.6¢   |  0.5¢   | 99.5¢  | 99.4¢  |
  | 25 bps decrease      | 93¢     | 92¢     | 8¢     | 7¢     |
  | No change            | 7¢      | 6¢      | 94¢    | 93¢    |
  | 25+ bps increase     | 0.3¢    | 0.2¢    | 99.8¢  | 99.7¢  |

- Buy-Yes opportunities:

  - `25 bps decrease` — gap=0.1000, cost=99.9000  
    - entry: YES @ 92  
    - hedge: YES 50+ bps decrease @ 0.6  
    - hedge: YES No change @ 7  
    - hedge: YES 25+ bps increase @ 0.3  

  - `No change` — gap=0.1000, cost=99.9000  
    - entry: YES @ 6  
    - hedge: YES 50+ bps decrease @ 0.6  
    - hedge: YES 25 bps decrease @ 93  
    - hedge: YES 25+ bps increase @ 0.3  

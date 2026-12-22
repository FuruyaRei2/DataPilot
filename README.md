# DataPilot

用中文查询模拟电商数据。默认数据源是 Docker 中的 MySQL 8.4，保留原来的 CSV 练习模式。两种模式各用一套工具，统计范围不同。

## 本地演示

![销售概览、月度趋势、地区排名与会话界面](docs/dashboard.png)

完成下文首次数据库初始化后，在项目根目录运行：

```bash
docker compose --profile app up -d --build
docker compose --profile app ps
```

打开 [销售分析工作台](http://127.0.0.1:8088) 或 [FastAPI 文档](http://127.0.0.1:8088/docs)。等待数据库就绪后访问 [健康检查](http://127.0.0.1:8088/api/health)。首页展示近一次查询的已支付销售额、订单量、客单价、月份和地区排行，Redis 缓存 60 秒。页面加载只查本地服务，点击发送才调用模型。向量相关模式需先下载下文的模型文件。

例如输入「北京地区的客单价是多少？」，追问「那上海呢？」。展开回答下方的执行路径可查看命中的知识、实际 SQL 和表格。Web 仅绑定本机，面向个人演示，没有多用户登录、鉴权和费用配额，请勿直接对公网开放。Web 容器只获得只读密码及模型配置，Redis 不映射宿主机端口。停用页面时运行 `docker compose --profile app stop web redis`，不会停止 MySQL。

### LangGraph 与会话

每个问题调用一次 [StateGraph](src/datapilot/workflow.py)。节点之间传递消息、工具轨迹、错误和结果。成功结束才写回会话，失败不保存半轮工具调用。

```mermaid
flowchart LR
  S([开始]) -->|RAG| R[retrieve 检索]
  S -->|全量或 CSV| D[decide 模型决策]
  R --> D
  D -->|工具请求| T[tools 校验和执行]
  T -->|返回结果| D
  T -->|可修复错误| F[recover 恢复全量上下文]
  F --> D
  T -->|达到上限| E[finish]
  D -->|回答| E
```

[FastAPI](src/datapilot/api.py) 使用随机 HttpOnly Cookie 区分浏览器。Redis 保存最近 5 轮，最后一次写入 1 小时后失效；Redis 重启或内存压力也可能清除会话。历史记录包含用户问题、SQL 和汇总结果。写请求需发送 `X-DataPilot: 1`。GET /api/history 恢复对话，POST /api/chat 接受 `{"question":"总销售额是多少？","mode":"full"}`，DELETE /api/history 清空会话。终端版只保留进程内记忆。

### MCP 与回归测试

```bash
uv run python -m datapilot.mcp_server
```

上述命令为 MCP 客户端启动 stdio 服务，不是交互式聊天。客户端工作目录设为项目根目录，命令为 uv，参数依次是 run、python、-m、datapilot.mcp_server。服务提供 describe_sales、search_metrics、query_sales，沿用只读账号和 SQLGlot 校验。执行 `uv run datapilot --mcp` 可在 CLI 将 SQL 请求改由 MCP 子进程执行（每次启动一个子进程，有额外延迟）。Web 默认使用同进程执行器。

以下检查使用本地模拟数据，无需调用付费模型：

```bash
uv run python scripts/check_mcp.py
docker compose --profile app exec -T web python - < scripts/check_web.py
uv run python scripts/evaluate.py --extended --rag hybrid
```

Web 检查按本项目固定数据集验证 12 个月和 20,000 笔订单。扩展回放包含原 6 题、70 道地区和状态变体、24 道逐月统计，检验执行结果及纠错流程。此次运行匹配 100/100，使用固定工具请求，不衡量模型对陌生问题的泛化能力。只有另加 `--live` 才会将这 100 题发给外部模型并产生费用。

## 已配置好的项目

在 DataPilot 根目录运行。第一次使用请先按下文初始化。

```bash
uv run datapilot "北京地区手机的已支付销售额是多少？"
uv run datapilot
uv run datapilot --csv "北京的销售额是多少？"
```

交互模式下可追问「那上海呢？」，输入 `clear` 清空历史，`exit` 退出。只在当前进程保存最近 5 轮，按用户问题切分。控制台显示实际执行的 SQL。MySQL 示例数据覆盖 2026 全年，属于模拟数据。CSV 只有 10 笔订单。

调用模型会将用户问题、相关历史、工具描述和工具结果发送至配置的模型服务，MySQL 模式还会发送可用的表结构。示例针对 DeepSeek 的非思考模式。使用自己的数据前请确认允许发送的信息范围。

## 从空环境启动

需要 Python 3.12+、uv、Docker Compose。将 `.env.example` 复制为 `.env`（仅首次），填写模型密钥、两个独立的数据库密码。保留只读密码为空，初始化脚本会生成。不要提交 `.env`。已导出的环境变量优先于文件中的设置。

```bash
uv sync --locked
docker compose up -d mysql
docker compose logs --tail=20 mysql
```

等待 MySQL 正式服务就绪。以下命令会在本机创建表、装入模拟数据并创建只读账号。已有数据的环境跳过导入。脚本拒绝覆盖非空表。

```bash
docker compose cp scripts/init_db.sql mysql:/tmp/init_db.sql
docker compose exec mysql mysql -u datapilot_user -p datapilot -e 'SOURCE /tmp/init_db.sql'
uv run python scripts/generate_data.py
uv run python scripts/setup_reader.py
uv run python -m datapilot.database.schema
uv run python scripts/validate_data.py
```

`setup_reader.py` 仅面向此 Compose 实例，使用容器内的管理员凭据创建 `datapilot_reader` 并向本地 `.env` 写入随机密码。重复运行只验证已有账号，不能用它重置密码。数据库导入使用 `datapilot_user`，模型查询路径不会回退到导入账号。

## 查询流程

1. [Schema 提取](src/datapilot/database/schema.py) 从数据库读取四张表的字段、主键和外键，排除用户名。进程启动时加载一次，修改表结构后重启应用。
2. [工具定义和指标](src/datapilot/tools/sql.py) 将表结构、业务定义和 MySQL 示例交给模型。销售额按已支付订单的成交单价乘数量汇总。联表后按订单 ID 去重计数。
3. [SQLGlot 校验](src/datapilot/database/guard.py) 解析单条聚合 SELECT，核对字段、外键和节点白名单，重新生成 SQL。只支持单层查询、显式外键等值关联及有限的聚合、窗口和日期函数。拒绝写入、多语句、注释、子查询、CTE、UNION 和跨库访问。
4. [执行器](src/datapilot/database/executor.py) 使用独立的 [只读连接池](src/datapilot/database/reader.py)，每次借出连接时检查四表授权、开启只读事务并设置 3 秒查询超时。结果最多 100 行，默认多读一行检测截断。DECIMAL 以字符串传输。
5. [Agent](src/datapilot/agent.py) 将检查反馈或可修复的 MySQL 错误按工具调用 ID 回传，允许模型改写。每个问题最多 3 次 SQL 工具尝试、5 次模型决策。执行成功不保证满足业务口径，需用参考结果评测。

当前权限边界是四张模拟表的 SELECT。用户名从模型可见结构中排除，数据库授权仍为表级。不要直接用此配置承载多租户或含敏感个人数据的生产业务。

## 测试和评测

```bash
uv run python -m unittest discover -s tests -v
uv run python scripts/evaluate.py
uv run python scripts/evaluate.py --live
```

第一条不需要数据库或 API。第二条使用本机 MySQL 和固定工具调用回放，第一题会先请求不存在的字段。第三条才会使用真实模型，发送表结构、问题和查询结果并产生 API 费用。评测会按题新建对话，失败时返回非零退出码。

[查看这次的核对记录和评测结果](docs/evaluation.md)

## 检索增强的 Text-to-SQL

默认 `full` 保留原有全表结构和固定指标提示词。使用 `--rag` 切换检索，不能和 `--csv` 混用。当前机器已经下载模型。新环境在项目根目录执行：

```bash
uv sync --locked
uv run python scripts/download_models.py
uv run datapilot --rag hybrid "北京地区平均每笔已支付订单消费多少元？"
```

| 模式 | 实现 |
|---|---|
| bm25 | jieba 业务分词、保留 SQL 标识符、手写 BM25，无需下载权重 |
| dense | BGE 中文 CLS 向量，Qdrant 余弦检索 |
| hybrid | BM25 和向量各召回前 10，RRF 融合，k=60 |
| rerank | 对融合后的前 10 个候选进行 BGE 交叉编码重排序 |

模型来自 [BGE small zh v1.5](https://huggingface.co/Xenova/bge-small-zh-v1.5) 和 [BGE reranker base](https://huggingface.co/Xenova/bge-reranker-base)。下载脚本固定版本、校验 SHA-256，缓存约 313 MiB 到 Git 忽略的 `.rag/`。推理用本机 ONNX Runtime。当前只有 18 条文档，采用 Qdrant 本地内存模式，每次启动按需重建，不需要单独的向量服务。

知识库包括 10 条业务规则、4 个手写 SQL 示例和 4 张实时反射的表。修改 JSONL 后重启进程。每次检索选最多 3 条规则、1 个示例和 2 个表候选，结合文本提及的表和关联所需的中间表生成提示词。短追问补入上一条用户问题。未命中可用知识或查询出错时回退到全量提示词。SQL 校验始终使用完整的只读业务 Schema。

检索本身不调用外部模型。对话模式会把命中的知识片段发送给配置的大模型。下列第一条仅需要本机 MySQL 和本地模型，第二条是离线回放，最后两条会产生 API 费用。

```bash
uv run python scripts/evaluate_retrieval.py --details
uv run python scripts/evaluate.py --rag hybrid
uv run python scripts/evaluate.py --live --rag full
uv run python scripts/evaluate.py --live --rag hybrid
```

详见 [检索和端到端对照结果](docs/evaluation.md#检索实验)。

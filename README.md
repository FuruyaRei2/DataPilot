# DataPilot

用中文查询模拟电商数据。默认数据源是 Docker 中的 MySQL 8.4，保留原来的 CSV 练习模式。两种模式各用一套工具，统计范围不同。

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

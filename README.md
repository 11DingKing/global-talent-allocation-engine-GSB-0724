# Global Talent Allocation Engine (GTAE)

服务中国企业出海的**全球语言人才池智能匹配后端服务**。管理人才的母语 / 语言方向 / 领域经验 / 认证 / 时区 / 每周容量 / 小时费率 / 不可合作客户 / 历史评分，
并针对项目的源目标语言 / 领域 / 时间窗 / 预计工时 / 预算 / 所需角色 / 最低认证 / 每天最少重叠工作时长，完成硬过滤 + 加权评分、原子占用容量、并发防超量、延期/取消重算、审计与解释。

技术栈：**Python 3.12 · FastAPI · PostgreSQL 16 · Celery · Redis · Alembic · Pydantic v2 · pytest**。

---

## 目录结构

```
app/
├── main.py                 # FastAPI 入口，挂载 /api/v1 路由
├── config.py               # 环境变量配置
├── database.py             # SQLAlchemy engine / Session / Base
├── celery_app.py           # Celery 实例
├── seed.py                 # 种子数据（中/英/日/韩/俄/哈语方向）
├── models/                 # Talent / Project / MatchTask / MatchResult / Allocation / AuditLog
├── schemas.py              # Pydantic 请求/响应模型（含权重校验）
├── services/
│   ├── timeutil.py         # IANA 时区、ISO 周、每日重叠、按周摊分工时
│   ├── matching.py         # 硬过滤 + 0-100 加权打分 + 未命中原因聚合
│   ├── capacity.py         # 每周容量校验、SELECT FOR UPDATE 原子占用
│   ├── plans.py            # 方案发布、项目取消/延期/调整工时重算
│   └── audit.py            # 审计写入
├── tasks/matching_tasks.py # Celery 后台匹配任务
└── api/                    # talents / projects / matches / allocations / calendar / audit 路由
alembic/                    # 迁移
tests/                      # pytest 自动化测试
docker-compose.yml          # postgres + redis + api + worker
Dockerfile
```

---

## 数据模型

| 实体 | 关键字段 |
|---|---|
| Talent | name, native_language, **timezone(IANA)**, weekly_capacity_hours, **hourly_rate_cents(整数分)**, historical_rating(0-5) |
| LanguageDirection | talent_id, source_language, target_language（多对一）|
| DomainExperience | talent_id, domain, years, level(1-5) |
| Certification | talent_id, cert_type, level(1-5), expires_at |
| ClientBlacklist | talent_id, client_id, reason（利益冲突）|
| Project | client_id, source/target_language, domain, start/end_date, estimated_hours, **budget_cents**, required_role, min_certification_level, min_daily_overlap_hours, project_timezone, status |
| MatchTask | project_id, weights(JSON), status(pending/running/completed/failed), no_candidate_reason |
| MatchResult | match_task_id, talent_id, passed, total_score(0-100), sub_scores(JSON), filter_failures, reason（入选/排除解释）|
| Allocation | project_id, talent_id, weekly_hours(JSON: `{"2026-W30": 30.0}`), total_hours, status(active/cancelled) |
| AuditLog | entity_type, entity_id, action, before_state/after_state(JSON), created_at |

---

## 匹配算法

### 1) 硬过滤（全部通过才视为可行候选人）
1. **语言方向**：存在与项目源→目标完全匹配的 `LanguageDirection`。
2. **认证**：存在 `level ≥ min_certification_level` 且未过期（`expires_at IS NULL OR ≥ start_date`）。
3. **利益冲突**：`client_id` 不在人才黑名单。
4. **剩余容量**：对项目跨的每个 ISO 周，现有活动占用 + 本项目该周需求 ≤ `weekly_capacity_hours`。
5. 停用人才（active=False）直接标记 `inactive_talent`。

### 2) 加权评分 0-100（权重可配置，**总和必须为 100**）

| 子项 | 算法 |
|---|---|
| domain | 同领域经验：`level/5*60 + min(years,10)/10*40`，无则 0 |
| timezone | 每日工作窗（9:00–17:00 本地）重叠小时数 / 8 × 100；低于 `min_daily_overlap_hours` 记 0 |
| budget | `rate_cents × estimated_hours ≤ budget_cents` → 100；否则 `100 × budget/cost` |
| rating | `historical_rating/5 × 100` |
| load_balance | `100 × (1 - 项目周期内周均利用率)`，鼓励负载均衡 |

`total_score = Σ sub_i × weight_i / 100`。每位候选人都返回 `passed / total_score / sub_scores / filter_failures / reason`。

### 3) 无可行候选人
返回结构化 `no_candidate_reason`：按硬过滤类型聚合计数 + 容量缺口明细，而不是空数组。

---

## 容量与并发一致性

- 容量按 **ISO 周**（`YYYY-Www`）记账；跨周项目按日历日均摊 `estimated_hours` 到每周。
- `book_allocation` 在一个事务内：`SELECT ... FOR UPDATE` 锁住人才行 → 重算已占容量 → 校验 → 写入 Allocation。
- `publish_plan` 对同一批候选人按 `talent_id` 排序并持有进程级 RLock，结合 PG 行锁保证：
  - 同一人才参与多个项目时，任一自然周不得超量。
  - 两个项目并发发布不会重复占用同一容量（第二个事务会看到已提交的占用并抛 `CapacityError`，整体回滚）。
- 取消项目/分配：状态置 `cancelled`，容量即时释放。
- 调整工时/延期：按新的起止与工时重新摊派到周；若某周因此超量，对应分配自动置 `cancelled` 并附 `capacity_over_after_adjustment` 原因，供重新匹配。
- 时间一律使用 **IANA 时区**（`zoneinfo`），金额一律使用**整数分**。

---

## API 一览（前缀 `/api/v1`）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/talents` | 创建人才（含语言方向/领域/认证/黑名单）|
| GET | `/talents` | 列表（可按 active 过滤）|
| GET | `/talents/{id}` | 详情 |
| PATCH | `/talents/{id}` | 更新费率/容量/时区/评分等 |
| DELETE | `/talents/{id}` | 停用 |
| POST | `/projects` | 创建项目 |
| GET | `/projects` | 列表 |
| GET | `/projects/{id}` | 详情 |
| PATCH | `/projects/{id}` | 更新 |
| POST | `/projects/{id}/cancel` | 取消项目，释放所有分配 |
| POST | `/projects/{id}/adjust` | 延期/调整工时，重算容量 |
| GET | `/projects/{id}/allocations` | 项目下分配 |
| POST | `/matches` | 创建匹配任务（异步 Celery）|
| GET | `/matches` | 列表（可按 project_id）|
| GET | `/matches/{id}` | 任务状态 + 每位候选人分项得分/原因 |
| POST | `/matches/{id}/run` | 同步执行匹配（测试/无 worker 环境）|
| POST | `/allocations/publish` | 发布方案，原子占用容量 |
| GET | `/allocations` | 按 talent/project/status 查询 |
| POST | `/allocations/{id}/cancel` | 取消单条分配，释放容量 |
| GET | `/calendar/talent/{id}` | 人才容量日历（按周）|
| GET | `/audit` | 审计日志（可按 entity_type/id 过滤）|
| GET | `/healthz` | 健康检查 |

交互式文档：`http://localhost:8000/docs`。

---

## 容器化启动（推荐）

```bash
docker compose up --build
```

启动后：
- API：http://localhost:8000
- OpenAPI：http://localhost:8000/docs
- Postgres：localhost:5432 (postgres/postgres/gtae)
- Redis：localhost:6379
- API 容器启动时自动执行 `alembic upgrade head` + `python -m app.seed`，并启动 Celery worker。

种子数据包含 10 位人才，覆盖 **zh/en/ja/ko/ru/kk** 六个语种、12 条语言方向，以及一个演示项目。

### 本地（非 Docker）启动

需要 Python 3.12、本地 Postgres 16 与 Redis：

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GTAE_DATABASE_URL="postgresql+psycopg2://postgres:postgres@localhost:5432/gtae"
export GTAE_REDIS_URL="redis://localhost:6379/0"
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --port 8000
# 另开一个终端启动 worker
celery -A app.celery_app worker --loglevel=info
```

---

## 完整验收命令

### 1) 自动化测试（覆盖所有指定场景）

```bash
# 在仓库根目录（Python 3.12 虚拟环境已激活，依赖已安装）
python -m pytest -v
```

测试覆盖：
- **硬过滤**：语言方向 / 认证 / 过期认证 / 利益冲突 / 停用人才 / 通过路径（`tests/test_hard_filters.py`）
- **权重校验**：默认和为 100、自定义、非 100 拒绝、越界拒绝、零权重组合（`tests/test_weights.py`）
- **跨周容量**：单周内、跨周累计、不超量、第三周失败、日历反映（`tests/test_capacity.py`）
- **时区重叠**：上海-伦敦/纽约/东京、相同时区全重叠、跨 DST、跨周平均（`tests/test_timezone.py`）
- **并发发布**：同人才两项目并发仅一个成功且不超量；不同人才并发都成功（`tests/test_concurrency.py`）
- **取消释放**：取消项目、取消单条分配、调整工时、延期、调整后超量自动取消（`tests/test_cancel_adjust.py`）
- **结果解释**：无候选人聚合计数、每位候选人含分项得分、结构化原因（`tests/test_explanations.py`）
- **端到端 API**：人才→项目→匹配→发布→日历→取消→审计全链路（`tests/test_api_flow.py`）

> 默认使用 SQLite 内存库跑测试（无需 Postgres）。若要用 Postgres 跑真实并发行为：
> ```bash
> GTAE_TEST_DATABASE_URL="postgresql+psycopg2://postgres:postgres@localhost:5432/gtae_test" pytest -v
> ```

### 2) 容器化验收

```bash
docker compose up --build -d
# 健康检查
curl -s http://localhost:8000/healthz
# 查看种子人才
curl -s http://localhost:8000/api/v1/talents | python -m json.tool | head -40
```

### 3) 端到端 curl 流程

```bash
# 创建项目
PID=$(curl -s -X POST http://localhost:8000/api/v1/projects -H 'Content-Type: application/json' -d '{
  "name":"ZH-EN 科技本地化","client_id":"client-acme","source_language":"zh","target_language":"en",
  "domain":"tech","start_date":"2026-08-01","end_date":"2026-08-21","estimated_hours":80,
  "budget_cents":400000,"required_role":"translator","min_certification_level":3,
  "min_daily_overlap_hours":2,"project_timezone":"Asia/Shanghai"
}' | python -c "import sys,json;print(json.load(sys.stdin)['id'])")
echo "Project: $PID"

# 创建匹配任务（默认权重 25/20/20/20/15=100）
TID=$(curl -s -X POST http://localhost:8000/api/v1/matches -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"$PID\"}" | python -c "import sys,json;print(json.load(sys.stdin)['id'])")
echo "MatchTask: $TID"

# worker 会异步执行；也可同步触发：
curl -s -X POST http://localhost:8000/api/v1/matches/$TID/run | python -m json.tool | head -60

# 查看结果（取首位入选候选人）
TOP=$(curl -s http://localhost:8000/api/v1/matches/$TID | python -c "
import sys,json
d=json.load(sys.stdin)
ps=[r for r in d['results'] if r['passed']]
ps.sort(key=lambda r:-r['total_score'])
print(ps[0]['talent_id'] if ps else '')")
echo "Top talent: $TOP"

# 发布方案（原子占用）
curl -s -X POST http://localhost:8000/api/v1/allocations/publish -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"$PID\",\"match_task_id\":\"$TID\",\"allocations\":[{\"talent_id\":\"$TOP\",\"total_hours\":80}]}"

# 查看容量日历
curl -s "http://localhost:8000/api/v1/calendar/talent/$TOP?weeks=6" | python -m json.tool

# 取消项目（释放容量）
curl -s -X POST "http://localhost:8000/api/v1/projects/$PID/cancel?reason=client_churn"
```

### 4) 权重校验

```bash
# 权重和不为 100 → 422
curl -s -X POST http://localhost:8000/api/v1/matches -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"$PID\",\"weights\":{\"domain\":10,\"timezone\":10,\"budget\":10,\"rating\":10,\"load_balance\":10}}"
```

### 5) 无可行候选人解释

当硬性条件无人满足时，`GET /matches/{id}` 返回：
```json
{
  "no_candidate_reason": {
    "message": "无可行候选人",
    "filter_failure_counts": {"语言方向不匹配": 5, "认证等级不满足": 3, "剩余容量不足": 2},
    "talents_evaluated": 10,
    "capacity_issues": [{"talent_id":"...","week":"2026-W31","capacity":40,"already_allocated":35,"requested":20,"shortfall":15}]
  }
}
```

---

## 配置（环境变量，前缀 `GTAE_`）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `GTAE_DATABASE_URL` | `postgresql+psycopg2://postgres:postgres@localhost:5432/gtae` | SQLAlchemy URL |
| `GTAE_REDIS_URL` | `redis://localhost:6379/0` | 同时作为 Celery broker/backend |
| `GTAE_API_PREFIX` | `/api/v1` | API 前缀 |

---

## 设计要点

- **时间**：全部存储 IANA 时区名；`timeutil.daily_overlap_hours` 以项目起始日参考 DST 偏移，将双方 9–17 本地窗换算到 UTC 求交并处理跨日环绕。
- **金额**：统一整数分（`hourly_rate_cents` / `budget_cents`），避免浮点误差。
- **周容量**：ISO 周键 `YYYY-Www`，按日摊分；`distribute_hours_by_week` 保证部分周按天比例分配。
- **原子性**：`SELECT FOR UPDATE` + 按 talent_id 排序 + 进程 RLock 三重保障；任一候选人失败即整体回滚，不会留下半发布状态。
- **可解释**：每位候选人返回中文 reason 与分项分数；无可行时聚合失败原因。
- **审计**：创建/更新/发布/取消/调整全部写入 `audit_logs`。

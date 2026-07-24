# Global Talent Allocation Engine

服务中国企业出海的**全球语言人才智能匹配后端**。管理译员的母语、语言方向、领域经验、
认证、时区、每周容量、小时费率、利益冲突客户与历史评分；管理项目的源/目标语言、领域、
时间窗、预计工时、预算、所需角色、最低认证与每天最少重叠时长。匹配时先执行**硬过滤**
（语言方向 / 认证 / 利益冲突 / 剩余容量），再对领域经验、时区重叠、预算匹配、历史评分、
负载均衡做**加权打分（0–100，权重可配置且必须求和为 100）**，并对每位候选人返回入选/排除
原因与分项得分。方案发布时**原子占用**人才容量，保证任一自然周不被超量占用、并发发布不会
重复占用同一容量；项目取消 / 延期 / 调整工时会正确重算与释放。无可行候选人时返回**具体
未满足条件**而非空数组。

- **语言 / 框架**：Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL 16 · Celery · Redis
- **约定**：时间统一使用 IANA 时区（`zoneinfo`），金额统一使用整数分（cents），每周容量以
  ISO 周（周一）为锚点。

---

## 架构

```
app/
  core/config.py          # 配置（环境变量 / .env）
  db/session.py           # SQLAlchemy engine / session / Base
  models/                 # ORM 模型 + 领域常量
  schemas/                # Pydantic 请求/响应模型（含权重求和=100 校验）
  services/
    timezone_utils.py     # IANA 时区重叠、ISO 周、工时分摊
    matching.py           # 硬过滤 + 加权打分引擎
    capacity.py           # 原子容量占用、取消释放、调整重算、容量日历
    audit.py              # 审计写入
  api/                    # talents / projects / matches / plans / calendar / audit 路由
  workers/                # Celery app + 匹配后台任务
alembic/                  # 数据库迁移
seeds/seed.py             # 中英日韩俄哈语方向种子数据
tests/                    # 自动化测试
```

### 匹配算法
1. **硬过滤**（任一不满足即排除，并给出原因）：
   - 语言方向 `source->target` 必须匹配；
   - 认证等级 ≥ 项目最低认证（`none<basic<professional<expert<master`）；
   - 客户不在译员的利益冲突名单；
   - 译员为 active；
   - 项目跨越的**每个 ISO 周**剩余容量都足够。
2. **加权打分**（每维 0–100）：`domain / timezone / budget / rating / load`，
   与项目权重（默认 25/20/20/20/15，可覆盖，**必须和为 100**）加权后整除 100 得到 0–100 总分。
   时区重叠不足、预算超支、周负载超载会同时将候选人置为“排除”，并归入未满足条件。

### 并发与容量安全
`publish_plan_atomic` 先对 talent 行加 `SELECT ... FOR UPDATE`，再在锁内复核该周其它项目
的占用量，因此两个并发发布会**串行化**，同一自然周不会超量，两个项目不会重复占用同一容量。
`published_plans` 上的**部分唯一索引**保证每个项目至多一个 active 方案。

---

## 快速启动（容器化）

需要本机安装 Docker。一条命令拉起 **PostgreSQL 16 + Redis + 迁移&种子 + API + Celery Worker**：

```bash
docker compose up --build
```

> 若本机 5432 / 6379 / 8000 已被占用，用环境变量改映射的**宿主机端口**（容器内端口不变）：
> ```bash
> DB_HOST_PORT=55440 REDIS_HOST_PORT=63799 API_HOST_PORT=8100 docker compose up --build
> ```

启动顺序：`db`/`redis` 健康后运行 `migrate`（`alembic upgrade head` + 种子），随后启动
`api`（`:8000`）与 `worker`。验证：

```bash
curl -s localhost:8000/health
# {"status":"ok","service":"Global Talent Allocation Engine"}
```

- Swagger UI: http://localhost:8000/docs
- OpenAPI: http://localhost:8000/openapi.json

停止并清理：

```bash
docker compose down          # 停止
docker compose down -v       # 停止并删除数据库卷
```

---

## 本地开发（不使用容器跑应用）

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env         # 按需修改 POSTGRES_* / REDIS_URL

# 仅用容器提供依赖服务
docker run -d --name gtae-db  -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=talent_engine -p 5432:5432 postgres:16-alpine
docker run -d --name gtae-redis -p 6379:6379 redis:7-alpine

alembic upgrade head         # 建表
python -m seeds.seed         # 种子数据

uvicorn app.main:app --reload --port 8000                      # API
celery -A app.workers.celery_app.celery_app worker --loglevel=info   # Worker
```

---

## API 一览（前缀 `/api/v1`）

| 方法 & 路径 | 说明 |
|---|---|
| `POST /talents` · `GET /talents` · `GET/PUT/DELETE /talents/{id}` | 人才增删改查（DELETE 为停用） |
| `POST /projects` · `GET /projects` · `GET/PUT /projects/{id}` | 项目增改查 |
| `POST /projects/{id}/cancel` | 取消项目并释放容量 |
| `POST /projects/{id}/adjust` | 调整时间窗 / 工时并重算容量 |
| `POST /matches/projects/{id}` | 发起后台匹配任务（Celery） |
| `GET /matches/tasks/{id}` · `GET /matches/tasks` | 查询匹配任务与结果（含分项得分/原因/未满足条件） |
| `POST /plans/projects/{id}/publish` | 发布方案并原子占用容量 |
| `GET /plans/projects/{id}` | 查询项目方案 |
| `GET /calendar/talents/{id}` | 人才容量日历（按周已用/剩余） |
| `GET /audit` | 审计日志（可按 entity_type/entity_id/action 过滤） |

---

## 完整验收命令

以下命令从零验证迁移、种子、算法与全部测试。使用独立的 PostgreSQL 16 测试库。

```bash
# 0) 准备虚拟环境
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) 启动 PostgreSQL 16（测试库；端口可自定义）
docker run -d --name gtae-pg-test \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres \
  -e POSTGRES_DB=talent_engine_test -p 55439:5432 postgres:16-alpine

export TEST_DATABASE_URL="postgresql+psycopg2://postgres:postgres@localhost:55439/talent_engine_test"
export DATABASE_URL="$TEST_DATABASE_URL"

# 2) 迁移可正向/回滚
alembic upgrade head
alembic downgrade base
alembic upgrade head

# 3) 种子数据（覆盖 zh/en/ja/ko/ru/kk 语言方向）
python -m seeds.seed

# 4) 运行全部自动化测试（含覆盖率）
pytest --cov=app --cov-report=term-missing

# 5) 端到端冒烟：启动 API 并调用健康检查
uvicorn app.main:app --port 8000 &
sleep 3 && curl -s localhost:8000/health && kill %1
```

### 测试覆盖的验收点

| 测试文件 | 覆盖需求 |
|---|---|
| `tests/test_hard_filters.py` | 语言方向 / 认证 / 利益冲突 / 剩余容量 硬过滤 |
| `tests/test_weights.py` | 权重求和必须为 100（schema/service/API 三层），自定义权重生效 |
| `tests/test_capacity.py` | 跨周工时分摊、同人多项目跨周不超量 |
| `tests/test_timezone.py` | IANA 时区每日重叠计算与最小重叠门槛 |
| `tests/test_concurrency.py` | 两个项目并发发布，恰好一个成功、容量不被重复占用 |
| `tests/test_cancel_adjust.py` | 取消释放容量、延期/改工时重算、超载被拒 |
| `tests/test_explanations.py` | 每位候选人返回原因+分项得分；无候选人时返回具体未满足条件 |
| `tests/test_api_flow.py` · `tests/test_api_crud.py` | 端到端 API 流与增删改查 |

> 说明：测试通过 `CELERY_TASK_ALWAYS_EAGER=true` 让匹配任务在进程内同步执行，无需
> 单独的 broker/worker；并发测试使用真实线程 + 独立数据库连接，真正触发行级锁串行化。

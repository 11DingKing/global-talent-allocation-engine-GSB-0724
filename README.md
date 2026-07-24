# Global Talent Allocation Engine

服务中国企业出海的全球语言人才池智能匹配后端服务。基于 Python 3.12、FastAPI、PostgreSQL 16、Celery 与 Redis 构建。

## 功能概览

- **人才管理**：母语、语言方向（含认证等级/分数）、领域经验、IANA 时区、周容量、小时费率（分）、不可合作客户、历史评分
- **项目管理**：源/目标语言、领域、时间窗、预计工时、预算（分）、所需角色、最低认证、每日最少重叠工时、自定义权重
- **智能匹配**：硬过滤（语言方向、认证等级、利益冲突、剩余容量、活跃状态）+ 软评分（领域经验、时区重叠、预算匹配、历史评分、负载均衡），总分 0-100，权重可配置且总和必须为 100
- **容量管理**：原子占用（SELECT FOR UPDATE 行锁）、自然周容量上限、并发发布安全、延期/取消/工时调整自动重算
- **异步执行**：Celery 后台任务生成匹配结果
- **完整审计**：所有变更写入审计日志
- **结果解释**：每位候选人返回入选/排除原因及分项得分；无可行候选人时返回具体未满足条件

## 技术栈

| 组件 | 版本 |
|------|------|
| Python | 3.12+ (兼容 3.11) |
| FastAPI | 最新稳定版 |
| PostgreSQL | 16 |
| SQLAlchemy | 2.0 |
| Alembic | 最新稳定版 |
| Celery | 5.x |
| Redis | 7.x |
| Pydantic | v2 |
| pytest | 7.x |

## 快速启动

### Docker Compose 一键启动（推荐）

```bash
# 克隆项目后在根目录执行
docker compose up -d --build

# 等待服务健康检查通过后，查看 API 文档
open http://localhost:8000/docs
```

启动后自动执行：
1. PostgreSQL 16 + Redis 7 启动
2. `alembic upgrade head` 运行数据库迁移
3. API 服务在 8000 端口启动
4. Celery Worker 启动并监听任务队列
5. 种子数据服务运行，插入覆盖中/英/日/韩/俄/哈语方向的示例人才和项目

### 本地开发启动

前置条件：Python 3.11+、PostgreSQL 16、Redis 7 运行中

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 2. 复制环境变量配置
cp .env.example .env
# 编辑 .env 中的数据库和 Redis 连接信息

# 3. 运行迁移
alembic upgrade head

# 4. 启动 API
uvicorn app.main:app --reload --port 8000

# 5. 另开终端启动 Celery Worker
celery -A app.workers.celery_app worker --loglevel=info

# 6. （可选）加载种子数据
python -m seeds.seed
```

## API 文档

启动后访问 Swagger UI：`http://localhost:8000/docs` 或 ReDoc：`http://localhost:8000/redoc`

### 核心端点

| 方法 | 路径 | 说明 |
|------|------|------|
| **人才** | | |
| POST | `/api/v1/talents` | 创建人才 |
| GET | `/api/v1/talents` | 人才列表 |
| GET | `/api/v1/talents/{id}` | 人才详情 |
| PUT | `/api/v1/talents/{id}` | 更新人才 |
| DELETE | `/api/v1/talents/{id}` | 停用人才 |
| **项目** | | |
| POST | `/api/v1/projects` | 创建项目 |
| GET | `/api/v1/projects` | 项目列表 |
| GET | `/api/v1/projects/{id}` | 项目详情 |
| PUT | `/api/v1/projects/{id}` | 更新项目 |
| POST | `/api/v1/projects/{id}/cancel` | 取消项目（释放容量） |
| POST | `/api/v1/projects/{id}/adjust` | 调整项目时间/工时 |
| **匹配任务** | | |
| POST | `/api/v1/matches/projects/{id}` | 发起异步匹配任务（202） |
| GET | `/api/v1/matches/{task_id}` | 查询匹配结果 |
| GET | `/api/v1/matches` | 匹配任务列表 |
| **方案发布** | | |
| POST | `/api/v1/plans/publish` | 发布匹配方案（原子占用容量） |
| GET | `/api/v1/plans/project/{project_id}` | 项目方案列表 |
| GET | `/api/v1/plans/calendar/{talent_id}` | 人才容量日历 |
| **审计** | | |
| GET | `/api/v1/audit-logs` | 审计日志列表 |

### 数据模型要点

- **金额**：所有金额以整数「分」存储，避免浮点精度问题
- **时区**：使用 IANA 标准时区标识符（如 `Asia/Shanghai`、`America/New_York`）
- **认证等级**：`none` < `basic` < `professional` < `expert` < `master`
- **项目状态**：`draft` → `matching` → `matched` → `published` → `in_progress` → `completed` / `cancelled`
- **权重配置**：`domain`, `timezone`, `budget`, `rating`, `load` 五维权重，总和必须为 100

## 验收测试

### 运行全部自动化测试

```bash
# 在项目根目录（需安装 dev 依赖）
pip install -e ".[dev]"

# 运行单元测试（SQLite 内存数据库，无需外部依赖，快速）
pytest tests/ -v
# 预期输出：58 passed, 19 skipped

# 运行包含 PostgreSQL 16 / Redis 7 / Celery 的集成测试（需要 Docker）
pytest tests/ -v --run-integration
# 预期输出：77 passed
```

单元测试覆盖所有核心业务逻辑，使用 SQLite 内存数据库，无需任何外部服务即可运行。集成测试通过 testcontainers 自动启动 PostgreSQL 16 和 Redis 7 容器，验证真实数据库的行锁、聚合查询、Celery 异步任务队列等在生产环境下的行为。

### 测试覆盖范围

| 测试文件 | 类型 | 覆盖场景 |
|----------|------|---------|
| `test_matching.py` | 单元 | 时区重叠计算、认证等级排序、硬过滤（语言/认证/利益冲突/容量/不活跃）、权重校验（和为100）、领域/预算/负载软评分、无候选人时返回未满足条件、每位候选人含原因和分项得分 |
| `test_capacity.py` | 单元 | 跨周容量分配、单周上限检查、重复发布拒绝、取消释放容量、调整工时（延长/增加/超量拒绝/日期平移）、容量日历查询 |
| `test_concurrency.py` | 单元 | 两线程同时发布同一人才仅一个成功（SQLite BEGIN IMMEDIATE 模拟）、两项目不同周容量可同时发布成功 |
| `test_api.py` | 单元 | 全部 REST API 端点集成测试（CRUD、匹配任务、发布/取消流程） |
| `test_integration.py` | 集成 | PostgreSQL 真实硬过滤/权重/跨周容量/FOR UPDATE并发锁/取消释放/工时调整/时区重叠；Celery + Redis 异步匹配任务全链路（真实 broker/worker/result backend） |

### 端到端手动验收

以下命令序列演示完整流程：

```bash
# 确保 Docker Compose 已启动
curl -s http://localhost:8000/health

# 1. 创建人才
curl -s -X POST http://localhost:8000/api/v1/talents \
  -H "Content-Type: application/json" \
  -d '{
    "name": "张三",
    "native_language": "zh",
    "timezone": "Asia/Shanghai",
    "hourly_rate_cents": 30000,
    "weekly_capacity_hours": 40,
    "historical_rating": 92,
    "language_directions": [
      {"source_language": "en", "target_language": "zh", "certification_level": "expert", "certification_score": 90}
    ],
    "domains": [
      {"domain_name": "technology", "experience_years": 7},
      {"domain_name": "legal", "experience_years": 3}
    ],
    "blocked_clients": ["CompetitorA"]
  }'

# 2. 创建项目（自定义权重）
curl -s -X POST http://localhost:8000/api/v1/projects \
  -H "Content-Type: application/json" \
  -d '{
    "name": "技术文档翻译",
    "client_name": "TechCorp",
    "source_language": "en",
    "target_language": "zh",
    "domain": "technology",
    "start_date": "2025-04-01",
    "end_date": "2025-04-30",
    "estimated_hours": 60,
    "budget_cents": 2000000,
    "required_role": "translator",
    "min_certification_level": "professional",
    "min_daily_overlap_hours": 2,
    "weights_config": {"domain": 25, "timezone": 20, "budget": 20, "rating": 20, "load": 15}
  }'

# 3. 发起匹配任务（返回 task_id）
TASK_ID=$(curl -s -X POST http://localhost:8000/api/v1/matches/projects/1 | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")

# 4. 查询匹配结果（轮询直到 status=completed）
sleep 2
curl -s http://localhost:8000/api/v1/matches/$TASK_ID

# 5. 发布方案（原子占用容量）
curl -s -X POST http://localhost:8000/api/v1/plans/publish \
  -H "Content-Type: application/json" \
  -d "{\"project_id\": 1, \"talent_id\": 1, \"match_task_id\": $TASK_ID}"

# 6. 查看人才容量日历
curl -s http://localhost:8000/api/v1/plans/calendar/1

# 7. 取消项目（释放容量）
curl -s -X POST http://localhost:8000/api/v1/projects/1/cancel

# 8. 查看审计日志
curl -s http://localhost:8000/api/v1/audit-logs
```

### 验证关键特性

```bash
# 测试权重校验（应返回 422）
curl -s -X POST http://localhost:8000/api/v1/projects \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Bad Weights", "client_name": "C", "source_language": "en", "target_language": "zh",
    "domain": "tech", "start_date": "2025-05-01", "end_date": "2025-05-31",
    "estimated_hours": 10, "budget_cents": 100000,
    "weights_config": {"domain": 50, "timezone": 50, "budget": 50, "rating": 50, "load": 50}
  }'

# 测试无候选人时返回具体原因
curl -s http://localhost:8000/api/v1/matches/$SOME_TASK | python3 -c "
import sys, json
data = json.load(sys.stdin)
if data.get('unmet_conditions'):
    print('未满足条件:', data['unmet_conditions'])
else:
    for c in data['results']:
        print(f\"{c['talent_name']}: score={c['score']}, passed={c['passed']}, reasons={c['reasons']}\")
"
```

## 项目结构

```
├── app/
│   ├── api/              # FastAPI 路由模块
│   │   ├── talents.py    # 人才 CRUD
│   │   ├── projects.py   # 项目 CRUD + 取消/调整
│   │   ├── matches.py    # 匹配任务（异步触发）
│   │   └── plans.py      # 方案发布、容量日历、审计
│   ├── core/
│   │   └── config.py     # Pydantic Settings 配置
│   ├── db/
│   │   └── session.py    # SQLAlchemy 引擎和会话
│   ├── models/
│   │   └── models.py     # 全部 ORM 模型
│   ├── schemas/
│   │   └── schemas.py    # Pydantic v2 请求/响应模型
│   ├── services/
│   │   ├── matching.py   # 核心匹配引擎（硬过滤+软评分）
│   │   ├── capacity.py   # 原子容量管理（发布/取消/调整）
│   │   └── timezone_utils.py # IANA 时区工具函数
│   ├── workers/
│   │   ├── celery_app.py # Celery 实例配置
│   │   └── tasks.py      # 异步任务定义
│   └── main.py           # FastAPI 应用入口
├── alembic/
│   └── versions/
│       └── 0001_initial.py  # 初始数据库迁移
├── seeds/
│   └── seed.py           # 种子数据（13人才 + 6项目）
├── tests/
│   ├── conftest.py       # 测试 fixtures
│   ├── helpers.py        # 测试数据工厂
│   ├── test_matching.py  # 匹配算法测试
│   ├── test_capacity.py  # 容量管理测试
│   ├── test_concurrency.py # 并发安全测试
│   └── test_api.py       # API 集成测试
├── Dockerfile
├── docker-compose.yml
├── alembic.ini
├── pyproject.toml
└── .env.example
```

## 匹配算法详解

### 硬过滤（任一不满足即排除）

1. **语言方向**：人才必须具有项目要求的 source→target 语言方向
2. **认证等级**：人才该方向的认证等级必须 ≥ 项目要求的最低等级
3. **利益冲突**：人才的 blocked_clients 列表中不包含项目客户名
4. **剩余容量**：在项目覆盖的每个自然周内，人才已分配工时 + 本次需分配工时 ≤ 周容量上限
5. **活跃状态**：人才 `is_active = true`

### 软评分（0-100 分）

| 维度 | 权重默认值 | 评分规则 |
|------|-----------|---------|
| 领域经验 | 25 | 0年=0, <1年=20, 1-3年=40, 3-5年=60, 5-10年=80, ≥10年=100 |
| 时区重叠 | 20 | 低于要求最低重叠=排除; ≥要求50%, ≥70%=85, ≥90%=100 |
| 预算匹配 | 20 | 超预算=0排除; 余≤5%=60, ≤20%=75, ≤40%=90, >40%=100 |
| 历史评分 | 20 | 直接使用人才 historical_rating 值（0-100） |
| 负载均衡 | 15 | 占用后负载 >100%=排除; 0-30%=100, 30-50%=80, 50-75%=60, 75-90%=40, 90-100%=20 |

总分 = (domain_score × w_d + timezone_score × w_tz + budget_score × w_b + rating_score × w_r + load_score × w_l) / 100

权重通过 `weights_config` 自定义，但五维之和必须恰好为 100，否则返回 422。

## 容量管理机制

- **自然周对齐**：以 ISO 周（周一开始）为分配粒度，工时按项目在该周的天占比 pro-rata 分配
- **原子发布**：使用 PostgreSQL `SELECT ... FOR UPDATE` 行锁，确保并发发布不重复占用
- **跨周保护**：每个自然周独立计算上限，同一人才在同一周内累计分配不超过 weekly_capacity_hours
- **取消释放**：项目取消时，标记 PublishedPlan 为 released，删除 CapacityAllocation 记录
- **调整重算**：修改日期/工时后，重新计算周分配，检测新负载，不足时回滚并报错
- **审计追踪**：所有发布/取消/调整操作写入 AuditLog 表

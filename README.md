# 随版 · 开源发布手册链接复证

给维护多个支持分支的 Rivercopy 开源团队提供 API，定位废弃手册链接的合适替代段落，并冻结供文档构建消费的重定向清单。

Rivercopy 同步工具有六位社区维护者。2.4 维护版和 3.0 主线共用发布会议，中文和英文文档由不同值班组维护。过去值班员凭标题在离线导出中逐条搜索，容易误用新版文档、引用移动过的锚点或漏记批准人。上游提供 Markdown 快照与废弃引用段落，本服务完成分支内检索、锚点复证和批准记录，文档构建系统读取发布清单。

| 角色 | 职责 |
|---|---|
| operator | 登记发布及待迁移旧链接，导入离线快照、复证锚点行、提交检索 |
| admin | 登记支持分支，所属分支的维护者确认候选并签发清单 |
| viewer | 查看手册目录、检索结果、发布观察和冻结清单 |

## 一班操作

1. 09:04 将 `river-2.4` 的 2.4.8 建为 `RC-248`。
2. 09:08 把旧手册 `/guide/legacy/sync.md#old-cursor` 加入退役列表，录入升级前需要恢复同步游标的上下文。
3. 09:12 从 2.4 分支导入 `/guide/ops/migration.md` 的 `7ac2481` 快照。
4. 09:14 发现主线也有同名手册。检索只返回 `river-2.4` 的简体中文候选。
5. 09:17 用离线快照行号和摘要确认第二行 `checkpoint-resume` 锚点。
6. 09:21 值班员提交检索，核对同分支兼容段落及相似度。
7. 09:27 维护者确认 `OLD-CURSOR` 替代位置并冻结清单。
8. 09:30 文档构建读取清单 JSON 和 SHA-256，将旧路径重定向至已确认锚点。

seed 预置 2.4 和 3.0 两份独立快照、2.4 发布单、旧链接与候选段落。手工操作从复证或检索开始，初始默认分支维护者为 `admin`。

## 启动及调用

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

用 `docker compose port gateway 80` 查询网关地址。请求 `GET /health` 检测连通性，`GET /openapi.json` 查看字段和响应。 `POST /auth/login` 请求字段为 `username`、`password`，后续使用 Bearer Token。演示用户为 `admin`、`operator`、`viewer`，默认密码分别为 `admin-wangxu-demo`、`operator-wangxu-demo`、`viewer-wangxu-demo`。

- `GET /branches/river-2.4/passages?locale=zh-CN` 返回当前段落编号、摘要和锚点行号。
- `POST /passages/{section_id}/attestations` 提交已人工核对的 `export_ref`、`observed_sha256`、`observed_fragment`、`observed_line`。
- `POST /retirements/OLD-CURSOR/ranking` 创建检索，用 `GET /jobs/{id}` 读取。
- 分支维护者以 `POST /retirements/OLD-CURSOR/confirmation` 提交 `section_id`、`ranking_job`、`rationale`。
- `POST /releases/RC-248/manifest` 冻结，`GET /releases/RC-248/manifest` 读取。
- `GET /releases/RC-248/checklist`（或 `POST` 同路径）一次返回发布单全部旧链接的去重席位清单；`POST /releases/RC-248/checklist-jobs` 改为后台批次任务。
- `GET /content/{passage_sha256}/occurrences` 按正文摘要回查同一正文的全部路径与版本。

库内路径以 `/guide/` 开始并以 `.md` 结束。导入用 `## 标题 {#fragment}` 定义锚点，保留完整正文和审阅的标题行。目录更新通过 `expected_previous_revision` 防止覆盖了维护者没见过的版本。已有确认绑定到旧版本时，冻结操作拒绝；待新快照重新复证、检索和确认后继续。离线凭据用于追溯记录，本服务全程在持久化的 Markdown 和内部路径上计算。

| 部件 | 职责 |
|---|---|
| Python 3.12 / FastAPI | 发布、文档目录和复证 API |
| scikit-learn | 字符 n-gram TF-IDF 和余弦相似度 |
| PostgreSQL | 发布、候选、复证、清单和任务 |
| Redis | worker 心跳 |
| Nginx | API 网关 |
| Docker Compose | 五服务和健康检查 |

在 `.env.example` 查看项目 ID、网关/API/数据库端口、数据库密码和 JWT 密钥。首次初始化可用 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD` 设定演示账户密码。用 `SEED_DEMO=false` 跳过默认导入。本地开发在 `backend/` 安装 `requirements.txt`，配置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID`，分别运行 `uvicorn main:app` 和 `python -m core.queue_worker`。数据库和 Redis 可通过 Compose 启动。

## 模型与源码

当前同分支同语种段落以小写字符 2–5 gram 建立稀疏特征，平滑 IDF、次线性词频和 L2 归一化后，计算旧上下文向量和各段落的余弦相似度。最多列出六个正分候选。同分按路径和锚点排序。候选分数随目录快照和旧链接上下文决定。全部候选不可用或分数为零时，先补充该分支的文档段落，再提交检索。

**复证位按正文去重。** 排序单位是“内容席位（content seat）”而不是单条段落：正文解析后的 SHA-256（`passage_sha256`）相同的段落，无论发布在 2.4 线还是副本线、无论路径/锚点/标题或来源版本是否不同，都只占前六席中的一个席位；席位的 `occurrences` 保留全部同文落点（`section_id`、路径、锚点、行号、版本、文档摘要与复证状态），作业结果的 `trace_occurrences` 与 `GET /content/{content_sha256}/occurrences` 进一步回查所有分支、路径和历史版本。正文有任何改动或迁移步骤不同，内容摘要即不同，会成为独立席位（只做精确同一判定，不做相似合并）。席位 ID 由内容摘要派生，因此晚到的同文副本只向既有席位追加 occurrence；已确认的 `link_substitutions` 落点、签发给定清单的记录不会被改写，重试同一批检索或重建清单得到相同席位与顺序，也不新增席位。

整本 600 节、160 条旧链接由 `domain/checklist.py` 一次拟合字符 n-gram 索引、批量打分生成整发布单清单：`GET/POST /releases/{code}/checklist` 同步返回，`POST /releases/{code}/checklist-jobs` 入队 `build_release_checklist` 任务后用 `GET /jobs/{id}` 读取；实测 600 节 × 160 链接在数秒内完成，满足 60 秒出清单的约束。确认接口仍接收具体 `section_id`，该段落可以是席位主落点或任一 occurrence；冻结清单记录所选确切落点及其 `content_sha256`，目录推进后旧版本绑定仍按既有规则拒绝冻结。

`backend/domain/` 包含发布登记、Markdown 目录、复证检索和发布签发。`backend/core/` 提供登录、审计与作业，`backend/migrations/` 建表。语言和发布状态枚举见 `domain/contracts.py`。语言约束也见 010、020 迁移，状态计算见 `domain/release_register.py`。清单 SHA-256 用 UTF-8 且键排序的紧凑 JSON 生成。冻结保留原始发布版本，即使随后目录推进，新版本也只影响尚未冻结的发布。

MIT License，见 [LICENSE](LICENSE)。

## 目录结构

```text
├── backend/                        FastAPI 应用、业务处理和后台任务
│   ├── main.py                     应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile                  构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt            Python 依赖清单
│   ├── core/                       运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py               读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py          登录和身份查询接口
│   │   ├── jobs.py                 后台任务入队与状态查询
│   │   └── queue_worker.py         从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                     手册分支与索引、替代锚点复证、重定向清单
│   │   ├── routes.py               业务 API 的路由入口
│   │   ├── markdown_sections.py    从 Markdown 提取可检索的小节与锚点
│   │   ├── passage_similarity.py   字符 n-gram 相似度与同文内容席位去重
│   │   ├── checklist.py            整本发布单的批量去重复证清单（600 节 × 160 链接）
│   │   ├── anchor_attestations.py  登记替代锚点的复证材料
│   │   ├── release_manifest.py     生成可供文档构建使用的冻结清单
│   │   ├── tasks.py                为 worker 注册本项目的异步任务
│   │   └── seed.py                 准备业务演示数据
│   ├── migrations/                 按编号执行的 PostgreSQL 迁移，覆盖发布分支、文档索引和重定向清单
│   │   └── 001_core.sql            创建账号、审计事件和任务队列表
│   ├── tests/                      内容席位去重契约的无数据库单元测试
│   └── scripts/                    演示环境初始化命令
│       └── seed_demo.py            初始化演示账号并导入业务样例
├── gateway/                        Nginx 网关配置
│   └── default.conf                转发 HTTP 请求到 API，并限制登录频率
├── .env.example                    本地启动所需的环境变量示例
└── docker-compose.yml              编排网关、API、worker、PostgreSQL 与 Redis
```

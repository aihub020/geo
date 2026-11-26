# 踩坑防线与硬规则沉淀（PITFALLS.md）

> 依据 `AGENTS.md`：架构审查与开发过程中暴露的高危踩坑点，凝练为 1–2 句可执行硬规则沉淀于此，后续所有任务卡强制遵守。

1. **粉体目数与微米严禁走线性量纲转换**：硅藻土等行业的「目数（mesh）」与「粒径微米（$\mu\text{m}$）」成反比非线性关系，必须先走行业包 `nonlinear_conversions` 标准筛对照表/公式转为微米后再做容差比对，严禁直接塞入 `pint` 报量纲异常。
2. **全铁与酸溶铁严禁混为同一指标**：检测报告中的化学成分 `Fe2O3含量（%）` 与水处理/食品级溶出指标 `酸溶铁（mg/kg）` 相差百倍，必须作为两个独立属性抽取与比对，防止正常回答被 100% 误报为 AI 幻觉。
3. **SQLite 业务库与队列库必须物理分文件并开启 WAL**：本地运行时 `geo.db` 与 Huey 任务队列 `huey.db` 严禁共用同一 SQLite 文件，且连接建立时必须执行 `PRAGMA journal_mode=WAL` 与 `busy_timeout=30000`，杜绝批量采集并发锁表。
4. **RSSHub 严禁合并源码**：RSSHub 采用 AGPL-3.0 协议，仅允许在 `docker-compose.yml` 中使用官方原版镜像通过 HTTP/RSS 接口外部调用，严禁将其代码引入仓库或打包修改版分发。
5. **机器代码文件严禁注入自然语言合规文案**：`JSON-LD`、`robots.txt`、`sitemap.xml`、`catalog.json` 等结构化文件过合规闸门时只校验事实溯源与无 `[待确认]` 占位符，严禁追加自然语言 AIGC 声明破坏语法。
6. **阿里云百炼联网引用必须调用原生 Generation 接口**：百炼 OpenAI 兼容接口（`compatible-mode`）会丢弃 `search_info.search_results` 引用网页列表；需要采集引用 URL 时必须调用原生接口 `/api/v1/services/aigc/text-generation/generation` 并传入 `search_options.enable_source=true`。
7. **未经用户同意严禁触发任何真实 AI 请求，且报告必须聚焦目标企业「森大硅藻土」相关性**：任何在线大模型请求必须先询问用户获批；输出分析报告时严禁只列纯技术名词问答，必须重点呈现目标企业「森大硅藻土」及竞品厂家的提及率、推荐位次与背后的引用信源。
8. **生产导入必须同步 `requirements/base.txt` 且 Compose 必须等待 `service_healthy`**：向 `backend/app/` 新增任何非可选（非 `try/except ImportError`）第三方库导入时，必须同步写入 Docker 构建用的 `backend/requirements/base.txt` 并通过自动化导入门禁测试；`docker-compose.yml` 中前端必须依赖 `backend: condition: service_healthy`，严禁在后端启动崩溃时呈现前端“假正常”。
9. **容器内 `REPO_ROOT` 必须按特征文件动态定位且持久化目录必须直接绑定宿主机 `./data`**：`config.py` 严禁写死 `parents[3]` 定位根目录（容器内会错算为系统 `/`），`docker-compose.yml` 必须通过 `./data:/app/data` 与独立 `DOCKER_DATABASE_URL` 防止宿主机 `.env` 相对路径把库文件写入容器临时层导致重建丢数据。
10. **最简路径优先，严禁测试期滥用重型 Docker 构建**：日常开发与验收优先通过 `dev_start.ps1` 使用本地 `.venv` + Vite 热更新秒启（1 秒生效、零下载打包），仅在阶段收尾发版或新增镜像依赖核验时才执行 `docker compose up -d --build`。

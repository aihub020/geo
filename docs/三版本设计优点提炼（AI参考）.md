# GEO 工作台 · 三版本设计优点提炼（供其它 AI 平台参考）

> 用途：为另一个 AI 平台开发/重构同类「AI 获客 GEO 工作台」提供可复用的设计参考。
> 提取方式：直接读取 git 标签快照（v1.1、v1.2、master `26cd876`）的真实配置与源码，每条优点均标注证据文件。
> 提取日期：2026-12-07

---

## 〇、三版定位与演进脉络

| 版本 | 一句话定位 | 导航规模 | 页面 | API 路由 | 后台 |
|---|---|---|---|---|---|
| **v1.1** | 工程验证最完整的「整合看板 + 深度体检后台」 | 6 组 20 项 + 8 项后台 | 7 顶层页 + 14 子页 | 12 个路由模块 | 8 大配置模块 |
| **v1.2** | 业务白话化的「三视角 OA 实战台」 | 5 组 13 项 + 5 项后台 | 4 顶层页 + 12 子页 | 12 个路由模块 | 5 大控制塔 |
| **26cd876**（最终版） | 反造假 + 配置驱动的「V6 完全体」 | 5 组 11 项 + 6 项后台 | 12 个独立页 | 19 个路由模块 | 6 大控制塔 |

**演进逻辑**：v1.1 把能力做全 → v1.2 把语言翻译成业务话、把视角拆开 → 26cd876 把结构拆干净、把可信度做成系统。

---

## 一、功能维度优点

### 1.1 v1.1：可信度设计的起点

1. **指标下钻到原始证据**：每张 KPI 卡可下钻 `EvidenceDetailView` 四 Tab（原始回答 / 幻觉解析 / 结构化字段 / 历史约束）；页头声明「所有数值由后端 `backend/app/metrics/` 纯函数计算，前端只消费展示，原始回答只增不改」。（证据：`frontend/src/pages/OverviewPage.tsx`、`frontend/src/components/ui/EvidenceDetailView.tsx`）
2. **「不画 0%」的空状态哲学**：无样本时 KPI 显示 `N/A` 而非 `0`，图表位渲染空卡 + 明确操作指引；`EmptyChartHint` 带 `adminTab` 参数，可一键跳到对应后台配置页。（证据：`OverviewPage.tsx`、`MonitorPage.tsx`）
3. **「诊断结论·四分开」认知框架**：事实 / 推测 / 建议 / 验证四格并列，证据不足标「待验证」，绝不编造确定性因果。（证据：`DiagnosisPage.tsx`）
4. **效果结论规范产品化**：`PerformancePage` 用「允许这样写 / 不允许这样写」约束 AI 输出（禁止「提升 171%」「保证全网排名第一」等绝对承诺），配合 DiD 净提升、可比性检查清单 5 项、优化前后原文并排。（证据：`PerformancePage.tsx`）
5. **「平台 × 问题类别」交叉矩阵**：无数据平台严格标 `N/A` 并注明「不等于 0%、不计入分母」，防止看板误读。（证据：`MonitorPage.tsx`）
6. **AI 档案子站 6 产物 Tab 预览**：Markdown 档案 / HTML+JSON-LD / catalog.json / llms.txt / robots.txt / sitemap.xml，附搜索引擎索引提交清单（百度/头条/搜狗/360/IndexNow）与停费一键 410 Gone。（证据：`DirectorySitePage.tsx`）
7. **独立的数据源登记与指标注册表**：核心指标定义表 + 口径下钻原始回答；采集通道登记保留完整 6 维运维与成本字段——这两页在 v1.2 被删。（证据：`WorkbenchSubPages.tsx`）
8. **API 端点中心化**：`apiConfig.ts` 文件头注释「禁止在业务组件中硬编码接口字符串」，集中定义近百个端点生成器；CORS 特意为浏览器插件放行 `^(chrome-extension|extension|moz-extension)://.*$`。（证据：`frontend/src/config/apiConfig.ts`、`backend/app/main.py`）
9. **16 个业务组件的三段式向导**：如 `FactsWorkbench`「资料上传（同工作区 sha256 去重）→ 事实卡左右对照核验」、`AssetGeneratorPanel` 三步向导、`RunWorkbench` 预算闸门前置。（证据：`frontend/src/components/*.tsx`）

### 1.2 v1.2：业务白话化与三视角

1. **三种视角一套引擎**：`ViewMode = "oa" | "boss" | "admin"`，顶栏三按钮 `📋 员工 OA 前台 / 📊 老板体检报告 / ⚙️ 超管后台`，老板视角下 `geo-app` 强制单列。（证据：`frontend/src/App.tsx`、`frontend/src/config/navigationConfig.ts`）
2. **老板报告双形态**：桌面 3 屏沙盘（红「第 1 屏·抢单实况还原」/ 橙「第 2 屏·全渠道隐身漏洞与 AI 错参警报」/ 绿「第 3 屏·高潜增量方向与 30 天定点反超清单」）+ 微信 1 页竖屏破冰简报。（证据：`frontend/src/pages/BossReportPage.tsx`）
3. **`oa_dashboard.py` 纯函数聚合**：278 行无 IO、无 DB 依赖，含 `build_channel_health_cards`、`build_oa_weekly_todos`、`compute_bayesian_feedback_weights`——让看板根据实时业务状态自动派活、越用越懂企业。（证据：`backend/app/metrics/oa_dashboard.py`）
4. **五步执行路线图**：①基线摸底 ②建事实卡 ③生成合规稿 & 编译子站 ④发平台登记 URL ⑤7–14 天同口径复测，自动定位「当前建议优先完成第 N 步」。（证据：`frontend/src/components/ui/ExecutionGuideCard.tsx`）
5. **一键建档诊断**：输入企业名 + 官网，自动串联「匹配/建档 → 官网 AI 可读性 6 维体检 → 导出《AI 可见度体检报告》」，并提示「零隐性 API 扣费」。（证据：`frontend/src/components/ui/QuickDiagnosisPanel.tsx`）
6. **预算 / MDE 双闸门**：默认 `execution_mode: "mock"` 零费；切 `live` 必须勾选「我已确认本次将调用真实在线 API 并承担预估费用」；执行前展示调用次数、预估费用/余额、MDE `±x.x pp`、样本充分度。（证据：`frontend/src/components/ui/InlineCostConfirm.tsx`）
7. **全局日期范围筛选**：`近 7 天 / 近 30 天 / 近 90 天 / 全部周期`，同时过滤 runs 与 timeline.run_points。（证据：`navigationConfig.ts`、`App.tsx`）
8. **相对 v1.1 新增 API**：`GET /workspaces/{id}/oa-home`、`POST .../reports/wechat-icebreaker`、`GET /system/admin-overview`、`PUT /system/banned-words`、`PATCH /workspaces/{id}/channels`、`POST .../facts/quick-onboard`。（证据：`git diff --stat v1.1 v1.2` 对应后端文件）

### 1.3 最终版 26cd876：反造假与工程化

1. **12 个单职责页面**：`HomeOverviewPage`（数据总览与待办）、`CompanyBrainPage`（企业知识库）、`KeywordsPage`（客户常问词库）、`RadarPage`（市场空白机会）、`MonitorPage`（AI 排名与纠错监测）、`AuditPage`（官网与各平台体检）、`CompetitorsPage`（竞争对手分析）、`ContentWorkshopPage`（AI 内容与视频脚本创作）、`SubsiteAndLedgerPage`（官网引导代码与发布记录）、`ResultsAndReportPage`（优化前后效果对比）、`BossReportView`（一键 AI 诊断与月报）、`SystemAdminPage`（系统管理总后台）。（证据：`frontend/src/pages/`）
2. **19 个 API 路由模块**：`health / workspaces / workspaces_ops / facts / audits / questions / runs / calibration / judges / maintenance / metrics / signals / assets / content_studio / actions / ai_probe / self_check / system_admin / intel_v4`，统一 `/api/v1` 前缀，FastAPI tags 标签化；前端 `apiConfig.ts` 集中 150+ 端点，三档超时 `6000 / 10000 / 120000ms`。（证据：`backend/app/api/router.py`、`backend/app/main.py`、`frontend/src/config/apiConfig.ts`）
3. **三种视图 + 权限隔离 + 状态持久化**：`ViewMode = "hall" | "workbench" | "boss_report" | "admin"`；客户端 `client_token` 存在时「系统管理总后台」按钮不渲染且强制降级为 workbench，严格单企业拉取；`localStorage` 与 `?ws=&mode=&page=` 双向同步，白名单校验防非法值。（证据：`frontend/src/config/navigationConfig.ts`、`frontend/src/App.tsx`）
4. **防造假三件套（用户可验证）**：①外部真实 URL 一键点击复核；②实测控制台「原始问答抽屉」展示完整 Prompt、大模型原始回答正文、抓取引用网址；③本地数据库 `answer_records` 只增不改（Append-Only）。（证据：`docs/USER_MANUAL.md` 第四章）
5. **代码层四重 hardening**：`test_anti_faking_gate.py` 拦截 5 类造假（VERIFIED 无 `signed_at`、摘录不在原文快照、`search_triggered=True` 却无 citations、`example.*/virtual://` 假链接、暗账分数）；`test_anti_faking_fail_closed.py` 验证无 Key/断网/零实测时抛 503 或返回 0 条，不静默降级模板；`backend/app/db/events.py` 用 ORM 事件拦截 UPDATE/DELETE（含批量）；`compliance_gate.py` 发布前拦禁用词、`[待确认]` 占位符、虚构测评口吻。（证据：`backend/tests/`、`backend/app/db/events.py`、`backend/app/generators/compliance_gate.py`）
6. **数据透明标签常驻**：`DataTransparencyBanner` 显示 `live_crawl / live_search / historical_ai_run` 三色来源标签，并提供诚实警示条（如 `AI_PLATFORMS_NOT_MEASURED` 一键跳监测页）。（证据：`frontend/src/components/DataTransparencyBanner.tsx`）
7. **测试规模**：静态统计 39 个 `test_*.py` 文件、131 个 `def test_` 函数，按业务域切分（反造假、V4 整改、Sprint4 买家问题、内容视频 GEO、引用命中、月度战报、数据隔离等），配套 `claim_golden_50.json` / `entity_golden_50.json` 金标集。（证据：`backend/tests/`）
8. **相对 v2.1 的 10 项具体改进**：

| v2.1 诊断的隐患 | 26cd876 的改进实证 |
|---|---|
| 巨石文件病（1405 / 1719 行） | 拆为 12 个独立页面；`AGENTS.md` 规定单文件 ≤ 500 行、零孤儿组件 |
| 字段错位（前端读 `tl.points` 等） | `chartOptions.ts` 使用真实 `TimelineRunPoint` 字段 |
| 前端假健康分公式 | 首页注释「严格读取后端 `/oa-home` 正式口径，禁止前端私自拼装公式」 |
| 纯正则判官、单模型通道 | 新增实体/立场判定提示词、多通道注册、真机校准看板接线 |
| 硅藻土硬编码污染 14 文件 | 行业词下沉 `config/industry_packs/`、`config/platform_preferences.yaml` |
| 142 接口零鉴权、客户门户仅隐藏菜单 | `isClientPortal` 后端式单企业拉取 + admin 强制降级 + `clientVisible: false` |
| 假图表（写死 SVG 坐标） | 全局扫描 0 命中，图表全部绑定真实数组 |
| 「3 屏刺痛诊断书」形式主义 | 改为 `GrabOrderTruthBlocks` 四块实战真相，附 AI 原话与可点击引用 |
| 沉睡的 8 件套协议引擎 | 完整暴露 8 文件 + 一键编译 + ZIP 下载 + 收录提交 |
| 需付费才出报告 | `AiProbeModePicker` 免费 probe / 付费 paid 双模式，付费须显式确认 |

（证据：`docs/Geo工作台 全盘诊断与重构蓝图 V2.md`、`AGENTS.md`、`frontend/src/utils/chartOptions.ts`）

---

## 二、版面设计维度优点

### 2.1 v1.1

**左侧导航完整结构（6 组 20 项，逐项真实名称）**

| 分组 | 菜单项 |
|---|---|
| 总览（00） | 工作台首页 |
| 发现（01—02） | 行业研究、企业与项目、商业机会、关键词库、问题库管理 |
| 诊断（03—04） | GEO 监测、GEO 诊断、竞品对比、人工复核 |
| 执行（05—07） | 内容策略、内容生产、AI 档案子站、优化执行 |
| 验证（08—09） | 效果分析、项目报告 |
| 基础与系统（SYS） | 数据源登记、指标注册表、AI 助手（二期徽标）、能力门禁（二期徽标） |

（证据：`frontend/src/config/navigationConfig.ts` 的 `NAV_GROUPS`）

**布局与交互**：
- 双模式切换：`adminMode` 决定前台 / 后台；退出后台自动 `reloadCurrentWorkspace()`。（证据：`App.tsx`）
- 骨架：`aside.geo-sidebar`（sticky 全高、字母 G 品牌头、多租户工作区下拉、底部状态卡显示「后端在线·通道 N 个 / 本月预算 ¥x/¥y」）+ `.main-wrap`（sticky 顶栏 + main + footer）。（证据：`App.tsx`）
- 顶栏四件套：面包屑（含下钻返回按钮）、全局日期筛选、⚡一键诊断、刷新、⚙管理员后台。（证据：`App.tsx`）
- `drillState` 保存 `{code, backKey}`，实现「任意 KPI 卡 → 原始证据 → 返回原页」闭环。（证据：`App.tsx`）
- `Promise.allSettled` 并发拉 13 个接口，部分失败不阻塞整页。（证据：`App.tsx`）

**设计系统（纯 CSS 变量）**：`config/theme_tokens.yaml`（后端 YAML）→ `/health` 返回 `theme_tokens` → 前端 `applyThemeCssVariables()` 注入 CSS 变量 + antd `ConfigProvider`，业务组件严禁写死色值。

| 令牌类别 | 真实值 |
|---|---|
| 主题色 | `--brand #1B4D8F`、`--brand-bright #3B72D9`、`--brand-deep #143A6C`、`--brand-tint #E8F0FD` |
| 语义色 | `--ok #0B7A57`、`--warn #9A6316`、`--danger #B43427`，各有 `-soft` 底色 |
| 中性色 | `--bg #F6F8FB`、`--card #FFFFFF`、`--line #E6EBF2`、`--t1 #14202F / --t2 #4A5768 / --t3 #5F6B7E` |
| 字体 | `"Plus Jakarta Sans","PingFang SC","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif` |
| 字号/间距 | `--f-xs 13px` → `--f-num 40px`（KPI 用 `tabular-nums`）；间距 4/8/12/16/20/24/32/40px |
| 圆角/布局 | 8/12/16px；sidebar 256px、header 66px；三层阴影；`--ease cubic-bezier(0.25,1,0.5,1)`、`--dur 180ms` |

（证据：`frontend/src/styles/workbench.css`、`frontend/src/config/themeConfig.ts`、`config/theme_tokens.yaml`）

**独特视觉/交互**：①`.dash` 1.58:1 黄金分栏；②ECharts `markLine` 把执行动作以 `#9A6316` 虚线叠加到趋势；③三率漏斗 E→M→R 渐浅渐变条暗示「收窄」；④三套语义状态标签（`.geo-tag` 五态、`.todo-pr` P0/P1/P2、`.check-mk` y/w/n）；⑤`.nav-p2` 二期规划小徽标；⑥KPI 卡四张递浅色阶 + hover 上浮 2px；⑦`.nav-count` 幻觉条数徽标；⑧`@media` 1280/900px 响应式。（证据：`workbench.css`、各 Page 组件）

### 2.2 v1.2

**左侧导航完整结构（5 组 13 项）**

| 分组 | 菜单项（label / eyebrow） |
|---|---|
| 战略总览（00） | 工作台首页 —「每日 OA 协同作战桌」 |
| 发现（01，养大脑·找增量） | 企业知识大脑、行情与增量雷达、AI 商机词库 |
| 诊断（02，查全网·扒同行） | 全渠道体检、AI 监测与错参排雷、同行底牌对标、询盘与销售诊断 |
| 执行（03，多态智造·助销售） | 分平台内容智造、企业 AI 专属子站、销售赋能与协同工单 |
| 验证（04，看实效·促进化） | 效果与转化复盘、全景报告中心 |

（证据：`frontend/src/config/navigationConfig.ts`）

**布局与交互**：
- `.geo-app` 为 CSS Grid `var(--sidebar-w) minmax(0,1fr)`，侧栏 sticky 全高；侧栏四段：品牌头、当前服务企业下拉（显示 N/9 渠道已开）、分组导航、底部状态卡。（证据：`App.tsx`、`styles/workbench.css`）
- 顶栏含视角切换器 + 一键建档诊断 + 日期选择；`Promise.allSettled` 并发 9 个接口。（证据：`App.tsx`）
- 每项菜单绑定 Ant Design 图标（`NAV_ICONS` 映射）；`monitor` 显示幻觉徽章、`home` 显示未完成待办徽章。（证据：`App.tsx`）

**设计系统**：`config/theme_tokens.yaml` → `themeConfig.ts` → CSS 变量 + antd token，首次实现「业务组件严禁写死色值」。令牌值与 v1.1 同源（primary `#1B4D8F`、success `#0B7A57`、warning `#9A6316`、danger `#B43427`、bg `#F6F8FB`、border `#E6EBF2`）；字号阶梯 `--f-xs 13 → --f-num 40`；间距 4→40px；圆角 8/12/16px；`.dash` 1.58:1；断点 1280/1100/900/720px。（证据：`config/theme_tokens.yaml`、`frontend/src/config/themeConfig.ts`、`styles/workbench.css`）

**独特视觉/交互**：①老板 3 屏彩条版式（标题上方 4px 红/橙/绿彩条 + Tag + 大白话标题）；②`.phone-frame` 微信预览框（396px、10px 深边框、34px 圆角、刘海「09:41 / 5G」、红色渐变头图）；③待办勾选打卡留痕（删除线 + 「已打卡留痕」绿标）；④`<details className="fold-drawer">` 把 DiD/CI 严谨统计收进折叠区，日常零干扰；⑤`.engine-drawer` / `.confirm-panel` 覆盖式面板。（证据：`BossReportPage.tsx`、`OaHomePage.tsx`、`OaWorkspacePages.tsx`、`styles/workbench.css`）

### 2.3 最终版 26cd876

**左侧导航完整结构（5 组 11 项，含 `clientVisible` 客户门户可见性）**

| 分组 | 菜单项 | 客户可见 |
|---|---|---|
| 00 总览 | 1. 数据总览与待办 | ✅ |
| 01–03 发现 | 2. 企业知识库、3. 客户常问词库、4. 市场空白机会 | ✅ |
| 04–06 诊断 | 5. AI 排名与纠错监测、6. 官网与各平台体检、7. 竞争对手分析 | 竞品页 ❌ |
| 07–08 执行 | 8. AI 内容与视频脚本创作、9. 官网引导代码与发布记录 | ✅ |
| 09–10 验证 | 10. 优化前后效果对比、11. 一键 AI 诊断与月报 | ✅ |

（证据：`frontend/src/config/navigationConfig.ts` 的 `WORKBENCH_NAV_GROUPS`）

**布局与交互**：
- `.app` 为 `grid-template-columns: 260px minmax(0,1fr)`；`<main>` 三视图互斥条件渲染；`showSidebar = viewMode === "workbench" && Boolean(currentWorkspace)`；无工作区时展示欢迎卡引导。（证据：`App.tsx`）
- 侧栏图标为**手写 SVG 线性图标**（`NavSvgIcon`，`strokeWidth=2`），取代花哨 Emoji；激活态 `.nav-item.active`；底部可点击状态卡「核心引擎 X/6 在线」+ 四路引擎红绿灯 + 本月费用，点击弹 `EnginesHealthModal`。（证据：`frontend/src/components/WorkbenchSidebar.tsx`）
- 顶栏 `.mode-switcher` 三按钮 `🛠️ 实战工作台 / 📊 客户老板诊断书 / ⚙️ 系统管理总后台`；跨视图跳转 `handleJump(page, ctx)` 把 `{topic, weakness, mode}` 存入 `contentSeed` 注入内容车间。（证据：`App.tsx`）

**设计系统（三层令牌链路）**：`config/theme_tokens.yaml`（唯一源，注释「禁止组件硬编码固定色值」）→ `themeConfig.ts`（`DEFAULT_THEME_TOKENS` 兜底 + `applyThemeCssVariables()`）→ `styles/workbench.css` 的 `:root`。主色 `#1b4d8f / #3b72d9 / #143a6c`，语义色同前且各有 `-soft` 底 `#e8f5ef / #fdf4e6 / #fbecea`；字体改为 `"PingFang SC","Microsoft YaHei","Noto Sans SC","Helvetica Neue",system-ui,sans-serif`；字号阶梯含行高 `--f-xs 13/20 → --f-xl 30/38`；层级令牌 `--z-side 30 / --z-top 20 / --z-modal 200 / --z-toast 500`；断点 1200/900px。（证据：`config/theme_tokens.yaml`、`frontend/src/config/themeConfig.ts`、`frontend/src/styles/workbench.css`）

**独特视觉/交互**：①高密度 `.eyebrow + .page-head（标题+lede+actions）+ .card` 三段式；②三色信源徽章 `SourceBadge`、`.hl-bad #fde0dd` / `.hl-good #d8f3e6` 逐句高亮 AI 原文差异；③`GrabOrderTruthBlocks` 四块真相卡，AI 原话左边框 `3px solid var(--brand)` 可展开全文，每条引用 `[平台] 域名` 可点击 `<a target="_blank">`；④`chartOptions.ts` 中我方用 `#1b4d8f / #0b7a57`、同行灰 `#94a3b8 / #cbd5e1`，`★` 标记我方；⑤`.phone-frame` 392px、`.modal-mask` `backdrop-filter: blur(3px)`、toast 4.5 秒自动消失、`fade-in` 入场。（证据：`styles/workbench.css`、`components/GrabOrderTruthBlocks.tsx`、`utils/chartOptions.ts`）

---

## 三、后台管理维度优点

### 3.1 v1.1：8 大配置模块（全部是低频引擎操作）

| # | 菜单完整名称 | desc |
|---|---|---|
| 1 | 工作区与实体管理 | 客户工作区、品牌/竞品实体、排他冲突 |
| 2 | 蓝海信号与机会研判 | 公开信号拉取、主题聚类、机会卡转问题 |
| 3 | 询盘脱敏与题库冻结 | 询盘导入脱敏、五维裂变、四象限、题库冻结 |
| 4 | 体检、采样与幻觉排雷 | 6 维体检、批量实测、自动判定与幻觉排雷 |
| 5 | 画册核验与合规资产 | PDF OCR、事实签收、广告法合规闸门与稿件生成 |
| 6 | AI 档案子站编译与降级 | 静态编译、JSON-LD/llms.txt 与停费一键降级 |
| 7 | C 端 10 题校准台 | 人工留痕真实 C 端 AI 界面表现，交叉验证 API 一致性 |
| 8 | 发布台账与索引提交 | 上线 URL 登记、索引提交与 AI 引用命中同步 |

（证据：`navigationConfig.ts` 的 `ADMIN_NAV_ITEMS`）

**设计亮点**：后台复用前台外壳但 logo 变为「⚙ 管理员后台」；顶栏 `.env-pill` 明示「后台配置模式 · 保存后自动同步前台」+ 蓝色呼吸点；预算闸门前置（默认「免费离线演练」防误扣费）；合规闸门四态（failed / ready / published）。

**四条联动机制**（可直接复用）：①主题热同步（YAML → `/health` → CSS 变量 + antd）；②前台 → 后台深链（空状态 `adminTab` 一键跳配置）；③后台 → 前台回流（退出后台自动 `reloadCurrentWorkspace()`）；④进度驱动前台内容（后台落库聚合为 6 位 `progress`，`ExecutionGuideCard` 自动推进下一步）。（证据：`App.tsx`、`themeConfig.ts`、各 Workbench 组件）

**外置配置 12 项**：`settings.yaml`、`theme_tokens.yaml`、`channels.yaml`、`audit_rules.yaml`、`platform_preferences.yaml`、`url_normalize.yaml`、`ai_bot_user_agents.yaml`、`compliance/banned_words.txt` + `rules.yaml`、`industry_packs/diatomite/*`、`searxng/settings.yml`。

### 3.2 v1.2：5 大控制塔

| # | 菜单完整名称 | desc |
|---|---|---|
| 1 | 企业开户与弹性渠道授权 | 服务企业管理、排他检测、渠道模块开关及子站停费降级 |
| 2 | 行业知识包中心 | 跨行业外置种子词库、单位换算与主流平台清单 |
| 3 | AI 平台配方与漂移监控 | 各大 AI 近 30 天引用信源偏好及多态编译配方 |
| 4 | 抓取节点与算力预算账本 | SearXNG / Crawl4AI / MinerU 节点、模型通道及月度预算 |
| 5 | 全局涉法词库与金标进化池 | 在线维护广告法禁用词库，复核边界纠偏样本 |

（证据：`frontend/src/config/navigationConfig.ts` 的 `ADMIN_NAV_ITEMS`）

**设计亮点**：后台品牌「⚙ 超管控制塔 / 低频高权限 · 5 大核心控制模块」；顶栏 pill「低频底层配置 · 保存后实时联动 OA 前台」；`tenants` 页左右双栏，9 渠道 `<Switch>` 禁止全关（提示「每家企业至少保留 1 个启用渠道」），停费三档 🟢正常在线 / 🟡停费降级（剥离联系方式）/ 🔴下线（410）；`nodes` 页展示三大引擎协议（SearXNG AGPL-3.0、Crawl4AI Apache-2.0、MinerU AGPL-3.0）；`compliance` 页禁用词红色 closable `<Tag>`。（证据：`frontend/src/pages/AdminBackendView.tsx`）

**五条联动链路**：渠道开关 → 前台隐藏未开渠道；禁用词 → 内容合规闸门实时同步；子站状态 → 降级/下线；预算上限 → 采样闸门拦截 live；主题令牌 → 全站换肤。（证据：`AdminBackendView.tsx`、`OaHomePage.tsx`、`health.py`、`InlineCostConfirm.tsx`）

### 3.3 最终版 26cd876：6 大后台控制塔

| 图标 | 菜单完整名称 | key | 功能 |
|---|---|---|---|
| 🗂️ | 客户档案大厅 (N) | `hall` | 搜索、四态筛选、批量删除、编辑企业/预算/排他/专属端，一键生成 `?client_token=<id>` 专属链接 |
| 🏢 | 主体、别名与排他管理 | `entities` | `role: self/competitor`、正向别名、`negative_aliases`（防同名异业串味）、官方域名、冲突检测红绿提示 |
| 🧠 | AI 算法规则与违禁词 | `recipes` | 4 子 Tab：6 大平台检索偏好提示词 / 评分权重（**强制 5 项权重和 = 1.00，否则按钮禁用**）/ 正负推荐判定 / 体检扣分权重 + 在线违禁词 |
| 🌐 | 平台字典与行业模板库 | `platforms` | 全网监测平台矩阵（key/name/domain/category + cost_tag/ai_affinity/login_wall/default_enabled）+ 行业模板问题母库 |
| 🔌 | 模型通道与真付费开关 | `engines` | `channels[]`（provider/model_id/is_active/estimated_unit_cost_cny）、月预算默认 300、`allow_paid_ai` 总开关 |
| 🩺 | 系统自查与运行日志 | `selfcheck` | 表格「检查项 / 状态 / 取证结果 / 怎么修」，区分 required/optional，三态「就绪/注意/失败」 |

（证据：`frontend/src/pages/SystemAdminPage.tsx`、`frontend/src/components/Admin*.tsx`、`SelfCheckPanel.tsx`）

**核心机制 `atomic_write_yaml()`**：序列化 → 写同目录临时文件 → `fsync` → `os.replace` 原子替换 → `get_config_bundle.cache_clear()` 热刷新；所有更新先经 Pydantic 预校验（`SettingsConfig.model_validate` 等），错误码 `VALIDATION_ERROR`。（证据：`backend/app/services/system_config_service.py`）

**六条联动**：`PUT /system/ai-rules` → 权重/阈值/意向词/判定提示词 → 内容车间配方；`PUT /system/banned-words` → 违禁词实时命中；`PUT /system/platforms` → 体检按平台域名独立检索；`PUT /system/paid-ai` → 首页一键切换；`theme_tokens.yaml` → 全站换肤；后台「进入工作台 / 打开诊断书」直接切 `viewMode` 往返。（证据：`backend/app/api/v1/system_admin.py`、`ContentWorkshopPage.tsx`、`HomeOverviewPage.tsx`）

**`SelfCheckPanel` 的设计哲学**（注释原文）：「只展示后端取证结果，不在前端二次推断『应该没问题』……底层没启动、失败了，要在这里看得见，而不是靠报告里编话。」

---

## 四、文档体现的设计理念

| 版本 | 核心理念 |
|---|---|
| v1.1 | **三层形态职责分离**：售前体检报告（老板 3 屏破冰）/ OA 作战台（解决 95% 日常业务）/ 超管后台（低频高权限）；**工程黑话→业务人话映射表**（`曝光率 E`→「AI 露脸占比」、`DiD`→「扣除平台自然波动后的真实净增长」）；单一计算源（指标只在 `backend/app/metrics/` 无 IO 纯函数实现，`E ≥ M ≥ R` 强断言） |
| v1.2 | **绝对禁区**（老板看不懂 / UI 买椟还珠 / 前后台角色错位 / 套模板洗稿）；**卡片四段式闭环**：真实抓取事实（带出处）→ 对生意的具体影响 → AI 科学建议 → 一键处理按钮；**AI 先算、人做微调**；白帽合规铁律（原始回答 Append-only + SHA256、C 端数据只经手动插件采集、询盘入库前脱敏、工作区硬隔离） |
| 26cd876 | **五条产品铁律**（严禁假公式曲线/关键词堆砌/逼人干蠢活/只给建议不给成品/前后台职责混乱）；**双受众体验**（老板 3 秒知死穴、实施员 5 步傻瓜干活）；**AGENTS.md 工程宪法**（单文件 ≤ 500 行、零孤儿组件、Fail-Closed 零静默降级、21 表封顶、`workspace_id` 强隔离）；**PITFALLS.md 27 条踩坑防线**；**文档即设计契约**（PRD/AGENTS/PITFALLS/METRICS/EXECUTION_PLAN 固化为机械门禁） |

---

## 五、可直接复用的优点清单（按优先级）

### P0 — 强烈建议其它平台照抄

1. **可信度 UI 契约**：指标卡可下钻原始证据四视图；无数据显示 `N/A` 不画 `0%`；「允许这样写 / 不允许这样写」结论规范产品化。（v1.1）
2. **反造假三层兜底**：用户可点真实 URL 复核 + 原始问答抽屉；代码层 Append-only ORM 事件 + Fail-Closed 测试 + 合规闸门；数据透明标签常驻。（26cd876）
3. **前后台分治**：前台单职责页面流水线，后台只放低频高权限配置；顶栏视角切换器无缝串联；配置写入即生效。（v1.2 + 26cd876）
4. **单一令牌链路**：后端 YAML 唯一源 → `/health` → CSS 变量 + antd token，业务组件禁止硬编码色值/接口字符串，换肤改一处。（三版一脉相承）
5. **单一计算源**：所有指标公式只在后端无 IO 纯函数实现，前端只消费；硬断言 `E ≥ M ≥ R`，违反即熔断。（v1.1 + 26cd876）

### P1 — 强烈建议采用

6. **三种视角一套引擎**：员工 OA / 老板报告 / 超管后台，老板视角单列、微信 1 页破冰简报。（v1.2 → 26cd876）
7. **空状态即引导**：空图表不只是提示，还带一键跳后台配置的深链（`adminTab`）。（v1.1）
8. **成本与统计双闸门**：默认 mock 零费、live 显式勾选确认、执行前展示 MDE 与样本充分度；严谨统计收进折叠抽屉。（v1.2）
9. **纯函数看板自动派活**：根据实时业务状态生成「本周待办工单 + 贝叶斯渠道权重」，看板从静态报表升级为作战桌。（v1.2）
10. **原子配置写入 + Pydantic 预校验 + 缓存热刷新**：改配置不丢数据、不重启。（26cd876）

### P2 — 按需选用

11. **二期规划徽标**（`phase2: true` → `.nav-p2`）表达路线图。（v1.1）
12. **微信手机预览框**（396px 边框 + 刘海 + 红渐变头图）用于老板简报。（v1.2）
13. **手写 SVG 线性图标**替代 Emoji，视觉更统一。（26cd876）
14. **客户专属端 `client_token`**：单企业隔离 + 后台按钮不渲染 + `clientVisible` 控制敏感页隐藏。（26cd876）
15. **系统自查页「检查项 / 状态 / 取证结果 / 怎么修」**：失败要在页面看得见，不靠报告编话。（26cd876）

---

## 六、组合建议（给新版本的最优借鉴方案）

- **要「可信度、可审计」** → 抄 v1.1 的证据下钻四视图 + N/A 空状态 + 结论规范。
- **要「客户演示、老板秒懂」** → 抄 v1.2 的三视角切换 + 老板 3 屏沙盘 + 微信 1 页简报。
- **要「工程交付、长期维护」** → 抄 26cd876 的 12 单职责页 + 反造假四重 hardening + 配置原子热更新。

**理想新版本 = v1.1 的可信度 UI + v1.2 的三视角叙事 + 26cd876 的反造假工程底座。**

> 注：最终版静态统计为 39 个测试文件、131 个测试函数；此前口头提到的「41 个测试」未找到源码字面出处，请以本节数字为准。

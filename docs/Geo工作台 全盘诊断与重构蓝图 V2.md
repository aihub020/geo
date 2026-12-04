# GEO 工作台 · 全盘诊断与重构蓝图（v2.1 接地气小工单版）

> 编制日期：2026-11-29  
> 适用范围：`E:\GEO` 工业 B2B GEO 工作台（React + FastAPI + SQLite + Chrome 插件）  
> 文档定位：**本项目唯一权威诊断与重构总纲**（旧版 `GEO工作台_诊断与改造方案_v1.md` 可直接删除，避免文档打架）。

---

## 一、全盘诊断结论：底座很强，但结构失控、一半核心能力在沉睡

对全部源码（后端 142 个 REST 接口、21 张库表、现役前端全部页面与组件、Chrome 插件与启动脚本）逐文件审查后，核心结论如下：

### 1. 五大深层隐患

| 序号 | 深层隐患 | 代码实锤证据 | 造成的实际后果 |
| :--- | :--- | :--- | :--- |
| **1** | **巨石文件病 + 平行造轮子** | 全库超过 600 行的文件达 22 个：`full_diagnosis_service.py`（1884 行）与 `deep_audit_service.py`（938 行）双套诊断引擎并存；前端被硬塞进 `WorkbenchPagesA.tsx`（1405 行）和 `WorkbenchPagesB.tsx`（1719 行）。 | AI 改一个小功能要吞上千行上下文，极易注意力丢失，顺手写错字段名、删丢旧组件。 |
| **2** | **致命字段错位与前端造假** | 效果对比页读 `tl.points` 和 `diffData.items`，但后端 `/metrics/timeline` 返回 `run_points`、`/metrics/diff` 返回 `question_comparisons`（且原话为对象）；首页健康分是前端私自拿 `coveredCount/totalProbed*100+20` 瞎算的，待办勾选存在内存里刷新即丢。 | 哪怕跑 10 轮复测，效果对比页照样永远空白或报错；首页指标与后端口径脱节。 |
| **3** | **核心引擎隐形天花板** | `entity_judge.py` 和 `hallucination_judge.py` 为 100% 纯正则规则（零大模型语义复核）；`probe_client.py` 仅实现阿里云百炼单一通道，且 C 端真机校准看板被前端甩成孤儿。 | 纯正则易把负面评价误判为“已推荐”；API 联网结果与手机豆包/元宝/DeepSeek 真机结果存在认知落差。 |
| **4** | **跨行业通用性被暗中污染** | `硅藻土 / 森大 / 助滤剂 / diatomite` 硬编码散落在 14 个后端核心 Python 文件中。 | 接入第二个行业时，兜底逻辑极易串台或漏提关键信息。 |
| **5** | **商业化安全与阻塞瓶颈** | 后端 142 个接口全部零鉴权、零租户校验，所谓“客户门户”仅前端隐藏菜单；140/142 接口为同步阻塞函数；`dev_start.ps1` 未启动异步队列，且后端 0 定时任务。 | 上云对外开放时存在跨客户数据泄露红线；全网深爬/批测易卡死超时；自动化复测落不了地。 |

### 2. 被严重低估的三张王牌（必须唤醒，绝不丢弃）

1. **超前协议编译引擎（`directory_compiler.py`）**：已支持一键生成 `llms.txt`、`schema.jsonld`、`catalog.json`、`nlweb_mcp.json`、`profile.md`、`robots.txt`、`sitemap.xml` 全套 8 件面向下一代 AI Agent 的机器可读资产。
2. **C 端真机校准引擎（`calibration_service.py` + 浏览器插件）**：后端已建好“API 批测 vs 豆包/元宝/DeepSeek/千问真机原话截图一致性校准”完整链路，仅前端未接线。
3. **信源引用命中与衰减预警引擎（`action_service.py` + `metrics_service.py`）**：已实现“发布台账 URL 自动比对 AI 引用命中”以及“曾被稳定引用、连续 2 轮失踪即触发漂移预警”。

---

## 二、先做减法再做加法：砍掉花架子，唤醒沉睡底座

### 1. 减法清单（立即砍掉或冻结）

| 处理对象 | 处置方式 | 原因 |
| :--- | :--- | :--- |
| **“3 屏刺痛诊断书”与“微信破冰简报”** | **彻底替换** | 形式主义、空洞吓唬，企业主一眼看穿没真货；替换为第三章《接地气版一键抢单诊断报告》。 |
| **笨重的“全量询盘导入 / 销售脱敏 / OA 打卡”** | **冻结（不删库表，前台隐藏）** | 偏离 GEO 核心闭环；Sprint 3 改为极简“3 秒登记 AI 来源线索”。 |
| **管理后台“手动粘贴 AI 蜘蛛日志”** | **降级隐藏（不推前台）** | 人工天天粘贴不现实，保留接口但不推前台。 |
| **平行冗余诊断引擎与死代码** | **合并并物理清理** | 合并 `deep_audit_service.py` 与 `full_diagnosis_service.py` 重复逻辑；物理删除确认废弃的 `KpiCard`、`PrototypeBlocks` 及无用旧服务文件。 |

### 2. 底层沉睡资产唤醒总表（全部接通，一个不落）

| 业务模块 | 后端已造好但沉睡的接口/能力 | 孤儿前端组件/服务 | 打通后的真实页面变化 |
| :--- | :--- | :--- | :--- |
| **工作台首页** | `GET /workspaces/{id}/oa-home` | `EChartBox.tsx` | 废除前端假健康分公式，直连后端正式指标；待办状态持久化存库；首页呈现真实图表。 |
| **高意图词库** | `POST /questions/mine`、`POST /questions/classify-quadrants`、`GET /questions/{id}/fanout`、`GET /questions/intent-funnel` | `questionApi.ts` | 支持一键挖词、四象限自动分层、查看 AI 追问裂变（Fan-Out）与商业意图漏斗。 |
| **行业雷达与蓝海** | `POST /signals/fetch`、`POST /signals/topics/analyze`、`POST /blue-ocean/analyze`、`GET/PATCH /opportunities`、`POST /opportunities/{id}/promote-questions` | `signalApi.ts` | 干掉写死的静态提示；可一键拉取真实行业信号、分析蓝海机会并一键转为正式采购词。 |
| **全网阵地体检** | `POST /audits/whitebox-geo`、`POST /audits/export-checklist` | `auditApi.ts` | 支持一键跑白盒 GEO 可读性评分并导出可交接给建站人员的整改清单。 |
| **AI 监测、排雷与校准** | `GET /calibration/runs`、`GET /calibration/runs/{id}/board`、`POST /assets/generate-counter-attack` | `EvidenceDetailView.tsx`、`SourceBadge.tsx`、`InlineCostConfirm.tsx`、`calibrationApi.ts` | 每条监测结果可下钻查看 AI 原话/引用/真实性三色徽章；每条幻觉排雷直接加“一键生成急救纠偏稿”；恢复“API vs 手机 C 端真机校准看板”。 |
| **内容车间与质检** | `POST /assets/{id}/compliance-check`、`PATCH /workspaces/{id}/assets/{id}/status` | `assetApi.ts` | 生成稿件自动过合规与质检网关，展示拦截原因与修改建议，支持草稿状态流转。 |
| **基建整改与发布台账** | `PATCH /action-logs/{id}`、`POST /action-logs/sync-citations`、`POST /directory/compile` | `actionApi.ts` | 突出展示 8 件套超前协议编译（`llms.txt`/`schema.jsonld`/`catalog.json`/`nlweb_mcp.json`）；台账支持在线回填/修改上线 URL，并可一键核验哪些已发链接已被 AI 引用。 |
| **效果对比与项目报告** | `GET /metrics/diff`（`question_comparisons`）、`GET /metrics/timeline`（`run_points` + `citation_decay_alerts`）、`POST /reports/monthly-assessment` | `RetestComparisonPanel.tsx`、`reportApi.ts` | 修复字段错位，展示真实多轮折线图、逐题 AI 原话左右高亮对比、连续 2 轮引用失踪衰减预警；报告页支持一键生成月度考核战报与新版一键诊断报告。 |

---

## 三、新版一键诊断报告（接地气实战版：看谁先被客户找到）

中小企业大多产品差不多、大家都能做，不搞虚头巴脑的“核心壁垒”和形式主义的“3 屏刺痛假分数”。一键诊断只解决一个最实在的问题：**客户现在问 AI 的时候，AI 先推了谁、凭什么推它、我们怎么抢到客户前面去。**

### 1. 极简输入（30 秒能填完的大白话）
1. **公司名称 + 官网地址**（没有官网可留空）；
2. **主推产品 / 常卖型号**（尤其把官网没写、AI 查不到的新品或主推货填进去）；
3. **主要卖给哪些地区 / 哪些行业客户**（如：华东食品厂、全国化工客户、本地工程商）；
4. **客户平时最爱问的 2~3 个问题，或明确不接的单**（选填，例如不接零散小单）。

### 2. 四块实战真相输出（不打假分，全带 AI 原话与可点击链接）
1. **买家现在问 AI，AI 到底推了谁？**
   - 拿客户真实会问的找厂家/选型问题去测主流 AI，直接摆出 AI 原话：有没有提到你？把单子推给了哪几家同行？如果 AI 把你的业务/产品说错了，顺手标出是哪条旧网页误导了 AI。
2. **同行凭什么被 AI 先找到？**
   - 直接把排前面的同行被 AI 引用的那几篇具体网页扒出来（附可点击链接）：人家是在知乎、1688、行业站还是官网发了什么内容、写了什么表格/案例才被 AI 选中？
3. **哪些没人抢的好词你能立刻占住？**
   - 结合你的主推产品和目标客户，筛出 5~10 个“客户真在问、但现在 AI 回答很模糊或同行没怎么发内容”的细分采购词（蓝海机会）。
4. **这周先干哪 3 件事就能让 AI 先找到你？**
   - 不说空话，直接列出最省力、见效最快的 3 个动作（例如：先改哪条旧信息、先发哪 2 个平台的什么内容、先抢哪 3 个词）。**成交后一键转入正式工作台，报告里的产品、同行、蓝海词直接继承，零重复录入。**

---

## 四、拆小执行：Sprint 1 四张独立小工单 + Sprint 2/3 路线图

**核心防翻车铁律：严禁一次性把几十个文件的大包袱丢给 AI！** Sprint 1 拆为 4 张独立小工单，每张只干 1 件窄边界的事，改完立刻跑门禁验证，通过一张再发下一张：

- **工单 1A（修致命 Bug + 首页与效果对比见真章）**：只修效果对比页 `run_points` / `question_comparisons` 字段错位 + 接入 `EChartBox` 和 `RetestComparisonPanel`（亮出衰减预警）+ 首页废除假健康分直连 `/oa-home` 且待办持久化。
- **工单 1B（拆巨石文件 + 清硅藻土硬编码 + 删死代码）**：只把 `WorkbenchPagesA/B.tsx` 拆为一页一文件（单文件 ≤ 500 行），清理后端 14 个文件中的硅藻土/森大硬编码，合并重复诊断逻辑，物理删除废弃孤儿组件。
- **工单 1C（唤醒全部沉睡后端接口）**：只把词库（挖词/四象限/Fan-Out/漏斗）、雷达（拉取信号/蓝海分析/转词）、体检（白盒评分/整改清单）、AI 监测（原话下钻/三色徽章/幻觉一键急救稿/C 端真机校准板）、内容与台账（合规校验/8 件套协议展示/在线回填 URL/一键核验 AI 引用命中）全部接通。
- **工单 1D（上线接地气版一键诊断报告 + 月度战报）**：废除旧 3 屏刺痛与微信简报，上线第三章《接地气版一键诊断报告》并接通 `/reports/monthly-assessment` 月度战报。

### 后续演进（Sprint 1 全部点验通过并打 Git 标签后再依次执行）
- **Sprint 2（引擎升维与最后一公里）**：双判官机制（规则初筛 70% + Flash 语义复核 30%）+ 4 维质检（补去 AI 味黑名单与事实卡数字核对）+ 内容 6 态流水线（客户确认留痕 + 改事实联动提醒更新旧帖）+ Chrome 插件新增 L2 免密一键填编辑器（知乎/公众号/1688）。
- **Sprint 3（商业化安全与本机自动化）**：后端 JWT + `workspace_id` 租户隔离（真正劈开顾问多客户总控台 vs 客户轻门户）+ 长任务异步进度条 + Windows 本机开机自动补跑与定时复测/链接存活巡检 + 3 秒登记 AI 来源线索归因。

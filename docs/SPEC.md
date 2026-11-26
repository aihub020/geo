# 工业 B2B · GEO 与蓝海获客智能工作台 完整开发规格书（v3.5 · 汇总提炼归档版）

> **项目定位**：面向国内**各行业工业制造 / B2B 企业**的「网络营销整体规划 + 内部获客流程优化 + 蓝海市场挖掘 + AI 搜索可见度（GEO）+ 获客增单」服务交付工作台。使用者是**营销服务商（本人）**，客户是工业企业；工作台是交付引擎，不是卖给客户自己操作的 SaaS（渠道白标放到最后阶段）。  
> **首个内测行业与标杆企业**：**硅藻土（`diatomite`）**，默认检测我方标杆企业定为 **「森大硅藻土」**（关联主体含 `东莞市森大硅藻土材料有限公司`、`临江市森大硅藻土科技有限公司`），打磨全链路后再以行业包扩展至其他工业行业。  
> **核心原则**：**交付物倒推功能**（不能变成交付物的功能不做）、**数据 100% 真实可溯源可复现**、**测得准再谈改得好**、**白帽合规**、**架构抗 AI 演进且开发分期克制（拒绝过度设计）**、**产品打磨优先**。  
> **版本演进与汇总说明（v3.5 相对早期方案与 v3.4 的整合）**：
> - **保留并强化 v3.4 核心基石**：①「蓝海情报 + GEO」双引擎并行，蓝海情报可独立收费 ②「API 代理通道 + C 端手动校准」双通道采集与漂移感知 ③重复采样、Bootstrap/Wilson 区间、MDE 提示与对照组 DiD ④「自有综合档案平台（L1）+ 高权重第三方平台（L2）+ 客户官网（L3）」三层载体，核心权重沉淀在本人掌控域名 ⑤补齐内部获客流程诊断、21 张表字段/状态机/API 契约、YAML 配置模板、插件契约与阶段 0–1 任务卡 ⑥彻底摒弃旧版「0 元起步」「10 分钟出报告」「独立建客户子站」「死磕反爬爬虫」「把搜索 API 当元宝回答」等不可兑现或高风险假设。
> - **融合提炼旧版实战精华**：①补全**商机四象限矩阵**（蓝海 / 同行偷家 / 红海 / 放弃）的明确业务定义与行动策略 ②在复测趋势图中明确**执行动作时间轴标线叠加**，将「执行动作」与「效果对比」在视觉与数据上焊死 ③明确 L1 档案库输出的 `catalog.json` + Markdown 切片为下一代 **AI Agent 自主采购（Agentic Commerce）** 零成本预留 ④将**竞品 AI 声量异动监测**与**全配置联系钩子（`contact_hook`）动态注入/停费剥离**细化落地 ⑤在路线图中补齐**阶段业务价值（老板视角）**，确保每一步开发都能直接转化为谈单与交付弹药。

> [!NOTE]
> 标注【待实测】的条目来自公开资料，厂商能力/价格变化快，**必须在阶段 0 用真实账号验证**后再编码，AI 开发不得直接当事实写死。

---

## 零、文档使用说明

- 本文档（`docs/SPEC.md`）是开发的**唯一权威技术规格**（业务需求与抗演进设计配套见 `docs/PRD.md`）。AI 编码时未定义的口径不得自行发明，须登记到 `docs/OPEN_QUESTIONS.md` 由本人裁决。
- 代码变更必须同步修正本文档对应章节与 `docs/METRICS.md`（错误的文档比没有文档更可怕）。
- 阅读顺序：一（定位、闭环与抗演进）→ 二（已定裁决）→ 三（核心业务设计）→ 四（21 表与状态机）→ 五（技术栈、配置模板、API 与子系统）→ 六（前端、路线图与任务卡）→ 七至十一（商业、合规、风险、验收与 AI 规范）。

---

## 一、项目定位、商业闭环与抗演进架构

### 1.1 本人定位
帮工业企业**规划整体网络营销、优化企业内部获客流程、挖掘蓝海市场并获客、增加订单**。工作台负责把这些服务做成**可量化、可复现、可对比的交付物**，让服务能标准化、能批量做、能证明效果。

### 1.2 双引擎 · 六步强关联闭环（抓取 → 汇总 → 分析 → 生产 → 执行 → 对比）

```mermaid
flowchart LR
    A["1 蓝海情报与商情雷达<br/>政策/专利/论文/公告/新闻/询盘<br/>搜索联想词 + 竞品AI声量异动<br/>主题聚类+趋势加速度 → 蓝海机会卡"] --> B["2 问题挖掘与四象限分级<br/>询盘 > 销售问卷 > 搜索下拉<br/>> 问答平台 > AI追问 > 招标要求<br/>→ 四象限标签 + 冻结题库(实验/对照/探索)"]
    B --> C["3 摸底实测与全网体检排雷<br/>API代理通道批量重复采样 + C端校准<br/>官网/B2B/百科/自媒体/流程体检<br/>AI幻觉/负面排雷 + 行业信源作战图"]
    C --> D["4 事实底座与资产编译<br/>画册/手册解析→事实卡→核验/签收<br/>→合规闸门→L1档案页(含catalog.json)<br/>/ L2站外稿件 / L3官网改造包"]
    D --> E["5 执行台账与落地追踪<br/>登记真实发布URL/日期/关联题<br/>索引提交/平台资料更新<br/>自动追踪URL是否被AI引用命中"]
    E --> F["6 周期复测与因果对比<br/>冻结题库同通道复测<br/>动作时间轴叠加 + 引用命中/原文并排<br/>对照组DiD + 区间 + 询盘来源"]
    F -.->|沉淀新信号/新蓝海/新问题| A
```

- **蓝海引擎**回答「往哪里投、做什么产品/应用/地域、竞品在偷哪块蛋糕」（老板最关心，可单独收费）。
- **GEO 引擎**回答「这些方向上 AI 怎么回答、有没有张冠李戴或负面误导、我们能不能抢占、做了之后有没有铁证效果」。
- 两个引擎共享同一个**问题/机会中枢**（`questions` $\leftrightarrow$ `opportunity_cards`），彻底避免旧版「模块之间数据对不上」。

### 1.3 产品线（每条产品线 = 一类交付物）

| 产品线 | 交付物 | 角色 | 系统模块 |
|---|---|---|---|
| ① AI 可见度 + 蓝海体检报告 | 快速版（自动，成本 $\le 10$ 元/份）/ 深度版（$\le 50$ 元/份） | 获客入口 | 问题挖掘、实测、体检、幻觉排雷、蓝海速览、报告 |
| ② GEO 托管（月/季） | 任务清单 + 内容资产 + 执行台账 + 月度考核报告 | 主营收入 | 全部 |
| ③ 蓝海情报（独立收费） | 《蓝海机会卡》+ 行业机会月报/季报（可按行业卖给多家非竞争企业） | 第二收入线 + 获客 | 蓝海引擎 |
| ④ 增值单项 | 建站（Agent-ready 模板）、百科、B2B 平台代运营、《网络营销整体规划书》、《获客流程优化建议与 SOP》 | 客单价提升 | 体检、流程诊断、资产生成 |
| ⑤ 排他套餐 | 同细分品类/地域只服务一家 | 溢价 | 工作区冲突检测 |
| ⑥（最后阶段）渠道白标 | 给建站公司/代理商使用 | 规模化 | 多租户、白标 |

### 1.4 与市场同类的差异

| 对标 | 他们的做法 | 我们的差异 |
|---|---|---|
| Profound / Peec / Otterly（海外 GEO 监测） | 只测不改；Prompt 热度靠海外付费面板数据 | 测 + 改 + 证据链；以客户询盘为「真实问题面板」；覆盖国内模型 |
| Evertune | 每题 100 次采样，误差 $\pm 2\%$，成本极高 | 少题多次 + 区间 + 位置加权，**明示误差**，成本可控 |
| Scrunch AXP | CDN 边缘给 AI 爬虫返回专用页 | 借鉴其「AI 专用版内容」思想，落到自有 L1 档案平台与 Agent-ready 建站模板 |
| 国内 GEO 服务商（1–5 万/年入门，按词 3980 元/季） | 发稿量、截图交付、包上首页、部分黑帽投毒 | 白帽、可复现原始存证、对照组效果、事实核验与幻觉排雷，**以「可验证」对抗行业信任危机** |
| 传统 SEO 公司 | 关键词排名 | 网络营销整体规划 + 内部流程优化 + 蓝海情报 + AI 可见度一体化 |

### 1.5 抗 AI 演进与高拓展性架构（架构超前预留，开发极度克制）

1. **三层插件化扩展架构（零主业务改动）**：
   - `AIProvider`（AI 采集通道插件）：基于 **LiteLLM** 薄封装，只写各通道「联网/引用」差异部分；明天冒出新大模型或新搜索形态，只需新增一个配置 + 小适配器，主业务零改动。
   - `SignalProvider`（商情与蓝海信号插件）：V1 接「政策/论文/公告/新闻（RSSHub + changedetection.io + OpenAlex）+ 公开搜索联想词 + 竞品 AI 声量异动 + 内部询盘」；V2 可随时热插拔「行业垂直站 RSS / 招投标公开摘要 / 海关进出口」，数据统一落入 `market_signals`。
   - `AssetGenerator`（交付物编译插件）：底层围绕**结构化已核验事实卡（Fact Cards）**，今天一键渲染为诊断书、L1 档案页（JSON-LD / `llms.txt` / `catalog.json` / `profile.md`）、官网改造包、站外稿件、营销规划书与流程 SOP；未来 AI 生态演进时只需新增输出插件，**底层事实底座零废弃**。
2. **面向 AI Agent 自主采购（Agentic Commerce）与 MCP 的超前预留**：
   - 编译 L1 档案页时几乎零额外成本同步生成 `catalog.json`（标准产品规格/参数/认证机器可读目录）与纯 Markdown 切片页（`profile.md`），并预留 AI 爬虫来访统计位，提前适配下一代 AI Agent 自主比价与采购趋势；V2 可无缝新增 MCP (Model Context Protocol) 协议输出插件。
3. **行业包机制**：种子词、单位表、实体锚点（如硅藻土=CAS 61790-53-2/牌号/渗透率/白度；机械=型号/标准号；电子=料号）、平台清单、问题模板全部放 `config/industry_packs/`，新增行业零代码改动。
4. **双通道采集 + 漂移感知**：API 代理通道做趋势，C 端校准通道还原真实所见；通道指纹 + 健康监控 + 一致性系数确保 AI 平台规则一变立刻报警，绝不产生静默脏数据。
5. **统计与因果设计**：重复采样、位置加权、问题级 Bootstrap 区间、Wilson 辅区间、MDE 提示、自动对照组 DiD。
6. **AI 幻觉与负面排雷（工业 B2B 致命痛点）**：工业企业最怕 AI 把产能/资质说错，或把同名黑厂的负面安到自己头上。系统直接拿已核验事实卡与 AI 原始回答比对，揪出**事实冲突**与**负面风险**，并直接定位「是哪条引用 URL 误导了 AI」。
7. **执行台账 + 引用命中 + 动作时间轴**：记录每一次上线动作的真实 URL 与日期，复测时自动检查发布 URL 是否出现在 AI 引用列表里，并在趋势图上叠加**执行动作时间轴标线**，效果验证铁证如山。
8. **三层载体与多租户预留**：核心权重沉淀在本人掌控的「工业企业 AI 档案库」，客户停费可降级/下线；全库表首日自带 `workspace_id`，前期本机 SQLite 运行，后期一键切 PostgreSQL + 开启 `users` 登录鉴权即可云端协作或白标扩展。

---

## 二、已定裁决

| # | 议题 | 裁决 |
|---|---|---|
| 1 | 开发目录 | 全新独立目录从零干净构建，不碰旧代码；旧版仅提取核心数学算法思路（有效样本、三率防倒挂、Wilson 区间）做对拍参考 |
| 2 | 客户范围 | 各行业工业企业；架构以「行业包」扩展；**首个内测行业包确定为「硅藻土（`diatomite`）」** |
| 3 | 本人身份 | 营销服务商；工作台自用交付，V1 不做客户自助操作 |
| 4 | 蓝海定义 | A 市场蓝海（找方向）+ B AI 可见度蓝海（能否抢占）；长尾细分并入 B；以「能力邻近」为主，另出行业级开放探索报告 |
| 5 | 采集 | API 代理通道为主 + C 端半自动校准（本人在浏览器提问，插件一键抓取当前页回答与引用，支持手动粘贴+截图 0 成本兜底）；**禁止自动化登录/爬取 AI 网页** |
| 6 | C 端抽查量 | 每轮 10 题（实验组 5 + 对照组 5）$\times$ 2 个 App，约 20 分钟 |
| 7 | 真实提问来源 | 客户询盘/销售问答为第一优先（签约写入流程，系统自动脱敏）；缺失时退化为公开挖掘 |
| 8 | 合同考核 | **AI 可见度**（按附录 A 口径、区间与对照组表述，见 7.5 合同条款） |
| 9 | 载体 | 不建行业站、不建客户独立子域名；采用三层载体（3.6），核心为本人掌控的跨行业「工业企业 AI 档案库」 |
| 10 | 发布 | 客户自有账号代运营 + 本人行业内容号（中立科普、带标识）；系统管理发布队列，人工点击发布 |
| 11 | 排他 | 高价套餐可选，普通套餐不排他；系统自动检测新老客户竞品关系并告警 |
| 12 | 预算 | 按客户分摊；无客户时最低成本；预算闸门强制 |
| 13 | 体检报告 | 快速版 $\le 10$ 元/份（全自动 30 分钟内 + 人工审 10 分钟）；深度版 $\le 50$ 元/份 |
| 14 | 蓝海情报 | 独立收费产品线 |
| 15 | 部署 | V1 本机 Windows + Docker Desktop；首个付费客户后迁国内云服务器（约 100 元/月）；客户经报告链接/PDF 查看 |
| 16 | 开发方式 | 本人不读代码 → 「任务卡 + 验收剧本 + 自动回归」，不过验收不合并 |
| 17 | 节奏 | **产品打磨优先**；开发期用 2–3 家硅藻土合作企业做**免费内测**获取真实数据（用真实数据打磨产品） |
| 18 | 渠道白标 | 放到最后阶段（V3），届时再调研同行行情 |
| 19 | 有效样本 6 条件 | 先采用附录 B 建议版，待找回旧版原始定义后对齐 |

---

## 三、核心业务设计

### 3.1 采集通道模型

| 类别 `channel.kind` | 用途 | 计入可见度指标 | V1 候选 |
|---|---|---|---|
| `api_proxy` API 代理通道 | 大批量、稳定的趋势测量 | ✅（报表标注「代理」） | 阿里云百炼（千问联网原生接口，`enable_search`+`enable_source`，T-01 已实测 100% 返回 `search_results` 引用，均价约 ¥0.0084/次）、DeepSeek、火山方舟（豆包联网）【待配 Key 后实测】 |
| `consumer_manual` C 端校准通道 | 还原用户真实所见、计算一致性系数 | ✅（样本少、权重最高） | 浏览器插件抓取本人在豆包/DeepSeek/元宝/千问网页中的当前回答与引用；内置**手动粘贴文本 + 上传截图**作为 0 成本兜底 |
| `search_probe` 信源探测通道 | 看搜索层返回哪些网页 | ❌（只用于信源作战图） | 博查 / 秘塔 / 腾讯云联网搜索等搜索 API【待实测】 |

- **为什么**：行业研究显示同一模型 API 与 C 端回答的品牌/信源重合度可能只有 20–30%；腾讯云 WSA 这类是搜索 API，返回的是网页而不是元宝的回答，不能当「元宝可见度」。
- **通道指纹**：`fingerprint = hash(provider, model_id, 返回的模型版本, 是否联网, 搜索参数, 系统提示版本, temperature)`。实验期内指纹变化 → 对比自动标记「基线失效」并告警，避免把「模型升级」误判成「优化见效」。
- **通道健康监控**：每次批次记录成功率、联网触发率、平均引用数；任一指标相对上次骤降超过阈值 → 批次标记 `suspected_outage`（疑似通道故障），不进入报表（防海外 GEO 工具常见的「静默故障导致看板一夜归零」）。
- **可复现包**：每条回答保存完整原始响应 JSON、请求参数、时间戳、SHA256，不可篡改。

### 3.2 问题挖掘引擎与商机四象限矩阵

**来源优先级**（越靠前越接近真实采购语言）：
1. 客户询盘（邮件、微信/旺旺聊天导出、表单）→ 自动脱敏（手机号、邮箱、人名、公司名替换）→ 抽取问题句；
2. 销售/技术人员问卷「客户最常问的 20 个问题」；
3. 搜索下拉词、「相关搜索」（非官方接口，失败降级不报错，只作线索）；
4. 知乎/百度知道等问答平台问题标题（经 RSSHub 或合规接口，不用非商业许可的爬虫）；
5. AI 平台的推荐追问（C 端校准时顺带抓取）；
6. 招投标文件中的技术要求条款（付费插件）；
7. 竞品官网 FAQ、B2B 平台商品问答。

**处理流水线**：抽取 → 向量去重聚类（同义问法归为一个问题簇）→ LLM 按「品类 $\times$ 意图 $\times$ 角色（采购/技术/老板）$\times$ 地域 $\times$ 工况」裂变补全 → 自动标注 `is_branded`（问题是否含品牌名）→ 人工勾选入库。

**商机四象限矩阵（`questions.quadrant`）**：
结合基线实测后的可见度与商情需求强度（阈值由 `config/settings.yaml` 中 `quadrant.thresholds` 控制），将非品牌商机题自动归入四个象限，直接指导优化优先级：

| 象限标签 | 判定特征 | 业务含义与作战策略 |
|---|---|---|
| **蓝海区 (`blue_ocean`)** | 高需求 / 低竞品集中度（AI 回答泛泛或无头部垄断） | **最高优先级抢占**：快速通过 L1 档案页与高密度事实语料建立首个权威信源 |
| **同行偷家区 (`competitor_steal`)** | 高需求 / 我方低可见度但竞品高频被推荐 | **重点反攻区**：剖析竞品被引用的信源 URL，针对性在同类型 L2 平台与 L1 补齐对比事实 |
| **红海区 (`red_ocean`)** | 高需求 / 大量头部厂商与权威媒体已占满引用位 | **防御与长尾切入**：不硬刚宽泛大词，拆解具体工况/认证/地域长尾题切入 |
| **放弃区 (`drop`)** | 低需求 / 无明显商业转化意图或超出企业能力边界 | **暂缓投入**：移出核心考核题库，节省采样与内容成本 |

**题库冻结**：每题标 `group` $\in \{\text{treatment}, \text{control}, \text{explore}\}$；对照组 $\ge$ 实验组的 $30\%$ 且意图分布相近；核心考核只用**非品牌问题**。

### 3.3 蓝海情报与商情雷达引擎

**A 层 · 市场蓝海与商情异动（找方向）**

| 信号源 | 获取方式 | 许可/成本 | 启用期 |
|---|---|---|---|
| 政策文件（国务院、工信部、发改委、地方产业政策、首批次目录等） | changedetection.io 监控页面变化 + RSSHub | 免费 | V1 |
| 论文 | OpenAlex API（CC0 数据） | 免费 | V1 |
| 专利 | 公开专利检索/数据集【待核验商用条款】 | 免费/低价 | V1 |
| 上市公司公告、年报（下游扩产、新项目） | 巨潮资讯等公开公告 | 免费 | V1 |
| 行业新闻、展会信息、公开搜索联想词 | RSSHub + 公开 Suggest 接口（失败降级） | 免费 | V1 |
| **竞品 AI 声量异动** | 基于跨批次 `answer_mentions` 监控竞品在探索/监控题中的提及率突增 | 内部数据 | V1 基础 / V2 预警推送 |
| 客户询盘中的新应用/新地域 | 内部数据（脱敏） | 免费（最有价值） | V1 |
| 招投标、海关进出口、行业垂直站深度订阅 | 付费 API / 垂直 RSS 插件，客户付费后开启 | 付费 | V2 |

处理：KeyBERT 抽关键词 → BERTopic 主题聚类（含动态主题）→ 每个主题按周统计文档数，计算**趋势加速度**（近 8 周斜率 vs 前 8 周，最小样本量阈值进配置）→ 与客户**能力画像**（来自已核验事实卡：产品、工艺、认证、产能）计算**能力匹配度**。

**B 层 · AI 可见度蓝海（能否抢占）**：对机会对应的问题簇做实测，计算：AI 回答中供应商集中度（HHI）、头部推荐方的引用信源强度、AI 回答是否泛泛/拒答、我方与竞品当前可见度。

**机会评分**（权重全部进配置）：
$$S = w_1 D + w_2 G + w_3(1 - C) + w_4 V_{\text{gap}} + w_5 M$$
$D$ 为需求强度、$G$ 为趋势加速度、$C$ 为竞争强度、$V_{\text{gap}}$ 为 AI 可见度空白、$M$ 为能力匹配度，均归一到 $[0, 1]$。另给**置信度**：至少 2 类独立证据才可标「可信」，否则标「假设」。

**《蓝海机会卡》字段**：方向名称、一句话机会描述、需求证据（每条必带真实来源 URL 与抓取时间）、趋势曲线、竞争强度、AI 可见度空白、能力匹配度与缺口、时间窗口判断、建议动作（产品/内容/渠道/GEO 题目）、置信度、关联问题簇。

> [!IMPORTANT]
> 蓝海机会卡是**证据包 + 研判建议**，不是预言。报告措辞统一为「信号显示」「建议验证」，避免承诺性表述带来的商业纠纷。

**行业机会月报/季报**（独立收费产品）：按行业包汇总公开信号与开放探索结果（V2 可叠加「竞品声量突增预警」与「新兴工况商机周报」），不含任何客户私有数据，可卖给同行业多家非竞争企业。

### 3.4 统计与效果证据

- **重复采样**：每题每通道重复 $k$ 次（默认 5，配置项）。
- **发起前显示 MDE**：根据当前基线率与样本量计算本次能检测到的最小变化，例如 $n \approx 60$ 只能检测 $10\% \to 30\%$，$10\% \to 20\%$ 需要 $n \approx 200$。样本不足时明确提示「本轮结果只能看大趋势」。
- **区间**：主区间用**以问题为单位的 Bootstrap 95% 区间**（同题重复回答不独立）；辅区间用 Wilson 95% 置信区间（直接调用 `statsmodels`，旧版代码只做对拍参考）。
- **位置加权可见度**：参考 Evertune，第 1 位权重 $1.0$，此后每位乘衰减系数（默认 $0.9$，配置项）。
- **执行动作时间轴叠加（Action Timeline Overlay）**：在多轮复测的趋势对比图（ECharts）上，自动将 `action_logs` 中的关键上线动作（如「L1 档案页上线」「知乎选型稿件发布」「百科参数纠错完成」）以垂直标线叠加到时间轴上，直观展示「动作落地 → 指标爬坡」的时序关联。
- **效果证据分级**（报告按此顺序呈现）：
  1. **直接证据**：我方发布 URL 被 AI 引用（引用命中）+ 动作时间轴标线；
  2. **原文证据**：同一问题前后回答并排、高亮差异；
  3. **统计证据**：对照组双重差分 $\Delta = (T_{\text{后}} - T_{\text{前}}) - (C_{\text{后}} - C_{\text{前}})$ 及 95% 区间（按同题前后配对差值 $d_i = y_{i,\text{后}} - y_{i,\text{前}}$ 分别在实验组与对照组内独立 Bootstrap 重采样）；
  4. **业务证据**：询盘来源中「AI 渠道」占比变化（客户愿意配合时）。

### 3.5 判定类模块（根治识别不准、指标倒挂与 AI 幻觉）

- **实体识别**：别名/简称/英文名/旧名/型号 → `rapidfuzz` 模糊匹配 + `jieba` 词边界 → **负向别名**（同名他厂/黑厂的地名、法人、地址上下文）排除 → 歧义交给 LLM 结构化判定（Instructor）。**上线门槛**：人工标注 $\ge 50$ 条回答的金标集，$F_1 \ge 0.90$。
- **AI 幻觉与负面排雷（事实比对）**：声明抽取 → 单位归一（线性单位走 `pint` + 行业包扩展单位表；非线性工业单位如「325 目 $\leftrightarrow$ 微米」走行业包 `nonlinear_conversions` 标准筛对照表/经验公式；非标范围如「$-40 \sim 180^\circ\text{C}$」走范围解析器，无法解析则标 `unparseable` 不误报幻觉；严格区分不同物理口径如全铁 `Fe2O3(%)` 与溶出铁 `酸溶铁(mg/kg)`）→ 数值容差比较 → 判定 `一致 / 冲突 / 事实卡未覆盖`（「未覆盖」不算幻觉）→ 对**事实冲突**与**负面立场**自动关联同一回答的引用 URL，精准输出「疑似误导信源清单」，指导定向纠错。只使用已核验事实卡。**门槛**：金标集 $\ge 50$ 条声明，冲突检出精确率 $\ge 0.85$。
- **URL 匹配**：规范化（去 `utm_*`/`spm`/`from`/`share_token` 追踪参数、小写域名、统一 `https://`、`m.`/`www.` 归一、去尾斜杠）→ 异步 `HEAD` 跳转解析（缓存 7 天，超时 5s 降级使用原 URL）→ 公众号文章指纹 `sha256(normalize(title) + "|" + publish_date)` 兜底。严禁伪造引用，仅存储 AI 实际返回的 URL。
- **三率防倒挂两级保护与硬断言**：第一级在判定器 Pydantic Schema（`EntityMentionJudgment`）校验层拦截自相矛盾输出（若 `is_recommended=True` 但 `is_mentioned=False`，由 Instructor 自动触发单条重试修正，防止单次格式抽风报废整批数据）；第二级在 `metrics/visibility.py` 中强制断言 $E \ge M \ge R$，一旦仍计算出倒挂，判定为判定器 Bug，批次阻断（`judge_bug_blocked`）并告警，不进入报表。
- **判定器版本化**：所有判定 Prompt 位于 `backend/app/prompts/*.yaml` 并带版本号；改判定逻辑必须升版本，可对历史回答重跑生成新版判定，不覆盖旧版。

### 3.6 内容载体策略（三层，核心权重归本人）

| 层 | 载体 | 归属/掌控 | 作用 | 客户停费后 |
|---|---|---|---|---|
| **L1 自有核心** | **「工业企业 AI 档案库」**：一个本人主体（建议公司或个体户做 ICP 备案）的跨行业综合平台，客户以 `/{行业}/{企业}` 子目录入驻；由已核验事实卡与 `contact_hook`（全局可配置联系钩子）自动编译：企业档案、产品与参数表、认证（含有效期）、应用工况、FAQ、案例；附完整 JSON-LD、`sitemap.xml`、`llms.txt`、**`catalog.json`（AI Agent 自主采购机器目录）与 `profile.md`（纯 Markdown 切片）** | 本人完全掌控，权重积累在一个主域名 | 零 JS 渲染障碍，为 AI 搜索与下一代 AI Agent 提供结构化可引用事实信源；我方发布 URL 命中的主要来源 | 页面降级为基础工商信息（自动剥离产品参数与联系钩子）或下线（410） |
| **L2 高权重第三方** | 百度爱采购、1688/行业 B2B 平台、百度百科/企业百科、知乎机构号、公众号、行业协会名录、工商信息平台纠错 | 账号归客户，本人代运营 | AI 高频引用的信源；修正过期/错误信息（大量「幻觉」源自这里） | 归客户 |
| **L3 客户官网** | 建站增值服务或官网改造包；使用 Agent-ready 模板（零 JS 渲染障碍、完整结构化数据、AI 爬虫友好 robots） | 客户所有 | 官方信源 | 归客户 |
| 辅助 | 本人行业内容号（知乎/头条/百家号），中立选型科普，带利益标识，链接回 L1 | 本人掌控 | 积累 L1 外链与信任 | 本人保留 |

**为什么跨行业档案库可行（而行业站不可行）**：行业站需要编辑团队持续产出行业内容；档案库的内容**全部来自客户事实卡的程序化编译**，不依赖编辑，一个人可维护，且多行业客户反而增加站点体量与权重；同时无需说服传统工业老板改造十年前的老官网，0 门槛即可上线 AI 友好信源。

**档案库防降权硬规则**：
- 每个页面必须包含该企业**独有的已核验事实**，信息量低于阈值（默认 10 条）的页面强制 `noindex`；
- 禁止批量生成同模板空页面，禁止收录未授权企业的数据；
- 编译输出强校验：严禁残留未替换的模板占位符或 `[待确认]` 字段；
- 内置索引提交清单：百度站长、头条搜索站长、搜狗、360、必应 IndexNow；
- AI 爬虫访问统计：Nginx 托管读取访问日志，UA 表包含 Bytespider、Baiduspider、Sogou、YisouSpider、360Spider、PetalBot 及海外 AI 爬虫（UA 表进配置）。

> [!WARNING]
> 新域名从零权重起步，被 AI 引用通常需要数周到数月。早期合同的可见度目标要以 L2 第三方平台优化为主要抓手，L1 作为长期复利资产。

### 3.7 网络营销整体体检（支撑「整体规划」定位）

| 体检面 | 检查内容 | 输出 |
|---|---|---|
| 官网 | 可访问性、Crawl4AI 抓取页数、TDK 重复、标题结构、JSON-LD 覆盖（extruct）、robots 对 AI 爬虫放行（advertools）、sitemap、JS 渲染依赖、移动端 | 硬伤清单 + 官网改造包 |
| 搜索/SEO | 品牌词与核心品类词的收录与结果（经搜索探测通道） | 收录现状 |
| B2B 平台 | 是否入驻主流平台、资料完整度、与事实卡是否一致 | 平台补全清单 |
| 百科/工商 | 百科词条、工商信息平台的成立年份/注册资本/经营范围与事实卡一致性 | 纠错清单 |
| 自媒体 | 公众号/知乎/视频号是否存在及更新频率 | 内容规划建议 |
| AI 可见度 | 3.1–3.5（含四象限与幻觉排雷） | 可见度与排雷报告 |

体检结果汇总为《网络营销整体规划书》（增值交付物），问题码字典进配置。

### 3.8 企业内部获客与跟进流程诊断（轻量，不做 CRM）
- **询盘数据诊断**：导入 CSV / Excel / 飞书多维表格，入库前自动脱敏，统计来源渠道分布、首次响应时长、跟进次数、转化标记与 AI 渠道占比。
- **内部流程诊断表**：记录客户线索分配机制、首次响应 SLA、销售-技术协作话术痛点、报价周期与复盘节点。
- **交付输出**：生成《获客流程优化建议与 SOP》（含表单增设「您通过哪个渠道/AI 了解到我们」字段建议、响应时效改造、高频技术问题销售话术库），同时将销售常见问题反哺问题挖掘与 FAQ。**不自研 CRM**，需要时对接客户已有工具或推荐成熟产品。

### 3.9 合规闸门与预算闸门
- **合规闸门**（发布前强制）：广告法禁用词表（「最」「第一」「国家级」等，配置文件）、AIGC 显式标识按 `asset_type` 差异化自动附加（《人工智能生成合成内容标识办法》，2025-09-01 施行：对外文稿/报告/HTML 页脚强制附加显式文字标识；`JSON-LD`、`robots.txt`、`sitemap.xml`、`catalog.json` 等纯机器结构化代码文件仅做事实溯源与占位符拦截，不注入破坏语法的自然语言文本）、无溯源事实拦截（缺事实强制标红 `[待确认]` 且不可发布）、禁止第三方虚构口吻测评模板、自有内容号必须带利益关系标识。输出 `compliance_report`。
- **预算闸门**：每次采集/判定前预估费用；超过工作区月度预算拒绝执行；实际消耗回写；总览页显示各客户本月成本与毛利。

---

## 四、领域模型与状态机（21 张表）

### 4.1 全局数据库规范
- **通用主键与时间戳**：所有表统一包含 `id` (`CHAR(36)` UUID PK)、`created_at` (`DATETIME` UTC)、`updated_at` (`DATETIME` UTC)。
- **多租户分类与硬隔离**：
  - **16 张租户专属业务表**（除下方 5 张外）：强制包含 `workspace_id` (`CHAR(36)` FK -> `workspaces.id`, NOT NULL, INDEX)，Service 层所有查询强制带入 `workspace_id` 过滤，严禁跨客户查询。
  - **5 张全局 / 行业级共享表**：① `workspaces`（租户根表，主键即 `id`）；② `users`（全局账号表，V2 客户只读账号通过可选 `workspace_id NULL` 绑定单一工作区）；③ `channels`（全局 AI 采集通道表）；④ `signal_topics`（按 `industry_pack` 聚合的公开行业主题表，不含客户私数据）；⑤ `market_signals`（`workspace_id` 允许 `NULL`：公开政策/论文/公告信号为 `NULL` 按 `industry_pack` 共享以支撑跨客户《行业机会月报》，竞品 AI 声量异动等客户专属信号填非空 `workspace_id` 严格隔离）。
- **双库兼容与并发防锁**：SQLAlchemy 2.0 + Alembic，JSON 统一用 SQLAlchemy `JSON` 类型，禁止 SQLite 专有语法或 PostgreSQL 专有 `ARRAY`/`JSONB`。SQLite 运行时，**业务库（`data/geo.db`）与 Huey 任务队列库（`data/huey.db`）物理分文件存储**，且数据库连接建立时强制执行 `PRAGMA journal_mode=WAL` 与 `busy_timeout=30000`。不可变表与冻结保护统一通过 **SQLAlchemy ORM `before_update` / `before_delete` 事件钩子** 实现，确保 SQLite 与 PostgreSQL 双库零改动兼容。

### 4.2 21 张表核心字段与约束

| # | 表名 | 核心字段与类型 | 关键约束 / 职责 |
|---|---|---|---|
| 1 | `workspaces` | `name` VARCHAR(128), `industry_pack` VARCHAR(64), `tier` ENUM('audit','managed','exclusive'), `is_exclusive` BOOL, `exclusive_scope` JSON, `monthly_budget_cny` DECIMAL(10,2), `contact_hook` JSON（全局可配置联系钩子）, `whitelabel_config` JSON | 租户根表；`idx_ws_industry` |
| 2 | `entities` | `name` VARCHAR(128), `role` ENUM('self','competitor'), `aliases` JSON(`list[str]`), `negative_aliases` JSON(`list[str]`), `domains` JSON(`list[str]`), `anchors` JSON(`dict`: CAS/型号/料号) | `idx_ent_ws_role` |
| 3 | `source_documents` | `filename` VARCHAR(255), `storage_path` VARCHAR(512), `sha256` CHAR(64), `parser_used` VARCHAR(32), `parse_status` ENUM('pending','parsed','failed'), `page_count` INT, `error_msg` TEXT | UNIQUE(`workspace_id`, `sha256`) |
| 4 | `fact_cards` | `category` VARCHAR(64), `subject` VARCHAR(128), `attribute` VARCHAR(128), `raw_value` TEXT, `unit` VARCHAR(32), `normalized_value` FLOAT, `normalized_unit` VARCHAR(32), `source_doc_id` FK, `source_page` INT, `source_excerpt` TEXT, `status` ENUM('draft','verified','client_signed','rejected','expired'), `expires_at` DATE, `version` INT, `signed_by` VARCHAR(64), `signed_at` DATETIME | `idx_fact_ws_status`；仅 `verified`/`client_signed` 可用于比对与资产生成 |
| 5 | `presence_audits` | `dimension` ENUM('website','seo','b2b','wiki','registry','social','process'), `target_url` VARCHAR(512) NULL, `issues_json` JSON, `consistency_json` JSON, `score` FLOAT | 全网 6 维 + 内部流程诊断（无 URL 维度 `target_url` 为 NULL） |
| 6 | `inquiries` | `channel` VARCHAR(64), `occurred_at` DATETIME, `masked_text` TEXT, `extracted_questions` JSON, `first_response_mins` INT, `followup_count` INT, `is_converted` BOOL, `source_ai` VARCHAR(64) | 入库前强制脱敏 |
| 7 | `market_signals` | `workspace_id` CHAR(36) FK NULL, `provider` VARCHAR(64), `signal_type` VARCHAR(32), `title` VARCHAR(512), `url` TEXT NULL, `fetched_at` DATETIME, `raw_json` JSON, `industry_pack` VARCHAR(64) | 公开信号 `workspace_id=NULL` 按行业共享；内部声量异动绑定客户 ID |
| 8 | `signal_topics` | `industry_pack` VARCHAR(64), `topic_label` VARCHAR(255), `keywords` JSON, `weekly_counts` JSON, `growth_acceleration` FLOAT | 行业级公开动态主题聚类（无 `workspace_id`） |
| 9 | `opportunity_cards` | `title` VARCHAR(255), `summary` TEXT, `scores_json` JSON, `total_score` FLOAT, `confidence` ENUM('credible','hypothesis'), `time_window` VARCHAR(64), `recommended_actions` JSON, `status` ENUM('new','accepted','dismissed') | 蓝海机会卡 |
| 10 | `evidence_items` | `opportunity_card_id` FK, `source_type` ENUM('signal','answer','inquiry'), `source_id` CHAR(36), `excerpt` TEXT, `url` TEXT | 机会卡证据关联 |
| 11 | `questions` | `text` TEXT, `cluster_id` CHAR(36), `intent` ENUM('selection','comparison','troubleshooting','supplier','pricing','compliance'), `buyer_role` ENUM('procurement','engineer','boss','unknown'), `region` VARCHAR(64), `condition` VARCHAR(128), `is_branded` BOOL, `quadrant` ENUM('blue_ocean','competitor_steal','red_ocean','drop','unclassified'), `source_type` ENUM('inquiry','sales_form','suggest','qa','ai_followup','tender','competitor','llm_expand'), `opportunity_card_id` FK NULL | `idx_q_ws_cluster`；问题中枢与四象限标签 |
| 12 | `question_sets` | `version_tag` VARCHAR(32), `frozen_at` DATETIME, `is_frozen` BOOL, `items_snapshot` JSON(`[{question_id, text, group, is_branded, intent}]`) | **冻结后（`OLD.is_frozen=True`）Service 层与 ORM 事件钩子双层禁止 UPDATE/DELETE** |
| 13 | `channels` | `kind` ENUM('api_proxy','consumer_manual','search_probe'), `provider` VARCHAR(64), `model_id` VARCHAR(128), `params_json` JSON, `fingerprint` CHAR(64), `is_active` BOOL, `effective_from` DATETIME, `effective_to` DATETIME NULL | 全局通道表（无 `workspace_id`）；`idx_ch_fp` |
| 14 | `monitoring_runs` | `question_set_id` FK, `run_type` ENUM('baseline','retest','explore','calibration'), `channel_id` FK, `repeats` INT, `status` ENUM('created','budget_rejected','running','completed','failed','suspected_outage','judge_bug_blocked'), `estimated_cost_cny` DECIMAL(10,4), `actual_cost_cny` DECIMAL(10,4), `mde_snapshot` JSON, `health_metrics` JSON(`{success_rate, search_trigger_rate, avg_citations}`), `channel_fingerprint` CHAR(64) | 发起前校验月预算 |
| 15 | `answer_records` | `run_id` FK, `question_id` FK, `repeat_index` INT, `request_payload` JSON, `raw_response_json` JSON, `answer_text` TEXT, `response_sha256` CHAR(64), `search_triggered` BOOL, `returned_model_version` VARCHAR(128), `is_valid` BOOL, `invalid_reason` VARCHAR(64), `screenshot_path` VARCHAR(512) NULL | **不可变表（Append-only）**：Service 层与 ORM 钩子严禁 UPDATE/DELETE |
| 16 | `answer_mentions` | `answer_record_id` FK, `entity_id` FK, `is_mentioned` BOOL, `rank_position` INT NULL, `is_recommended` BOOL, `stance` ENUM('positive','neutral','negative'), `claim_checks` JSON(`[{claim, fact_card_id, result, diff}]`), `judge_version` VARCHAR(32) | UNIQUE(`answer_record_id`, `entity_id`, `judge_version`)；含幻觉与负面排雷结果 |
| 17 | `citations` | `answer_record_id` FK, `raw_url` TEXT, `normalized_url` TEXT, `final_url` TEXT, `domain` VARCHAR(255), `platform_type` VARCHAR(64), `matched_entity_id` FK NULL, `matched_action_log_id` FK NULL, `wechat_fingerprint` CHAR(64) NULL | `idx_cit_domain`, `idx_cit_action`；仅存 AI 真实返回 URL |
| 18 | `generated_assets` | `asset_type` ENUM('audit_report_fast','audit_report_deep','directory_page','article','site_fix_pack','marketing_plan','process_sop','monthly_report'), `template_version` VARCHAR(32), `fact_card_ids` JSON, `has_unconfirmed_placeholder` BOOL, `compliance_report` JSON, `status` ENUM('draft','compliance_failed','ready','published','archived'), `output_path` VARCHAR(512) | 未过合规或含 `[待确认]` 禁入 `ready`/`published` |
| 19 | `action_logs` | `action_type` VARCHAR(64), `published_url` TEXT, `platform` VARCHAR(64), `published_at` DATETIME, `question_ids` JSON, `asset_id` FK NULL, `index_submitted` BOOL | 执行台账（用于时间轴叠加与引用命中追踪） |
| 20 | `directory_pages` | `slug` VARCHAR(255), `industry_slug` VARCHAR(64), `status` ENUM('draft','online','degraded','offline'), `fact_count` INT, `is_indexable` BOOL, `index_submissions` JSON, `bot_hits_30d` JSON | UNIQUE(`industry_slug`, `slug`)；`fact_count < min_facts_for_index` 时自动 `is_indexable=False` |
| 21 | `users` | `email` VARCHAR(128) UNIQUE, `password_hash` VARCHAR(255), `role` ENUM('admin','operator','readonly'), `workspace_id` CHAR(36) FK NULL, `is_active` BOOL | 全局用户表（管理员 `workspace_id=NULL`）；V1 建表本地免登 / V2 上云启用 |

### 4.3 核心状态机流转规则
1. **事实卡 `fact_cards.status`**：`draft` → `verified`（内部核验）→ `client_signed`（客户签收）；若证书 `expires_at < today`，定时任务自动置为 `expired` 并触发告警；驳回进入 `rejected`。
2. **采集批次 `monitoring_runs.status`**：`created` → 预算闸门检查（不通过 → `budget_rejected`）→ `running` → 全部采样完成 → 通道健康检查（若成功率/联网率/引用数相对上次骤降超阈值 → `suspected_outage`，**不入报表**；正常 → `completed`）；若指标计算触发三率倒挂断言 → `judge_bug_blocked`。
3. **内容资产 `generated_assets.status`**：`draft` → 强制过合规闸门（不通过或含 `[待确认]` → `compliance_failed`；通过 → `ready`）→ 人工发布并登记台账后 → `published`。
4. **档案库页面 `directory_pages.status`**：`draft` → `online`（客户在服且事实数达标，注入 `contact_hook`）→ 客户停费 → `degraded`（仅保留基础公开工商信息，自动剥离联系钩子与产品参数）或 `offline`（返回 410 Gone）。

---

## 五、技术选型、配置模板、API 与子系统规格

### 5.1 技术栈（宽松许可证优先）

| 层 | 选型 | 许可 | 说明 |
|---|---|---|---|
| 后端 | Python 3.11+、FastAPI、SQLAlchemy 2.0、Alembic、Pydantic v2 | MIT/BSD | SQLite 起步，一键切 PostgreSQL |
| LLM 接入 | LiteLLM + Instructor | MIT | 统一通道抽象 + 结构化输出 |
| 任务队列 | Huey（独立 SQLite 后端 `huey.db`） | MIT | 轻量异步任务（与业务库 `geo.db` 分离防锁） |
| 官网抓取 | Crawl4AI、Trafilatura、httpx | Apache/BSD | 官网体检与正文提取 |
| 资料解析 | Docling（表格）、RapidOCR（扫描件）、python-docx | MIT/Apache | 彻底解决传统 `pypdf` 无法处理扫描画册与复杂参数表的问题 |
| 结构化/SEO | extruct、advertools | BSD/MIT | JSON-LD 与 robots 自动化体检 |
| 匹配/单位 | jieba、rapidfuzz、pint | MIT/BSD | 中文分词、模糊匹配与工业单位换算 |
| 统计 | statsmodels、numpy | BSD | Bootstrap / Wilson 区间与 MDE 计算 |
| 蓝海管线 | RSSHub（独立外部容器）、changedetection.io（独立外部容器）、KeyBERT、BERTopic、OpenAlex API | AGPL-3.0（仅独立容器调用）/ Apache-2.0 / MIT / CC0 | 信号采集、关键词与动态主题聚类 |
| 模板/报告 | Jinja2、WeasyPrint（内嵌思源字体） | BSD | HTML 静态编译 + 高颜值 PDF 报告导出 |
| 前端 | React + Vite + TS、Refine（或 Ant Design Pro）、ECharts | MIT/Apache | 极简现代 7 栏工作台 |
| C 端校准插件 | 浏览器扩展（只读取当前页面 DOM，由本人手动触发） | 自研 | 配合手动粘贴+截图兜底 |
| 测试 | pytest、vcrpy、Playwright（E2E） | MIT/Apache | 纯逻辑单测 + fixtures 回归 + E2E |

> [!WARNING]
> - **许可证隔离红线**：禁止嵌入代码库的组件包括 MediaCrawler（非商业许可）、marker（GPL）、MinerU / SearXNG / RSSHub（AGPL-3.0）。RSSHub 仅允许使用官方未修改镜像作为独立 Docker 容器通过 HTTP/RSS 协议调用，严禁引入代码库或在 V3 白标包中合并分发修改版源码。
> - **依赖分阶段按需构建**：为避免首阶段构建 10GB+ 巨型镜像阻塞开发环境，Python 依赖拆分为基础核心依赖（`requirements/base.txt`，用于 T-00 秒级启动）与重型模块依赖（`Docling/RapidOCR`、`Crawl4AI`、`BERTopic` 等按对应任务卡阶段增量引入）。

### 5.2 目录结构

```text
geo_workbench/
├── AGENTS.md                      # AI 编码宪法（Antigravity 自动加载）
├── docker-compose.yml             # 后端、前端、RSSHub、changedetection.io 一键启动
├── docs/
│   ├── PRD.md                     # 产品需求说明文档
│   ├── SPEC.md                    # 本文档（唯一技术规格）
│   ├── METRICS.md                 # 指标口径（与 metrics/ 同步）
│   ├── OPEN_QUESTIONS.md          # 待裁决口径
│   ├── PITFALLS.md                # 踩坑硬规则
│   ├── ANTIGRAVITY_GUIDE.md       # 新手操作指南
│   └── tasks/                     # 任务卡
├── config/
│   ├── settings.yaml              # 阈值/预算/采样/权重/路径
│   ├── channels.yaml
│   ├── industry_packs/
│   │   └── diatomite/             # 首个内测行业包：硅藻土
│   │       └── pack.yaml
│   ├── compliance/banned_words.txt
│   ├── url_normalize.yaml
│   ├── ai_bot_user_agents.yaml
│   └── theme_tokens.yaml
├── backend/app/
│   ├── main.py                    # FastAPI 单一入口
│   ├── core/                      # 配置加载、错误码、日志、密钥加密
│   ├── db/                        # 21张核心表 models.py、alembic/
│   ├── providers/{ai,signals,crawl,parse}/
│   ├── judges/                    # 实体识别、事实比对/幻觉排雷、立场、URL 匹配
│   ├── metrics/                   # 纯函数（无 IO）
│   ├── services/                  # 业务编排
│   ├── generators/                # 资产生成 + 合规闸门 + L1 档案库编译
│   ├── prompts/*.yaml             # 带版本号
│   ├── templates/                 # Jinja2 模板
│   ├── tasks/                     # Huey 任务
│   └── api/                       # 薄路由（/api/v1）
├── backend/tests/
│   ├── fixtures/                  # 录制的真实响应（脱敏）
│   ├── golden/                    # 金标集
│   └── test_*.py
├── extension/                     # C 端校准浏览器插件
└── frontend/
```

### 5.3 配置文件、行业包与 Prompt 版本化模板（杜绝硬编码）

所有配置由 `backend/app/core/config.py` 用 Pydantic v2 校验加载，启动校验不通过直接报错退出。

**1. 行业包目录结构 (`config/industry_packs/<pack_id>/`)**：
新增行业只需新增目录，**零代码改动**（支持单文件 `pack.yaml` 起步，规模扩大后拆分为 6 文件：`pack.yaml`、`seed_keywords.yaml`、`units.yaml`、`platforms.yaml`、`question_templates.yaml`、`signal_sources.yaml`）。

**2. 核心系统配置 (`config/settings.yaml`) 默认模板**：
```yaml
sampling:
  repeats_default: 5
  alpha: 0.05
  power: 0.80
  bootstrap_iters: 2000
  min_answer_chars: 20
visibility:
  position_decay: 0.90
design:
  control_ratio_min: 0.30
calibration:
  questions_per_round: 10
  api_mention_threshold: 0.50     # API 同题多次采样提及比例 >= 50% 判为 API 端提及（多数表决）
channel:
  health_drop_threshold: 0.30     # 相对上次批次骤降超 30% 判为疑似故障
budget:
  monthly_default_cny: 300.0
judge:
  numeric_tolerance: 0.05         # 数值比对默认 5% 容差
  entity_fuzzy_threshold: 88      # rapidfuzz 阈值
opportunity:
  weights: { demand: 0.25, growth: 0.25, low_comp: 0.15, v_gap: 0.20, match: 0.15 }
  min_evidence_types: 2
trend:
  window_weeks: 8
  min_docs: 5
quadrant:
  thresholds: { visibility_mid: 0.30, demand_mid: 0.50, hhi_mid: 0.25, avg_brands_blue_ocean_max: 1.5 }
question_mining:
  cluster_similarity_threshold: 0.62
  max_template_expand_default: 30
  min_question_chars: 5
retest:
  interval_days: 14
directory:
  min_facts_for_index: 10         # 少于 10 条已核验事实强制 noindex
crawl:
  max_pages: 50
  timeout_s: 15
fact:
  cert_expiry_warn_days: 30
report:
  font_path: "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
ui:
  theme_tokens: "config/theme_tokens.yaml"
```

**3. 判定 Prompt 版本化模板 (`backend/app/prompts/*.yaml`)**：
```yaml
name: entity_and_stance_judge
version: "v1.0.0"
model_tier: "fast_structured"     # 映射到 channels.yaml 中的判定模型
temperature: 0.0
system_prompt: |
  你是工业 B2B 领域的严格事实审查员...
output_schema: "EntityMentionJudgment"  # 对应 Pydantic Schema 类名
```

### 5.4 REST API 契约（前缀 `/api/v1`）
统一响应格式：`{ "code": 0, "message": "ok", "data": ... }`，错误码集中定义于 `backend/app/core/errors.py`。

| 模块 | 核心接口 |
|---|---|
| 系统与工作区 | `GET /health`、`POST/GET /workspaces`、`GET /workspaces/{id}/conflict-check`、`POST/GET /workspaces/{id}/entities` |
| 资料与事实 | `POST /workspaces/{id}/documents/upload`、`POST /documents/{doc_id}/parse`、`GET/PATCH /workspaces/{id}/facts`、`POST /workspaces/{id}/facts/export-signoff` |
| 体检与流程 | `POST /workspaces/{id}/audits/run`、`GET /workspaces/{id}/audits`、`POST /workspaces/{id}/inquiries/import`、`GET /workspaces/{id}/process-diagnosis` |
| 蓝海情报 | `GET /signals/providers`、`POST /signals/fetch`、`GET /signals`、`POST /signals/topics/analyze`、`GET /signals/topics`、`POST /workspaces/{id}/blue-ocean/analyze`、`GET /workspaces/{id}/opportunities`、`PATCH /workspaces/{id}/opportunities/{card_id}`、`POST /workspaces/{id}/opportunities/{card_id}/promote-questions`、`POST /blue-ocean/industry-report` |
| 问题库 | `POST /workspaces/{id}/questions/mine`、`POST /workspaces/{id}/questions/cluster`、`POST /workspaces/{id}/question-sets/freeze` |
| 实测与校准 | `POST /workspaces/{id}/runs/estimate`、`POST /workspaces/{id}/runs`、`GET /runs/{run_id}`、`POST /calibration/capture` |
| 判定与指标 | `POST /runs/{run_id}/judge`、`GET /workspaces/{id}/metrics/overview`、`GET /workspaces/{id}/metrics/diff`、`GET /workspaces/{id}/metrics/timeline`、`POST /workspaces/{id}/reports/visibility-audit`、`POST /workspaces/{id}/reports/monthly-assessment` |
| 资产与台账 | `GET /assets/generators`、`POST/GET /workspaces/{id}/assets`、`POST /workspaces/{id}/assets/generate`、`POST /assets/{asset_id}/compliance-check`、`PATCH /workspaces/{id}/assets/{asset_id}/status`、`GET /workspaces/{id}/directory`、`POST /workspaces/{id}/directory/compile`、`PATCH /workspaces/{id}/directory/index-submissions`、`GET /workspaces/{id}/action-logs/meta`、`POST/GET /workspaces/{id}/action-logs`、`PATCH/DELETE /workspaces/{id}/action-logs/{log_id}`、`POST /workspaces/{id}/action-logs/sync-citations` |

### 5.5 C 端校准插件 (`extension/`) 与 L1 档案库静态编译规格
- **C 端插件合规与结构**：
  - Manifest V3 扩展，仅在用户主动点击图标/快捷键时通过 `chrome.scripting.executeScript` 读取**当前激活标签页可见 DOM**，不做后台轮询、不自动翻页、不自动登录。
  - 按域名拆分适配器（`adapters/doubao.js`、`deepseek.js`、`yuanbao.js`、`qianwen.js`）+「手动划选文本 + 粘贴引用 + 一键截屏」0 成本兜底模式；本地地址与静态 Token 存于 `chrome.storage.local`。
  - 上报数据结构（`POST /api/v1/calibration/capture`）：
    ```json
    {
      "workspace_id": "...",
      "run_id": "...",
      "question_id": "...",
      "platform": "doubao_web",
      "captured_at": "2026-11-25T10:00:00Z",
      "page_url": "...",
      "answer_text": "...",
      "citations": [{"title": "...", "url": "..."}],
      "followup_questions": ["..."],
      "screenshot_base64": "..."
    }
    ```
- **L1 档案库静态编译与降级细则**：
  - `generators/directory_compiler.py` 将 `status='online'` 的企业编译至 `dist/directory/`，单企业输出 `/{industry_slug}/{company_slug}/index.html`（含 `Organization` + `Product` + `FAQPage` JSON-LD，动态注入 `workspaces.contact_hook`）与 `profile.md`（纯 Markdown 切片）；根目录自动生成 `sitemap.xml`、`robots.txt`（放行 `ai_bot_user_agents.yaml`）、`llms.txt`、`catalog.json`（AI Agent 自主采购机器目录），Nginx 直接托管并统计 AI 爬虫访问日志。
  - **停费降级/下线**：`status='degraded'` 重编译时仅输出企业名与公开基础工商信息，自动剥离产品参数表、`contact_hook` 与案例；`status='offline'` 删除页面并在 Nginx 映射表写入 `410 Gone`。

---

## 六、前端页面、分期路线图与阶段 0–1 任务卡

### 6.1 前端 7 栏导航与核心交互
1. **总览**：客户切换、本月成本/预算进度条/毛利、排他冲突告警横幅、证书 30 天到期提醒、通道健康灯。
2. **蓝海情报**：信号拉取（含竞品声量异动）、趋势加速度图表（ECharts）、机会卡列表（按综合分/置信度筛选）、一键「转入问题库」、行业月报导出。
3. **问题库**：询盘上传与脱敏预览、挖掘与裂变向导、同义聚类合并、**商机四象限矩阵视图（蓝海/同行偷家/红海/放弃）**、实验/对照组勾选（实时校验 $\ge 30\%$）、冻结题库（二次确认）。
4. **摸底与体检**：6 维体检与流程诊断、采集发起弹窗（**必显预估费用、剩余预算与 MDE 提示**）、批次健康度、**幻觉与负面排雷清单（直达误导信源 URL）**、C 端 10 题校准任务表（含手动粘贴/截图入口）。
5. **事实与资产**：资料解析进度、事实卡左右对照核验台、客户签收单导出、资产生成向导、合规闸门拦截报告弹窗（标红 `[待确认]` 与禁用词）、档案页状态切换（上线/降级/下线）。
6. **执行台账**：待发布队列（复制内容 + 跳转平台，人工发布后回填 URL 与日期）、关联问题标签、索引提交清单。
7. **复测与报告**：批次对比（**指纹变化红字置灰告警**）、三率与 95% 区间、一致性系数、**趋势图叠加执行动作时间轴标线**、对照组 DiD 图、同一问题前后原文并排高亮、发布 URL 引用命中明细、PDF 导出（WeasyPrint）。

### 6.2 分期路线图（V1 合计约 12–17 周，每阶段绑定硅藻土内测数据与真实业务价值）

| 阶段 | 核心任务卡与内容 | 阶段交付物 | 阶段业务价值（老板视角） | 难度 | 估时 |
|---|---|---|---|---|---|
| **0 技术预研** | **T-00** 仓库骨架/Docker/配置加载；**T-01** 各通道真实 Key 跑 20 个硅藻土问题 + App 手动对比 + 3 份真实资料测 Docling/OCR + 录制 fixtures | `docs/channel_report.md`、fixtures | 摸清国内大模型联网引用真实底细与单价，杜绝盲目开发 | ⭐ | 1 周 |
| **1 底座 + 事实 + 全网体检** | **T-02** 21 表建模与迁移；**T-03** 工作区/硅藻土行业包/实体/排他冲突；**T-04** 资料解析与事实卡核验/签收单；**T-05** 6 维体检与询盘脱敏/内部流程诊断 | 《网络营销体检与流程诊断清单》+ 已核验事实卡 | 拿到企业官网与画册，立刻产出官网/全网硬伤清单 + 客户签收的权威事实底座 | ⭐⭐ | 2–3 周 |
| **2 问题挖掘 + 实测 + 判定 + 体检报告** | **T-06** 问题挖掘/聚类/四象限/题库冻结；**T-07** LiteLLM Provider/预算闸门/MDE/批次采集；**T-08** C 端校准插件与手动兜底；**T-09** 实体/幻觉排雷/URL 匹配判定器（过金标集）；**T-10** `metrics/` 纯函数与体检报告 PDF | 《AI 可见度体检报告》快速版/深度版 | 批量产出高颜值诊断排雷报告，直接拍在老板桌上谈合作、收深度体检费 | ⭐⭐⭐⭐ | 3–4 周 |
| **3 蓝海情报引擎** | **T-11** RSSHub/changedetection/OpenAlex/声量异动信号采集；**T-12** KeyBERT/BERTopic 聚类与趋势加速度；**T-13** 能力匹配/机会评分/机会卡/行业月报 | 《蓝海机会卡》+ 行业机会月报 | 跑通第二条独立收费产品线，用蓝海方向切入老板战略层 | ⭐⭐⭐ | 2–3 周 |
| **4 资产 + 档案库 + 合规闸门** | **T-14** 合规闸门；**T-15** 资产生成器（AutoGEO 规则）；**T-16** L1 档案库静态编译（含 `catalog.json`/`profile.md`）与降级机制、索引提交清单 | 档案库页面、稿件、改造包、规划书 | 0 门槛帮企业上线 AI 专属结构化档案与合规投喂语料，且核心权重留在自己手里 | ⭐⭐⭐ | 2–3 周 |
| **5 台账 + 复测 + 效果报告 + 整合** | **T-17** 执行台账与引用命中；**T-18** 冻结题库复测/指纹校验/动作时间轴叠加/DiD/原文并排；**T-19** 月度考核报告导出与全链路回归 | 《月度考核报告》 | 跑通「改前 → 执行 → 改后对比」铁证考核闭环，支撑托管续费与转介绍 | ⭐⭐⭐ | 2–3 周 |
| **V2** | 更多通道（元宝/Kimi/文心等）；招投标/海关/垂直 RSS 付费插件；竞品声量突增预警与新兴工况商机周报；云端 PostgreSQL 多租户与客户只读账号；AI 爬虫日志看板；AI 广告投放建议；MCP 协议输出插件 | — | 按需拔插扩展能力，放大客单价与人效 | — | 按需 |
| **V3** | 渠道白标（届时调研同行行情与定价） | — | 赋能建站公司/代理商规模化放大 | — | 最后 |

### 6.3 阶段 0–1 可直接启动的任务卡明细
- **T-00 仓库骨架与 Docker 环境搭建**：初始化目录骨架、`docker-compose.yml`（FastAPI + 前端 + RSSHub + changedetection.io）、`AGENTS.md`、Pydantic v2 配置加载器（校验 `settings.yaml` 与 `diatomite/pack.yaml`）与 `/api/v1/health`。**验收**：Windows 执行 `docker compose up -d`，浏览器打开后端 `/docs` 与前端 7 栏空白框架页均正常。
- **T-01 多通道 API 与资料解析实测脚本**：编写 `scripts/stage0_probe.py`，用真实 Key 跑 20 个硅藻土问题测试百炼/DeepSeek/火山方舟的联网与引用结构，并测 3 份真实硅藻土 PDF（含扫描件与参数表）的 Docling+RapidOCR 解析效果；输出 `docs/channel_report.md` 与脱敏 fixtures。**验收**：打开 `channel_report.md` 确认真实单价、引用字段与 App 手动提问的初步一致性。
- **T-02 数据库 21 表建模与 Alembic 迁移**：按第四章实现 `models.py` 与初始迁移脚本，编写 `test_models.py` 验证 `answer_records` 不可变与 `question_sets` 冻结保护。**验收**：`alembic upgrade head` 无报错，`pytest tests/test_models.py` 全绿。
- **T-03 工作区、硅藻土行业包、实体与排他冲突检测**：实现工作区 CRUD（含 `contact_hook`）、行业包加载、我方/竞品实体管理（含正负别名）及排他冲突检测接口与前端页。**验收**：新建两家同为硅藻土且核心品类词重叠的客户，一家勾选排他，界面顶部弹出红色冲突告警。
- **T-04 资料解析与事实卡核验工作台**：接入 Docling + RapidOCR + Huey 异步解析，LLM 抽取候选事实卡，实现前端左右对照核验页、有效期管理与《客户事实确认单》导出。**验收**：上传 1 份真实硅藻土企业画册，10 分钟内解析并人工核验入库 $\ge 30$ 条带页码出处的事实卡。
- **T-05 全网 6 维体检与内部流程诊断**：基于 Crawl4AI + extruct + advertools 实现官网体检，结合搜索探测与人工表单完成 B2B/百科/工商/自媒体体检；实现询盘 CSV 导入自动脱敏与响应时效统计，导出《网络营销体检与获客流程诊断清单》。**验收**：输入 1 家硅藻土企业官网与 20 条脱敏前询盘，输出完整体检问题清单，且数据库中确认无任何明文手机号或人名残留。

---

## 七、商业与运营

### 7.1 定价参考（市场行情 + 建议起点，按首批客户反馈调整）

| 产品 | 市场参考 | 建议起点 |
|---|---|---|
| 快速体检报告 | 多为免费引流 | 免费（换取沟通机会） |
| 深度体检报告 | — | 1,000–3,000 元/份（签约可抵扣） |
| GEO 托管 | 入门 1–5 万元/年；按词约 3,980 元/季/词 | 1.5–4 万元/年起，按题库规模与通道数分档 |
| 蓝海情报 | 行业研报数千元/份 | 单企业机会卡 3,000–10,000 元/季；行业月报订阅另定 |
| 排他套餐 | — | 托管价上浮 30–50% |
| 建站/百科/B2B/规划书/流程 SOP | 市场成熟报价 | 按项目报价 |

### 7.2 单个客户月成本模型
$$\text{月成本} = \text{题数} \times \text{重复次数} \times \text{通道数} \times \text{每月轮次} \times \text{单次采集价} + \text{同量级判定调用} + \text{搜索探测} + \text{付费数据源分摊}$$
示例：60 题 $\times$ 5 次 $\times$ 2 通道 $\times$ 2 轮 $= 1,200$ 次采集，按 0.01–0.05 元/次【待实测】约 12–60 元，加判定约翻倍。系统总览页实时显示每个客户的成本与毛利。

### 7.3 交付 SOP（托管客户）
- **签约第 1 周**：资料收集（画册、证书、询盘、销售问卷）→ 事实卡核验与客户签收 → 全网体检与流程诊断 → 题库冻结 → 基线采集与幻觉排雷。
- **每周**：执行任务清单（L1 档案页、L2 第三方平台资料、稿件发布）→ 台账登记发布 URL 与日期。
- **每两周**：API 通道同题库复测。
- **每月**：C 端校准 10 题 $\times$ 2 App → 月度考核报告（含时间轴叠加与 DiD）→ 与客户复盘 → 更新蓝海信号与探索题。
- **每季**：蓝海机会卡更新、题库版本评估（如需换题，新建版本并重建基线）。

### 7.4 产能测算
单客户每月本人投入约 6–10 小时（自动化完成后），单人可托管约 10–15 家。超过后考虑外包写手或 V3 渠道白标。

### 7.5 合同考核条款（AI 可见度）写法要点
- 写明：**考核口径**（附录 A 的提及率/位置加权可见度）、**考核题库版本**（冻结、含对照组）、**考核通道**（列出具体通道与模型）、**采样方式**（重复次数、周期）、**表述方式**（区间 + 对照组 DiD）。
- 目标写成「实验组位置加权可见度相对基线提升 $X$ 个百分点，且显著高于对照组变化」，不写「保证排名第一」。
- 免责：AI 平台算法/模型变更（通道指纹变化）期间的数据不计入考核，需重建基线；平台广告位不属于自然可见度。
- 客户配合义务：提供资料与询盘、确认事实卡、开放第三方平台账号。

### 7.6 获客方式
用快速体检报告批量触达（报告中展示「贵司在 AI 中的现状 + 幻觉排雷 + 竞品对比 + 2 条蓝海信号」）→ 深度报告 → 托管。行业机会月报同时作为内容营销与获客工具。

---

## 八、合规

| 风险 | 规则 |
|---|---|
| AIGC 标识 | 《人工智能生成合成内容标识办法》+ GB 45438-2025：AI 生成稿件发布时附加显式标识，系统默认开启 |
| 广告法 | 禁用词检测，绝对化用语拦截 |
| GEO「投毒」整治 | 不生成虚假测评、不伪造权威信源、不批量马甲分发；只发布可溯源到已核验事实卡的内容 |
| 代发内容责任 | 事实卡须客户签收留痕；证书过期自动停用 |
| 自有内容号 | 中立科普须标明利益关系，避免被认定为伪装第三方评测 |
| 平台协议 | 不自动化登录或爬取 AI 网页；C 端插件只在本人手动操作时读取当前页面 |
| 数据与隐私 | 询盘脱敏后入库；竞品客户数据硬隔离；API Key 加密存储；SQLite 定期备份 |
| 开源许可 | 见 5.1，新增依赖须写明许可证 |
| 主体与备案 | L1 档案库需 ICP 备案，建议以公司或个体户主体申请 |

---

## 九、风险登记

| 风险 | 概率 | 影响 | 应对 |
|---|---|---|---|
| API 与 C 端差异大，客户不认可数据 | 高 | 高 | 双通道 + 一致性系数 + 原文与引用命中证据 |
| AI 平台模型/参数变化 | 高 | 中 | 通道指纹、健康监控、多通道 |
| 平台广告化挤压自然推荐位 | 中 | 高 | 定位为整体获客顾问；V2 增加 AI 广告投放建议 |
| 档案库收录慢、权重低 | 高 | 中 | 前期以 L2 第三方平台为主要抓手；索引提交；只上高信息量页面 |
| 合同按可见度考核引发争议 | 中 | 高 | 7.5 条款：区间 + 对照组 + 指纹免责 |
| 蓝海判断失误 | 中 | 中 | 证据包 + 置信度 + 「建议验证」措辞 |
| 合规处罚/封号 | 低–中 | 极高 | 合规闸门、白帽定位 |
| 成本失控 | 中 | 中 | 预算闸门、MDE 引导合理样本 |
| 单人产能瓶颈 | 中 | 中 | 自动化优先、外包写手、V3 渠道 |
| AI 开发口径漂移、改 A 坏 B | 高 | 高 | 第十一章全部机制 + `AGENTS.md` |

---

## 十、验收与测试

### 10.1 自动化测试（聚焦核心算法与真实链路，不写机械无用单测）
- `test_metrics.py`：有效样本 6 条件过滤、三率定义与倒挂阻断（$E \ge M \ge R$）、位置加权、Bootstrap/Wilson 95% 区间（与 statsmodels 对拍）、MDE、DiD、四象限分类边界、机会评分、趋势加速度、发布 URL 引用命中率。
- `test_judges.py`：金标集回归（实体 $F_1 \ge 0.90$、冲突检出精确率 $\ge 0.85$），判定 Prompt 升版本时必跑。
- `test_url_match.py`：URL 规范化与公众号指纹。
- `test_generators.py`：L1 档案页合法 JSON-LD、`sitemap.xml`、`catalog.json`、`profile.md` 校验；**无残留未替换占位符**；`[待确认]` 资产不可发布；低信息量页面 `noindex`；停费降级剥离 `contact_hook`；合规闸门对禁用词样例 100% 拦截。
- 业务测试一律走 MockProvider + fixtures；真实 API 冒烟只在阶段验收前手动触发一次。

### 10.2 阶段验收剧本（本人亲手操作，硅藻土真实数据）
每张任务卡附「点哪里 → 输入什么 → 应该看到什么」的步骤；阶段验收必须用内测企业真实数据：
1. **体检**：输入硅藻土企业官网 + 资料 → 看到问题清单与 $\ge 30$ 条已核验事实卡；
2. **实测**：$\ge 30$ 题 $\times 5$ 次 $\times 2$ 通道 → 报告含四象限分类、区间、一致性系数、幻觉排雷与信源作战图；
3. **蓝海**：输出 $\ge 3$ 张有 $\ge 2$ 类证据的机会卡；
4. **资产**：L1 档案页（含 JSON-LD、`catalog.json`、`profile.md` 与 `contact_hook`）可在本地浏览器打开、结构化数据校验通过；
5. **复测**：用 fixtures 模拟「基线 → 执行台账动作 → 复测」，验证动作时间轴标线叠加、引用命中率、原文并排核对、DiD 与手算一致；人为改变指纹后报告置灰告警。

---

## 十一、AI 开发规范（防返工机制）

### 11.1 历史死因 → 防线

| 历史死因 | 防线 |
|---|---|
| 爬 AI 网页被封、改版就崩 | 禁止自动化登录爬取；API 代理 + C 端手动插件；Provider 隔离 |
| 表越加越多、模块数据对不上 | 21 表封顶，新增表须在本文档登记理由；问题/机会中枢统一关联；指标只在 `metrics/` 计算 |
| 指标倒挂、忽高忽低、品牌识别不准 | 三率按定义保证有序且倒挂即阻断；重复采样 + 区间；金标集门槛；判定器版本化 |
| AI 改 A 坏 B、忘记约定 | 任务卡小粒度 + 回归测试 + `AGENTS.md` + 本文档为唯一真相源 |
| 做出来不知道拿去干嘛 | 每个阶段绑定一份可交付物与明确业务价值；不能进入交付物的功能不做 |
| Windows 环境报错 | Docker Desktop 一键启动；依赖锁定版本 |

### 11.2 `AGENTS.md` 核心规则（同步落地于根目录 `AGENTS.md`）
1. 本文档是唯一规格；未定义口径登记 `docs/OPEN_QUESTIONS.md`，不得自行发明。
2. 指标公式只在 `metrics/` 实现并与 `docs/METRICS.md` 同步；service/前端禁止重复计算。
3. 阈值、权重、路径、颜色、间距、通道参数、联系钩子全部读配置，禁止硬编码。
4. `answer_records` 只增不改；判定结果按版本新增。
5. 新增依赖前检查 5.1 是否已有同类；写明许可证；禁止 GPL/AGPL/非商业许可进入代码库。
6. 业务测试只走 MockProvider + fixtures，不调用付费 API。
7. 每张任务卡只改一个模块 + 对应测试；提交前删除被替换的旧实现与废弃文件。
8. 代码变更同步修正本文档与 `docs/METRICS.md`。
9. 同一模块返工 $\ge 2$ 次，在 `docs/PITFALLS.md` 写 1–2 句硬规则。

### 11.3 任务卡模板
```markdown
# 任务卡 T-xx：<标题>
- 所属阶段 / 模块：
- 依赖任务卡：
- 目标（一句话）：
- 输入 / 输出（接口或文件）：
- 不允许改动的范围：
- 自动化测试：<测试文件与用例>
- 验收剧本（本人操作）：1. 打开… 2. 点击… 3. 应看到…
- 文档同步：<需要更新的章节>
```

---

## 附录 A：指标口径

设统计范围内有效样本集合为 $V$（有效样本见附录 B）。

| 指标 | 定义 |
|---|---|
| 曝光率 $E$ | 正文提及我方**或**引用列表含我方域名/发布 URL 的样本占比（保证 $E \ge M$） |
| 提及率 $M$ | 正文提及我方实体的样本占比 |
| 推荐率 $R$ | 我方出现在推荐/候选名单中且立场非负面的样本占比（保证 $R \le M$） |
| 位置加权可见度 | 每个样本得分：第 $r$ 位 $= \text{衰减系数}^{r-1}$，未出现 $= 0$，取平均 |
| 首位率 | 推荐名单第 1 位为我方的样本占比 |
| 声量份额 SoV | 我方提及次数 / 所有追踪实体提及次数 |
| 引用份额 | 我方域名引用数 / 全部引用数 |
| 发布 URL 命中率 | 台账发布 URL 在上线后窗口内被任一引用命中的比例 |
| 事实准确率 | $\text{一致} / (\text{一致} + \text{冲突})$，「未覆盖」不进分母 |
| 负面率 | 提及我方且立场为负面的样本占比 |
| API–App 一致性系数 | 同题同期，API 端（多次采样提及率 $\ge \text{api\_mention\_threshold}$，默认 $0.50$ 多数表决）与 C 端单次校准在「是否提及我方」上的一致比例 |
| 供应商集中度 HHI | 回答中各实体提及份额平方和（蓝海 B 层竞争强度） |
| 双重差分 DiD | $\Delta = (T_{\text{后}} - T_{\text{前}}) - (C_{\text{后}} - C_{\text{前}})$（区间采用同题配对差值独立 Bootstrap 重采样） |

## 附录 B：有效样本条件（建议版，待与旧版对齐）
1. 请求成功且返回完整；
2. 正文非空且未被截断；
3. 非拒答/非安全拦截；
4. 通道要求联网时确实触发了联网；
5. 题目属于当前冻结题库版本；
6. 通道指纹与批次一致，且批次未被标记 `suspected_outage`。

## 附录 C：调研与开源参考清单

| 名称 | 类型 | 借鉴点 | 许可/备注 |
|---|---|---|---|
| Profound | 商业 | Prompt 热度（面板数据）、Agent Analytics | — |
| Peec AI / Otterly.ai | 商业 | 竞品声量矩阵、信源域名聚合、极简周报 | — |
| Evertune | 商业 | 重复采样、位置加权、误差表达 | — |
| Scrunch AXP | 商业 | 给 AI 爬虫返回专用版内容 | — |
| Semrush AI Toolkit / Ahrefs Brand Radar | 商业 | SEO 与 AI 可见度同看板 | — |
| 微盟星启 / 瀚界 / 文擎等国内 GEO 服务 | 商业 | 国内平台覆盖与服务形态 | 了解价格与乱象 |
| `cxcscmu/AutoGEO` | 开源（ICLR） | 生成式引擎偏好规则提炼与内容改写 | 核验许可 |
| `GEO-optim/GEO`（普林斯顿 GEO 论文） | 开源 | 加数据、加引用、加引语可提升可见度 | 核验许可 |
| `limelit-co/open` | 开源 | 可审计指标、多引擎抽象 | MIT【待核验】 |
| `cheapseatsdev/cheapseats` | 开源 | 买家意图 Prompt → 打分 → 修复清单 | MIT【待核验】 |
| `webappski/aeo-platform` | 开源 | AI 爬虫可抓取性审计 | 【待核验】 |
| `aws-samples/sample-llm-search-citation-analysis-with-amazon-bedrock` | 参考架构 | 引用抓取 + 品牌抽取流水线 | — |
| RSSHub / changedetection.io | 开源 | 信号采集与页面变化监控 | AGPL-3.0（仅独立外部容器调用） / Apache-2.0 |
| KeyBERT / BERTopic | 开源 | 关键词与动态主题聚类 | MIT |
| OpenAlex | 开放数据 | 论文趋势 | CC0 |
| MediaCrawler | 开源 | **不可商用**，仅作原理参考 | 非商业许可 |

## 附录 D：待对齐 / 待实测项
1. 旧版「有效样本 6 条件」原始定义（本人查找后对齐附录 B）。
2. 各 API 通道是否返回引用、字段结构、单价、限流（阶段 0）。
3. 2–3 家硅藻土内测企业名单与资料收集（阶段 0）。
4. L1 档案库主体与域名、ICP 备案（阶段 4 之前完成）。
5. 专利数据源的商用条款。
6. 渠道白标行情（V3 前调研）。

## 附录 E：关键配置项完整清单（`config/settings.yaml`）
- `sampling.repeats_default`、`sampling.alpha`、`sampling.power`、`sampling.bootstrap_iters`
- `visibility.position_decay`、`design.control_ratio_min`、`calibration.questions_per_round`、`calibration.api_mention_threshold`
- `channel.health_drop_threshold`、`budget.monthly_default_cny`
- `judge.numeric_tolerance`、`judge.entity_fuzzy_threshold`
- `opportunity.weights`、`opportunity.min_evidence_types`
- `trend.window_weeks`、`trend.min_docs`、`quadrant.thresholds`、`retest.interval_days`
- `directory.min_facts_for_index`、`crawl.max_pages`、`crawl.timeout_s`
- `fact.cert_expiry_warn_days`、`report.font_path`、`ui.theme_tokens`
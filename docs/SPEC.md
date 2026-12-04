# 中小企业全渠道获客、AI 可见度（GEO）与战略增长决策工作台 完整开发规格书（v5.0 · 清创归位定型版）

> **【唯一权威技术规格声明 · 2026 定型基准】**  
> 1. 本文档（`docs/SPEC.md`）是本项目的**唯一权威技术规格书**（此前所有 v4.1 / V6 等临时过渡方案文档均已清理废止）。  
> 2. **数据库与算法底座**：严格保持第四章 **21 张表封顶**、`backend/app/metrics/` 纯函数单一计算源、以及第一版已验证的 `run_service` / `judge_service` / `opportunity_service` / `asset_generator` / `directory_compiler` 核心引擎不变，**严禁新建平行文件架空原骨架**。  
> 3. **前后台交互定型**：左侧采用极简清晰的**独立白底圆角分组卡片式导航**（「00 总览 → 01–03 发现 → 04–06 诊断 → 07–08 执行 → 09–10 验证」共 5 组 10 页 + 底部实时采集/AI 引擎与预算状态卡），右侧 100% 直连 21 表真实数据并直接产出可复制成品；L1 托管档案子站编译收归超管后台；**全站严禁任何死字符串模板凑字数与前端写死 SVG 假坐标**。

> **项目定位**：面向国内**各行业中小制造与 B2B 企业**的「全渠道网络营销规划 + 内部获客与销售流程优化 + 增量蓝海市场挖掘 + AI 搜索可见度（GEO）+ 战略转型决策」一体化智能平台。完美兼容**营销顾问赋能交付**与**企业市场/运营/销售员工日常 OA 协同办公**双形态（前端解决 95% 日常办公闭环，超管后台仅管低频底层规则与授权）。  
> **首个内测行业与标杆企业**：**硅藻土（`diatomite`）**，默认检测我方标杆企业定为 **「森大硅藻土」**（关联主体含 `东莞市森大硅藻土材料有限公司`、`临江市森大硅藻土科技有限公司`），打磨全链路后通过可插拔行业包零代码扩展至任意中小企业赛道。  
> **核心原则**：**客户零门槛秒懂、操作员 OA 级顺滑**、**原骨架核心武器零遗失**、**数据 100% 真实可溯源零幻听（严禁套话通用稿）**、**AI 科学算词 + 人工微调**、**同源多态编译抗 AI 演进（拒绝传统 SEO 铺软文）**、**越用越懂企业（且绝不索要企业成本/利润商业机密）**。  
> **版本演进与汇总说明（v4.0 针对初版实测痛点的架构级纠偏升级）**：
> - **保留并强化 v3.5 全部硬核底座**：①「蓝海情报 + GEO」双引擎并行 ②「API 代理通道 + C 端浏览器插件真机采集」双通道与漂移感知 ③ 重复采样、Bootstrap/Wilson 区间、MDE 提示与对照组 DiD ④「企业 AI 专属档案子站（L1）+ 高权重外部平台（L2）+ 客户官网（L3）」三层载体 ⑤ 21 张表封顶、纯函数指标单一计算源、不可变原始记录与开源最强工具栈（`MinerU`、`SearXNG`、`Crawl4AI`、`RSSHub`）。
> - **根治初版四大实测痛点（v4.0 核心升级）**：① **前后台职责彻底归位**：纠正旧版把日常办公重模块塞进管理员后台、前台右侧堆砌工程自检黑话（`E1-E4`、`T1.2`、`MetricPoint`）的错位，重构为「零黑话员工日常 OA 作战前台（5组13页）+ 低频超管引擎控制后台（5模块）+ 《接地气版一键抢单诊断报告》（四块实战真相）」；② **原骨架 6 大明珠完整归位**：确保浏览器插件自动抓取（`extension/`）、AI 档案子站全套能力（秒推收录+蜘蛛日志+暗号钩子）、同行霸榜网页 `Crawl4AI` 逆向拆解反超、3分钟无手册极速建档、内部询盘与销售 SOP 诊断、一键抢单诊断报告（替代旧 3 屏刺痛与微信破冰简报）在前台显性串联；③ **注入「越用越懂企业」的四层认知决策引擎**：企业四维动态基因图谱（产品技术标准/市场竞争定位/弹性全渠道开关/脱敏线索反馈，*绝不索要企业成本与利润机密*）+ 业务结果反哺贝叶斯权重飞轮 + 四维交叉因果推理引擎 + 平台引用偏好漂移感知；④ **弹性全渠道按需增减**：支持根据不同企业实际情况动态开启/增减营销渠道模块。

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
3. **严格区分「5 大跨行业通用底层算法」与「可选外挂行业词典插件」**：工作台的 **5 大核心算法**（买家意图语义聚类与多维裂变、概率采样与推荐顺位衰减加权、HHI 垄断度与商机四象限分流、AI 引用信源逆向图谱与归因、对照组 DiD 净效果归因）保持 **100% 跨行业、跨企业通用**；种子词、特殊单位换算（如硅藻土目数↔微米、全铁/酸溶铁口径隔离）、实体锚点、平台清单与问题模板全部作为可选行业包外置在 `config/industry_packs/`，新增行业零代码改动，无插件时系统照常运行。
4. **双通道采集 + 漂移感知**：API 代理通道做趋势，C 端校准通道还原真实所见；通道指纹 + 健康监控 + 一致性系数确保 AI 平台规则一变立刻报警，绝不产生静默脏数据。
5. **统计与因果设计**：重复采样、位置加权、问题级 Bootstrap 区间、Wilson 辅区间、MDE 提示、自动对照组 DiD。
6. **AI 幻觉与负面排雷（工业 B2B 致命痛点）**：工业企业最怕 AI 把产能/资质说错，或把同名黑厂的负面安到自己头上。系统直接拿已核验事实卡与 AI 原始回答比对，揪出**事实冲突**与**负面风险**，并直接定位「是哪条引用 URL 误导了 AI」。
7. **执行台账 + 引用命中 + 动作时间轴**：记录每一次上线动作的真实 URL 与日期，复测时自动检查发布 URL 是否出现在 AI 引用列表里，并在趋势图上叠加**执行动作时间轴标线**，效果验证铁证如山。
8. **三层载体与多租户预留**：核心权重沉淀在本人掌控的「工业企业 AI 档案库」，客户停费可降级/下线；全库表首日自带 `workspace_id`，前期本机 SQLite 运行，后期一键切 PostgreSQL + 开启 `users` 登录鉴权即可支持企业员工 OA 协同或白标扩展。
9. **「越用越懂企业」的四层动态认知与战略决策机制（严守零幻听与商业机密边界）**：
   - **企业四维动态基因图谱（Graph-Constrained RAG）**：围绕「产品与技术标准、市场定位与竞争同行、按企业动态开启的弹性全渠道矩阵、脱敏线索与销售转化反馈」构建活体知识底座（**严禁要求企业录入成本、利润率等核心商业机密**）；私有事实严格受图谱约束，外部扫描必挂真实 URL 快照，杜绝幻听编造。
   - **AI 科学算词 + 业务反馈贝叶斯自适应飞轮**：商机词由 AI 基于全网真实搜索下拉、问答、招投标、推荐追问与脱敏询盘自动聚类提纯（人工仅做勾选与微调补充）；随着使用产生员工采纳、AI 引用命中与领样暗号/询盘成单反馈，通过纯函数贝叶斯后验更新（见 `docs/METRICS.md` 第六节）按月自动进化该企业的专属词根与渠道优先级。
   - **四维交叉因果战略推理 + 引用偏好漂移感知**：强制将「我方真实技术底牌 × 全渠道扫描短板 × 同行霸榜网页 `Crawl4AI` 实测拆解 × 行业 16 周需求加速度」交叉推理输出战略建议；同时实时监测各 AI 平台引用域名与结构漂移（JS 散度），热更新多态编译配方，彻底告别脆弱的传统 SEO 铺软文。

---

## 二、已定裁决

| # | 议题 | 裁决 |
|---|---|---|
| 1 | 开发目录 | 全新独立目录从零干净构建，不碰旧代码；旧版仅提取核心数学算法思路（有效样本、三率防倒挂、Wilson 区间）做对拍参考 |
| 2 | 客户范围 | 各行业中小企业；架构以「行业包 + 企业专属知识大脑」扩展；**首个内测行业包确定为「硅藻土（`diatomite`）」** |
| 3 | 使用形态与前后台分工 | 兼容**顾问赋能交付**与**企业员工日常 OA 协同办公**；95% 日常业务在零黑话 OA 前台闭环，超管后台仅放低频核心配置与渠道授权 |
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
4. 知乎/百度知道/爱采购问答等平台问题标题（经本地自托管 `SearXNG` 多引擎聚合检索或 RSSHub 等最强开源工具采集）；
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

**考卷真实性与透明穿透机制（破除盲盒与自嗨质疑）**：
- **拒绝黑盒**：工作台全面开放题库透明穿透能力，管理员后台与前台支持逐题查看正文、对应买家角色（采购/技术/决策人）、真实意图分类及商机四象限，杜绝“不知考了什么题”的黑盒盲盒感；
- **真实长尾提纯机制**：真实客户提问千千万，系统通过三层漏斗提纯高价值商机场景词：
  1. **角色特征过滤**：通过 `_ROLE_KEYWORDS` 强制过滤无采购意图的口水闲聊词，仅保留涉及参数、现货、交期、证书、工况与进口平替的问句；
  2. **语义聚类去重**：利用 `jieba` 分词与 `rapidfuzz` 模糊匹配，将数百句同义口语提问聚类为 1 个信息密度最高的标准代表题；
  3. **商机四象限分流**：结合 HHI 垄断度与 AI 回答基线，优先筛出尚未被同行垄断的「蓝海区」与竞品霸榜我方缺位的「同行偷家区」，杜绝自嗨词。

### 3.3 蓝海情报与商情雷达引擎

**A 层 · 市场蓝海与商情异动（找方向）**

| 信号源 | 获取方式 | 许可/成本 | 启用期 |
|---|---|---|---|
| 政策文件（国务院、工信部、发改委、地方产业政策、首批次目录等） | changedetection.io 监控页面变化 + RSSHub | 免费 | V1 |
| 论文 | OpenAlex API（CC0 数据） | 免费 | V1 |
| 专利 | 公开专利检索 / 开放数据集 / `SearXNG` 聚合抓取 | 免费/低价 | V1 |
| 上市公司公告、年报（下游扩产、新项目） | 巨潮资讯等公开公告 | 免费 | V1 |
| 行业新闻、展会信息、公开搜索联想词 | `SearXNG` + RSSHub + 公开 Suggest 接口（失败降级） | 免费 | V1 |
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
- **AI 幻觉与负面排雷（事实比对）**：先按段落/句子做实体归属切分（防同篇竞品参数跨厂串味）→ 声明抽取 → 单位归一（通用线性单位走 `pint`；单行业特殊规则如硅藻土「325 目 $\leftrightarrow$ 微米」与「全铁 `Fe2O3(%)` vs 酸溶铁 `mg/kg`」仅属可插拔 `diatomite` 行业词典配置，非底层算法；非标范围如「$-40 \sim 180^\circ\text{C}$」走范围解析器，无法解析标 `unparseable` 不误报幻觉）→ 数值容差比较 → 判定 `一致 / 冲突 / 事实卡未覆盖`（「未覆盖」不算幻觉）→ 对**事实冲突**与**负面立场**自动关联同一回答的引用 URL，精准输出「疑似误导信源清单」，指导定向纠错。只使用已核验事实卡。**门槛**：金标集 $\ge 50$ 条声明，冲突检出精确率 $\ge 0.85$。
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

**档案库防降权与五步破冷启动方案**：
- **域名起点破局**：严禁将静态页扔在零历史全新白板域名上守株待兔，优先选用**有正规建站收录历史的老备案域名**或直接挂在成熟老主站子目录下；
- **高权重外站引蜘蛛 + 主动秒推**：L2 平台（搜狐、知乎、百家号、1688）发稿时将 L1 档案页作为《完整牌号检测数据总表出处》挂引用外链；后台打通 **必应 IndexNow 秒推 API + 百度站长 API + 头条搜索站长主动推送**；
- **全网稀缺 HTML 结构化对比表**：专放同行只敢贴模糊图片、我方做成干净 HTML 代码表格的《国产 vs 进口牌号对标表》《分工况选型参数总表》，提升搜索引擎与大模型采纳权重；
- **严控上架质量防站群判罚**：每页须有高度差异化的企业独有信息，有效事实低于阈值（默认 10 条）强制 `noindex`；编译输出禁止残留未替换占位符或 `[待确认]` 字段；
- **AI 爬虫访问统计**：Nginx 托管读取访问日志，UA 表包含 Bytespider、Baiduspider、Sogou、YisouSpider、360Spider、PetalBot 及海外 AI 爬虫（UA 表进配置）。

#### 3.6.1 各主流 AI 平台信源偏好与发布格式差异化矩阵

各大主流大模型（DeepSeek、豆包、腾讯元宝、通义千问、百度文心）因底层检索索引与生态壁垒不同，对信源生态和内容格式呈现出截然不同的偏好，系统通过 `config/platform_preferences.yaml` 与交付物多态模版实现差异化分发：

| 目标 AI 平台 | 核心信源倾向与抓取生态 | 针对性分发渠道 | 推荐交付物形态代码 | 风格特征与要点 |
|---|---|---|---|---|
| **DeepSeek (V3 / R1)** | 学术论文、行业标准规范（GB/T、HG/T、JC/T）、技术白皮书、纯文本 Markdown 结构 | L1 档案库、知乎技术专栏、工业官网纯文本页 | `deepseek_spec` | **硬核技术白皮书与参数推导矩阵**：高信息密度、嵌入极限指标公差表、物理/化学排障推导机理，杜绝口水营销词。 |
| **字节跳动 · 豆包** | 字节高权发生态（今日头条、头条号、抖音图文资讯）、知乎问答、百家号 | 今日头条、知乎高赞、百家号、垂直自媒体 | `doubao_faq` | **场景痛点型 FAQ 与采购避坑指南**：以买家实际工况糟心问题切入（如浑浊、压差飙升），模块化 Q&A 一问一答，采购核对清单。 |
| **腾讯元宝 (混元)** | **微信公众号独家生态护城河**、腾讯新闻、搜狗百科、知乎 | 微信公众平台（企业认证公众号/行业自媒体）、腾讯企鹅号 | `yuanbao_wechat` | **公众号深度技术长文与标杆案例**：微信图文排版、第三方权威质检证明图片解析、标杆工厂实操交付复盘。 |
| **阿里通义千问 (Qwen)** | 阿里巴巴 1688 工业品买家圈、爱企查企业资质认证、阿里云社区、企业官网 | 1688 源头工厂详情页、企业官网技术子站 | `qianwen_b2b` | **B2B 源头工厂选型规格与履约保障书**：突出矿山储量、年产能、现货仓储、免费寄样流程与阶梯供货承诺。 |
| **百度文心一言 (百度搜索)** | 百度爱采购、百度百家号、百度文库、配置 IndexNow 的独立站 | 百度爱采购、百度百家号、配置 Schema.org 微数据的官网 | `baidu_jsonld` | **Schema.org 结构化问答与权威科普**：内嵌 FAQPage / Product 微数据，对齐爱采购技术参数。 |
| **全局 AI 爬虫 / 国际平台** | `llms.txt`、静态干净 HTML/Markdown、开放架构标准 | L1 自有企业 AI 档案库 | `directory_page` | **机器友好型 LLMs 目录**：零 JS 阻拦，单页完整聚合企业全部核验事实与标准。 |

> [!IMPORTANT]
> **短线 L2 + 长线 L1 双轨交付节奏**：签约前 1–3 个月，80% 火力主攻爱采购、百科、搜狐、公众号、抖音等高权重平台快速拿结果交差，同时反哺自有老域名档案总站；半年后总站权重养成，成为锁死续费的私家护城河。

### 3.7 弹性全渠道立体体检（支撑「按企业增减渠道」与「整体战略规划」）

不同中小企业的营销渠道重点存在显著差异，系统采用 **可插拔弹性渠道注册机制（`enabled_channels`）**：前期默认内置核心渠道矩阵（官网、主流 AI 平台、百度/搜狗搜索、1688/爱采购等 B2B 平台、百科/工商、微信公众号/视频号、知乎、抖音、自有 AI 档案子站），后台可按企业实际情况勾选增减，后续可平滑扩展小红书、招投标网、行业垂直站、外贸独立站等渠道，未启用渠道在前台自动隐藏。

| 体检面 | 检查内容（全自动真实抓取快照，严禁套话编造） | 输出 |
|---|---|---|
| 官网 | 可访问性（含 HTTP/HTTPS 自动回退）、`Crawl4AI` 抓取页数与渲染前后正文对比、TDK 重复、标题结构、JSON-LD 覆盖（`extruct`）、robots 对 AI 爬虫放行（`advertools`）、sitemap、移动端 | 硬伤清单 + 官网改造包 |
| 搜索/SEO | 品牌词与核心品类词的多引擎真实收录与排名快照（经本地 `SearXNG` 与搜索探测通道） | 收录现状与缺口 |
| B2B 平台 | 是否入驻目标高权平台（1688/爱采购/行业垂直网）、文字化规格完整度、与企业大脑事实是否一致 | 平台补全与文字化改造清单 |
| 百科/工商 | 百科词条、企查查等公开平台的成立年份/资质/经营范围与企业事实卡一致性 | 纠错清单 |
| 自媒体与短视频 | 公众号/视频号/知乎/抖音是否存在、活跃度及同行内容对标 | 分平台内容规划建议 |
| AI 可见度与同行底牌 | 3.1–3.5（含多模型逐题交叉对比、错参/负面排雷及同行霸榜网页 `Crawl4AI` 实测参数拆解） | 一键抢单诊断报告（四块实战真相） |

体检结果汇总为《网络营销整体规划书》（增值交付物），问题码字典进配置。

**全网 6 维体检一键聚合触发机制与前后台联动（消除未测死角）**：
- **痛点与重构原因**：旧版将体检入口深埋于管理员后台底层，且要求人工下拉逐个手动触发 6 次，前台界面长期呈现灰色的“未测”而无操作入口，导致用户体验割裂；
- **接口与联动设计**：
  - 后端提供统一聚合接口 `POST /api/v1/workspaces/{workspace_id}/audits/run-all`，自动按行业包（如 `diatomite` 的高权重 B2B 平台、国家标准与企业事实卡）秒级并行跑完 7 大维度（官网技术、SEO收录、B2B入驻、百科词条、工商口径、官方自媒体、内部流程）；
  - 前台「GEO 诊断」页的柱状图卡片右上角常驻挂载 `⚡ 一键全网 6 维体检` 按钮，用户在前台直接点击即可触发全量重测并实时就地刷新；
  - 后台「体检与采样」控制台顶部常驻一键补齐卡片，彻底消除“找不到体检入口”与“挨个手动填表”的交互痛点。

### 3.8 企业内部获客与跟进流程诊断（轻量，不做 CRM）
- **询盘数据诊断**：导入 CSV / Excel / 飞书多维表格，入库前自动脱敏，统计来源渠道分布、首次响应时长、跟进次数、转化标记与 AI 渠道占比。
- **内部流程诊断表**：记录客户线索分配机制、首次响应 SLA、销售-技术协作话术痛点、报价周期与复盘节点。
- **交付输出**：生成《获客流程优化建议与 SOP》（含表单增设「您通过哪个渠道/AI 了解到我们」字段建议、响应时效改造、高频技术问题销售话术库），同时将销售常见问题反哺问题挖掘与 FAQ。**不自研 CRM**，需要时对接客户已有工具或推荐成熟产品。

### 3.9 三层弹性内容合规闸门与预算闸门
- **三层弹性内容机制与精准合规闸门（废除死锁 PDF 手册）**：
  1. **80% 行业通用工程干货层（完全放开）**：工艺机理、选型逻辑、故障排查、国标通用要求可直接结合行业知识深度撰写，无需强迫先上传 PDF 手册；
  2. **无手册 3 分钟极速建档**：支持手工表单/口头录入主推型号、产区、核心工况与已有资质即可开干；
  3. **20% 涉法硬红线层（精准拦截）**：发布前强制检查广告法绝对化禁用词表（「最」「第一」「国家级」等，配置文件）、拦截伪造证书编号、编造虚假合作客户、乱写未核实极限承诺值及残留 `[待确认]` 占位符（未测新工况自动采用*“支持按具体工况提供实验室小试与定向寄样验证”*合规话术覆盖）；按 `asset_type` 差异化配置 AIGC 标识（纯机器结构化代码文件 `JSON-LD`/`robots.txt`/`sitemap.xml`/`catalog.json` 不注入破坏语法的自然语言文本）。输出 `compliance_report`。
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
| 1 | `workspaces` | `name` VARCHAR(128), `industry_pack` VARCHAR(64), `tier` ENUM('audit','managed','exclusive'), `is_exclusive` BOOL, `exclusive_scope` JSON, `monthly_budget_cny` DECIMAL(10,2), `contact_hook` JSON（全局可配置联系与分工况领样暗号钩子）, `whitelabel_config` JSON（扩展承载企业级 `enabled_channels` 弹性渠道开关、市场定位及贝叶斯自适应权重快照，守住 21 表封顶红线） | 租户根表；`idx_ws_industry` |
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

### 5.1 技术栈（内部自用 · 实战效果第一）

| 层 | 选型 | 许可（供未来商业化备查） | 说明 |
|---|---|---|---|
| 后端 | Python 3.11+、FastAPI、SQLAlchemy 2.0、Alembic、Pydantic v2 | MIT/BSD | SQLite 起步，一键切 PostgreSQL |
| LLM 接入 | LiteLLM + Instructor | MIT | 统一通道抽象 + 结构化输出 |
| 任务队列 | Huey（独立 SQLite 后端 `huey.db`） | MIT | 轻量异步任务（与业务库 `geo.db` 分离防锁） |
| 官网抓取与逆向 | `Crawl4AI`、开源版 `Firecrawl`、Trafilatura、httpx | Apache/AGPL/BSD | 动态网页渲染对比截图、竞品霸榜正文一键剥离 |
| 元搜索探测 | `SearXNG`（本地自托管聚合搜索） | AGPL-3.0 | 零接口费并发抓取多引擎搜索结果、长尾词与外链摸底 |
| 资料解析 | `MinerU` / `marker`（主力高精度解析）、Docling、RapidOCR、python-docx | AGPL/GPL/MIT/Apache | 顶级中文双栏画册、跨页合并表格、盖章歪斜扫描件解析 |
| 结构化/SEO | extruct、advertools | BSD/MIT | JSON-LD 与 robots 自动化体检 |
| 匹配/单位 | jieba、rapidfuzz、pint | MIT/BSD | 中文分词、模糊匹配与通用工业单位换算 |
| 统计 | statsmodels、numpy | BSD | Bootstrap / Wilson 区间与 MDE 计算 |
| 蓝海管线 | `RSSHub`、`changedetection.io`、`SearXNG`、KeyBERT、BERTopic、OpenAlex API | AGPL-3.0 / Apache-2.0 / MIT / CC0 | 信号采集、关键词与动态主题聚类 |
| 模板/报告 | Jinja2、WeasyPrint（内嵌思源字体） | BSD | HTML 静态编译 + 高颜值 PDF 报告导出 |
| 前端 | React + Vite + TS、Ant Design 5、ECharts | MIT/Apache | 极简现代 7 栏工作台 |
| C 端校准插件 | 浏览器扩展（只读取当前页面 DOM，由本人手动触发） | 自研 | 配合手动粘贴+截图兜底 |
| 测试 | pytest、vcrpy、Playwright（E2E） | MIT/Apache | 纯逻辑单测 + fixtures 回归 + E2E |

> [!NOTE]
> - **内部自用解除开源协议限制（效果第一）**：本工作台现阶段为内部自用与效果验证系统（非对外售卖源码，未来商业化另行改版），**已全面废除**对 GPL / AGPL 等开源协议的禁用限制，鼓励直接集成 `MinerU`、`marker`、`SearXNG`、`Crawl4AI`、开源版 `Firecrawl`、`RSSHub` 等 GitHub 实战最强开源组件，仅注明协议供未来商业化备查。
> - **依赖分阶段按需构建**：为避免首阶段构建 10GB+ 巨型镜像阻塞开发环境，Python 依赖拆分为基础核心依赖（`requirements/base.txt`）与重型模块依赖（`MinerU`/`marker`/`Crawl4AI`/`BERTopic` 等按需通过独立容器或增量环境启用）。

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
| 系统与工作区 | `GET /health`、`GET /system/admin-overview`、`PUT /system/banned-words`、`POST/GET /workspaces`、`PATCH /workspaces/{id}/channels`、`GET /workspaces/{id}/conflict-check`、`POST/GET /workspaces/{id}/entities` |
| 资料与事实 | `POST /workspaces/{id}/documents/upload`、`POST /documents/{doc_id}/parse`、`GET/PATCH /workspaces/{id}/facts`、`POST /workspaces/{id}/facts/export-signoff` |
| 体检与流程 | `POST /workspaces/{id}/audits/run`、`GET /workspaces/{id}/audits`、`POST /workspaces/{id}/inquiries/import`、`GET /workspaces/{id}/process-diagnosis` |
| 蓝海情报 | `GET /signals/providers`、`POST /signals/fetch`、`GET /signals`、`POST /signals/topics/analyze`、`GET /signals/topics`、`POST /workspaces/{id}/blue-ocean/analyze`、`GET /workspaces/{id}/opportunities`、`PATCH /workspaces/{id}/opportunities/{card_id}`、`POST /workspaces/{id}/opportunities/{card_id}/promote-questions`、`POST /blue-ocean/industry-report` |
| 问题库 | `POST /workspaces/{id}/questions/mine`、`POST /workspaces/{id}/questions/cluster`、`POST /workspaces/{id}/question-sets/freeze` |
| 实测与校准 | `POST /workspaces/{id}/runs/estimate`、`POST /workspaces/{id}/runs`、`GET /runs/{run_id}`、`POST /calibration/capture` |
| 判定与指标 | `POST /runs/{run_id}/judge`、`GET /workspaces/{id}/oa-home`、`GET /workspaces/{id}/metrics/overview`、`GET /workspaces/{id}/metrics/diff`、`GET /workspaces/{id}/metrics/timeline`、`POST /workspaces/{id}/reports/visibility-audit`、`GET /workspaces/{id}/reports/grab-order`、`GET /workspaces/{id}/reports/grab-order/html`、`POST /workspaces/{id}/reports/monthly-assessment` |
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

### 6.1 「白卡分组左栏导航 + 21 表真骨架实操右栏 + 超管控制后台」唯一定型交互架构

> **视觉与反造假铁律**：
> 1. **左侧边栏（固定宽 `256px`）**：采用独立白底圆角分组卡片式布局（浅灰底上浮独立白卡，顶部蓝色 `G` 品牌标与当前客户工作区蓝底高亮切换卡，每组带 `00` / `01–03` / `04–06` / `07–08` / `09–10` 编号胶囊、线性图标盒与真实待处理数字角标）；**左下角常驻「实时引擎健康与月度预算状态卡」**（秒级并发探活显示阿里百炼联网、`SearXNG`、`Crawl4AI`、画册 OCR 在线状态及真实 API 已用金额，严禁阻塞超时或写死“演示数据”）。
> 2. **右侧主操作区**：100% 直连第四章 21 张数据库表与第一版核心 Service，**严禁新建平行假文件架空原骨架，严禁前端写死任何 SVG 折线/雷达图坐标，严禁多平台共用死字符串拼接模板**。

#### 1. 操作前台（5 大卡片分组 · 10 个闭环实操页）
- **【总览 `00`】**
  - **00 工作台首页（`home`）**：老板 3 秒直击死穴（① 非品牌采购词下 AI 丢单原话现场还原；② 官网 2 层深爬抓出的常识错字/广告法违禁词/死图片硬伤报警；③ 实施员优先抢单待办总单，点 `去解决 →` 带参数直跳对应实操页；④ 我方 vs 真同行 AI 推荐份额对比）。
- **【发现 `01–03`】**
  - **01 企业数字家底（`brain`）**：绑定 `fact_cards`、`source_documents` 与 `whitelabel_config.correction_memories`。支持官网 2 层栏目穿透深爬 + 顺藤摸瓜抓页面挂载的官方 1688 旺铺 + 视觉大模型/OCR 读取图片参数表 + 大模型结构化提纯初填 70% 真实家底，同时输出网上缺失的核心字段清单供人工 3 分钟补齐核验锁死（含企业概况、产品规格表、进口平替对照表、资质证书库、官网内页原文预览抽屉、业务边界规则）。
  - **02 采购词与痛点库（`keywords`）**：绑定 `questions` 与 `question_sets`。分为**【买前寻源比价词】**（真实产品词根 × 百度/1688/搜狗下拉联想，严禁拿企业名硬拼！）与**【用中工艺排障痛点词】**（`SearXNG` 行业问答排障帖 + 脱敏询盘提取）双栏视图；经角色意图漏斗与大模型语义质检剔除字典/无关废词，支持勾选一键冻结考核词库（自动配比对照组）。
  - **03 行业行情与蓝海（`radar`）**：直接绑定 `market_signals`、`signal_topics`、`opportunity_cards` 与 `evidence_items`（接通 `signal_service` + `topic_service` + `opportunity_service`）。提供信号源选择与实时拉取操作栏，基于真实按周文档计数绘制热度斜率（无真数据时诚实引导拉取，严禁画假公式折线），输出带双证据 URL 与本厂能力匹配度的《蓝海机会卡》。
- **【诊断 `04–06`】**
  - **04 AI 监测与排雷（`monitor`）**：直接绑定 `monitoring_runs`、`answer_records`、`answer_mentions`、`citations`。① **主力批量联网采集归位**：选冻结词库与模型通道 → 展示预估花费与 MDE → 一键发起多模型联网批量采样并自动跑实体/错参交叉判定；② **C 端插件校准闭环**：`runs` 接口返回完整 `channel_key` 与 `channel_name`，插件免填回传立即点亮状态并支持查看原文与截图，附低置信度人工复核入口；③ **真 AI 引用网站排行榜（Citation Map）**：仅统计非品牌采购题下 AI 回答真实引用的 `citations` 域名与热帖 URL；④ 错参/负面左右红绿对照排雷（定位祸首 URL，一键跳内容车间写澄清稿）。
  - **05 全网阵地体检（`audit`）**：绑定 `presence_audits`。官网展示 5 项白盒硬指标得分与错字/违禁词/死图片内页证据；其余主流 B2B/自媒体/百科经 `SearXNG` 按独立语法精准检索，**透明展示本次搜索词与真实命中 URL**。
  - **06 同行拆解对比（`competitors`）**：绑定 `entities(role='competitor')`、`answer_mentions` 与 `competitor_watches`。① 顶部切换任意采购问题，**真实动态查询并刷新该题下各 AI 推荐的同行位次、原话摘录与引用链接**；② 同行名单严格排除我方名称子串与黄页死链，通过 `Crawl4AI` + 大模型抓取真同行官网初填《同行综合实力对比矩阵》，支持自定义表头与人工修订锁死；③ 粘贴同行高排名文章一键剥离结构与参数盲区；④ 对接 `changedetection.io` 监控同行关键页变动 Diff。
- **【执行 `07–08`】**
  - **07 分平台内容车间（`content`）**：绑定 `generated_assets` 与 `config/platform_preferences.yaml`（**物理废除死字符串模板生成器**）。顶部**下拉选择词库问题 + 多选勾选本厂已核验 `FactCard` 参数/平替卡 + 勾选同行盲区**；右上角提供 **「🔧 查看/微调本平台 AI 写作提示词（Prompt）与结构规则」** 抽屉；调用大模型生成高信息密度工程干货（DeepSeek 参数推导表、微信公众号内联样式直贴富文本、豆包 150–250 字自包含 Q&A 卡片、1688 顶部纯文字规格块、百度内嵌 `FAQPage` JSON-LD 微数据 HTML、抖音分镜口播稿、小红书图文分镜），强制经 `compliance_gate.py` 校验。
  - **08 基建整改与台账（`execution`）**：绑定 `SiteFixPackAssetGenerator` 与 `action_logs`。① **官网傻瓜成品工具**：一键吐出填好本厂真实参数的**纯文字 HTML 规格表格代码、修正后页面 TDK 与简介、`Schema.org JSON-LD` 代码块、`robots.txt`、`llms.txt` 与 `catalog.json`**，复制粘贴即用；② **发布工单与收录引用台账**：回填外发 URL，经 `SearXNG` 查收录并在复测后同步 AI 引用命中；展示后台已托管上线的企业官方数字档案页预览链接与专属领样暗号。
- **【验证 `09–10`】**
  - **09 前后效果对比（`results`）**：直接绑定 `/metrics/diff` 与 `/metrics/timeline`。选择基线批次 vs 复测批次，逐题左右并排高亮对比 AI 完整原话差异，并在真实多轮复测曲线上叠加 `action_logs` 动作日期竖线（仅有单轮基线时诚实展示首轮原话存证与待复测提示，折叠区收起对照组 DiD 统计明细）。
  - **10 项目交付报告（`reports`）**：绑定真实诊断与考核生成器，一键预览并打印导出《接地气版一键抢单诊断报告（四块实战真相，HTML/PDF）》、《月度效果考核复盘报告》与《行业增量机会月报》。

#### 2. 系统超管控制后台（右上角 `⚙️ 系统管理后台` · 5 大独立控制塔）
1. **企业诊断档案大厅与专属客户端开关**（搜索筛选全部企业、级联物理删除测试脏工作区、生成 `?client_token=` 客户专属端链接）；
2. **企业主体、正负向别名与赛道排他冲突管理**（防同名他厂串味、排他保护扫描）；
3. **L1 托管官方数字档案子站（`directory/`）总控台**（一键静态编译档案页与 `catalog.json`、搜索引擎主动秒推、停费一键降级剥离联系方式或 410 下线、导入真实 Nginx 访问日志统计 AI 蜘蛛来访）；
4. **采集容器、大模型通道与月度费用账本**（实时探活 `SearXNG` / `Crawl4AI` / `changedetection` / `RSSHub` / OCR、通道指纹与月度 API 账单闸门）；
5. **分平台默认 Prompt 配方、跨行业知识包与全局违禁词库**（可视化编辑 `platform_preferences.yaml`、行业词典与广告法禁用词）。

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

## 八、实用合规底线（放开 80% 干货 · 守住 20% 涉法红线）

| 风险 | 规则 |
|---|---|
| 广告法与涉法硬红线 | 拦截广告法绝对化禁用词；严禁伪造不存在的证书编号、编造虚假合作客户、乱写未核实极限承诺值；未测新工况统一以“支持实验室小试与定向寄样验证”安全话术覆盖 |
| 三层弹性内容源 | 80% 行业通用工艺机理/选型/排障干货完全放开撰写，支持无 PDF 手册 3 分钟表单快速建档；不再强迫所有内容 100% 死锁 PDF 事实卡 |
| AIGC 标识 | 按实际发布平台与交付物类型灵活配置显式标识（机器结构化代码文件不注入破坏语法的自然语言文案） |
| 证书有效期 | 客户证书过期自动停用并拦截引用，避免误发过期资质引发法律纠纷 |
| 平台协议 | 不自动化登录或爬取 AI 网页；C 端插件只在本人手动操作时读取当前页面 |
| 数据与隐私 | 询盘脱敏后入库；竞品客户数据硬隔离；API Key 加密存储；SQLite 定期备份 |
| 开源许可（内部自用） | 内部自用测试期**不设 GPL/AGPL 开源协议限制**，优先选用 GitHub 效果最强的开源工具（仅记录协议供未来商业化改版备查） |
| 主体与备案 | L1 档案库优先采用有正规收录历史的老备案域名 |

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
5. 新增依赖前检查 5.1 是否已有同类；内部自用期以实战效果第一为原则，解除 GPL/AGPL 限制，仅在汇报中写明许可证供未来商业化备查。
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
| `MinerU` / `marker` | 开源 | 复杂中文双栏画册、跨页表格与盖章扫描件高精度解析转 Markdown | AGPL-3.0 / GPL（内部自用不设限） |
| `SearXNG` | 开源 | 本地自托管多引擎聚合元搜索（零成本体检、长尾词与外链摸底） | AGPL-3.0（内部自用不设限） |
| `Crawl4AI` / 开源版 `Firecrawl` | 开源 | 无头浏览器动态网页渲染对比、竞品霸榜正文一键剥离 | Apache-2.0 / AGPL-3.0 |
| RSSHub / changedetection.io | 开源 | 信号采集与页面变化监控 | AGPL-3.0 / Apache-2.0（内部自用不设限） |
| KeyBERT / BERTopic | 开源 | 关键词与动态主题聚类 | MIT |
| OpenAlex | 开放数据 | 论文趋势 | CC0 |
| MediaCrawler | 开源 | 社媒公开数据抓取原理参考 | 非商业许可（内部测试参考，商业化另行替换） |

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
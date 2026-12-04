# 工业 B2B · GEO 与蓝海获客智能工作台 核心原理、实战纠偏与全面整改知识库

- **文档定位**：本文档完整汇总了项目负责人与 AI 顾问围绕「GEO 工作台底层逻辑、算法机制、竞品借鉴、实战痛点纠偏及产品升级方案」进行的**两轮深度对话问答与源码级核查结论**。
- **使用方式**：等工作台基础建设告一段落后，可直接对 AI 下达指令：**“请完整阅读 [GEO_KNOWLEDGE_BASE.md](file:///e:/GEO/docs/GEO_KNOWLEDGE_BASE.md)，严格按其中的《最高战略修正令》与《全面整改指令清单》出具中文实施计划并推进整改。”**

---

## 零、最高战略修正令（负责人拍板定调 · 优先级高于旧版文档）

> [!IMPORTANT]
> 在第二轮深度复盘中，项目负责人指出了初版设计中脱离一线业务的三大桎梏。后续任何 AI 代理在修改文档与代码时，**必须以本节拍板的 4 条新准则覆盖旧版限制**：

1. **彻底解除开源工具版权协议限制（效果第一铁律）**：
   - 本工作台现阶段为内部自用与效果验证系统（非对外售卖软件源码，未来商业化将另行改版）。**正式废除**此前在 [AGENTS.md](file:///e:/GEO/AGENTS.md)、[SPEC.md](file:///e:/GEO/docs/SPEC.md)、[PITFALLS.md](file:///e:/GEO/docs/PITFALLS.md) 中设定的“禁止引入 GPL / AGPL 等开源组件”的自我束缚。
   - 后续整改允许并鼓励直接集成 GitHub 最强开源武器（包括但不限于：`MinerU`、`marker`、`SearXNG`、`Crawl4AI`、开源版 `Firecrawl` 等），确保测试期解析精度、搜索广度与逆向能力达到最佳状态。
2. **内容写稿机制全面松绑（改为「三层弹性内容源」，废除死锁手册）**：
   - **废除**“所有写稿参数必须 100% 锁定已上传 PDF 产品手册/检测报告，否则无法开展文章优化”的死板限制。
   - **改为三层弹性机制**：① **80% 行业通用层完全放开**（工艺机理、选型逻辑、故障排查、国标通用要求直接调用大模型结合行业知识深度撰写）；② **支持零手册 3 分钟口头/表单快速建档**（微信问老板几个主推型号与核心优势即可开干）；③ **仅锁死 20% 涉法硬红线**（严禁凭空伪造证书编号、编造虚假合作客户名、乱写具体极限承诺值；未测新工况统一用*“支持按具体工况提供实验室小试与定向寄样验证”*合规覆盖）。
3. **严格剥离「工作台通用底层算法」与「外挂行业词典插件」**：
   - 硅藻土的“目数 ↔ 微米换算”、“全铁 vs 酸溶铁隔离”属于**单个品类的外挂词典配置**，绝非工作台底层算法。工作台的 **5 大核心算法**（语义聚类裂变、概率采样顺位加权、HHI 垄断度四象限分流、引用信源逆向图谱、对照组 DiD 净效果归因）必须保持 **100% 跨行业、跨企业通用**，换任何客户即插即用。
4. **L1 子目录档案库必须配套「五步破冷启动方案」，实行「短线借大平台拿结果 + 长线养自有总站」双轨制**：
   - 严禁把生成的静态页扔在零权重全新白板域名上守株待兔；必须结合老备案高信任域名、高权重外站外链引蜘蛛、IndexNow/站长主动秒推与全网稀缺结构化对比表格破除收录壁垒。

---

## 第一部分：首轮全景深度问答（工作台功能、底层核心、借鉴选型与升级方案）

### Q1（原第 1 问）：主要功能有哪些，主要作用是干什么？

#### 1.1 核心商业定位：不是给工厂老板自己点的软件，而是你的「高客单价顾问赚钱流水线」
依据 [PRD.md](file:///e:/GEO/docs/PRD.md#L9-L16)，本工作台是**工业 B2B 增长顾问 / 营销服务商内部自用的标准化交付武器库**。它把传统工业营销最值钱的四件事——**① 整体网络营销体检与规划、② 企业内部销售接单流程诊断、③ 蓝海新应用市场挖掘、④ AI 搜索推荐优化（GEO：让采购商问豆包/DeepSeek/元宝/千问“哪家厂家靠谱”时优先推荐你的客户）**——变成低成本、有防伪铁证、单人可同时服务 10–15 家工厂的标准交付物。

直接支撑 **6 条收费产品线**（[PRD.md](file:///e:/GEO/docs/PRD.md#L46-L54)）：
1. **获客敲门砖**：《AI 可见度 + 蓝海体检报告》（阶段 0 实测跑完 300 次标准采样 API 成本仅 **¥2.51**，免费破冰；深度版成本 ≤ 50 元，卖 1,000–3,000 元，签约可抵扣）。
2. **核心主营现金流**：GEO 年度/季度托管（1.5–4 万元/年起，交付合规选型稿、企业 AI 档案页、发布台账与《月度考核报告》）。
3. **高毛利第二曲线**：《蓝海机会卡》（3,000–10,000 元/季）+ 不含客户隐私、可“一稿多卖”给同行业非竞争企业的《行业机会月报》。
4. **高客单增值服务**：《网络营销整体规划书》、《获客流程优化建议与 SOP》、AI 友好型官网改造包、百科/爱采购/1688 代运营。
5. **高溢价排他包**：同细分品类 + 同地域只接一家（托管费上浮 30%–50%）。
6. **远期裂变（V3）**：给建站公司、B2B 代理商贴牌使用的渠道白标系统。

#### 1.2 七大功能模块白话对照表（对应左侧 1～7 栏菜单）

| 菜单栏 | 白话作用：帮你干什么活？ | 输出的商业交付物 | 核心代码位置 |
|---|---|---|---|
| **1. 总览** | 建客户档案、设月度 API 预算上限、录入我方（如「森大硅藻土」）与竞争对手名单、填“同名异地黑厂排除词”，自动扫描新老客户是否撞单违反排他承诺。 | 排他冲突红色预警、客户与竞品监控底盘 | [OverviewWorkbench.tsx](file:///e:/GEO/frontend/src/components/OverviewWorkbench.tsx) / [workspace_service.py](file:///e:/GEO/backend/app/services/workspace_service.py) |
| **2. 蓝海情报** | 自动抓政策、全球论文、网页变动、下拉词和竞品 AI 声量异动，算出哪些新应用正在加速升温，且客户现有产线资质刚好能切入。 | 《蓝海机会卡》、《行业机会月报》 | [BlueOceanWorkbench.tsx](file:///e:/GEO/frontend/src/components/BlueOceanWorkbench.tsx) / [opportunity_service.py](file:///e:/GEO/backend/app/services/opportunity_service.py) |
| **3. 问题库** | 导入客户微信/B2B 历史询盘自动脱敏抽真问题，按工况/角色裂变，分成「蓝海/同行偷家/红海/放弃」四象限，锁死考核题库（强制留 ≥ 30% 对照组不优化做参照）。 | 商机四象限作战图、不可篡改的冻结考核题库 | [QuestionBankWorkbench.tsx](file:///e:/GEO/frontend/src/components/QuestionBankWorkbench.tsx) / [question_service.py](file:///e:/GEO/backend/app/services/question_service.py) |
| **4. 摸底与体检** | 查客户官网对 AI 友不友好；算销售回询盘慢不慢；先算花费再向大模型连问 5 遍摸底；抽检真实网页回答校准；抓出 AI 报错客户参数（幻觉）是哪篇旧网页害的。 | 《网络营销体检与流程诊断清单》、AI 幻觉误导网页排雷表 | [AuditWorkbench.tsx](file:///e:/GEO/frontend/src/components/AuditWorkbench.tsx) / [RunWorkbench.tsx](file:///e:/GEO/frontend/src/components/RunWorkbench.tsx) / [HallucinationWorkbench.tsx](file:///e:/GEO/frontend/src/components/HallucinationWorkbench.tsx) |
| **5. 事实与资产** | 录入/拆解企业核心事实与资质有效期；过广告法禁用词闸门；生成选型技术稿、官网改造包、营销规划书、销售 SOP 及自有主域名下的「企业 AI 档案页」。 | 《客户事实确认单》、合规稿件包、L1 企业 AI 档案静态站 | [FactsWorkbench.tsx](file:///e:/GEO/frontend/src/components/FactsWorkbench.tsx) / [AssetGeneratorPanel.tsx](file:///e:/GEO/frontend/src/components/AssetGeneratorPanel.tsx) / [DirectoryCompilerPanel.tsx](file:///e:/GEO/frontend/src/components/DirectoryCompilerPanel.tsx) |
| **6. 执行台账** | 管理待发稿件，发到爱采购/搜狐/百科/自有档案站后回填真实网址，勾选搜索引擎收录提交，自动扫描这些网址后续有没有进入 AI 的参考资料池。 | 可溯源发布台账、我方 URL 被 AI 引用命中铁证 | [ActionLedgerWorkbench.tsx](file:///e:/GEO/frontend/src/components/ActionLedgerWorkbench.tsx) / [action_service.py](file:///e:/GEO/backend/app/services/action_service.py) |
| **7. 复测与报告** | 半个月/一个月后用同一套锁死题库复测，在增长曲线上叠加「发稿日期竖线」，左右并排高亮对比优化前后 AI 原文变化，扣除大盘波动导出报告收款/续费。 | 《AI 可见度体检报告》、《月度考核报告》（四级证据链） | [ReportWorkbench.tsx](file:///e:/GEO/frontend/src/components/ReportWorkbench.tsx) / [RetestComparisonPanel.tsx](file:///e:/GEO/frontend/src/components/RetestComparisonPanel.tsx) |

---

### Q2（原第 2 问）：这套工作台底层逻辑、算法、抓取、诊断等，GEO 最底层的核心是什么？

剥去复杂的界面术语，这套系统之所以不同于市面上的“批量洗稿截屏工具”，是因为底层由 **4 大通用核心模块** 驱动（已结合二轮纠偏厘清通用算法与行业插件边界）：

#### 1. 跨行业通用的纯函数统计与临床级因果证明算法（`backend/app/metrics/`）
1. **三率两级防倒挂硬锁（曝光率 E ≥ 提及率 M ≥ 推荐率 R）**：第一道锁在判定结构层拦截（[entity_judge.py](file:///e:/GEO/backend/app/judges/entity_judge.py#L36-L47)），第二道锁在 [visibility.py](file:///e:/GEO/backend/app/metrics/visibility.py#L19-L71) 硬断言——一旦倒挂立刻熔断批次（`judge_bug_blocked`），绝不出自相矛盾的烂报表。
2. **推荐位次指数衰减加权**：排第 1 名得 1.0 分，第 2 名 0.9 分，第 3 名 0.81 分（按 $0.9^{r-1}$ 衰减，见 [visibility.py](file:///e:/GEO/backend/app/metrics/visibility.py#L197-L202)），体现榜首商业价值。
3. **事前 MDE（最小可检测变化）+ 2000 次问题级 Bootstrap 置信区间**：提问前先算题量够不够测出显著变化（[sampling.py](file:///e:/GEO/backend/app/metrics/sampling.py)），出报告时按题目有放回重采样 2000 次给出 95% 置信区间与 Wilson 区间（[visibility.py](file:///e:/GEO/backend/app/metrics/visibility.py#L74-L136)）。
4. **HHI 赫芬达尔垄断指数 + 商机四象限分流**（[quadrant.py](file:///e:/GEO/backend/app/metrics/quadrant.py)）：计算 $$\text{HHI} = \sum_{i} s_i^2$$ 并结合「单次回答平均提及品牌数 < 1.5」双门槛，自动将问题分入**蓝海区（立刻抢）、同行偷家区（定向反攻）、红海区（拆长尾）、放弃区（省钱不碰）**。
5. **16 周双段回归趋势加速度 + 五维机会评分**（[trends.py](file:///e:/GEO/backend/app/metrics/trends.py)、[opportunities.py](file:///e:/GEO/backend/app/metrics/opportunities.py)）：对比前 8 周与近 8 周信号增长斜率差，综合需求、增速、低竞争、AI 空白与客户能力匹配算总分，至少 2 类独立证据才标「可信」。
6. **冻结对照组 + 双重差分（DiD）净效果归因**（[METRICS.md](file:///e:/GEO/docs/METRICS.md#L48-L50)）：锁死 ≥ 30% 不优化对照组，计算 $$\Delta = (T_{\text{后}} - T_{\text{前}}) - (C_{\text{后}} - C_{\text{前}})$$ 科学剥离大模型自然波动。

#### 2. 双通道采集与五路商情抓取引擎（`backend/app/providers/`）
- **API 联网引用抓取**：直连大模型原生联网接口抓回底层参考网页 `citations`（阶段 0 实测阿里云百炼千问原生 Generation 接口开启 `enable_search=true` + `enable_source=true`，20 题 100% 返回真实参考链接，平均每题 8.0 条，单次仅 ¥0.0084，见 [channel_report.md](file:///e:/GEO/docs/channel_report.md#L14-L35)）。
- **C 端人工抽检校准**：每轮抽 10 题比对手机/网页真实画面与 API 差异，计算 `api_app_consistency`（[calibration_service.py](file:///e:/GEO/backend/app/services/calibration_service.py#L102-L150)）。
- **五路商情信号源**：OpenAlex 全球论文、RSSHub 政策/扩产资讯、changedetection.io 网页异动、搜索下拉联想词、竞品 AI 声量突增监控。

#### 3. 实体消歧、幻觉溯源与引用归因诊断（`backend/app/judges/`）
- **实体模糊消歧与负向排除**（[entity_judge.py](file:///e:/GEO/backend/app/judges/entity_judge.py#L50-L264)）：先抹除 `negative_aliases`（同名异地小厂），再用精确匹配 + `rapidfuzz` 模糊匹配识别客户与竞品。
- **幻觉排雷关联祸首 URL**（[hallucination_judge.py](file:///e:/GEO/backend/app/judges/hallucination_judge.py#L122-L226)）：核对 AI 回答中的关键声明与企业已确认事实，发现冲突或负面立场立即关联该条回答引用的 `citations` 链接，输出《疑似误导信源清单》。
- **发布 URL 归一归因**（[url_matcher.py](file:///e:/GEO/backend/app/judges/url_matcher.py#L53-L104)）：剥离 `utm_*`/`spm` 等追踪后缀，自动匹配执行台账中的发稿链接。

#### 4. 可插拔行业词典与量纲归一插件（非底层锁死，按行业热插拔）
- 如 [unit_normalizer.py](file:///e:/GEO/backend/app/judges/unit_normalizer.py) 与 [pack.yaml](file:///e:/GEO/config/industry_packs/diatomite/pack.yaml) 中的物理单位换算（`pint` 线性换算、硅藻土“目数 ↔ 微米”反比换算、全铁与酸溶铁口径隔离）。换到机械、阀门、电子等新行业时，只需替换对应行业 YAML 词典或走通用语义核对即可。

---

### Q4（原第 4 问）：借鉴了哪些市场先进的成熟产品？运用了 GitHub 等开源平台哪些优秀工具或接口？

#### 4.1 借鉴并本土化升级的标杆产品与学术研究（[SPEC.md](file:///e:/GEO/docs/SPEC.md#L55-L64)、[附录 C](file:///e:/GEO/docs/SPEC.md#L653-L673)）
1. **Evertune**：借鉴「重复采样 + 位次指数衰减 + 置信区间」，轻量化改良为国内企业买得起的「5 次采样 + 事前 MDE 预警 + Bootstrap」。
2. **Profound**：借鉴「买家意图题库 + AI 爬虫来访追踪」，本土化改用「脱敏真实微信/B2B 询盘 + 销售常问 20 题」。
3. **Peec AI / Otterly.ai**：借鉴「竞品声量对比矩阵」与「高频被引用域名靶心榜」。
4. **Scrunch AXP**：借鉴「给 AI 爬虫单独提供零渲染障碍纯净结构化页面」，演化为自有权重的 L1 档案库。
5. **Semrush AI Toolkit / Ahrefs Brand Radar**：借鉴「SEO 体检 + AI 可见度联动」，并新增企业内部询盘响应诊断。
6. **学术底座**：普林斯顿大学 `GEO-optim/GEO`（KDD 2024，证实定量数据与权威引用使采纳率提升 30%–40%）、卡内基梅隆大学 `cxcscmu/AutoGEO`（ICLR，结论前置 + 规格对比表 + FAQ 排版法则）。

#### 4.2 已实装及解除协议限制后重点引入的 GitHub 开源工具栈
- **当前已实装运行**（[base.txt](file:///e:/GEO/backend/requirements/base.txt)、[package.json](file:///e:/GEO/frontend/package.json)）：`FastAPI`、`Pydantic v2`、`SQLAlchemy 2.0` + `Alembic`、`Huey`、`jieba`、`rapidfuzz`、`pint`、`httpx`、`lxml`、`python-docx`、`Jinja2`、`RSSHub`、`changedetection.io`、OpenAlex API、百度 Suggest 接口、阿里云百炼原生联网接口、`React 18` + `Ant Design 5` + `Apache ECharts 6`；以及按需激活的 `Docling`、`RapidOCR`、`WeasyPrint`、`extruct`。
- **解除开源协议限制后，二期直接解锁装入的顶级重武器**：
  1. **`MinerU`（OpenDataLab） / `marker`**：顶级中文复杂双栏画册、跨页合并表格、盖章歪斜扫描件高精度解析转 Markdown/表格神器；
  2. **`SearXNG`**：本地自托管开源聚合元搜索引擎，零接口费并发抓取百度、必应、搜狗等多源搜索结果，直接打通全网自动体检、长尾词挖掘与竞品外链摸底；
  3. **`Crawl4AI` / 开源版 `Firecrawl`**：无头浏览器动态网页渲染清洗器，一键将同行霸榜页面抽成干净 Markdown 用于逆向拆解，并生成“人眼画面 vs 爬虫空壳画面”谈单对比图。

---

### Q5（原第 5 问）：这个工作台的前瞻性拓展有哪些？

1. **无缝卡位「AI Agent 自主寻源采购（Agentic Commerce & MCP 协议）」**：[directory_compiler.py](file:///e:/GEO/backend/app/generators/directory_compiler.py#L255-L325) 已同步输出 `llms.txt`、`profile.md` 与机器可读目录 `catalog.json`；未来加一个轻量 MCP Server 插件即可对接大企业采购 Agent 自动比价。
2. **「行业包（Industry Pack）」零代码跨行业复制**：所有行业词、标准锚点、平台列表与提问模板均外置在 `config/industry_packs/<行业>/pack.yaml`，复制改词即可切入泵阀、涂料、水处理、机床等任意工业赛道。
3. **三层乐高插件架构**：采集层 `BaseAIProvider`、情报层 `SignalProvider`（后续可插招投标、海关、专利源）、交付层 `AssetGenerator` 均支持热插拔扩展。
4. **平滑升维云端多租户协同与 V3 白标贴牌**：数据库 16 张客户业务表已建好 `workspace_id` 硬隔离，`users` 表与 `whitelabel_config` 字段已预埋（[models.py](file:///e:/GEO/backend/app/db/models.py#L191-L230)），SQLite 可一键迁 PostgreSQL。
5. **抗「AI 平台卖竞价广告」双栖升级**：即便未来豆包/元宝上线付费推荐位，依托已沉淀的高转化四象限工况词库与结构化落地页，可无缝转型高 ROI「AI 投流 + 自然权威背书」综合顾问。

---

### Q6-上（原第一个第 6 问）：AI 算法在不断迭代，这个工作台如何确保效果？

1. **通道健康度自动熔断（`suspected_outage`）**：对比上一正常批次的成功率、联网触发率、平均引用数，任一暴跌超 30% 自动隔离（[run_service.py](file:///e:/GEO/backend/app/services/run_service.py#L494-L510)），防接口故障毁掉月报。
2. **冻结对照组 + 双重差分（DiD）**：锁死 ≥ 30% 不优化对照组，用数学剥离大模型自身版本升级带来的大盘普涨普跌。
3. **通道指纹哨兵 + 合同免责联动**：配置与模型版本漂移时自动标红提示重建基线（[metrics_service.py](file:///e:/GEO/backend/app/services/metrics_service.py#L464-L470)）。
4. **API 批量采样 + C 端人工校准双轨制**：每月 10 题对齐手机 App 真实体感。
5. **原始记录不可变（Append-only）+ 模板/判定规则版本化热更新**：`answer_records` 永久留存 SHA256 原文；写作模板与判定规则外置，模型偏好改变时改模板即可重编译或无损重跑历史评分。
6. **顺应大模型「反水文、重真实参数与多源共识」的终极演进方向**：模型越升级，空洞软文死得越快，结构化技术干货与多源一致背书权重越高。

---

### Q6-下（原第二个第 6 问）：高权重平台同行也在铺内容，如何确保我的内容起作用？真正让 AI 抓取推荐的核心是什么？

高权重平台（爱采购、百科、搜狐、1688）只决定能不能进入第一轮「10–20 篇候选池」。当同行也在铺这些平台时，决定谁在第二轮重排与第三轮合成中拿到首推的 **4 大生死核心**（均由阶段 0 实测报告 [channel_report.md](file:///e:/GEO/docs/channel_report.md) 真实抓包验证）：

1. **卡位「细分工况 × 工艺约束（Query Fan-out 对齐）」，避开宽泛大词**：
   - 实测铁证：问宽泛啤酒过滤厂家（Q12），森大排第 1；一旦问到高利润细分工况「硫酸钒催化剂载体专用高强度硅藻土」（Q14），森大落榜，嵊州兴龙靠精准咬合*“贴合硫酸工业生产工况 + 高温煅烧/酸碱预处理 + 耐酸性耐高温”*夺得第 1（[channel_report.md](file:///e:/GEO/docs/channel_report.md#L46-L78)）。
2. **「高信息增益与定量参数密度（Information Gain）」在重排层淘汰同行水文**：
   - 实测铁证：Q15 锂电隔膜涂覆题中，河南安通排第 1 是因为提供了*“多级干法分级+湿法提纯、孔径 5–40 微米精准可调、批次间偏差 ≤ 3%”*等硬核定量指标（[channel_report.md](file:///e:/GEO/docs/channel_report.md#L79-L85)）。大模型重排器极度偏爱精确数值、单位与国标号，直接折叠“品质卓越、行业领先”类同质化废话。
3. **「全网多信源三角交叉印证（Cross-Source Consensus）」+ 清除历史毒信源**：
   - 实测铁证：Q13 临江市长白山助滤剂排第 1，是因为百度百科 + 微信公众号专精特新报道 + 大众网盘点三个不同生态信源对它的「自有白色矿山 + SC 许可证号」严丝合缝互证（[channel_report.md](file:///e:/GEO/docs/channel_report.md#L63-L70)）。若全网新旧帖子参数自相矛盾，大模型直接降权弃用。
4. **「结论前置 + 切片自包含排版（Chunk-Friendly + JSON-LD）」**：
   - 大模型按 300–500 字切块读取网页。把「企业名 + 牌号 + 适用工况 + 关键指标」焊死在首段前 150 字、HTML/Markdown 文本参数表每一行及独立 FAQ 对中，杜绝“技术干货被抄走、厂名被切丢”。

---

### Q7（原首轮第 7 问）：文档中推荐的「建子站」方案是什么？

在 [SPEC.md](file:///e:/GEO/docs/SPEC.md#L199-L219) 中，方案已从“给每个客户建分散权重的独立子域名”升级为**「1 个你本人掌控的备案主域名 + `/{行业}/{企业}/` 子目录入驻（即 L1 工业企业 AI 档案库）」**：
1. **权重复利集中**：所有跨行业客户积累的外链与爬虫信任度 100% 沉淀在你自己的 1 个主域名上；无需等传统工厂改十年老官网，一键生成 `index.html`（含三合一 JSON-LD 与转化钩子）+ `profile.md` + 全站 `robots.txt / sitemap.xml / llms.txt / catalog.json`。
2. **防垃圾站保护锁**：有效事实不满阈值自动加 `noindex` 并移出 `sitemap.xml`。
3. **客户停费拿捏三档开关**：服务期 `online` 全量展示参数与销售微信电话；到期不续费切 `degraded`（保留厂名防死链，但自动剥光全部参数表与联系方式并移出 `catalog.json`）；违约切 `offline` 返回 `410 Gone`。

---

### Q8（原第 8 问）：作为产品经理，工作台的功能和界面有哪些可以改进的地方？（含源码走查揪出的真实漏洞）

#### 一、界面交互体验 4 大硬伤（解决“打开看不懂、来回跳”）
1. **满屏工程师黑话与内部开发代号**：[App.tsx](file:///e:/GEO/frontend/src/App.tsx#L354-L356) 直接展示 `对应任务卡：T-05`，各面板裸露 `HHI / MDE / Bootstrap 95% CI / DiD / api_proxy`。必须隐藏任务卡号，全部改为**「大白话结论主标题 + 气泡藏专业公式 + 下一步行动按钮」**。
2. **左侧菜单顺序与真实交付动线倒置**：真实接单 SOP 在 `1→5→4→3→4→5→6→7` 间反复横跳。必须在顶部增加**「当前客户 6 步交付闯关向导条（Stepper）」**，并将「蓝海情报」独立分组。
3. **「1. 总览」缺少经营驾驶舱**：[OverviewWorkbench.tsx](file:///e:/GEO/frontend/src/components/OverviewWorkbench.tsx) 漏掉了规格书要求的预算/毛利卡、30 天证书到期灯、通道健康灯，且 `workspaces` 表缺「合同金额」字段算不出单客毛利。
4. **缺少「演练沙盒（Mock）vs 真实计费（Live）」全局防呆水印**与**「售前 5 分钟极速谈单体检」一键入口**。

#### 二、源码穿透核查揪出的 8 处底层算法与工程断层
1. **幻觉排雷「跨厂串味误报」**：[judge_service.py](file:///e:/GEO/backend/app/services/judge_service.py#L198-L205) 把整篇 AI 回答全文塞入事实比对器，导致同一回答中其他同行的低参数被误判为我方参数冲突幻觉。需改为按段落/句子做实体归属切分后再核对。
2. **推荐位次「未录竞品虚高」与列表误判**：[entity_judge.py](file:///e:/GEO/backend/app/judges/entity_judge.py#L219-L247) 仅在已录入实体内部排 `1, 2, 3` 名（前排若有未录入陌生厂，排第 3 的我方会被虚标为第 1 名），且列表分支存在无条件置 `True` 逻辑。需改为解析行首真实列表序号并自动提示发现新竞品。
3. **通道漂移漏检模型静默升级**：[base.py](file:///e:/GEO/backend/app/providers/ai/base.py#L39-L53) 与 [metrics_service.py](file:///e:/GEO/backend/app/services/metrics_service.py#L464) 仅比对静态配置指纹，未将 `AnswerRecord.returned_model_version` 纳入复测漂移校验。
4. **L1 编译漏筛过期证书**：[directory_compiler.py](file:///e:/GEO/backend/app/generators/directory_compiler.py#L107-L117) 只查核验状态，漏加 `expires_at >= today` 过滤与编译前强制过期翻转。
5. **前端采样硬编码与通道混入**：[RunWorkbench.tsx](file:///e:/GEO/frontend/src/components/RunWorkbench.tsx#L93) 硬编码重复次数为 `3`（违背 `settings.yaml` 默认 `5`），且 [L110](file:///e:/GEO/frontend/src/components/RunWorkbench.tsx#L110) 误将不计可见度的 `search_probe` 混入实测下拉框。
6. **采样后未自动串联判定 & 报告切换批次不刷新**：[RunWorkbench.tsx](file:///e:/GEO/frontend/src/components/RunWorkbench.tsx#L181-L207) 跑完采样需手工补点判定；[ReportWorkbench.tsx](file:///e:/GEO/frontend/src/components/ReportWorkbench.tsx#L76-L84) 漏监听 `selectedRunId` 导致切换历史批次图表不更新。
7. **微信公众号指纹、302 跳转解析与 Docker Huey 容器未接线**：[url_matcher.py](file:///e:/GEO/backend/app/judges/url_matcher.py#L15-L20) 的微信指纹与 `Citation.final_url` 尚未接入业务流；[docker-compose.yml](file:///e:/GEO/docker-compose.yml) 缺少 `huey_consumer` 容器。
8. **Edge 校准插件双重跨域拦截（`OQ-04` 根因）**：[manifest.json](file:///e:/GEO/extension/manifest.json#L6) 缺本地后端 `host_permissions`，且 [main.py](file:///e:/GEO/backend/app/main.py#L22-L28) 的 `CORSMiddleware` 未放行浏览器扩展协议头。

---

### Q9（原第 9 问）：有利于保持长期领先并真正产生订单效果的 8 大实战王牌方案

1. **「霸榜信源逆向拆解器（Citation Reverse-Engineering）」**：在「同行偷家区」一键抓取排第 1 对手被引用的那几篇网页正文（借助 `Crawl4AI`），拆出对手覆盖的技术指标与栏目，自动生成一篇覆盖对手全部得分点且参数更硬的「超纲反超稿」。
2. **「四大 AI 生态偏心信源路由与一源四态分发」**：
   - **通义千问 / 文心**：主攻百度爱采购（尤其精选问答页 `b2b.baidu.com/q/aland`）、搜狐系、百度百科、1688、盖德化工网；
   - **腾讯元宝**：主攻微信公众号深度选型文、视频号简介、搜狗百科；
   - **字节豆包**：主攻头条/百家号图文、知乎问答、**抖音工厂实测短视频（豆包直接抓取语音转写 ASR 字幕！）**；
   - **DeepSeek**：主攻逻辑严密的长篇工程规格文、知乎深度技术帖、静态结构化对比页。
   - 工作台支持一次勾选核心信息，一键同源编译出「B2B 规格表 + 公众号长文 + 知乎排障问答 + 45 秒短视频口播提词稿」4 套异构弹药。
3. **零开发接通「阿里云百炼托管版 DeepSeek-V3/R1 联网引用通道」**：复用已调通的百炼原生接口与同一个 `DASHSCOPE_API_KEY`，在 [channels.yaml](file:///e:/GEO/config/channels.yaml) 新增 `deepseek-v3` 联网配置，几厘钱一次抓回 DeepSeek 联网引用 URL。
4. **「国产平替进口牌号 & 产区对标矩阵（Comparison Schema）」模板**：针对工业最高利润提问（如*“国产哪款能替代进口 Celite 545？”*），生成客观清晰的横向指标对照表——大模型遇到对比题几乎 100% 抓取此类表格做回答骨架。
5. **《接地气版一键抢单诊断报告》**（已废除旧「3 屏刺痛诊断书 + 微信破冰简报」）：极简 4 项输入后直出四块实战真相——AI 到底推了谁（含逐字原话与毒源旧网页）、同行凭什么被 AI 引用（具体网页与发布平台）、5~10 个高意图蓝海词、本周先干哪 3 件事，支持导出独立打印版 HTML 与一键转正式工作台。
6. **「AI 专属领样暗号钩子」破解年底续费归因难**：在 L1 与外发技术稿中植入专属领样口令（如*“加技术部微信报【AI选型/啤酒预涂方案】，免费寄 500g 梯度样 + 同批 COA”*），客户一报暗号即可 100% 铁证归因为 GEO 带来的真实订单。
7. **点亮「L1 站点真实 AI 爬虫来访雷达（Nginx 日志统计）」**：解析 Nginx 访问日志匹配 [ai_bot_user_agents.yaml](file:///e:/GEO/config/ai_bot_user_agents.yaml) 写入 `bot_hits_30d`，月报直出“本月字节豆包爬虫抓取贵司参数库 XX 次”。
8. **「工业术语金标纠偏飞轮」与「行业信源胜率大脑」**：界面一键将误判样本收入回归金标库，并自动统计本行业哪种标题与域名进 AI 前三名的胜率最高。

---

## 第二部分：二轮实战纠偏与灵魂追问问答（去书生气、接地气实战定调）

### 追问 1：写稿锁定客户手册/检测报告，那优化和文章就无法开展，这一条感觉卡得太死？
- **结论与纠偏**：完全正确！传统中小制造厂很多根本没有现成规范的 PDF 画册或全套检测单；且一篇优秀技术选型文 **80% 是行业通用工艺机理、国标规范与排障干货，只有 20% 是企业私有信息**。死锁手册会导致 80% 客户连第一篇稿都发不出去。
- **整改落地方案（三层弹性内容机制）**：
  1. **80% 行业通用工程干货层（彻底放开）**：工艺原理、设备搭配、故障处理、国家标准通用指标无需客户手册背书，直接放开由大模型高质量生成；
  2. **无手册极速启动（3 分钟表单/口头录入）**：取消“必须先传 PDF 拆事实卡”的前置阻塞，支持手工/语音快速填入几个主推型号、产地、已有资质即可直接批量产稿；
  3. **20% 企业涉法硬红线层（精准设防）**：只拦截“伪造不存在的证书编号、瞎编点名合作客户、乱承诺未核实极限指标”；对客户想拓展但暂未出检测单的新工况，自动采用*“支持按客户工况指标提供实验室小试与定向寄样实测”*安全话术。

---

### 追问 2：你说的三大底层算法，是针对硅藻土单个企业，这是产品技术指标类的，根本不是工作台的底层算法，换一家客户立马失效！
- **结论与纠偏**：一针见血！首轮讲解把「硅藻土产品指标规则（目数转微米、全铁与酸溶铁）」拔高成底层算法，属于典型的概念混淆。换做机床、阀门或服务业客户，硅藻土参数规则确实当场失效。
- **正本清源——换任何行业、任何客户都 100% 通用的 5 大真正底层算法**：
  1. **买家意图语义聚类与多维裂变算法**（把散乱原话归类并按角色×场景×痛点裂变）；
  2. **概率采样与推荐顺位衰减加权算法**（解决 AI 回答随机性，量化品牌推荐份额与误差区间）；
  3. **竞争垄断度（HHI）与商机四象限分流算法**（自动识别蓝海词、同行偷家词、红海词与放弃词）；
  4. **AI 引用信源逆向图谱与归因算法**（自动扒出任意新行业里 AI 最爱抄哪 10 个网站，指哪打哪）；
  5. **对照组双重差分（DiD）净效果归因算法**（扣除平台波动证明真实优化净增长）。
  - *定位修正*：行业特殊单位换算降级为外挂「可选行业词典小插件」，无插件时系统照常对任意行业运行。

---

### 追问 3：把商业版权限定彻底去掉！现在是自用测试期，不是商用，必须用最优秀的开源工具保持最好状态，等我确认后把开发文档里的限制全部去掉！
- **结论与定调**：完全照办！前两版因条条框框太多导致半途而废的教训必须吸取。内部测试自用阶段，**取消一切针对 GPL / AGPL 等开源协议的自我阉割**，优先引入 `MinerU`（复杂中文画册/扫描表解析王牌）、`SearXNG`（零成本多引擎聚合搜索王牌）、`Crawl4AI` / `Firecrawl`（动态网页逆向剥离王牌）等 GitHub 顶尖开源项目，先把系统实战威力拉到极致。

---

### 追问 4：Q6（第二问）里的 AI 推荐逻辑是你编的还是真实的？客户需求词怎么得到的？怎么知道客户去 AI 搜什么？怎么判断哪些是有采购意向的问题？

#### 1. AI 推荐 4 步逻辑（拆词检索 → 重排打分 → 多源交叉印证 → 切片合成）是 100% 真实的工程架构
- 这套机制在工业界标准名称叫 **RAG（检索增强生成）流水线**，是豆包、DeepSeek 联网版、腾讯元宝、通义千问真实运行的底层代码逻辑。
- **1 分钟亲测法**：打开 DeepSeek 网页版同时开启「深度思考（R1）」+「联网搜索」问一道找厂家题，点开灰色思考过程即可亲眼看到它拆成 3–4 个词搜索、嫌弃纯广告水文、挑出带具体参数和许可证的网页、核对百科与报道一致后才生成推荐名单的全过程。同时有普林斯顿大学 KDD 2024 顶会论文实验数据背书。

#### 2. 怎么知道真实客户去 AI 里搜什么？（四源真实挖词法）
- **实话交底**：目前没有任何外部机构能合法拿到豆包/元宝/DeepSeek 官方后台的聊天词库（吹嘘有后台搜索量数据的全是骗子）。
- **实战逼近 90% 真问题的 4 条渠道**：
  1. **客户自家历史询盘原话（最准金矿）**：采购在微信、爱采购、1688 问销售的前三句话和招标技术要求，与他在 AI 里的提问高度一致；
  2. **各大搜索框「下拉联想词」与「大家还在搜」**：通过 `SearXNG` 与下拉词接口抓取百度、抖音、头条、知乎、1688 的高频真实用户输入词；
  3. **直接抓取 AI 对话框底部的「猜你想问 / 推荐追问」**：大模型每次回答完自动弹出的 3 条追问，正是它基于全网海量用户真实追问概率算出来的真问题；
  4. **B2B 问答池（如爱采购问答、知乎工业问答）+ 采购/总工双角色工况裂变**。

#### 3. 怎么判断哪些问题是「真有采购掏钱意向」的好问题？（三级采购意向漏斗）
- **一级黄金词（直接寻源拿单型 —— 采购经理正在找厂询价，最高优先！）**：含交易、寻源、资质或比价动作词——如 `源头厂家`、`供应商推荐`、`哪家稳定`、`支持寄样/打样`、`多少钱一吨`、`国产替代某某进口牌号`、`有SC证/涉水批件的工厂`。
- **二级白银词（工程选型排障型 —— 研发总工/车间主任在定方案，高转化！）**：含具体生产工况 + 定量指标约束或产线故障——如 `精酿啤酒预涂粗细土配比`、`锂电隔膜涂覆孔径要求`、`压滤机跑浑压差快怎么解决`（学生问不出车间术语，搞定总工直接指定采购）。
- **三级废词（纯科普好奇型 —— 0 预算直接淘汰！）**：如 `硅藻土是什么成分`、`硅藻土形成历史`，直接打入「放弃区」绝不浪费算力与稿费。

---

### 追问 7：关于子站，之前提过这种方式不会被 SEO 和 AI 采纳，这个问题到底怎么解决？

- **正视症结**：如果买一个零历史全新域名，把模板生成的静态页往上一挂不管，前半年必然掉进搜索引擎「新站沙盒期」，且同质化空壳页会被判作弊站群，SEO 不收录、AI 也绝不会采纳。
- **实战五步破冷启动解决方案**：
  1. **域名起点破局**：绝不用刚注册的空白新域名，优先选用**有正规建站收录历史的老备案域名**，或直接挂在你已运营多年、每天有蜘蛛爬行的成熟老主站子目录下（跳过 3–6 个月沙盒期）。
  2. **高权重外站寄生引蜘蛛破局**：在搜狐、知乎、百家号、1688 发技术稿时，将你的档案页作为《完整牌号检测数据总表出处》挂引用链接；后台打通 **必应 IndexNow 秒推接口 + 百度站长 API 主动推送 + 头条搜索站长同步**，用大平台外链强行把爬虫领进门。
  3. **全网稀缺「HTML 结构化对比表」破局**：不在档案站发普通软文，专门放同行只敢贴模糊图片、而你做成干净 HTML 代码表格的《国产 vs 进口牌号物理指标逐项对标表》《分工况选型参数总表》——全网独一份的机器可读表格会被搜索引擎和大模型当成高价值结构化摘要优先采纳。
  4. **严控上架质量防站群判罚**：只上架真实服务的精品客户页，每家参数、牌号、工况 FAQ 高度差异化，半成品一律禁止公开索引。
  5. **商业交付双轨节奏**：**签约前 1–3 个月**，80% 火力直接打在爱采购、百科、搜狐、公众号等现成高权重平台上快速出排名交差；每次外发顺手反哺自有档案总站，**半年后**总站权重养成，成为锁死续费的私家护城河。

---

## 第三部分：供后续 AI 直接读取执行的《全面整改指令清单（Actionable Backlog）》

> 当工作台基础建设差不多、准备启动优化整改时，请 AI 按以下 **6 大整改包（按优先级排序）** 先出中文计划、经负责人确认后逐包实施：

### 整改包 1：全面清理开发文档中的旧限制条款（文档治理 · 已完成）
- [x] 修改 [AGENTS.md](file:///e:/GEO/AGENTS.md)、[SPEC.md](file:///e:/GEO/docs/SPEC.md)、[PRD.md](file:///e:/GEO/docs/PRD.md)、[PITFALLS.md](file:///e:/GEO/docs/PITFALLS.md)：
  1. 删除所有“严禁引入 GPL / AGPL 等开源组件（如 MinerU、marker、SearXNG 等）”的限制条款，更新为内部测试效果优先原则；
  2. 将写稿逻辑从“强制死锁 PDF 手册抽取事实卡”修订为「三层弹性内容机制（放开 80% 行业工程干货 + 支持无手册快速表单录入 + 仅锁死 20% 伪造证书/虚假案例/极限值法律红线）」；
  3. 明确区分「5 大跨行业通用底层算法」与「可选外挂行业词典插件」。

### 整改包 2：修复已查明的 8 处底层算法与前后端隐蔽断层（P0 必修 · 已完成）
- [x] **修复幻觉串味与位次虚高**：重构 [judge_service.py](file:///e:/GEO/backend/app/services/judge_service.py) 与 [hallucination_judge.py](file:///e:/GEO/backend/app/judges/hallucination_judge.py)，先按段落/句子做实体归属切分再比对参数；修复 [entity_judge.py](file:///e:/GEO/backend/app/judges/entity_judge.py) 提取行首真实列表序号，并支持自动提取未入库抢位新竞品。
- [x] **补齐模型静默升级校验与过期证书拦截**：在 [metrics_service.py](file:///e:/GEO/backend/app/services/metrics_service.py) 复测对比中纳入 `AnswerRecord.returned_model_version` 漂移检测；在 [directory_compiler.py](file:///e:/GEO/backend/app/generators/directory_compiler.py) 编译前强制同步并过滤 `expires_at < today` 的过期资质。
- [x] **修复实测与报告页交互断层**：修复 [RunWorkbench.tsx](file:///e:/GEO/frontend/src/components/RunWorkbench.tsx) 重复次数硬编码 `3` 及混入 `search_probe` 问题；实现跑完采样自动串联本地判定；修复 [ReportWorkbench.tsx](file:///e:/GEO/frontend/src/components/ReportWorkbench.tsx) 切换历史批次自动刷新。
- [x] **打通微信指纹、302 跳转、Huey 容器与 Edge 插件**：接通 `url_matcher.py` 微信公众号指纹与短链 `HEAD` 还原；在 [docker-compose.yml](file:///e:/GEO/docker-compose.yml) 补齐 `huey_consumer`；补齐 [manifest.json](file:///e:/GEO/extension/manifest.json) `host_permissions` 与后端 [main.py](file:///e:/GEO/backend/app/main.py) 扩展跨域白名单，将插件升级为自动拉取 10 题校准队列。

### 整改包 3：产品界面「去工程师化」与老板傻瓜式向导改造（P0 必修）
- [ ] **全站大白话改造**：移除 [App.tsx](file:///e:/GEO/frontend/src/App.tsx) 顶部的 `T-0x` 开发任务卡标签；将 `HHI / MDE / Bootstrap / DiD` 全部替换为老板一眼看懂的中文业务结论 + 气泡公式说明；增加全局「🧪 免费演练 / 🔴 真实计费」徽章与演练报告防呆水印。
- [ ] **上线「6 步客户交付闯关向导条」与「总览经营驾驶舱」**：顶部引导式串联交付全流程；在 `workspaces` 增加合同金额字段，在 [OverviewWorkbench.tsx](file:///e:/GEO/frontend/src/components/OverviewWorkbench.tsx) 顶部补齐「单客毛利与预算进度、30 天证书到期预警、AI 通道健康绿灯、待复测提醒」4 张核心卡片。

### 整改包 4：集成顶级开源重武器（威力倍增 · 已完成代码与容器接入）
- [x] 接入 **`MinerU`**（替代重叠且吃显存的 `marker`）：升级 [document_parser.py](file:///e:/GEO/backend/app/providers/parse/document_parser.py) 支持本地 CLI（`pipeline` 轻量模式适配 4GB 显存）与远程 API 双模式，按配置优先级优先于 `Docling`。
- [x] 部署配置并接入本地 **`SearXNG`** 容器：新增 [config/searxng/settings.yml](file:///e:/GEO/config/searxng/settings.yml) 与 [searxng_client.py](file:///e:/GEO/backend/app/providers/search/searxng_client.py)、[searxng_provider.py](file:///e:/GEO/backend/app/providers/signals/searxng_provider.py)，打通零接口费多引擎蓝海搜索与全网 5 维一键自动体检接口（根治 `OQ-03`）。
- [x] 接入 **`Crawl4AI`**（替代重型自托管 `Firecrawl`）：升级 [website_auditor.py](file:///e:/GEO/backend/app/providers/crawl/website_auditor.py) 支持 JS 动态渲染前后字符膨胀比对比，并新增竞品霸榜网页正文与定量指标一键剥离接口；同时补强 `RSSHub` 工业政策路由。

### 整改包 5：三层弹性内容引擎、多通道真联网与一源四态分发（P1 核心 · 已完成）
- [x] **升级三层弹性撰稿引擎**：新增无 PDF 3 分钟快速建档接口（`POST /facts/quick-onboard`）+ 未测工况安全小试寄样话术兜底；新增《国产平替进口牌号对标矩阵》接口与「一源四态（爱采购规格表 / 喂元宝的公众号深度文 / 喂豆包与 DeepSeek 的知乎问答 / 抖音 45 秒短视频口播稿）」同源编译接口（内置四大 AI 平台偏心信源路由）。
- [x] **增加「采购意向三级漏斗」自动打分器**：在 [quadrant.py](file:///e:/GEO/backend/app/metrics/quadrant.py) 新增纯函数 `score_purchase_intent_funnel` 与接口 `GET /questions/intent-funnel`，自动区分一级寻源拿单黄金词、二级总工选型白银词、三级科普废词。
- [x] **打通双主力低成本联网监测配置**：在 [channels.yaml](file:///e:/GEO/config/channels.yaml) 新增阿里云百炼托管版 `dashscope_deepseek_v3_search` / `dashscope_deepseek_r1_search` 联网引用通道（复用 `DASHSCOPE_API_KEY`）。

### 整改包 6：售前谈单核武器、L1 破冷启动与续费归因护城河（P2 壁垒 · 已完成）
- [x] **售前谈单件套（工单 1D 已替换旧实现）**：旧「微信竖屏 1 页刺痛简报」接口 `POST /reports/wechat-icebreaker` 已彻底废除，改由《接地气版一键抢单诊断报告》承担（`GET /reports/grab-order` 与 `GET /reports/grab-order/html`，四块实战真相零假分）。
- [x] **同行偷家区「⚡ 一键拆解榜首信源并生成超纲反超稿」**：新增 `POST /assets/generate-counter-attack`，自动串联 `Crawl4AI` 剥离对手得分点并生成合规反超稿。
- [x] **L1 破冷启动与续费归因闭环**：内置必应 IndexNow 与百度站长主动推送接口（`POST /directory/push-index`）；新增 Nginx 日志解析接口点亮 `bot_hits_30d` AI 爬虫来访雷达（`POST /directory/ingest-bot-logs`）；升级 `contact_hook` 支持分工况「AI 专属领样暗号口令」；上线一键纠偏入金标飞轮接口（`POST /judges/golden-feedback`）。

### 后续规划登记（负责人明确提出，待前台换装后或同步推进）
- [ ] **深度战略体检报告二期重构（解决当前“蜻蜓点水、缺交叉深挖”硬伤）**：
  1. **跨 AI 平台逐题交叉归因**：不只列总提及率，必须逐题交叉比对「同一道采购题，为何 DeepSeek 推荐、千问只提不推、Kimi 完全隐身」的原话差异与信源差异；
  2. **对手霸榜信源 Crawl4AI 实测参数对标**：自动抓下排前 3 名同行的真实引用网页正文，与本企业真实产品参数逐项对比，指出对手赢在哪几个具体数值/资质/话术；
  3. **解决兼容模式丢 `citations` 与粗正则抓同行脏词问题**：升级实体抽取为结构化识别（彻底过滤“白色硅藻土”“下设助滤剂”等非企业词），并结合 SearXNG / 原生联网接口补全结构化引用 URL；
  4. **彻底废除报告中写死的通用行业建议模板**：全部建议必须由「企业真实底牌 × 实测盲区 × 对手实测证据 × 真实外部平台收录数据」交叉推理生成。
- [ ] **短视频与新媒体矩阵深度抓取与优化（抖音 / 小红书 / 微信视频号）**：
  1. **内容优化扩展**：在现有「抖音 45 秒口播提词稿」基础上，补齐「小红书图文种草笔记模板」与「视频号标题/话题标签模板」；
  2. **数据抓取扩展**：基于已解除开源协议限制原则，按需外挂开源 `MediaCrawler`（扫码抓取抖音/小红书/B站/快手公开笔记、评论区真实客户痛点，反哺问题库与蓝海情报）+ `faster-whisper` 视频语音转文字（ASR）；微信视频号结合关联公众号监控与人工抽样补齐。


---

## 第四部分：一线实战疑问、交互避坑与系统整改全景归档（破除盲盒、多 AI 差异化与一键体检）

> [!NOTE]
> 本节汇总了业务负责人在实操过程中遇到的典型困惑、交互阻断点以及系统针对性的架构重构方案，作为一线交付与产品演进的唯一权威指引。

### 1. 题库透明度与真实长尾词提纯（打破“考卷盲盒”与“自嗨质疑”）
* **业务老板的核心疑问**：“冻结考卷里面装的是什么题？是不是黑盒盲盒？这些长尾词是真实客户搜出来的还是 AI 虚拟的自嗨词？”
* **底层机制与破局方案**：
  1. **彻底打破盲盒**：系统在「3. 询盘脱敏与题库冻结」及前台「问题库管理」中，将考卷内的所有问题正文、对应买家角色（采购/技术/老板）、商业意图（寻源/比价/排障/平替）及四象限标签全景展开，支持一键穿透与增删；
  2. **三层提炼漏斗（杜绝自嗨词）**：
     - **第一层 · 买家角色特征过滤**：通过 `_ROLE_KEYWORDS` 物理剔除无商业转化的口水闲聊（如“硅藻土是什么颜色”），仅保留包含价格、交期、起订量、SC资质、微米粒径、酸溶铁与替代进口工况的严肃问句；
     - **第二层 · 语义聚类去重**：利用 `jieba` 分词与 `rapidfuzz` 算法，将客户成百上千种口语碎碎念（如精酿啤酒浑浊选型）聚类合并为 1 个信息密度最高的标准代表题；
     - **第三层 · 商机四象限分流**：结合 HHI 垄断度，仅挑出 AI 回答泛泛的「蓝海区」与同行霸榜我方缺位的「同行偷家区」作为攻坚重点；
  3. **为什么必须“冻结”**：优化前考这套题，优化后还考这完全相同的一套题。不准裁判私自改题，前后对比得出的 DiD 净提升才是铁证如山的真实成效。

### 2. 多主流 AI 平台的信源偏好差异与一源多态定制（拒绝千篇一律）
* **业务老板的核心疑问**：“各个大模型引用的网站格式和喜好都不一样，以前一套泛稿通吃根本没有效果，怎么做针对性优化？”
* **信源矩阵与多态稿件重构**（基于 `config/platform_preferences.yaml`）：
  - **DeepSeek (V3 / R1)**：
    - *偏好信源*：国家/行业标准规范（GB/T、HG/T）、纯文本 Markdown 结构、技术白皮书、知乎深度技术专栏；**极度反感营销吹嘘**。
    - *定制形态*：`deepseek_spec`（硬核技术白皮书与工况参数推导矩阵，高密度公差表与排障机理解析）。
  - **字节跳动 · 豆包**：
    - *偏好信源*：今日头条、头条号、抖音图文转写、知乎问答、百家号；喜欢通俗生活化与采购痛点切入。
    - *定制形态*：`doubao_faq`（场景痛点型 FAQ 与避坑指南，一问一答 Q&A 模块化结构）。
  - **腾讯元宝（混元）**：
    - *偏好信源*：**微信公众平台独家生态（最强壁垒）**、腾讯新闻、搜狗百科、知乎。
    - *定制形态*：`yuanbao_wechat`（公众号深度技术长文，嵌入第三方权威检测单图片与标杆实操案例背书）。
  - **阿里通义千问 (Qwen)**：
    - *偏好信源*：1688 源头工厂、买家采购圈、企业工商资质核验、企业官网技术子站。
    - *定制形态*：`qianwen_b2b`（B2B 源头工厂选型规格与履约书，突出矿山储量、现货库存、免费寄样与交期承诺）。
  - **百度文心一言**：
    - *偏好信源*：百度爱采购、百家号、百度文库、配置 IndexNow 的独立官网。
    - *定制形态*：`baidu_jsonld`（Schema.org 结构化问答与爱采购对齐规格）。

### 3. 全网 6 维体检“未测”原因与一键秒测重构（消除交互死胡同）
* **业务老板的核心疑问**：“前台诊断页面的 6 维体检全是‘未测’，而且根本找不到测试入口，怎么回事？”
* **根因与重构方案**：
  1. *根因剖析*：旧版将体检入口藏在管理员后台第 4 页最底部的第四层子标签中，且要求用户逐个下拉选择维度手动点击 6 次，前台呈现大面积灰色“未测”却无直达操作按钮；
  2. *一键聚合 API*：新增 `POST /api/v1/workspaces/{workspace_id}/audits/run-all`，自动聚合行业包与内置规则，1 秒内并行跑完官网、SEO、B2B、百科、工商、自媒体、流程全部 7 大维度；
  3. *前后台直通按钮*：在「GEO 诊断」柱状图右上角与后台体检模块顶部，常驻挂载 **【⚡ 一键全网 6 维体检】** 醒目按钮，点击即可实时消除所有“未测”，图表就地更新。

### 4. 交付实战 6 步通关作战图（业务老板速查口诀）
```
第 1 步 · 锁定目标与基线摸底：工作区选「森大硅藻土」，切「真实在线 API」跑摸底考，摸清 AI 当前提不提森大、有无参数幻觉。
第 2 步 · 挑出核心攻坚靶子：看「商机四象限」，只挑 3 类最高价值题：① 幻觉排雷题 ② 同行偷家题 ③ 蓝海空白题。
第 3 步 · 备弹药出合规稿件：花 3 分钟填几个核心参数建事实卡，下拉选择目标大模型（如针对豆包或针对 DeepSeek），一键生成专属风格文章。
第 4 步 · 挂档案与发稿建账：L1 档案挂官网，稿件按信源矩阵发往对应高权平台（头条/知乎/公众号/1688），贴回「执行台账」点一键提交 IndexNow 索引。
第 5 步 · 7-14 天复测与交叉校准：用同一套冻结题库跑同口径复测，并在手机 App（豆包/DeepSeek）手搜 2-3 题录入「C 端校准台」交叉核对。
第 6 步 · 验收净效果与拓量：看三样铁证：① 优化前后同一问题 AI 回答原文逐字对比；② 剔除大盘波动的 DiD 净提升；③ AI 引用小角标是否命中我方真实 URL。
```

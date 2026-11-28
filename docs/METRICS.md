# 指标口径权威字典（METRICS.md）

> **唯一计算源原则**：本文档所有指标公式**只能**在 `backend/app/metrics/` 中以无 IO、无数据库依赖的纯函数实现，并与 `docs/SPEC.md` 附录 A、附录 B 保持严格同步；Service 层与前端严禁重复实现计算逻辑。

---

## 一、有效样本过滤条件（集合 $V$）

一条采集记录（`answer_records`）计入统计分母 $V$，必须同时满足以下 6+1 个条件（`OQ-01` 方案 A，实现于 `metrics/sampling.py`）：
1. 请求成功且响应结构完整；
2. 回答正文 `answer_text` 非空、未被异常截断且长度不少于 `sampling.min_answer_chars`（默认 `20` 字符）；
3. 非拒答、非安全合规拦截话术（命中 `sampling.refusal_keywords` 任一关键词即过滤）；
4. 当通道配置要求联网搜索时，`search_triggered == True`；
5. 关联问题属于当前考核的冻结题库版本（`question_sets.is_frozen == True`）；
6. 通道指纹与批次一致，且所属批次状态不为 `suspected_outage` 或 `judge_bug_blocked`。

---

## 二、核心可见度与竞争指标

设有效样本数为 $N = |V|$（当 $N = 0$ 时返回空指标快照并标记样本不足）：

| 指标名称 | 符号 / 字段名 | 纯函数计算定义 | 约束与防错断言 |
|---|---|---|---|
| **曝光率** | $E$ (`exposure_rate`) | 正文提及我方（`is_mentioned=True`）**或**引用列表含我方域名/发布 URL 的有效样本占比 | 布尔并集保证 $E \ge M$ |
| **提及率** | $M$ (`mention_rate`) | 正文提及我方实体（`is_mentioned=True`）的有效样本占比 | $0 \le M \le E \le 1$ |
| **推荐率** | $R$ (`recommendation_rate`) | 我方出现在推荐/候选名单（`is_recommended=True`）且立场非负面（`stance != 'negative'`）的有效样本占比 | 强制断言 $E \ge M \ge R$，违反即抛异常阻断批次（`judge_bug_blocked`） |
| **位置加权可见度** | `weighted_visibility` | 单样本第 $r$ 位得分为 $\gamma^{r-1}$（默认衰减系数 $\gamma = 0.90$，读配置 `visibility.position_decay`），未出现记 $0$，对 $V$ 取算术平均 | $r \ge 1$ |
| **首位率** | `top1_rate` | `rank_position == 1` 的有效样本占比 | $\le M$ |
| **声量份额 (SoV)** | `share_of_voice` | 我方被提及总次数 / 所有追踪实体（我方+竞品）被提及总次数 | 分母为 $0$ 时记 $0.0$ |
| **引用份额** | `citation_share` | 命中我方实体域名的引用条数 / 有效样本全部引用总条数 | 分母为 $0$ 时记 $0.0$ |
| **发布 URL 命中率** | `action_url_hit_rate` | `action_logs` 中含有效 `published_url` 的执行动作，在上线后复测窗口内（`captured_at >= published_at`）被任一有效样本（`is_valid=True` 且所属批次非 `suspected_outage`/`judge_bug_blocked`/`budget_rejected`）的 AI 引用命中的台账占比；纯函数实现于 `metrics/visibility.py::compute_action_url_hit_rate` | 按规范化 URL、`final_url` 或公众号指纹匹配；上线前历史引用不计入命中率 |
| **事实准确率** | `fact_accuracy` | $\text{一致声明数} / (\text{一致声明数} + \text{冲突声明数})$ | `事实卡未覆盖` 与 `unparseable` 不计入分母 |
| **负面率** | `negative_rate` | 提及我方且 `stance == 'negative'` 的样本占全部有效样本（及占提及样本）比例 | 同步关联疑似误导信源 URL |
| **API–App 一致性系数** | `api_app_consistency` | 同题同期，API 端（同题重复采样提及率 $\ge \text{api\_mention\_threshold}$，默认 $0.50$ 多数表决记为 $1$，否则记 $0$）与 C 端单次校准（提及记 $1$，未提及记 $0$）结果一致的题目占比 | 阈值由 `calibration.api_mention_threshold` 控制 |
| **供应商集中度 (HHI)** | `hhi` | 回答集合中各实体提及份额 $s_i$ 的平方和 $\sum_i s_i^2$ | 范围 $[0, 1]$，衡量头部垄断集中度 |

---

## 三、统计推断、MDE 与因果评估指标

1. **问题级 Bootstrap 95% 置信区间（主区间）**：
   - 因同一问题重复采样 $k$ 次之间不满足独立同分布假设，以**问题（Question）**为抽样单元：先计算每道题在 $k$ 次重复中的均值 $y_q$，再对题目集合有放回重采样 $B$ 次（读配置 `sampling.bootstrap_iters`，默认 $2000$），取 $2.5\%$ 与 $97.5\%$ 分位数。
2. **Wilson 95% 置信区间（辅区间）**：
   - 调用 `statsmodels.stats.proportion.proportion_confint(method='wilson')` 计算，用于快速核对参考。
3. **最小可检测变化（MDE）**：
   - 发起批次前，根据当前基线率 $p_0$、题目样本量 $n$、显著性水平 $\alpha$（默认 $0.05$）与统计功效 $1-\beta$（默认 $0.80$），计算双样本/配对比例检验可检出的最小绝对提升幅度。
4. **对照组双重差分（DiD）**：
   - 点估计：$\Delta = (\bar{T}_{\text{后}} - \bar{T}_{\text{前}}) - (\bar{C}_{\text{后}} - \bar{C}_{\text{前}})$；
   - 95% 置信区间：因前后复测基于同一冻结题库，先按题目计算配对提升量 $d_{q} = y_{q,\text{后}} - y_{q,\text{前}}$，再分别在实验组 $\{d_{q \in T}\}$ 与对照组 $\{d_{q \in C}\}$ 内独立 Bootstrap 重采样求差值分布分位数。
5. **蓝海机会综合评分与趋势加速度**：
   - 趋势加速度 $G$：以连续 $2W$ 周（默认 $16$ 周）的周度公开文档序列为输入，分别对前 $W$ 周（$0 \dots W-1$）与近 $W$ 周（$W \dots 2W-1$）做普通最小二乘（OLS）线性回归得斜率 $k_{\text{prev}}$ 与 $k_{\text{recent}}$，取 $\text{acceleration} = k_{\text{recent}} - k_{\text{prev}}$；总文档数低于 `trend.min_docs`（默认 `5`）时标记 `is_qualified = False`（`insufficient_docs`），其归一得分 `growth_score` 封顶在 `0.45`，不参与高分排序；
   - 综合分 $S = w_1 D + w_2 G + w_3(1 - C) + w_4 V_{\text{gap}} + w_5 M$，权重严格读取 `opportunity.weights`，至少具备 `opportunity.min_evidence_types`（默认 $2$）类独立证据方可标为 `credible`（否则标为 `hypothesis`）；
   - 企业能力匹配度 $M$（实现于 `metrics/opportunities.py`）：仅基于工作区 `status IN ('verified', 'client_signed')` 的已核验事实卡计算关键词覆盖率（权重 `0.70`）与命中事实支持度（权重 `0.30`），无已核验事实卡时记 `0.0`。

---

## 四、商机四象限分级与考核题库设计校验（T-06，实现于 `metrics/quadrant.py`）

1. **商机四象限判定（`classify_question_quadrant`，落实 `OQ-02` 方案 A）**：
   - 全部阈值统一读取 `config/settings.yaml` 中 `quadrant.thresholds`（`demand_mid=0.50`、`visibility_mid=0.30`、`hhi_mid=0.25`、`avg_brands_blue_ocean_max=1.5`）；
   - **放弃区 (`drop`)**：`demand_score < demand_mid`；
   - **蓝海区 (`blue_ocean`)**：高需求（`demand_score >= demand_mid`），且同时满足 `avg_brands_mentioned < avg_brands_blue_ocean_max`、`hhi < hhi_mid` 与 `competitor_visibility < visibility_mid`；
   - **红海区 (`red_ocean`)**：高需求，且呈现多强混战（`avg_brands_mentioned >= avg_brands_blue_ocean_max` 且 `hhi < hhi_mid`，即使 HHI 偏低也防止误判为蓝海）或我方/竞品已充分竞争；
   - **同行偷家区 (`competitor_steal`)**：高需求、非多强分散混战，且我方低可见度（`self_visibility < visibility_mid`）但少数头部竞品高频占坑（`competitor_visibility >= visibility_mid`）。
2. **考核题库设计校验（`validate_question_set_design`）**：
   - 组别仅允许 `treatment` / `control` / `explore`；禁止重复题目 ID；
   - 含品牌词题目（`is_branded=True`）严禁进入 `treatment` 或 `control`；
   - 实验组至少 1 题，且对照组题数满足 `control_count >= ceil(treatment_count * design.control_ratio_min)`（默认 `0.30`）；
   - 对比实验组与对照组意图分布，若存在实验组覆盖而对照组完全缺失的意图，输出非阻断建议告警。

---

## 五、竞品 AI 声量异动监测口径（T-11，实现于 `metrics/signals.py`）

1. **计算对象与隔离规则**：
   - 仅评估所属工作区内 `role == 'competitor'` 的追踪实体；计算结果作为私有商情信号绑定非空 `workspace_id` 写入 `market_signals`，严禁跨工作区共享。
2. **前后批次有效样本门槛**：
   - 对比当前工作区最近两轮 `status == 'completed'` 批次（前轮 `prev`、本轮 `curr`），均仅统计 `AnswerRecord.is_valid == True` 的有效回答与最新 `judge_version` 的 `AnswerMention`；
   - 两轮有效样本数均须达到 `signals.competitor_spike.min_valid_samples`（默认 `3`），否则跳过以防止极小样本噪音误报。
3. **突增判定与分级**：
   - 计算提及率绝对增幅 $\Delta M = M_{\text{curr}} - M_{\text{prev}}$ 与相对增幅 $g = \Delta M / M_{\text{prev}}$（当 $M_{\text{prev}} = 0$ 且 $M_{\text{curr}} > 0$ 时记 $g = 1.0$）；
   - 当 $\Delta M \ge \text{min\_delta\_mention\_rate}$（默认 `0.15`）且（$M_{\text{prev}} = 0$ 或 $g \ge \text{min\_relative\_growth}$，默认 `0.50`）时触发异动信号；
   - 若 $\Delta M \ge \text{high\_delta\_mention\_rate}$（默认 `0.30`）标为 `high`（高危飙升），否则标为 `medium`（显著上升）。

---

## 六、企业自适应进化权重与平台偏好漂移指标（支撑「越用越懂企业」与抗演进）

1. **商机词根与渠道贝叶斯后验价值权重（`metrics/adaptive_weights.py` 规划纯函数）**：
   - 每个细分工况词簇或发布渠道 $i$ 维护 Beta 先验分布 $\text{Beta}(\alpha_{i,0}, \beta_{i,0})$（冷启动先验均值由公开需求热度 $D_i$ 与三级采购意图漏斗得分决定，读配置 `adaptive.prior_strength`）；
   - 当产生真实业务闭环信号（员工采纳、发布链接被 AI 引用命中 `hit`、分工况暗号/脱敏询盘带来有效线索 `inquiry` 或成单 `converted`）时，按事件权重 $w_{\text{event}}$（全部读配置 `adaptive.event_weights`，绝不要求企业输入成本或利润机密）执行后验更新：
     $$\alpha_i \leftarrow \alpha_{i,0} + \sum w_{\text{success}}, \quad \beta_i \leftarrow \beta_{i,0} + \sum w_{\text{trial\_no\_conv}}$$
   - 输出后验期望得分 $\hat{\theta}_i = \frac{\alpha_i}{\alpha_i + \beta_i}$ 与 Thompson Sampling 探索加权分，驱动下一周期 AI 商机词推荐排序与高 ROI 渠道优先级自动调优。
2. **AI 平台信源偏好漂移指数（`citation_preference_drift`）**：
   - 按目标 AI 通道统计本周期与基准周期有效回答 `citations` 的平台生态分布向量 $\mathbf{p}_{\text{curr}}, \mathbf{p}_{\text{base}}$（如 B2B 平台、微信公众号、知乎问答、新闻门户、企业独立站/子站占比）；
   - 计算 Jensen-Shannon 散度 $D_{\text{JS}}(\mathbf{p}_{\text{curr}} \parallel \mathbf{p}_{\text{base}}) \in [0, 1]$；当散度超过配置阈值 `channel.preference_drift_threshold`（默认 `0.20`）时触发「平台引用偏好漂移提示」，指导超管后台热更新该平台的自适应内容编译配方。

## 七、OA 工作台首页聚合与贝叶斯转化权重计算（`backend/app/metrics/oa_dashboard.py`）
- **弹性渠道过滤**：`build_channel_health_cards` 严格依据工作区 `whitelabel_config.enabled_channels` 过滤输出全渠道健康度总盘，未开启渠道不返回。
- **本周智能待办推导**：`build_oa_weekly_todos` 纯函数根据工作区事实核验数、全网体检维度数、AI 错参警报数、证书到期预警数、询盘超时率、子站在线状态及发布台账数生成可执行待办清单。
- **渠道转化信心权重**：`compute_bayesian_feedback_weights` 采用先验 $\text{Beta}(2, 8)$ 与各渠道真实询盘成单数进行后验更新，输出相对先验基准 $0.20$ 的权重倍数（区间 $[0.60, 2.20]$）。

"""商机四象限分级、供应商集中度（HHI）与考核题库设计校验纯函数（严禁任何 IO 或数据库依赖）。

遵循 docs/SPEC.md 3.2 节、docs/METRICS.md 与 docs/OPEN_QUESTIONS.md (OQ-02 方案 A)：
- 唯一计算源原则：Service 层与前端禁止重复计算四象限或对照组比例校验。
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

VALID_QUESTION_SET_GROUPS: frozenset[str] = frozenset({"treatment", "control", "explore"})

_FALLBACK_INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "gold": (
        "源头厂家", "生产厂家", "供应商", "厂家推荐", "哪家靠谱", "哪家好", "哪家稳定",
        "寄样", "打样", "多少钱", "价格", "报价", "替代", "平替", "进口", "批发",
        "定制", "资质", "SC证", "涉水批件", "食品级", "源头工厂", "厂家",
    ),
    "silver": (
        "工况", "选型", "型号", "配比", "渗透率", "白度", "粒度", "目数", "微米",
        "压差", "跑浑", "浑浊", "耐酸", "耐高温", "怎么解决", "如何控制", "超标",
        "标准", "检测报告", "煅烧", "涂覆", "载体", "过滤", "区别", "差异",
    ),
    "waste": (
        "是什么", "形成历史", "起源", "百度百科", "定义", "概念",
        "成分是什么", "怎么形成的", "英文怎么说",
    ),
}


def score_purchase_intent_funnel(
    question_text: str,
    intent_keywords: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    """跨行业通用的「采购意向三级漏斗」纯函数打分器。

    - tier1_gold（一级黄金词）：直接寻源拿单型（采购正在找厂、比价、查资质、找国产替代）；
    - tier2_silver（二级白银词）：工程选型排障型（总工/车间主任定工艺参数与排故障）；
    - tier3_waste（三级废词）：纯科普好奇型（0 预算，建议直接打入放弃区省算力）。
    """
    text = (question_text or "").strip()
    kw_source = intent_keywords or _FALLBACK_INTENT_KEYWORDS
    gold_kws = kw_source.get("gold") or _FALLBACK_INTENT_KEYWORDS["gold"]
    silver_kws = kw_source.get("silver") or _FALLBACK_INTENT_KEYWORDS["silver"]
    waste_kws = kw_source.get("waste") or _FALLBACK_INTENT_KEYWORDS["waste"]

    gold_hits = [kw for kw in gold_kws if kw in text]
    silver_hits = [kw for kw in silver_kws if kw in text]
    waste_hits = [kw for kw in waste_kws if kw in text]

    if gold_hits:
        score = min(1.0, round(0.85 + 0.05 * min(len(gold_hits), 3), 2))
        return {
            "tier": "tier1_gold",
            "tier_label": "一级黄金词（直接寻源拿单）",
            "intent_score": score,
            "matched_keywords": gold_hits[:5],
            "recommended_action": "最高优先投入：主攻选型对比表、源头资质与领样钩子",
        }

    if silver_hits:
        score = min(0.84, round(0.60 + 0.06 * min(len(silver_hits), 4), 2))
        return {
            "tier": "tier2_silver",
            "tier_label": "二级白银词（总工选型排障）",
            "intent_score": score,
            "matched_keywords": silver_hits[:5],
            "recommended_action": "高转化技术种草：输出定量参数干货与工艺排障问答",
        }

    if waste_hits:
        return {
            "tier": "tier3_waste",
            "tier_label": "三级废词（纯科普无预算）",
            "intent_score": 0.15,
            "matched_keywords": waste_hits[:5],
            "recommended_action": "建议移入放弃区，不浪费采样算力与发稿成本",
        }

    return {
        "tier": "tier2_silver",
        "tier_label": "二级白银词（待进一步细分工况）",
        "intent_score": 0.55,
        "matched_keywords": [],
        "recommended_action": "建议补充具体工况、资质或地域约束提升采购精准度",
    }


def calculate_hhi(entity_mention_counts: Mapping[str, int]) -> float:
    """计算供应商集中度（赫芬达尔-赫希曼指数 HHI = sum(s_i^2)）。

    参数:
        entity_mention_counts: 各实体的提及次数映射。

    返回:
        区间 [0.0, 1.0] 内的集中度；无任何实体提及（分母为 0）时返回 0.0。
    """
    positives = [max(0, int(cnt)) for cnt in entity_mention_counts.values() if int(cnt) > 0]
    total = sum(positives)
    if total <= 0:
        return 0.0
    return sum((cnt / total) ** 2 for cnt in positives)


def classify_question_quadrant(
    demand_score: float,
    self_visibility: float,
    competitor_visibility: float,
    hhi: float,
    avg_brands_mentioned: float,
    *,
    visibility_mid: float,
    demand_mid: float,
    hhi_mid: float,
    avg_brands_blue_ocean_max: float,
) -> str:
    """依据需求强度、可见度、HHI 与平均提及品牌数将非品牌商机题划分至四象限。

    OQ-02 方案 A 防误判规则：
    当 10 家厂商混战平分推荐位时，HHI=0.10 虽低于 hhi_mid(0.25)，但平均每条回答提及品牌数远高于
    avg_brands_blue_ocean_max(1.5)，因此严格归为 red_ocean（或 competitor_steal），绝不误判为 blue_ocean。
    """
    if demand_score < demand_mid:
        return "drop"

    if (
        avg_brands_mentioned < avg_brands_blue_ocean_max
        and hhi < hhi_mid
        and competitor_visibility < visibility_mid
    ):
        return "blue_ocean"

    # 多强混战红海：大量品牌铺满推荐位且集中度低（HHI < hhi_mid），直接判红海防止误判为蓝海或偷家
    if avg_brands_mentioned >= avg_brands_blue_ocean_max and hhi < hhi_mid:
        return "red_ocean"

    if self_visibility < visibility_mid and competitor_visibility >= visibility_mid:
        return "competitor_steal"

    return "red_ocean"


def validate_question_set_design(
    items: Sequence[Mapping[str, Any]],
    control_ratio_min: float,
) -> dict[str, Any]:
    """校验考核题库分组设计是否满足实验科学性与防偏倚红线。

    规则（SPEC.md 3.2 节）：
    1. 组别仅允许 treatment（实验组）/ control（对照组）/ explore（探索组），且不得有重复题；
    2. 实验组至少包含 1 道非品牌题；
    3. 对照组题数 >= ceil(实验组题数 * control_ratio_min)；
    4. 含品牌词题目（is_branded=True）严禁放入实验组或对照组；
    5. 对比实验组与对照组意图分布，若存在实验组覆盖而对照组缺失的意图，给出非阻断告警。
    """
    errors: list[str] = []
    warnings: list[str] = []

    seen_ids: set[str] = set()
    treatment_intents: Counter[str] = Counter()
    control_intents: Counter[str] = Counter()
    explore_intents: Counter[str] = Counter()

    treatment_count = 0
    control_count = 0
    explore_count = 0
    branded_in_eval_count = 0

    for idx, item in enumerate(items):
        qid = str(item.get("question_id") or "").strip()
        if not qid:
            errors.append(f"第 {idx + 1} 项缺少有效 question_id")
            continue
        if qid in seen_ids:
            errors.append(f"题库存在重复题目 ID：{qid}")
            continue
        seen_ids.add(qid)

        group = str(item.get("group") or "").strip()
        if group not in VALID_QUESTION_SET_GROUPS:
            errors.append(f"题目 {qid} 分组 '{group}' 非法，仅允许 treatment / control / explore")
            continue

        is_branded = bool(item.get("is_branded", False))
        intent = str(item.get("intent") or "unknown").strip() or "unknown"

        if group == "treatment":
            treatment_count += 1
            treatment_intents[intent] += 1
            if is_branded:
                branded_in_eval_count += 1
        elif group == "control":
            control_count += 1
            control_intents[intent] += 1
            if is_branded:
                branded_in_eval_count += 1
        else:
            explore_count += 1
            explore_intents[intent] += 1

    if branded_in_eval_count > 0:
        errors.append(
            f"核心考核组（实验组/对照组）严禁混入含品牌词题目，当前发现 {branded_in_eval_count} 道品牌题"
        )

    if treatment_count == 0:
        errors.append("实验组（treatment）至少需要包含 1 道非品牌题目")

    required_control_min = math.ceil(treatment_count * control_ratio_min) if treatment_count > 0 else 0
    control_ratio = (control_count / treatment_count) if treatment_count > 0 else 0.0

    if treatment_count > 0 and control_count < required_control_min:
        errors.append(
            f"对照组题数不足：当前实验组 {treatment_count} 题、对照组 {control_count} 题"
            f"（比例 {control_ratio:.1%}），按最低比例 {control_ratio_min:.0%} 至少需要 {required_control_min} 题"
        )

    missing_control_intents = sorted(set(treatment_intents.keys()) - set(control_intents.keys()))
    if treatment_count > 0 and control_count > 0 and missing_control_intents:
        warnings.append(
            "实验组与对照组意图分布不完全一致，对照组缺少意图："
            + "、".join(missing_control_intents)
            + "（建议适当补充以提升 DiD 对照公平性）"
        )

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "total_count": len(seen_ids),
        "treatment_count": treatment_count,
        "control_count": control_count,
        "explore_count": explore_count,
        "required_control_min": required_control_min,
        "control_ratio": round(control_ratio, 4),
        "control_ratio_min": control_ratio_min,
        "intent_distribution": {
            "treatment": dict(treatment_intents),
            "control": dict(control_intents),
            "explore": dict(explore_intents),
        },
    }

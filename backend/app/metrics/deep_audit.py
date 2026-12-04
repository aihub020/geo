"""一键企业 GEO 战略深度体检：综合主评分（GEO 占 85% / 官网仅 15%）与战略整改纯函数。"""

from __future__ import annotations

from typing import Any


def compute_enterprise_health_score(
    *,
    website_score: float | None,
    presence_scores: dict[str, float | None],
    ai_mention_rate: float | None,
    ai_recommendation_rate: float | None,
    hallucination_count: int = 0,
    negative_count: int = 0,
    opportunity_count: int = 0,
    credible_opportunity_count: int = 0,
    website_issues: list[dict[str, Any]] | None = None,
    presence_issues: list[dict[str, Any]] | None = None,
    blind_spot_count: int = 0,
    untracked_competitor_count: int = 0,
) -> dict[str, Any]:
    """计算企业 GEO 战略健康主评分（0-100）：AI推荐40% + 外部信源25% + 蓝海切入20% + 官网底盘15%。"""
    # 1. AI 搜索推荐力（40% — 核心主权重）
    if ai_mention_rate is not None and ai_recommendation_rate is not None:
        raw_ai = float(ai_mention_rate) * 50.0 + float(ai_recommendation_rate) * 50.0
        penalty = min(35.0, hallucination_count * 12.0 + negative_count * 15.0)
        ai_val = round(max(0.0, min(100.0, raw_ai - penalty)), 1)
    else:
        ai_val = 0.0

    # 2. 外部高权信源覆盖度（25%）
    valid_presence = [float(v) for v in presence_scores.values() if v is not None]
    presence_val: float | None = (
        round(sum(valid_presence) / len(valid_presence), 1) if valid_presence else None
    )

    # 3. 蓝海新市场储备与承接准备度（20%，无机会数据时诚实记 0 分，不编造 25 分保底）
    if opportunity_count > 0:
        blue_val = round(min(100.0, 45.0 + opportunity_count * 8.0 + credible_opportunity_count * 12.0), 1)
    else:
        blue_val = 0.0

    # 4. 企业官网技术底盘（15% — 退居辅助底盘，不喧宾夺主）
    web_val = float(website_score) if website_score is not None else 0.0

    parts: list[tuple[float, float]] = [(ai_val, 0.40), (blue_val, 0.20), (web_val, 0.15)]
    if presence_val is not None:
        parts.append((presence_val, 0.25))
    weight_sum = sum(w for _, w in parts)
    overall = round(sum(val * (w / weight_sum) for val, w in parts), 1) if weight_sum > 0 else 0.0

    if overall >= 80:
        grade, grade_label, verdict = "A", "行业领跑", "AI 推荐位与外部权威信源已形成护城河，可向高利润细分新市场扩张。"
    elif overall >= 65:
        grade, grade_label, verdict = "B", "具备基础", "已有一定全网声量，但核心卖点与高利润工况尚未占领 AI 首推位。"
    elif overall >= 45:
        grade, grade_label, verdict = "C", "明显掉队", "采购商在 AI 搜源头厂家时，大量询盘正被高权平台同行截胡，急需补齐真实高权信源与硬参数证据。"
    else:
        grade, grade_label, verdict = "D", "高危隐身", "企业真实硬实力（产线/参数/检测资质）在 AI 世界几乎不可见，当务之急是立刻铺设结构化高权信源并改造纯文字参数表。"

    # 按投入产出比生成 P0 / P1 / P2 战略整改路线图
    action_plan: list[dict[str, str]] = []

    if ai_recommendation_rate is not None and ai_recommendation_rate < 0.30:
        action_plan.append(
            {
                "priority": "P0（第 1 周立刻做 · 零会员费）",
                "module": "铺设免费高权信源",
                "problem": f"当前 AI 推荐率仅 {round(ai_recommendation_rate * 100, 1)}%，实测发现已有 {untracked_competitor_count} 家同行正在抢占前排推荐位。",
                "action": "立刻把企业真实底牌（核验规格参数、资质认证、交期/起订量边界与量化案例）发布到高权阵地：知乎 + 搜狐号 + B2B 平台 + 微信公众号 + 短视频实测口播。",
            }
        )

    if blind_spot_count > 0:
        action_plan.append(
            {
                "priority": "P0（第 1–2 周 · 盘活现有平台）",
                "module": "详情页纯文字参数化改造 + 补齐 AI 认知盲区",
                "problem": f"企业填报的核心优势中，有 {blind_spot_count} 项在 AI 回答里完全未被提及（AI 难以读取纯图片详情页）。",
                "action": "在官网与 B2B 店铺热销品顶部补充纯文字「型号 + 核心数字规格参数 + 权威认证编号 + 交期与试样说明」结构化参数表，便于 AI 与搜索引擎直接抽取。",
            }
        )

    if hallucination_count > 0 or negative_count > 0:
        action_plan.append(
            {
                "priority": "P0（立刻止血）",
                "module": "AI 口碑与幻觉排雷",
                "problem": f"检测到 {hallucination_count} 处参数冲突、{negative_count} 条负面风险。",
                "action": "按疑似误导信源网址定向纠错，并用权威参数表与检测报告覆盖旧口径。",
            }
        )

    if opportunity_count > 0:
        action_plan.append(
            {
                "priority": "P1（第 2–4 周 · 跳出红海内卷）",
                "module": "切入高利润蓝海细分赛道",
                "problem": "传统通用产品红海竞争激烈、利润薄，但高纯/特种工况细分领域目前 AI 回答中头部尚未垄断。",
                "action": "依托「源头产能 + 权威资质 + 免费寄样」优势，优先制作 2 篇《国产平替进口标杆牌号对照表》与《高毛利细分工况选型参数表》，卡位高意向细分询盘。",
            }
        )

    if website_issues:
        action_plan.append(
            {
                "priority": "P2（长期底盘 · 顺手补齐）",
                "module": "官网底盘与 L1 自有档案页",
                "problem": f"官网存在 {len(website_issues)} 项技术短板（如缺 HTTPS / JSON-LD / robots.txt），但不必停下业务重做大官网。",
                "action": "先用工作台 L1 档案页承载结构化参数表与领样暗号，后期再顺手为老官网补上 HTTPS 与 JSON-LD 名片代码即可。",
            }
        )

    return {
        "overall_score": overall,
        "grade": grade,
        "grade_label": grade_label,
        "verdict": verdict,
        "dimension_scores": {
            "ai_visibility": ai_val,
            "presence_platforms": presence_val,
            "blue_ocean": blue_val,
            "website": round(web_val, 1),
        },
        "action_plan": action_plan,
    }

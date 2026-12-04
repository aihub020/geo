"""OA 协同工作台纯函数聚合计算模块（无 IO、无数据库依赖）。

遵循指标单一计算源原则：
1. 弹性渠道列表清洗与默认值归一；
2. 根据工作区真实业务快照生成本周智能增单待办工单；
3. 按工作区启用渠道过滤生成全渠道健康度总盘；
4. 基于 Beta-Binomial 后验更新计算各渠道转化信心权重（越用越懂企业进化闭环）。
"""

from __future__ import annotations

from typing import Any

DEFAULT_ENABLED_CHANNELS: tuple[str, ...] = (
    "website",
    "ai_platforms",
    "search_engine",
    "b2b",
    "wiki_registry",
    "wechat",
    "zhihu",
    "douyin",
    "subsite",
)

CHANNEL_META: dict[str, dict[str, str]] = {
    "website": {"name": "企业官网", "audit_dim": "website", "fix_page": "subsite"},
    "ai_platforms": {"name": "国内主流 AI", "audit_dim": "ai_overview", "fix_page": "monitor"},
    "search_engine": {"name": "百度 / 搜狗搜索", "audit_dim": "seo", "fix_page": "subsite"},
    "b2b": {"name": "1688 / 爱采购", "audit_dim": "b2b", "fix_page": "content"},
    "wiki_registry": {"name": "百科 / 工商信息", "audit_dim": "wiki", "fix_page": "content"},
    "wechat": {"name": "公众号 / 视频号", "audit_dim": "social", "fix_page": "content"},
    "zhihu": {"name": "知乎专栏", "audit_dim": "social", "fix_page": "content"},
    "douyin": {"name": "抖音短视频", "audit_dim": "social", "fix_page": "content"},
    "subsite": {"name": "企业 AI 专属子站", "audit_dim": "directory", "fix_page": "subsite"},
}


def normalize_enabled_channels(raw_channels: list[str] | tuple[str, ...] | None) -> list[str]:
    """规范化工作区弹性启用渠道列表，保持顺序且至少保留 1 个渠道。"""
    if not raw_channels:
        return list(DEFAULT_ENABLED_CHANNELS)
    valid_set = set(DEFAULT_ENABLED_CHANNELS)
    result: list[str] = []
    seen: set[str] = set()
    for ch in raw_channels:
        cid = str(ch).strip()
        if cid in valid_set and cid not in seen:
            seen.add(cid)
            result.append(cid)
    return result or list(DEFAULT_ENABLED_CHANNELS[:1])


def build_channel_health_cards(
    enabled_channels: list[str],
    audit_scores: dict[str, dict[str, Any]],
    ai_recommend_pct: float | None,
    directory_status: str | None,
) -> list[dict[str, Any]]:
    """仅对当前企业启用的渠道输出健康度卡片（未启用渠道不返回）。"""
    normalized = normalize_enabled_channels(enabled_channels)
    cards: list[dict[str, Any]] = []
    for cid in normalized:
        meta = CHANNEL_META[cid]
        dim = meta["audit_dim"]
        score: int | None = None
        status_label = "待体检"
        issue_count = 0

        if dim == "ai_overview":
            if ai_recommend_pct is not None:
                score = max(0, min(100, int(round(ai_recommend_pct * 100))))
                status_label = "推荐良好" if score >= 60 else ("急需抢占" if score >= 30 else "严重缺席")
            else:
                status_label = "待实测"
        elif dim == "directory":
            if directory_status == "online":
                score = 88
                status_label = "正常在线"
            elif directory_status == "degraded":
                score = 45
                status_label = "停费降级"
            elif directory_status == "offline":
                score = 0
                status_label = "已下线"
            else:
                score = None
                status_label = "待上线编译"
        else:
            audit_item = audit_scores.get(dim)
            if audit_item is not None and audit_item.get("score") is not None:
                score = int(round(float(audit_item["score"])))
                issue_count = int(audit_item.get("issue_count") or 0)
                status_label = "健康良好" if score >= 75 else ("有优化空间" if score >= 55 else "存在硬伤")

        cards.append(
            {
                "channel_id": cid,
                "channel_name": meta["name"],
                "score": score,
                "status_label": status_label,
                "issue_count": issue_count,
                "fix_page": meta["fix_page"],
            }
        )
    return cards


def build_oa_weekly_todos(
    *,
    verified_fact_count: int,
    audit_count: int,
    completed_run_count: int,
    hallucination_count: int,
    expiring_cert_count: int,
    directory_online: bool,
    action_log_count: int,
    sla_breach_count: int,
    question_count: int,
) -> list[dict[str, Any]]:
    """根据工作区实时数据状态生成本周智能增单待办工单（纯函数）。"""
    todos: list[dict[str, Any]] = []

    if hallucination_count > 0:
        todos.append(
            {
                "id": "todo-hallucination",
                "priority": "紧急",
                "title": f"处理 {hallucination_count} 条 AI 错参误导或负面风险警报",
                "description": "AI 引用了错误或过时页面导致我方参数口径偏差，请核对祸首链接并生成纠错内容。",
                "target_page": "monitor",
                "done": False,
            }
        )

    if expiring_cert_count > 0:
        todos.append(
            {
                "id": "todo-cert-expiry",
                "priority": "紧急",
                "title": f"更新 {expiring_cert_count} 项即将到期/已过期的资质证书",
                "description": "资质到期前未更新将自动暂停被内容生成与 AI 档案子站引用，请及时上传新证。",
                "target_page": "brain",
                "done": False,
            }
        )

    todos.append(
        {
            "id": "todo-brain-facts",
            "priority": "本周必做",
            "title": (
                f"企业知识大脑已核验 {verified_fact_count} 条核心事实"
                if verified_fact_count > 0
                else "完成企业知识大脑建档（3 分钟极速录入或上传画册解析）"
            ),
            "description": "核验产品参数、适用工况与资质底牌，是防止 AI 胡编和通过合规闸门的基础。",
            "target_page": "brain",
            "done": verified_fact_count >= 5,
        }
    )

    todos.append(
        {
            "id": "todo-keywords",
            "priority": "本周必做",
            "title": (
                f"AI 商机词库已沉淀 {question_count} 条采购问题"
                if question_count > 0
                else "生成并锁定本期 AI 高转化商机词库"
            ),
            "description": "基于询盘与行业问答自动筛出空白易抢词和同行霸榜必争词。",
            "target_page": "keywords",
            "done": question_count >= 10,
        }
    )

    todos.append(
        {
            "id": "todo-audit-scan",
            "priority": "本周必做",
            "title": (
                f"已完成 {audit_count} 项外部渠道与内部流程体检"
                if audit_count > 0
                else "点击执行「一键全渠道深度扫描」摸清外网硬伤"
            ),
            "description": "自动诊断官网可读性、搜索引擎收录、1688 规格文字化与百科口径一致性。",
            "target_page": "audit",
            "done": audit_count >= 5,
        }
    )

    if sla_breach_count > 0:
        todos.append(
            {
                "id": "todo-inquiry-sla",
                "priority": "紧急",
                "title": f"跟进 {sla_breach_count} 条首次响应超时的客户询盘",
                "description": "响应超时会导致高意向买家直接流失给同行，建议优化销售接单话术与分配流程。",
                "target_page": "inquiries",
                "done": False,
            }
        )

    todos.append(
        {
            "id": "todo-subsite",
            "priority": "增单推荐",
            "title": (
                "企业 AI 专属子站已在线，定期补充领样暗号与秒推收录"
                if directory_online
                else "一键编译上线「企业 AI 专属子站」并秒推搜索引擎收录"
            ),
            "description": "零渲染障碍纯文本档案页，供豆包、DeepSeek 等蜘蛛直接读取参数并转化客户。",
            "target_page": "subsite",
            "done": directory_online,
        }
    )

    todos.append(
        {
            "id": "todo-action-ledger",
            "priority": "增单推荐",
            "title": (
                f"已登记 {action_log_count} 条外网发布链接，追踪 AI 引用命中"
                if action_log_count > 0
                else "生产分平台定制稿件并登记发布链接至协同工单"
            ),
            "description": "按平台偏好发布内容并回填 URL，系统自动追踪是否进入 AI 引用列表。",
            "target_page": "sales",
            "done": action_log_count > 0 and completed_run_count >= 2,
        }
    )

    return todos


def compute_bayesian_feedback_weights(
    channel_stats: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """基于 Beta-Binomial 后验更新计算各获客渠道转化信心权重（纯函数）。

    先验 Beta(alpha=2, beta=8) 对应 20% 基准预期，随真实询盘与成单次数自动进化。
    """
    results: list[dict[str, Any]] = []
    for row in channel_stats:
        name = str(row.get("channel") or "未知渠道")
        inquiries = max(0, int(row.get("inquiries") or 0))
        converted = max(0, min(inquiries, int(row.get("converted") or 0)))
        ai_inquiries = max(0, int(row.get("ai_inquiries") or 0))

        alpha_post = 2.0 + float(converted)
        beta_post = 8.0 + float(max(0, inquiries - converted))
        posterior_mean = alpha_post / (alpha_post + beta_post)
        # 权重系数：相对先验 0.20 的倍数，限制在 [0.60, 2.20]
        weight_multiplier = round(max(0.60, min(2.20, posterior_mean / 0.20)), 2)

        results.append(
            {
                "channel": name,
                "inquiries": inquiries,
                "converted": converted,
                "ai_inquiries": ai_inquiries,
                "posterior_conversion_rate": round(posterior_mean, 4),
                "weight_multiplier": weight_multiplier,
                "suggestion": (
                    f"转化信心权重上调至 {weight_multiplier}x，建议下月加码投入"
                    if weight_multiplier >= 1.15
                    else (
                        f"当前权重 {weight_multiplier}x，保持常规跟进与响应提速"
                        if weight_multiplier >= 0.9
                        else f"当前权重 {weight_multiplier}x，建议检查承接话术或减少无效曝光"
                    )
                ),
            }
        )
    results.sort(key=lambda x: x["weight_multiplier"], reverse=True)
    return results

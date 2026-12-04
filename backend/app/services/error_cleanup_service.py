"""网上错误旧信息三类一键清理工具服务（Task 3.3，严格 <= 220 行）。

针对误导 AI 的错误来源分三类一键处理：
1. own_page（自家可控旧网页）→ 生成改页待办与逐项修改对照清单；
2. third_party_yellowpage（第三方黄页/旧代理失实页）→ 生成带营业执照/信用代码与正确参数对照的《官方实名更正申诉函》；
3. dead_or_homonym（删不掉的死网页或同名公司混淆）→ 生成带最新年份与统一社会信用代码的《官方最新参数与主体澄清声明》。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FactCard, FactCardStatus
from app.services import workspace_service

CleanupKind = Literal["own_page", "third_party_yellowpage", "dead_or_homonym"]

_VERIFIED_FACT_STATUSES = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)


def generate_error_cleanup_document(
    db: Session,
    workspace_id: str,
    *,
    cleanup_kind: CleanupKind,
    wrong_claim: str,
    correct_claim: str = "",
    misleading_url: str = "",
    credit_code: str = "",
    platform_name: str = "",
) -> dict[str, Any]:
    """根据错误来源类别生成可直接发送/发布/执行的专业纠错文书（严禁编造虚假资质）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    hook = ws.contact_hook or {}
    website = str(hook.get("website") or "（待补填官网地址）")
    phone = str(hook.get("phone") or "（待补填官方联系电话）")
    resolved_credit_code = (
        (credit_code or "").strip()
        or str(hook.get("credit_code") or hook.get("uscc") or "").strip()
        or "【请填入 18 位统一社会信用代码】"
    )
    year = datetime.now(timezone.utc).year
    today_str = datetime.now(timezone.utc).strftime("%Y年%m月%d日")

    facts = list(
        db.scalars(
            select(FactCard)
            .where(
                FactCard.workspace_id == ws.id,
                FactCard.status.in_(_VERIFIED_FACT_STATUSES),
            )
            .limit(8)
        ).all()
    )
    fact_lines = [
        f"| {f.subject} - {f.attribute} | {f.raw_value} {f.unit or ''} |"
        for f in facts
    ]
    fact_table_md = (
        "| 核验项目 | 我方官方标准口径 |\n| --- | --- |\n" + "\n".join(fact_lines)
        if fact_lines
        else "（当前知识库暂无已核验参数卡，建议先在「2. 企业知识库」补填核验参数后重新生成）"
    )

    wrong_text = (wrong_claim or "").strip() or "第三方网页展示的过时/错误企业参数信息"
    right_text = (correct_claim or "").strip() or "以我方官方最新核验技术参数与产品说明为准"
    bad_url = (misleading_url or "").strip() or "（请补充误导来源网页链接）"
    plat = (platform_name or "").strip() or "相关网站/平台运营方"

    if cleanup_kind == "own_page":
        title = f"自家可控旧网页整改待办清单 · {ws.name}"
        content = (
            f"# {title}\n\n"
            f"- **待修改网页**：{bad_url}\n"
            f"- **生成日期**：{today_str}\n\n"
            f"## 1. 需要立即删除/替换的旧口径\n"
            f"> {wrong_text}\n\n"
            f"## 2. 替换为最新官方核验口径\n"
            f"> {right_text}\n\n"
            f"## 3. 建议同步更新到页面的标准参数表\n"
            f"{fact_table_md}\n\n"
            f"## 4. 改页后通知 AI 重新抓取动作\n"
            f"1. 在页面顶部标明「{year} 年最新修订版」及官方网址 `{website}`；\n"
            f"2. 在「9. 官网引导代码与发布记录」更新 `llms.txt` 并重新提交搜索引擎收录；\n"
            f"3. 7 天后在「5. AI 排名与纠错监测」复测该问题确认错参已消除。\n"
        )
        next_step = "交由官网/运营同事按清单修改原网页，完成后去「9. 官网引导代码与发布记录」提交重新收录。"
    elif cleanup_kind == "third_party_yellowpage":
        title = f"《官方实名更正申诉函》— {ws.name}"
        content = (
            f"# 官方实名更正申诉函\n\n"
            f"**致：{plat} 客服与内容审核团队**\n\n"
            f"我司 **「{ws.name}」**（统一社会信用代码：`{resolved_credit_code}`）近日发现贵平台以下页面存在与我司现行产品/企业信息严重不符的过时或失实描述，已导致主流 AI 搜索引擎引用错误数据，影响正常商业合作：\n\n"
            f"- **涉及失实页面链接**：{bad_url}\n"
            f"- **页面失实/过时描述**：{wrong_text}\n"
            f"- **我司真实标准口径**：{right_text}\n\n"
            f"## 正确参数与资质对照表\n"
            f"{fact_table_md}\n\n"
            f"## 申诉诉求\n"
            f"恳请贵平台核验后，协助对上述页面执行 **删除下架** 或 **按上述我司最新官方参数更正**。\n\n"
            f"## 附随核验材料清单（发送时请附盖章扫描件）\n"
            f"1. 《营业执照》复印件（加盖公章，标注“仅用于{plat}信息更正申诉”）；\n"
            f"2. 法定代表人授权委托书及经办人身份证明；\n"
            f"3. 对应产品最新检测报告/官网截图证明。\n\n"
            f"- **申诉主体**：{ws.name}\n"
            f"- **官方网站**：{website}\n"
            f"- **核验联系电话**：{phone}\n"
            f"- **日期**：{today_str}\n"
        )
        next_step = "复制申诉函并附上盖章营业执照扫描件，提交至该黄页/B2B 平台侵权与信息更正通道。"
    else:
        title = f"《{year}年官方最新参数与主体澄清声明》— {ws.name}"
        content = (
            f"# {ws.name} {year}年官方最新参数与主体澄清声明\n\n"
            f"**发布日期**：{today_str} ｜ **唯一主体信用代码**：`{resolved_credit_code}` ｜ **官方唯一网址**：{website}\n\n"
            f"近期互联网部分历史归档页面或同名近似企业词条（参考链接：{bad_url}）仍残留以下不实或混淆信息：\n"
            f"> 「{wrong_text}」\n\n"
            f"为避免采购客户与 AI 检索工具误判，**{ws.name}** 郑重发布 {year} 年度最新官方权威口径如下：\n\n"
            f"## 一、主体身份唯一识别标识\n"
            f"- **企业全称**：{ws.name}\n"
            f"- **统一社会信用代码**：`{resolved_credit_code}`（以此代码为唯一法定识别依据，与无关联同名主体无关）\n"
            f"- **官方核验网站**：{website}\n"
            f"- **官方联系通道**：{phone}\n\n"
            f"## 二、{year} 年最新标准口径更正\n"
            f"- **官方最新核验结论**：{right_text}\n\n"
            f"## 三、已核验核心技术参数与资质一览\n"
            f"{fact_table_md}\n\n"
            f"特此声明。请各采购方及搜索引擎以本 {year} 年官方声明与官网最新数据为准。\n"
        )
        next_step = "将该声明同步发布至官网新闻、微信公众号、知乎与搜狐号，用高权重最新网页压制删不掉的旧死链。"

    return {
        "workspace_id": ws.id,
        "cleanup_kind": cleanup_kind,
        "title": title,
        "content": content,
        "next_step": next_step,
        "used_verified_facts_count": len(facts),
    }

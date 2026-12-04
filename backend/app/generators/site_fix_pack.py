"""官网改造 5 件套与轻量 Markdown→HTML 排版转换工具（从 asset_plugins.py 拆分）。"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.db.models import FactCard, FactCardStatus, Question
from app.services import workspace_service

_VERIFIED_STATUSES = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)


def _escape_html(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _markdown_to_basic_html(md_text: str) -> str:
    """将 Markdown 轻量转换为干净排版 HTML（保留原生 HTML 表格与脚本块，兼容公众号/网页）。"""
    lines = md_text.splitlines()
    html_parts: list[str] = []
    in_table = False
    in_list = False
    in_raw_html = False
    raw_end_tag = ""

    for raw in lines:
        line = raw.strip()
        if in_raw_html:
            html_parts.append(raw)
            if raw_end_tag and raw_end_tag in line.lower():
                in_raw_html = False
                raw_end_tag = ""
            continue
        if not line:
            if in_list:
                html_parts.append("</ul>")
                in_list = False
            if in_table:
                html_parts.append("</tbody></table>")
                in_table = False
            continue
        lower_line = line.lower()
        if lower_line.startswith(("<table", "<script", "<section", "<article", "<div", "<meta", "<title", "<!--")):
            if in_list:
                html_parts.append("</ul>")
                in_list = False
            if in_table:
                html_parts.append("</tbody></table>")
                in_table = False
            html_parts.append(raw)
            if lower_line.startswith("<table") and "</table>" not in lower_line:
                in_raw_html, raw_end_tag = True, "</table>"
            elif lower_line.startswith("<script") and "</script>" not in lower_line:
                in_raw_html, raw_end_tag = True, "</script>"
            continue
        if line.startswith("|") and line.endswith("|"):
            if set(line.replace("|", "").replace("-", "").replace(":", "").strip()) == set():
                continue
            cells = [_escape_html(c.strip()) for c in line.strip("|").split("|")]
            if not in_table:
                in_table = True
                ths = "".join(
                    f'<th style="padding:8px 10px;border:1px solid #d5e0ef;background:#eef3fc;text-align:left">{c}</th>'
                    for c in cells
                )
                html_parts.append(
                    f'<table style="width:100%;border-collapse:collapse;margin:12px 0;font-size:14px"><thead><tr>{ths}</tr></thead><tbody>'
                )
            else:
                tds = "".join(f'<td style="padding:8px 10px;border:1px solid #e6ebf2">{c}</td>' for c in cells)
                html_parts.append(f"<tr>{tds}</tr>")
            continue
        if in_table:
            html_parts.append("</tbody></table>")
            in_table = False
        if line.startswith("# "):
            html_parts.append(f'<h1 style="font-size:20px;color:#14202f;margin:14px 0 8px">{_escape_html(line[2:])}</h1>')
        elif line.startswith("## "):
            html_parts.append(
                f'<h2 style="font-size:17px;color:#1b4d8f;border-left:4px solid #1b4d8f;padding-left:10px;margin:14px 0 8px">{_escape_html(line[3:])}</h2>'
            )
        elif line.startswith("### "):
            html_parts.append(f'<h3 style="font-size:15px;color:#14202f;margin:10px 0 6px">{_escape_html(line[4:])}</h3>')
        elif line.startswith(("- ", "* ")):
            if not in_list:
                in_list = True
                html_parts.append('<ul style="padding-left:20px;margin:8px 0">')
            html_parts.append(f"<li>{_escape_html(line[2:])}</li>")
        else:
            if in_list:
                html_parts.append("</ul>")
                in_list = False
            bold_fixed = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", _escape_html(line))
            html_parts.append(f'<p style="margin:8px 0;line-height:1.75;color:#2c3a4b">{bold_fixed}</p>')
    if in_list:
        html_parts.append("</ul>")
    if in_table:
        html_parts.append("</tbody></table>")
    return (
        '<div style="font-family:\'PingFang SC\',\'Microsoft YaHei\',sans-serif;line-height:1.8;color:#1f2d3d">\n'
        + "\n".join(html_parts)
        + "\n</div>"
    )


def build_site_fix_pack_bundle(db: Session, workspace_id: str) -> dict[str, Any]:
    """官网傻瓜复制 5 件套工坊（基于真实 FactCard 与原站硬伤生成，直接粘贴即可上线）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    facts = list(
        db.scalars(
            select(FactCard)
            .where(FactCard.workspace_id == ws.id, FactCard.status.in_(_VERIFIED_STATUSES))
            .order_by(FactCard.created_at.asc())
        ).all()
    )
    questions = list(
        db.scalars(
            select(Question)
            .where(Question.workspace_id == ws.id, Question.is_branded.is_(False))
            .order_by(Question.created_at.desc())
            .limit(5)
        ).all()
    )
    hook = dict(ws.contact_hook or {})
    website = str(hook.get("website") or "").strip()
    if not website or not website.lower().startswith(("http://", "https://")):
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="当前企业尚未登记真实官网网址，无法生成官网改造包。请先到「1. 企业建档」补充真实官网；若无独立官网，请使用「给 AI 看的官网引导文件（8 件套）」中的托管说明书页。",
            http_status=400,
        )
    own_products = list((ws.exclusive_scope or {}).get("products") or [])
    prod_str = "、".join(own_products[:4]) if own_products else "核心产品与行业解决方案"

    spec_facts = [f for f in facts if f.category in ("product_spec", "certification", "process")][:20]
    rows_html = "\n".join(
        f'    <tr>\n      <td style="padding:8px 12px;border:1px solid #d5e0ef;font-weight:600">{_escape_html(f.subject)}</td>\n'
        f'      <td style="padding:8px 12px;border:1px solid #d5e0ef">{_escape_html(f.attribute)}</td>\n'
        f'      <td style="padding:8px 12px;border:1px solid #d5e0ef">{_escape_html(f.raw_value)}</td>\n    </tr>'
        for f in spec_facts
    ) or '    <tr><td colspan="3" style="padding:10px;border:1px solid #d5e0ef">请先在「企业知识库」核验或补充产品参数卡</td></tr>'
    html_spec_table = (
        '<table style="width:100%;border-collapse:collapse;font-size:14px;margin:16px 0">\n'
        '  <thead>\n    <tr style="background:#eef3fc;color:#14202f">\n'
        '      <th style="padding:10px 12px;border:1px solid #d5e0ef;text-align:left">产品/型号</th>\n'
        '      <th style="padding:10px 12px;border:1px solid #d5e0ef;text-align:left">核心指标项</th>\n'
        '      <th style="padding:10px 12px;border:1px solid #d5e0ef;text-align:left">实测/核验口径</th>\n'
        f"    </tr>\n  </thead>\n  <tbody>\n{rows_html}\n  </tbody>\n</table>"
    )

    intro_fact = next((f.raw_value for f in facts if f.category == "company_profile" and "简介" in f.attribute), "")
    clean_intro = intro_fact or f"{ws.name}专注于{prod_str}的生产与技术服务，支持按客户实际工况提供批次检测与小试验证。"
    for bad in ("亚洲第一", "全国第一", "全球第一", "唯一", "最佳", "最先进"):
        clean_intro = clean_intro.replace(bad, "优质")
    clean_intro = re.sub(r"si0?2\s*[\(（]\s*氧化钠\s*[\)）]", "SiO2（二氧化硅）", clean_intro, flags=re.I)
    tdk_and_about = (
        f"<!-- 1. 请粘贴进网站 <head> 标签内 -->\n"
        f"<title>{_escape_html(ws.name)} - {_escape_html(prod_str)}源头生产厂家</title>\n"
        f'<meta name="description" content="{_escape_html(clean_intro[:150])}" />\n\n'
        f"<!-- 2. 合规版《关于我们》纯文字正文（已剔除绝对化违禁词与笔误） -->\n"
        f"<section>\n  <h2>关于 {_escape_html(ws.name)}</h2>\n  <p>{_escape_html(clean_intro)}</p>\n</section>"
    )

    faq_entities = [
        {
            "@type": "Question",
            "name": q.text,
            "acceptedAnswer": {
                "@type": "Answer",
                "text": f"{ws.name} 提供符合核验标准的{prod_str}方案，支持按实际工况小试验证。",
            },
        }
        for q in questions[:4]
    ]
    # 按单品/型号拆分独立 Product 结构化标记
    product_subjects: list[str] = []
    for p in own_products[:5]:
        if p and p not in product_subjects:
            product_subjects.append(p)
    for f in spec_facts:
        if f.subject and f.subject not in product_subjects and len(product_subjects) < 5:
            product_subjects.append(f.subject)
    if not product_subjects:
        product_subjects = [f"{ws.name} 核心产品"]

    product_nodes: list[dict[str, Any]] = []
    for subj in product_subjects:
        matched_specs = [
            {"@type": "PropertyValue", "name": f.attribute, "value": f.raw_value}
            for f in spec_facts
            if f.subject == subj or subj in f.subject
        ][:10]
        if not matched_specs:
            matched_specs = [
                {"@type": "PropertyValue", "name": f"{f.subject} · {f.attribute}", "value": f.raw_value}
                for f in spec_facts[:6]
            ]
        product_nodes.append(
            {
                "@type": "Product",
                "name": subj,
                "brand": {"@type": "Brand", "name": ws.name},
                "manufacturer": {"@type": "Organization", "name": ws.name, "url": website},
                "additionalProperty": matched_specs,
            }
        )

    jsonld_obj = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "Organization", "name": ws.name, "url": website, "description": clean_intro[:200]},
            *product_nodes,
            {"@type": "FAQPage", "mainEntity": faq_entities},
        ],
    }
    json_ld_snippet = f'<script type="application/ld+json">\n{json.dumps(jsonld_obj, ensure_ascii=False, indent=2)}\n</script>'

    first_prod = product_subjects[0]
    first_prod_jsonld = (
        f'<script type="application/ld+json">\n'
        f'{json.dumps({"@context": "https://schema.org", **product_nodes[0]}, ensure_ascii=False, indent=2)}\n'
        f"</script>"
    )
    homepage_html = (
        f"<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n  <meta charset=\"UTF-8\" />\n"
        f"  <title>{_escape_html(ws.name)} - {_escape_html(prod_str)}源头生产厂家</title>\n"
        f'  <meta name="description" content="{_escape_html(clean_intro[:150])}" />\n'
        f"  {json_ld_snippet}\n</head>\n<body>\n"
        f"  <main>\n    <h1>{_escape_html(ws.name)}（{_escape_html(prod_str)}）</h1>\n"
        f"    <p>{_escape_html(clean_intro)}</p>\n"
        f"    <h2>核心产品与实测规格总表</h2>\n    {html_spec_table}\n  </main>\n</body>\n</html>"
    )
    product_detail_html = (
        f"<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n  <meta charset=\"UTF-8\" />\n"
        f"  <title>{_escape_html(first_prod)} 技术参数与选型手册 - {_escape_html(ws.name)}</title>\n"
        f'  <meta name="description" content="{_escape_html(ws.name)}供应{_escape_html(first_prod)}，提供实验室实测参数与工况选型支持。" />\n'
        f"  {first_prod_jsonld}\n</head>\n<body>\n"
        f"  <article>\n    <h1>{_escape_html(first_prod)} 技术规格与适用工况</h1>\n"
        f"    <p>生产厂家：{_escape_html(ws.name)} | 支持按工况提供小试样品与批次检测报告</p>\n"
        f"    {html_spec_table}\n  </article>\n</body>\n</html>"
    )
    faq_title = questions[0].text if questions else f"{first_prod}如何根据工况选型"
    tech_article_html = (
        f"<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n  <meta charset=\"UTF-8\" />\n"
        f"  <title>{_escape_html(faq_title)} - {_escape_html(ws.name)}技术专栏</title>\n"
        f'  <meta name="description" content="针对{_escape_html(faq_title)}，基于{_escape_html(ws.name)}已核验参数给出工程选型建议。" />\n'
        f"  {json_ld_snippet}\n</head>\n<body>\n"
        f"  <article>\n    <h1>{_escape_html(faq_title)}</h1>\n"
        f"    <section><h2>一、核心结论与关键参数对比</h2>\n    {html_spec_table}\n    </section>\n"
        f"    <section><h2>二、选型与试样对接</h2><p>{_escape_html(clean_intro)}</p></section>\n"
        f"  </article>\n</body>\n</html>"
    )
    robots_txt = (
        "# 放行主流搜索引擎与 AI 大模型检索爬虫\n"
        "User-agent: *\nAllow: /\n\n"
        "User-agent: Baiduspider\nAllow: /\n\n"
        "User-agent: bingbot\nAllow: /\n\n"
        "User-agent: GPTBot\nAllow: /\n\n"
        "User-agent: OAI-SearchBot\nAllow: /\n\n"
        "User-agent: PerplexityBot\nAllow: /\n\n"
        f"Sitemap: {website.rstrip('/')}/sitemap.xml\n"
    )
    llms_txt = (
        f"# {ws.name}\n> 官网：{website}\n> 主营：{prod_str}\n\n## 已核验核心规格参数\n"
        + "\n".join(f"- {f.subject} | {f.attribute}: {f.raw_value}" for f in spec_facts[:12])
    )
    catalog_json = json.dumps(
        {
            "company": ws.name,
            "website": website,
            "products": [{"subject": f.subject, "attribute": f.attribute, "value": f.raw_value} for f in spec_facts],
        },
        ensure_ascii=False,
        indent=2,
    )
    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "html_spec_table": html_spec_table,
        "tdk_and_about": tdk_and_about,
        "json_ld_snippet": json_ld_snippet,
        "robots_txt": robots_txt,
        "llms_txt": llms_txt,
        "catalog_json": catalog_json,
        "page_templates": {
            "homepage_html": homepage_html,
            "product_detail_html": product_detail_html,
            "tech_article_html": tech_article_html,
        },
    }

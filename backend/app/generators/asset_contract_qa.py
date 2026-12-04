"""统一结构化契约包装（geoflow.me 标准）、观察号隔离净化与 4 维真实质检门禁。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Entity, EntityRole, FactCard, GeneratedAsset, Workspace
from app.generators.asset_plugins import _CATEGORY_LABELS, _escape_html

_FIRST_PERSON_RE = re.compile(r"我们公司|我司|本厂|本公司|我们厂|咱厂|咱们厂|敝司")
_PHONE_RE = re.compile(r"(?<!\d)(?:1[3-9]\d{9}|400[-\s]?\d{3}[-\s]?\d{4}|0\d{2,3}[-\s]?\d{7,8})(?!\d)")
_WECHAT_RE = re.compile(r"(?:微信|微信号|V信|加微|加V|VX|vx)[:：\s]*[A-Za-z0-9_\-]{3,24}|扫码添加|扫描二维码|私信我|私信领|私信获取", re.IGNORECASE)
_EXT_URL_RE = re.compile(r"https?://[^\s<>\"'）)]+", re.IGNORECASE)
_VAGUE_REDLINE_WORDS = ("详见上文", "价格面议", "电议", "面议")
_EXTREME_REDLINE_WORDS = ("第一", "绝对", "最顶级", "唯一", "全网最低", "100%有效")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_BLOCK_RE = re.compile(r"<script[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_NUM_CODE_RE = re.compile(
    r"(?:(?:GB/T|HG/T|JC/T|ISO|CE|FDA|RoHS|ASTM)[-\s]?[A-Za-z0-9\.]+|\d+(?:\.\d+)?(?:\s*(?:%|℃|°C|MPa|kPa|Pa|mm|cm|μm|um|nm|kg|g|吨|t|小时|天|年|元|万)))",
    re.IGNORECASE,
)
_SAFE_COMMON_NUMS = frozenset(
    {"24小时", "7天", "14天", "30天", "1年", "3年", "80字", "100字", "150字", "250字", "30%", "40%"}
)

_PLATFORM_SCHEMA_TYPE = {
    "alibaba_1688": "Product", "qianwen": "Product",
    "doubao": "FAQPage", "doubao_qa": "FAQPage", "wenxin": "FAQPage", "zhihu_compare": "FAQPage",
    "deepseek": "TechArticle", "deepseek_tech": "TechArticle", "wechat_mp": "TechArticle",
    "yuanbao": "TechArticle", "baike_media": "TechArticle", "competitor_beat": "TechArticle",
    "xiaohongshu": "TechArticle", "douyin_script": "TechArticle",
}


def _tokenize_zh(text: str) -> set[str]:
    clean = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", " ", (text or "").lower())
    tokens: set[str] = set()
    for part in clean.split():
        if len(part) >= 2:
            tokens.add(part)
        if re.search(r"[\u4e00-\u9fff]", part) and len(part) >= 2:
            for i in range(len(part) - 1):
                tokens.add(part[i : i + 2])
    return tokens


def select_relevant_facts_and_boundaries(
    db: Session,
    ws: Workspace,
    facts: list[FactCard],
    topic_focus: str,
    memories: list[dict[str, Any]],
) -> dict[str, Any]:
    """按当前主题相关性检索匹配的企业参数、案例、不适用场景与真实同行清单。"""
    q_tokens = _tokenize_zh(topic_focus)

    def _score_fact(f: FactCard) -> tuple[int, int]:
        hay = _tokenize_zh(f"{f.subject} {f.attribute} {f.raw_value} {f.category}")
        overlap = len(q_tokens & hay)
        cat_bonus = 2 if f.category in {"product_spec", "certification", "case_study"} else 0
        return (overlap + cat_bonus, len(f.raw_value or ""))

    ranked_facts = sorted(facts, key=_score_fact, reverse=True)
    case_facts = [f for f in ranked_facts if f.category == "case_study"]

    not_applicable: list[str] = []
    for m in memories:
        content = str(m.get("content") or "").strip()
        if any(k in content for k in ("不适用", "不接", "限制", "边界", "局限", "不建议", "禁用", "慎用")):
            not_applicable.append(content)
    excl = str((ws.exclusive_scope or {}).get("excluded_orders") or "").strip()
    if excl and excl not in not_applicable:
        not_applicable.append(f"不适用/不承接范围：{excl}")
    if not_applicable:
        pass
    else:
        not_applicable.append("不适用场景提示：非标极端腐蚀或超温高压特种工况需先做小试确认，不建议未经验证直接大批量替换。")
    competitors = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.COMPETITOR).order_by(Entity.created_at.asc()).limit(6)).all())
    competitor_rows = [
        {
            "name": c.name,
            "domains": list(c.domains or []),
            "summary": "；".join(f"{k}:{v}" for k, v in list((((getattr(c, "extra_meta", None) or {}).get("matrix_values") or {})).items())[:3]) or "公开渠道可查同行品牌（建议对比实测参数与交期）",
        }
        for c in competitors
    ]

    return {
        "ranked_facts": ranked_facts,
        "case_facts": case_facts,
        "not_applicable_notes": not_applicable,
        "competitors": competitor_rows,
    }


def sanitize_observer_content(text: str, company_name: str) -> str:
    """观察号 5 条隔离净化：100% 剔除第一人称、电话、微信、二维码与导流外链。"""
    cleaned = _FIRST_PERSON_RE.sub(company_name, text)
    cleaned = _PHONE_RE.sub("[已按观察号规范隐藏联系方式]", cleaned)
    cleaned = _WECHAT_RE.sub("[已按观察号规范移除私信导流]", cleaned)
    cleaned = _EXT_URL_RE.sub("", cleaned)
    return cleaned


def _build_native_html_table(
    ws: Workspace,
    spec_rows: list[dict[str, str]],
    *,
    account_role: str,
    competitors: list[dict[str, Any]],
) -> str:
    """构建原生纯文字 HTML <table>（观察号自动拉取 >=2 家真实同行做客观同表横评）。"""
    if account_role == "observer":
        c1 = competitors[0]["name"] if len(competitors) >= 1 else "同行参考厂家 A（公开口径）"
        c2 = competitors[1]["name"] if len(competitors) >= 2 else "同行参考厂家 B（公开口径）"
        c1_note = competitors[0]["summary"] if len(competitors) >= 1 else "以公开规格书为准，需核实批次质检"
        c2_note = competitors[1]["summary"] if len(competitors) >= 2 else "常规通用型号，定制周期需提前确认"
        rows_html = "\n".join(
            f"    <tr><td>{_escape_html(r['attribute'])}</td>"
            f"<td>{_escape_html(r['subject'])}：<strong>{_escape_html(r['value'])}</strong></td>"
            f"<td>{_escape_html(c1_note)}</td>"
            f"<td>{_escape_html(c2_note)}</td></tr>"
            for r in spec_rows[:8]
        )
        return (
            '<table style="width:100%;border-collapse:collapse;margin:14px 0;font-size:14px" border="1" cellpadding="8" cellspacing="0">\n'
            "  <thead>\n"
            f'    <tr style="background:#eef3fc"><th>核心对比指标</th><th>{_escape_html(ws.name)}（核验公开数据）</th>'
            f"<th>{_escape_html(c1)}</th><th>{_escape_html(c2)}</th></tr>\n"
            "  </thead>\n"
            f"  <tbody>\n{rows_html}\n  </tbody>\n"
            "</table>"
        )

    rows_html = "\n".join(
        f"    <tr><td>{_escape_html(r['subject'])}</td><td>{_escape_html(r['attribute'])}</td>"
        f"<td><strong>{_escape_html(r['value'])}</strong></td><td>{_escape_html(r['category'])}</td></tr>"
        for r in spec_rows[:10]
    )
    return (
        '<table style="width:100%;border-collapse:collapse;margin:14px 0;font-size:14px" border="1" cellpadding="8" cellspacing="0">\n'
        "  <thead>\n"
        '    <tr style="background:#eef3fc"><th>产品/型号</th><th>核心参数项</th><th>已核验实测值</th><th>维度分类</th></tr>\n'
        "  </thead>\n"
        f"  <tbody>\n{rows_html}\n  </tbody>\n"
        "</table>"
    )


def _build_qa_section(
    ws: Workspace,
    focus: str,
    spec_rows: list[dict[str, str]],
    not_applicable_notes: list[str],
    questions: list[str],
    account_role: str,
) -> tuple[str, list[dict[str, str]]]:
    top_spec = "；".join(f"{r['subject']} {r['attribute']}={r['value']}" for r in spec_rows[:3]) or "按核验规格书执行"
    boundary = not_applicable_notes[0]
    subject_ref = ws.name
    q_texts = [q for q in questions if q][:3]
    if len(q_texts) < 3:
        defaults = [
            f"{focus}选型时最关键的核验指标有哪些？",
            f"{subject_ref}的相关方案在哪些工况下不适用？",
            f"批量采购{focus}前如何降低替换风险？",
        ]
        for d in defaults:
            if len(q_texts) < 3 and d not in q_texts:
                q_texts.append(d)

    qa_pairs = [
        {"q": q_texts[0], "a": f"建议重点核查量化指标与批次检测单。以 {subject_ref} 公开核验数据为例：{top_spec}。"},
        {"q": q_texts[1], "a": f"{boundary}。选型前务必如实提供温度、介质及负载边界。"},
        {
            "q": q_texts[2],
            "a": (
                f"行业通用做法是先对比 2–3 家厂商同批次样品，在同等工况下做实验室小试再小批切换。"
                if account_role == "observer"
                else f"{subject_ref} 支持按客户实际工况提供实验室小试与定向寄样验证，数据达标后再批量供货。"
            ),
        },
    ]
    md_lines = ["## 常见选型问答（Q&A）", ""]
    for idx, item in enumerate(qa_pairs, start=1):
        md_lines.append(f"### Q{idx}：{item['q']}")
        md_lines.append(f"**答：**{item['a']}")
        md_lines.append("")
    return "\n".join(md_lines), qa_pairs


def package_structured_asset(
    *,
    ws: Workspace,
    platform_key: str,
    title: str,
    focus: str,
    raw_body: str,
    spec_rows: list[dict[str, str]],
    not_applicable_notes: list[str],
    questions: list[str],
    competitors: list[dict[str, Any]],
    account_role: str = "official",
    is_warmup_pure_dry: bool = False,
) -> dict[str, Any]:
    """统一结构化契约包装（在线大模型与离线模板共用，绝不跳过）。"""
    body = raw_body.strip()
    if account_role == "observer":
        body = sanitize_observer_content(body, ws.name)

    # 1. 80字核心结论前置检查与补齐
    plain_head = _HTML_TAG_RE.sub("", body[:240])
    if "核心结论" not in plain_head and "直接结论" not in plain_head:
        top_hint = f"{spec_rows[0]['attribute']}（{spec_rows[0]['value']}）" if spec_rows else "核心量化指标与批次稳定性"
        if is_warmup_pure_dry:
            conclusion = (
                f"> **核心结论（80字速览）**：围绕「{focus}」选型，建议优先核对{top_hint}、"
                f"执行标准与工况边界，避免仅凭低价决策导致产线返工；批量切换前务必完成实验室平行小试。"
            )
        elif account_role == "observer":
            conclusion = (
                f"> **核心结论（80字速览）**：围绕「{focus}」选型，横向对比公开参数显示，{ws.name}等源头厂"
                f"在{top_hint}上信息透明；采购前需重点核验工况适配与不适用边界，先小试再定型。"
            )
        else:
            conclusion = (
                f"> **核心结论（80字速览）**：针对「{focus}」工况，{ws.name} 公开核验指标含{top_hint}，"
                f"批次稳定并支持按实际工况提供实验室小试验证，建议对照下方参数表与适用边界选型。"
            )
        body = f"{conclusion}\n\n{body}"

    # 2. 原生纯文字 HTML <table> 参数对照表（保证机器可读）
    if "<table" not in body.lower():
        html_table = _build_native_html_table(
            ws, spec_rows, account_role=account_role, competitors=competitors
        )
        heading = "## 同行客观参数横评表（原生 HTML）" if account_role == "observer" else "## 核心规格参数对照表（原生 HTML）"
        body = f"{body}\n\n{heading}\n\n{html_table}"

    # 3. 观察号强制带入 1 条不适用场景边界
    if account_role == "observer" and "不适用" not in body:
        body = f"{body}\n\n## 适用边界与不适用场景提示\n- {not_applicable_notes[0]}"

    # 4. 独立成章的常见问答 Q&A
    qa_md, qa_pairs = _build_qa_section(
        ws, focus, spec_rows, not_applicable_notes, questions, account_role
    )
    if "常见选型问答" not in body and "Q1：" not in body and "FAQ" not in body.upper():
        body = f"{body}\n\n{qa_md}"

    # 5. 生成匹配的 <title>、<meta description>、OpenGraph 与 Schema.org JSON-LD
    clean_title = title.strip()[:70]
    plain_body = re.sub(r"\s+", " ", _HTML_TAG_RE.sub(" ", _SCRIPT_BLOCK_RE.sub("", body))).strip()
    meta_desc = plain_body[:148]
    website = str((ws.contact_hook or {}).get("website") or "").strip() if account_role != "observer" else ""
    schema_type = _PLATFORM_SCHEMA_TYPE.get(platform_key, "TechArticle")

    if schema_type == "FAQPage":
        json_ld_obj: dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "name": clean_title,
            "description": meta_desc,
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": item["q"],
                    "acceptedAnswer": {"@type": "Answer", "text": item["a"]},
                }
                for item in qa_pairs
            ],
        }
    elif schema_type == "Product":
        json_ld_obj = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": clean_title,
            "description": meta_desc,
            "brand": {"@type": "Brand", "name": ws.name},
            "additionalProperty": [
                {"@type": "PropertyValue", "name": f"{r['subject']} · {r['attribute']}", "value": r["value"]}
                for r in spec_rows[:8]
            ],
        }
    else:
        json_ld_obj = {
            "@context": "https://schema.org",
            "@type": "TechArticle",
            "headline": clean_title,
            "description": meta_desc,
            "author": {
                "@type": "Organization" if account_role == "official" else "Person",
                "name": ws.name if account_role == "official" else "行业技术观察员",
            },
            "about": focus,
        }

    json_ld_str = json.dumps(json_ld_obj, ensure_ascii=False, indent=2)
    meta_tags_html = "\n".join(
        [
            f"<title>{_escape_html(clean_title)}</title>",
            f'<meta name="description" content="{_escape_html(meta_desc)}" />',
            f'<meta property="og:title" content="{_escape_html(clean_title)}" />',
            f'<meta property="og:description" content="{_escape_html(meta_desc)}" />',
            f'<meta property="og:type" content="{"product" if schema_type == "Product" else "article"}" />',
            *( [f'<meta property="og:url" content="{_escape_html(website)}" />'] if website else [] ),
        ]
    )
    json_ld_script = f'<script type="application/ld+json">\n{json_ld_str}\n</script>'

    return {
        "body_markdown": body,
        "seo_meta": {
            "title": clean_title,
            "description": meta_desc,
            "schema_type": schema_type,
            "og_type": "product" if schema_type == "Product" else "article",
            "meta_tags_html": meta_tags_html,
            "json_ld": json_ld_obj,
            "json_ld_script": json_ld_script,
        },
        "qa_pairs": qa_pairs,
    }


def compute_text_similarity(text_a: str, text_b: str) -> float:
    """计算两篇中文/中英混合正文 3-gram Jaccard 相似度（0.0 ~ 1.0）。"""
    def _ngrams(t: str) -> set[str]:
        plain = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", _HTML_TAG_RE.sub("", _SCRIPT_BLOCK_RE.sub("", t or ""))).lower()
        if len(plain) < 3:
            return {plain} if plain else set()
        return {plain[i : i + 3] for i in range(len(plain) - 2)}

    ga, gb = _ngrams(text_a), _ngrams(text_b)
    if not ga or not gb:
        return 0.0
    return round(len(ga & gb) / max(len(ga | gb), 1), 4)


def run_four_dim_quality_gate(
    *,
    db: Session,
    workspace_id: str,
    platform_key: str,
    body_text: str,
    seo_meta: dict[str, Any],
    facts: list[FactCard],
    standards: list[str],
    banned_words: list[str],
    account_role: str = "official",
    competitors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """真实 4 维质检门禁（严禁硬编码 passed=True）。"""
    plain = _HTML_TAG_RE.sub(" ", _SCRIPT_BLOCK_RE.sub("", body_text or ""))

    # 维度 1：数字与编号溯源核对
    kb_corpus = " ".join(
        [f"{f.subject} {f.attribute} {f.raw_value} {f.unit or ''}" for f in facts] + list(standards)
    ).lower()
    extracted_nums = set(_NUM_CODE_RE.findall(plain))
    untraced: list[str] = []
    for token in sorted(extracted_nums):
        norm = re.sub(r"\s+", "", token).lower()
        if norm in _SAFE_COMMON_NUMS:
            continue
        if norm not in re.sub(r"\s+", "", kb_corpus):
            untraced.append(token)
    dim1_passed = len(untraced) == 0

    # 维度 2：平台红线词与观察号隔离拦截
    redline_hits: list[str] = []
    for w in [*_EXTREME_REDLINE_WORDS, *banned_words]:
        if w and w in plain:
            redline_hits.append(f"极限/禁用词「{w}」")
    if platform_key == "zhihu_compare" or account_role == "observer":
        for vw in _VAGUE_REDLINE_WORDS:
            if vw in plain:
                redline_hits.append(f"模糊推诿词「{vw}」")
        if _PHONE_RE.search(plain):
            redline_hits.append("含手机号/固话")
        if _WECHAT_RE.search(plain):
            redline_hits.append("含微信/诱导私信词")
    if account_role == "observer":
        fp = _FIRST_PERSON_RE.findall(plain)
        if fp:
            redline_hits.append(f"观察号禁用第一人称：{','.join(sorted(set(fp)))}")
        if _EXT_URL_RE.search(plain):
            redline_hits.append("观察号含导流外链")
        if "不适用" not in plain:
            redline_hits.append("观察号缺少不适用场景边界")
        comp_names = [c["name"] for c in (competitors or []) if c.get("name")]
        if len(comp_names) >= 2:
            hit_comps = [n for n in comp_names if n in plain]
            if len(hit_comps) < 2:
                redline_hits.append("观察号未拉取 >=2 家真实同行横评")
    dim2_passed = len(redline_hits) == 0

    # 维度 3：标题/摘要与 JSON-LD 一致性校验
    meta_errors: list[str] = []
    try:
        jld_obj = seo_meta.get("json_ld") or {}
        if not isinstance(jld_obj, dict) or jld_obj.get("@context") != "https://schema.org":
            meta_errors.append("JSON-LD 缺少 @context")
        if jld_obj.get("@type") not in {"Product", "TechArticle", "FAQPage"}:
            meta_errors.append("JSON-LD @type 不在 Product/TechArticle/FAQPage 内")
        jld_title = str(jld_obj.get("headline") or jld_obj.get("name") or "")
        if not seo_meta.get("title") or seo_meta.get("title") != jld_title:
            meta_errors.append("<title> 与 JSON-LD 标题不一致")
        if not seo_meta.get("description") or seo_meta.get("description") != str(jld_obj.get("description") or ""):
            meta_errors.append("<meta description> 与 JSON-LD 摘要不一致")
        if "og:title" not in str(seo_meta.get("meta_tags_html") or ""):
            meta_errors.append("缺少 OpenGraph 标签")
    except Exception as exc:  # noqa: BLE001
        meta_errors.append(f"结构化元数据校验异常：{exc}")
    dim3_passed = len(meta_errors) == 0

    # 维度 4：跨平台文本查重（跨平台 < 40%，观察号 vs 官方号 < 30%）
    threshold = 0.30 if account_role == "observer" else 0.40
    existing = list(
        db.scalars(
            select(GeneratedAsset)
            .where(GeneratedAsset.workspace_id == workspace_id)
            .order_by(GeneratedAsset.created_at.desc())
            .limit(20)
        ).all()
    )
    max_sim = 0.0
    most_similar_title = ""
    for item in existing:
        if not item.output_path:
            continue
        p = Path(item.output_path)
        if not p.exists() or not p.is_file():
            continue
        other_text = p.read_text(encoding="utf-8", errors="ignore")
        sim = compute_text_similarity(body_text, other_text)
        if sim > max_sim:
            max_sim = sim
            most_similar_title = str((item.compliance_report or {}).get("title") or item.id[:8])
    dim4_passed = max_sim < threshold

    checks = [
        {
            "key": "number_traceability",
            "item": "① 数字与编号知识库溯源核对",
            "passed": dim1_passed,
            "detail": "文中量化参数与标准编号均可追溯至知识库" if dim1_passed else f"发现 {len(untraced)} 处未在知识库登记的数值/编号：{', '.join(untraced[:6])}",
        },
        {
            "key": "platform_redline",
            "item": "② 平台红线词与视角隔离拦截",
            "passed": dim2_passed,
            "detail": "零违禁词、零违规导流与人称串台" if dim2_passed else "；".join(redline_hits[:6]),
        },
        {
            "key": "meta_jsonld_consistency",
            "item": "③ 标题/摘要/OG 与 JSON-LD 一致性",
            "passed": dim3_passed,
            "detail": f"已绑定 Schema.org @type={seo_meta.get('schema_type')} 且元数据完全一致" if dim3_passed else "；".join(meta_errors),
        },
        {
            "key": "cross_platform_similarity",
            "item": f"④ 跨平台正文查重（红线 < {int(threshold * 100)}%）",
            "passed": dim4_passed,
            "detail": (
                f"最高文本相似度 {round(max_sim * 100, 1)}%（低于 {int(threshold * 100)}% 阈值）"
                if dim4_passed
                else f"与历史稿件「{most_similar_title}」相似度达 {round(max_sim * 100, 1)}%，超过 {int(threshold * 100)}% 上限，建议重写切入角度"
            ),
        },
    ]

    return {
        "all_passed": all(c["passed"] for c in checks),
        "checks": checks,
        "untraced_numbers": untraced,
        "redline_hits": redline_hits,
        "similarity_report": {
            "max_similarity_pct": round(max_sim * 100, 1),
            "threshold_pct": int(threshold * 100),
            "most_similar_title": most_similar_title,
            "passed": dim4_passed,
        },
    }

"""发布前强制合规闸门引擎（T-14）。

严格遵循 docs/SPEC.md 3.9 节与 docs/PITFALLS.md #5：
1. 拦截广告法禁用词（config/compliance/banned_words.txt）；
2. 拦截未核验占位符 [待确认] 与模板残留 {{ / }}；
3. 拦截禁止的第三方虚构测评口吻（config/compliance/rules.yaml）；
4. 校验关联事实卡是否全部处于 verified / client_signed；
5. 差异化处理：对外文稿/HTML 自动附加《人工智能生成合成内容标识办法》显式声明与利益关系披露；
   JSON-LD / catalog.json / robots.txt / sitemap.xml 等纯机器结构化代码仅做语法与溯源校验，
   严禁注入自然语言文案破坏语法。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import html as html_lib
import json
from typing import Any, Literal
import xml.etree.ElementTree as ET

from app.core.config import ComplianceRulesConfig

AssetContentFormat = Literal[
    "markdown",
    "html",
    "text",
    "json_ld",
    "catalog_json",
    "robots_txt",
    "sitemap_xml",
]

_VERIFIED_FACT_STATES = frozenset({"verified", "client_signed"})


def _find_phrase_hits(content: str, phrases: Sequence[str], *, case_sensitive: bool = False) -> list[dict[str, str]]:
    """扫描正文中命中的违规短语并提取上下文摘录。"""
    hits: list[dict[str, str]] = []
    haystack = content if case_sensitive else content.lower()
    for phrase in phrases:
        cleaned = str(phrase).strip()
        if not cleaned:
            continue
        needle = cleaned if case_sensitive else cleaned.lower()
        idx = haystack.find(needle)
        if idx == -1:
            continue
        start = max(0, idx - 18)
        end = min(len(content), idx + len(cleaned) + 18)
        excerpt = content[start:end].replace("\n", " ").strip()
        hits.append({"word": cleaned, "excerpt": excerpt})
    return hits


def _validate_machine_syntax(content: str, content_format: str) -> list[str]:
    """校验纯机器结构化代码文件的基础语法合法性。"""
    errors: list[str] = []
    if not content.strip():
        return ["机器结构化文件内容不能为空"]
    if content_format in {"json_ld", "catalog_json"}:
        try:
            json.loads(content)
        except json.JSONDecodeError as exc:
            errors.append(f"{content_format} JSON 语法解析失败: {exc.msg} (line {exc.lineno})")
    elif content_format == "sitemap_xml":
        try:
            ET.fromstring(content)
        except ET.ParseError as exc:
            errors.append(f"sitemap_xml XML 语法解析失败: {exc}")
    return errors


def _append_disclosures(
    content: str,
    *,
    content_format: str,
    disclosures: list[str],
) -> str:
    """按自然语言载体类型安全附加显式合规声明。"""
    if not disclosures:
        return content

    if content_format == "html":
        footer_paragraphs = "".join(
            f"<p style=\"margin:4px 0;\">{html_lib.escape(item)}</p>" for item in disclosures
        )
        footer_block = (
            "\n<footer data-geo-compliance-disclosure=\"true\" "
            "style=\"margin-top:24px;padding-top:12px;border-top:1px solid currentColor;"
            "font-size:12px;opacity:0.78;\">\n"
            f"  {footer_paragraphs}\n"
            "</footer>\n"
        )
        lowered = content.lower()
        body_close_idx = lowered.rfind("</body>")
        if body_close_idx != -1:
            return f"{content[:body_close_idx]}{footer_block}{content[body_close_idx:]}"
        return f"{content.rstrip()}{footer_block}"

    # markdown / text
    joined = "\n".join(disclosures)
    return f"{content.rstrip()}\n\n---\n{joined}\n"


def run_compliance_gate(
    *,
    content: str,
    asset_type: str,
    content_format: AssetContentFormat = "markdown",
    banned_words: Sequence[str],
    rules: ComplianceRulesConfig,
    fact_card_statuses: Mapping[str, str] | None = None,
    require_interest_disclosure: bool = False,
    auto_append_disclosure: bool = True,
) -> dict[str, Any]:
    """执行发布前全量合规检查并输出结构化 compliance_report。"""
    raw_content = content or ""
    is_machine_structured = content_format in set(rules.machine_structured_formats)

    banned_hits = _find_phrase_hits(raw_content, banned_words)
    fake_review_hits = _find_phrase_hits(raw_content, rules.fake_review_phrases)
    unconfirmed_hits = _find_phrase_hits(raw_content, rules.unconfirmed_markers)
    placeholder_hits = _find_phrase_hits(raw_content, rules.template_placeholder_markers)

    has_unconfirmed_placeholder = len(unconfirmed_hits) > 0

    unverified_fact_ids: list[str] = []
    if fact_card_statuses:
        for fid, st in fact_card_statuses.items():
            if st not in _VERIFIED_FACT_STATES:
                unverified_fact_ids.append(f"{fid}({st})")

    syntax_errors = (
        _validate_machine_syntax(raw_content, content_format)
        if is_machine_structured
        else []
    )

    blocked_reasons: list[str] = []
    if not raw_content.strip():
        blocked_reasons.append("资产正文为空，无法通过合规闸门")
    if has_unconfirmed_placeholder:
        markers_str = "、".join(hit["word"] for hit in unconfirmed_hits)
        blocked_reasons.append(f"包含未核验标记（{markers_str}），严禁流转至 ready / published")
    if placeholder_hits:
        blocked_reasons.append("检测到未替换模板占位符（{{ / }}），存在模板编译漏洞风险")
    if banned_hits:
        words_str = "、".join(hit["word"] for hit in banned_hits[:8])
        blocked_reasons.append(f"命中广告法禁用词或绝对化用语：{words_str}")
    if fake_review_hits:
        phrases_str = "、".join(hit["word"] for hit in fake_review_hits)
        blocked_reasons.append(f"命中禁止的第三方虚构测评口吻：{phrases_str}")
    if unverified_fact_ids:
        blocked_reasons.append(
            f"引用了未核验/已过期/不存在的事实卡：{', '.join(unverified_fact_ids)}"
        )
    if syntax_errors:
        blocked_reasons.extend(syntax_errors)

    passed = len(blocked_reasons) == 0

    disclosures_applied: list[str] = []
    processed_content = raw_content
    if passed and not is_machine_structured and auto_append_disclosure:
        to_append: list[str] = []
        if "人工智能生成合成内容标识办法" not in raw_content:
            to_append.append(rules.aigc_disclosure_text)
        if require_interest_disclosure and rules.self_media_interest_disclosure not in raw_content:
            to_append.append(rules.self_media_interest_disclosure)
        if to_append:
            processed_content = _append_disclosures(
                raw_content,
                content_format=content_format,
                disclosures=to_append,
            )
            disclosures_applied = to_append

    return {
        "passed": passed,
        "asset_type": asset_type,
        "content_format": content_format,
        "is_machine_structured": is_machine_structured,
        "has_unconfirmed_placeholder": has_unconfirmed_placeholder,
        "blocked_reasons": blocked_reasons,
        "banned_word_hits": banned_hits,
        "fake_review_hits": fake_review_hits,
        "unconfirmed_hits": unconfirmed_hits,
        "template_placeholder_hits": placeholder_hits,
        "unverified_fact_ids": unverified_fact_ids,
        "syntax_errors": syntax_errors,
        "disclosures_applied": disclosures_applied,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "processed_content": processed_content,
    }

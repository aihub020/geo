"""客户询盘强制 PII 脱敏引擎与 CSV 解析器。

安全底线（AGENTS.md & SPEC.md 3.8）：
- 任何询盘入库前必须屏蔽手机号、座机号、邮箱、微信号/QQ号、人名与客户企业名；
- 数据库仅保存脱敏后的 `masked_text`，严禁将 CSV 中的明文姓名/电话/公司名写入数据库；
- 脱敏占位符集中从 config/audit_rules.yaml 读取，禁止硬编码。
"""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from app.core.config import InquiryMaskingConfig, get_config_bundle

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")
_LANDLINE_RE = re.compile(r"(?<!\d)(?:0\d{2,3}[\s\-]?\d{7,8}|400[\s\-]?\d{3}[\s\-]?\d{4})(?!\d)")
_SOCIAL_RE = re.compile(
    r"(?:微信号?|wechat|wx|v信|qq)\s*[:：号]?\s*([A-Za-z0-9_\-]{5,24})",
    re.IGNORECASE,
)
_COMPANY_RE = re.compile(
    r"[\u4e00-\u9fffA-Za-z0-9（）()·]{2,26}(?:有限责任公司|股份有限公司|有限公司|集团公司|集团|制品厂|材料厂|化工厂|制造厂|加工厂)"
)
_EXPLICIT_PERSON_RE = re.compile(
    r"((?:联系人|姓名|客户姓名|对接人|采购员|来电人)\s*[:：]\s*)([\u4e00-\u9fff]{2,4}|[A-Za-z][A-Za-z\s]{1,20})"
)
_HONORIFIC_PERSON_RE = re.compile(
    r"(?<![\u4e00-\u9fff])([\u4e00-\u9fff]{1,2}(?:先生|女士|小姐|经理|厂长|总监|主任|老板|总|工))(?![\u4e00-\u9fff])"
)
_NON_PERSON_HONORIFIC_WORDS = frozenset(
    {
        "加工",
        "工艺",
        "工程",
        "化工",
        "总计",
        "总共",
        "总价",
        "总体",
        "总量",
        "总额",
        "汇总",
        "老总",
        "施工",
        "停工",
        "返工",
        "开工",
        "人工",
    }
)


def mask_inquiry_text(
    raw_text: str,
    extra_names: list[str] | None = None,
    extra_companies: list[str] | None = None,
    masking_cfg: InquiryMaskingConfig | None = None,
) -> tuple[str, dict[str, int]]:
    """对单条询盘文本执行全量 PII 脱敏并返回脱敏后文本及命中统计。"""
    cfg = masking_cfg or get_config_bundle().audit_rules.masking
    text = raw_text or ""
    stats = {"phone": 0, "email": 0, "social": 0, "person": 0, "company": 0}

    # 1. 优先屏蔽显式传入的企业名（按长度降序，避免子串残留）
    for comp in sorted({c.strip() for c in (extra_companies or []) if c and len(c.strip()) >= 2}, key=len, reverse=True):
        if comp in text:
            cnt = text.count(comp)
            text = text.replace(comp, cfg.company_placeholder)
            stats["company"] += cnt

    # 2. 优先屏蔽显式传入的人名
    for person in sorted({p.strip() for p in (extra_names or []) if p and len(p.strip()) >= 2}, key=len, reverse=True):
        if person in text:
            cnt = text.count(person)
            text = text.replace(person, cfg.person_placeholder)
            stats["person"] += cnt

    # 3. 邮箱、手机、座机、微信/QQ
    text, email_cnt = _EMAIL_RE.subn(cfg.email_placeholder, text)
    stats["email"] += email_cnt

    text, mobile_cnt = _MOBILE_RE.subn(cfg.phone_placeholder, text)
    text, landline_cnt = _LANDLINE_RE.subn(cfg.phone_placeholder, text)
    stats["phone"] += mobile_cnt + landline_cnt

    def _replace_social(match: re.Match[str]) -> str:
        stats["social"] += 1
        prefix = match.group(0)[: match.start(1) - match.start(0)]
        return f"{prefix}{cfg.social_placeholder}"

    text = _SOCIAL_RE.sub(_replace_social, text)

    # 4. 正则识别工商企业全称
    text, comp_cnt = _COMPANY_RE.subn(cfg.company_placeholder, text)
    stats["company"] += comp_cnt

    # 5. 正则识别显式「联系人：xxx」与称谓人名（如 张总 / 李经理 / 王工）
    def _replace_explicit_person(match: re.Match[str]) -> str:
        stats["person"] += 1
        return f"{match.group(1)}{cfg.person_placeholder}"

    text = _EXPLICIT_PERSON_RE.sub(_replace_explicit_person, text)

    def _replace_honorific_person(match: re.Match[str]) -> str:
        token = match.group(1)
        if token in _NON_PERSON_HONORIFIC_WORDS:
            return token
        stats["person"] += 1
        return cfg.person_placeholder

    text = _HONORIFIC_PERSON_RE.sub(_replace_honorific_person, text)

    return text, stats


def extract_questions_from_masked_text(masked_text: str) -> list[str]:
    """从脱敏后的询盘文本中抽取高频提问句（供问题库与流程话术复盘）。"""
    if not masked_text.strip():
        return []
    candidates = re.split(r"[\n\r]+|(?<=[？?。；;])", masked_text)
    questions: list[str] = []
    seen: set[str] = set()
    question_hints = ("?", "？", "吗", "多少", "什么", "哪个", "怎么", "如何", "能否", "有没有", "是否", "报价", "价格")
    for raw in candidates:
        cleaned = raw.strip(" ；;，,。")
        if len(cleaned) < 5:
            continue
        if any(h in cleaned for h in question_hints) and cleaned not in seen:
            seen.add(cleaned)
            questions.append(cleaned)
    return questions[:5]


_HEADER_MAP: dict[str, str] = {
    "channel": "channel",
    "渠道": "channel",
    "来源": "channel",
    "来源渠道": "channel",
    "occurred_at": "occurred_at",
    "时间": "occurred_at",
    "咨询时间": "occurred_at",
    "询盘时间": "occurred_at",
    "text": "text",
    "raw_text": "text",
    "内容": "text",
    "询盘内容": "text",
    "问题描述": "text",
    "contact_name": "contact_name",
    "姓名": "contact_name",
    "联系人": "contact_name",
    "company_name": "company_name",
    "公司": "company_name",
    "企业名称": "company_name",
    "客户名称": "company_name",
    "phone": "phone",
    "手机": "phone",
    "手机号": "phone",
    "电话": "phone",
    "email": "email",
    "邮箱": "email",
    "first_response_mins": "first_response_mins",
    "首次响应时长": "first_response_mins",
    "首次响应分钟": "first_response_mins",
    "响应分钟": "first_response_mins",
    "followup_count": "followup_count",
    "跟进次数": "followup_count",
    "is_converted": "is_converted",
    "是否成交": "is_converted",
    "转化": "is_converted",
    "source_ai": "source_ai",
    "ai来源": "source_ai",
    "获客ai": "source_ai",
}


def _decode_csv_bytes(content_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return content_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return content_bytes.decode("utf-8", errors="replace")


def _parse_bool(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    val = str(raw or "").strip().lower()
    return val in {"1", "true", "yes", "y", "是", "已成交", "成交", "转化"}


def _parse_optional_int(raw: Any) -> int | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return max(0, int(float(str(raw).strip())))
    except ValueError:
        return None


def parse_inquiry_csv(content_bytes: bytes) -> list[dict[str, Any]]:
    """解析多编码询盘 CSV 为标准行结构（不直接落库明文 PII）。"""
    text = _decode_csv_bytes(content_bytes)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []

    rows: list[dict[str, Any]] = []
    for raw_row in reader:
        mapped: dict[str, Any] = {}
        for col, val in raw_row.items():
            if col is None:
                continue
            std_key = _HEADER_MAP.get(col.strip().lower()) or _HEADER_MAP.get(col.strip())
            if std_key:
                mapped[std_key] = val.strip() if isinstance(val, str) else val

        if not mapped.get("text"):
            continue

        rows.append(
            {
                "channel": mapped.get("channel") or "未知渠道",
                "occurred_at": mapped.get("occurred_at") or "",
                "text": mapped["text"],
                "contact_name": mapped.get("contact_name") or "",
                "company_name": mapped.get("company_name") or "",
                "phone": mapped.get("phone") or "",
                "email": mapped.get("email") or "",
                "first_response_mins": _parse_optional_int(mapped.get("first_response_mins")),
                "followup_count": _parse_optional_int(mapped.get("followup_count")) or 0,
                "is_converted": _parse_bool(mapped.get("is_converted")),
                "source_ai": mapped.get("source_ai") or None,
            }
        )
    return rows

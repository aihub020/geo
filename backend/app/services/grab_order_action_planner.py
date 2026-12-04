"""《一键诊断报告》块 3（市场与蓝海问法）与块 4（诊断结论）规划器。

关键口径（对应实测踩坑）：
- 只收“客户会在 AI 里怎么问”的真问题：客户亲口问的、买家求助帖、以及明确标注的诊断样本问法；
  不再把百度/搜狗下拉关键词（source_type=SUGGEST 的机器拼词）当蓝海结论；
- 禁止「产品 · 主题标签」这类拼接人造词，禁止把两句话粘在一起的脏数据当问法；
- 没有 AI 引用就明说没有，不制造“AI 已引用”的假象；
- 块 4 是给企业决策者看的诊断判断（供参考），不是必须执行的优化任务清单。
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Question, QuestionSourceType

INTENT_LABELS = {
    "supplier": "找源头厂家",
    "selection": "产品选型对比",
    "comparison": "同行/方案比选",
    "troubleshooting": "工况排障解决",
    "pricing": "报价与采购预算",
    "compliance": "资质与标准核验",
}

KIND_CUSTOMER = "客户亲口问"
KIND_FORUM = "买家求助帖"
KIND_SAMPLE = "诊断样本问法"
PROBE_SEED_MARK = "诊断样本问法"

JUNK_PATTERNS = (
    r"如何评价.*城市",
    r"天气|旅游|美食|房价|招聘|股票|怎么读|拼音",
)

# 废除 30 字自残截断，完整保留买家五要素长段求助句与反问核验句
MAX_QUESTION_CHARS = 160
MIN_QUESTION_CHARS = 6
MERGED_QUOTE_RE = re.compile(r"[“”\"]")
# 客户一次问两件事时，入库文本会粘成一句（如「316L 比 304 贵一倍值不值”“有没有食品级认证」）。
# 这类样本不能整条丢掉——那是客户原话；按引号/分号/换行拆成独立问法，读取时拆、不改库。
MERGE_SPLIT_RE = re.compile(r"[“”\"；;\n]+")
STRIP_CHARS = " \t　，,、。.?？!！~～"


def _product_tokens(products: list[str]) -> list[str]:
    tokens: list[str] = []
    for prod in products:
        for raw in re.split(r"[\s,，、/]+", str(prod)):
            tok = raw.strip()
            if len(tok) >= 2:
                tokens.append(tok)
    return tokens


def _overlap(text: str, tokens: list[str]) -> int:
    return sum(1 for tok in tokens if tok and tok in text)


def _is_junk(text: str) -> bool:
    return any(re.search(pat, text) for pat in JUNK_PATTERNS)


def _question_kind(q: Question) -> str:
    if q.condition == PROBE_SEED_MARK:
        return KIND_SAMPLE
    if q.source_type == QuestionSourceType.INQUIRY:
        return KIND_CUSTOMER
    return KIND_FORUM


def _split_merged(text: str) -> list[str]:
    """把客户一口气问的多件事拆成独立问法；拆不出有意义片段时原样返回。"""
    parts = [p.strip(STRIP_CHARS) for p in MERGE_SPLIT_RE.split(text) if p.strip(STRIP_CHARS)]
    return [p for p in parts if MIN_QUESTION_CHARS <= len(p) <= MAX_QUESTION_CHARS] or []


def _usable_questions(db: Session, ws_id: str, tokens: list[str]) -> list[dict[str, str]]:
    """筛出能被当成“客户会问 AI 的话”的问题，剔除机器拼词与脏数据。

    取舍规则：
    - 客户亲口问过的问题（INQUIRY）一定保留：它本身就是采购方的原话，不需要靠词面匹配对齐产品；
    - 客户一条消息里问了两件事时按引号/分号拆开，两半都是原话，不整条丢弃；
    - 诊断样本问法保留：由主推产品生成，报告里已标注为样本；
    - 买家求助帖（QA）只有在词面命中主推产品时才保留，避免把无关行业帖混进来；
    - 百度/搜狗下拉拼词（SUGGEST）一律不进蓝海结论；
    - 与城市评价、天气、房价等无关话题一律剔除。
    排序：客户原话 > 诊断样本 > 求助帖，同组内词面命中越多越靠前。
    """
    rows = list(
        db.scalars(
            select(Question)
            .where(Question.workspace_id == ws_id, Question.is_branded.is_(False))
            .order_by(Question.created_at.desc())
            .limit(200)
        ).all()
    )
    scored: list[tuple[int, int, str, dict[str, str]]] = []
    for q in rows:
        raw = q.text.strip()
        if not raw:
            continue
        if q.condition == PROBE_SEED_MARK:
            rank = 3
        elif q.source_type == QuestionSourceType.INQUIRY:
            rank = 0
        elif q.source_type == QuestionSourceType.QA:
            rank = 1
        elif q.source_type in {QuestionSourceType.SALES_FORM, QuestionSourceType.SUGGEST}:
            rank = 2
        else:
            continue
        parts = _split_merged(raw) if MERGED_QUOTE_RE.search(raw) or "；" in raw else [raw]
        for text in parts:
            if len(text) < MIN_QUESTION_CHARS or len(text) > MAX_QUESTION_CHARS or _is_junk(text):
                continue
            overlap = _overlap(text, tokens)
            if rank in {1, 2} and tokens and overlap == 0:
                continue
            scored.append(
                (
                    rank,
                    -overlap,
                    text,
                    {"text": text, "kind": _question_kind(q), "intent": q.intent.value},
                )
            )
    scored.sort(key=lambda item: (item[0], item[1]))
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for _, _, text, payload in scored:
        if text in seen:
            continue
        seen.add(text)
        out.append(payload)
    return out


def build_block3_market_opportunities(
    db: Session,
    ws_id: str,
    diag: dict[str, Any],
    inputs: dict[str, Any],
    block1: dict[str, Any],
    limit: int = 8,
) -> dict[str, dict[str, Any] | list[dict[str, Any]]]:
    """块 3：AI 端的市场格局 + 哪些真实采购问法还没被你占住（蓝海参考）。"""
    products = list(inputs.get("main_products") or diag.get("core_products") or [])
    customers = str(inputs.get("target_customers") or "").strip()
    tokens = _product_tokens(products)
    probe = dict(diag.get("ai_probe") or {})
    probe_kinds = {
        str(item.get("text") or ""): str(item.get("kind") or "")
        for item in (probe.get("question_kinds") or [])
    }

    asked_self = block1.get("question_self_mentioned") or {}
    rivals = block1.get("ai_mentioned_competitors") or []

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for q in _usable_questions(db, ws_id, tokens):
        text = q["text"]
        if text in seen:
            continue
        seen.add(text)
        covered = text in asked_self
        self_seen = bool(asked_self.get(text))
        if covered and self_seen:
            coverage = "covered_self"
            scene = "AI 回答这类问法时已经会提到你，属于已占住的位置"
        elif covered:
            coverage = "covered_others"
            scene = "AI 已经会回答这类问法，但答案里没有你——这是最该争取的位置"
        else:
            coverage = "not_covered"
            scene = "本轮没有实测覆盖这种问法，属于待验证的空白问法"
        why = f"{scene}；{('目标客户是' + customers) if customers else '属于高意图采购问法'}。"
        items.append(
            {
                "keyword": text,
                "kind_label": probe_kinds.get(text) or q["kind"],
                "intent_label": INTENT_LABELS.get(q["intent"], "采购选型"),
                "why_easy": why,
                "ai_coverage": coverage,
                "ai_coverage_label": {
                    "covered_self": "AI 已提到你",
                    "covered_others": "AI 在答但不提你",
                    "not_covered": "本轮未覆盖",
                }[coverage],
            }
        )
        if len(items) >= limit:
            break

    uncovered = [i for i in items if i["ai_coverage"] == "covered_others"]
    blank = [i for i in items if i["ai_coverage"] == "not_covered"]
    repeat_rivals = [
        r.get("name")
        for r in rivals
        if int(r.get("mention_count") or 0) >= 2 and r.get("name")
    ]
    total_samples = int(block1.get("total_samples") or 0)

    if not block1.get("probe", {}).get("ran"):
        verdict = (
            "本次没有运行 AI 实测，市场格局与问法覆盖都无从判断；"
            "下面的问法只是客户可能怎么问，不代表 AI 现在怎么答。"
        )
    elif total_samples == 0:
        verdict = "本轮实测没有拿到有效 AI 回答，市场格局暂无法判断。"
    elif not rivals:
        verdict = (
            f"实测 {total_samples} 条回答里，AI 没有稳定点名任何一家同行，"
            "说明这类采购问题在 AI 端还没有形成明确的首推名单，属于相对空白的入口。"
        )
    else:
        named = "、".join([n for n in [r.get("name") for r in rivals[:4]] if n])
        repeat_note = (
            f"，其中 {'、'.join(repeat_rivals[:3])} 在不止一条回答里被提到（说明是稳定占位）"
            if repeat_rivals
            else ""
        )
        verdict = (
            f"实测 {total_samples} 条回答里，AI 把这类采购问题主要指向 {named} 等 {len(rivals)} 家同行"
            f"{repeat_note}。"
        )

    return {
        "market_summary": {
            "ai_sample_count": total_samples,
            "rival_count": len(rivals),
            "rival_names": [r.get("name") for r in rivals[:5] if r.get("name")],
            "repeat_rivals": repeat_rivals[:3],
            "uncovered_question_count": len(uncovered),
            "blank_question_count": len(blank),
            "verdict_text": verdict,
        },
        "items": items,
    }


def build_block4_diagnosis_conclusions(
    ws_name: str,
    block1: dict[str, Any],
    block2: dict[str, Any],
    block3: dict[str, Any],
) -> list[dict[str, str]]:
    """块 4：给企业决策者看的 3 条诊断判断（供参考，不强制进入优化流程）。"""
    probe = block1.get("probe") or {}
    total = int(block1.get("total_samples") or 0)
    self_cnt = int(block1.get("self_mentioned_count") or 0)
    rivals = block1.get("ai_mentioned_competitors") or []
    gaps = block2.get("gaps") or []
    market = block3.get("market_summary") or {}
    items = block3.get("items") or []
    uncovered = [i for i in items if i.get("ai_coverage") == "covered_others"]

    if not probe.get("ran"):
        status_title = "判断一：这次没跑 AI 实测，AI 端的真实处境还看不清"
        status_detail = (
            "一键诊断已完成公开信息采集（官网、平台、企业输入），但没有真实 AI 回答，"
            "所以“AI 会不会推荐你”无法下结论。勾选实测后重新生成一次即可看到真实处境。"
        )
        status_basis = str(probe.get("message") or "未发起真实 AI 实测")
    elif total == 0:
        status_title = "判断一：实测跑了，但没拿到有效 AI 回答"
        status_detail = "本轮通道没有返回可用回答，暂时无法判断 AI 是否推荐你，换通道或稍后复测即可。"
        status_basis = "有效回答 0 条"
    elif self_cnt == 0:
        names = "、".join([r.get("name", "") for r in rivals[:3] if r.get("name")])
        if names:
            status_title = "判断一：AI 现在不推荐你，采购入口被同行占着"
            status_detail = (
                f"实测 {total} 条真实 AI 回答里没有出现「{ws_name}」，"
                f"AI 直接点名了 {names} 等 {len(rivals)} 家同行；采购方在 AI 里问一圈，基本看不到你。"
            )
        else:
            status_title = "判断一：AI 现在完全不会提到你"
            status_detail = (
                f"实测 {total} 条真实 AI 回答里没有出现「{ws_name}」，也没有稳定点名任何一家同行。"
                "AI 用通用知识把问题答完了，采购方在 AI 里问一圈，看不到你，也拿不到可对比的厂家名单。"
            )
        status_basis = f"实测 {total} 条 · 提到你 0 条 · 点名同行 {len(rivals)} 家"
    else:
        status_title = "判断一：AI 会提到你，但首推位并不稳"
        status_detail = (
            f"实测 {total} 条回答中提到你 {self_cnt} 次；"
            f"同期 AI 还点名了 {len(rivals)} 家同行，谁被放在前面还要看具体问法。"
        )
        status_basis = f"实测 {total} 条 · 提到你 {self_cnt} 条"

    gap_title = "判断二：企业侧的短板在「AI 查不到你的可核验信息」"
    if gaps:
        gap_detail = f"{gaps[0]}。这一条是 AI 判断你的基础，属于企业自身信息资产问题，不是投放问题。"
        gap_basis = "；".join(gaps[:2])
    else:
        gap_title = "判断二：已采集到的材料里没有明显短板"
        gap_detail = (
            "官网、产品参数与资质这几项目前都拿得到，AI 判断你时有材料可用。"
            "报告只核对已采集到的内容，未采集到的部分不作推断。"
        )
        gap_basis = "已采集项未见硬伤"

    has_ai = bool(probe.get("ran")) and total > 0
    if not has_ai:
        act_title = "判断三：这批问法只是客户可能怎么问，AI 现在怎么答还没测"
        act_detail = (
            "本次没有 AI 回答样本，所以哪些问法被同行占住、哪些还是空白位都还不能判断。"
            + (
                "下面这些问法可以先留着，补跑一轮实测就能看出谁在被推荐。"
                if items
                else "补 2~3 条客户最常问的问题，才能知道该去争哪些问法。"
            )
        )
        act_basis = f"可用问法 {len(items)} 个 · AI 回答样本 0 条"
    elif uncovered:
        kw_names = "、".join([f"「{k['keyword']}」" for k in uncovered[:2]])
        has_rivals = bool(rivals)
        act_title = f"判断三：{len(uncovered)} 个问法 AI 在答却完全没提你，是可争取的空白位"
        act_detail = (
            f"例如 {kw_names}：AI 已经会回答这类问题，"
            + ("答案里出现的是同行。" if has_rivals else "但答案里没有任何一句提到你。")
            + "这些位置不需要全面改造，先把型号、材质、检测数据等可核验信息补到能被 AI 读到即可，"
            "是否动手由你决定，本报告只提供判断。"
        )
        act_basis = f"AI 在答却不提你 {len(uncovered)} 个 / 本轮未覆盖 {market.get('blank_question_count', 0)} 个"
    elif items:
        act_title = "判断三：现有问法里 AI 已经会提到你，市场入口没有硬缺口"
        act_detail = (
            "本轮问法没有出现“AI 在答却不提你”的空白位，说明基础入口还在；"
            "后续可以把相邻工况、相邻型号的问法补进来做对比观察。"
        )
        act_basis = f"可核对问法 {len(items)} 个"
    else:
        act_title = "判断三：还没有可核对的采购问法，市场空白位无法定位"
        act_detail = (
            "当前只有企业输入，没有客户真实问法也没有实测覆盖，"
            "补 2~3 条客户最常问的问题，就能判断哪些问法被同行占住。"
        )
        act_basis = "可用问法 0 个"

    return [
        {"no": "1", "title": status_title, "detail": status_detail, "basis": status_basis},
        {"no": "2", "title": gap_title, "detail": gap_detail, "basis": gap_basis},
        {"no": "3", "title": act_title, "detail": act_detail, "basis": act_basis},
    ]
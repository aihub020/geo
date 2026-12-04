"""实体提及、负向别名排除、位次排序、立场识别与第一级防倒挂校验引擎。

遵循 docs/SPEC.md 3.5 节：
1. 正向精确匹配 + 负向别名剥离防同名黑厂误判 + rapidfuzz 模糊匹配兜底；
2. 第一级三率防倒挂：在 Pydantic Schema 校验层拦截 is_recommended=True 但 is_mentioned=False 的自相矛盾输出；
3. 完全跨行业通用：不写死任何具体企业或行业词汇，全部来自工作区 entities 表与 prompts/entity_and_stance_judge.yaml。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, model_validator
from rapidfuzz import fuzz

_NUMBERED_LIST_LINE_RE = re.compile(
    r"^\s*(?:(?P<num1>\d{1,2})\s*[\.、\)）]|[（(](?P<num2>\d{1,2})[）)]|(?P<cn>[一二三四五六七八九十]{1,2})\s*、|(?P<bullet>[-*•●]))\s+"
)

_CN_NUM_MAP = {
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}

_UNTRACKED_CANDIDATE_RE = re.compile(
    r"^\s*(?:(\d{1,2})\s*[\.、\)）]|[（(](\d{1,2})[）)]|([一二三四五六七八九十]{1,2})\s*、|[-*•●]\s+|#{2,4}\s*(?:\d{1,2}[\.、]\s*)?)\s*"
    r"(?:\*{1,2})?([^：:（(，,。\n]{2,32}?)(?:\*{1,2})?(?:[：:（(，,。]|\s|$)"
)


def _parse_cn_rank(token: str) -> int | None:
    if not token:
        return None
    if token in _CN_NUM_MAP:
        return _CN_NUM_MAP[token]
    if token.startswith("十") and len(token) == 2 and token[1] in _CN_NUM_MAP:
        return 10 + _CN_NUM_MAP[token[1]]
    return None


def _extract_explicit_list_rank(seg_text: str) -> tuple[int | None, bool]:
    """解析行首列表标记：返回 (显式序号或 None, 是否命中任意列表符号)。"""
    m = _NUMBERED_LIST_LINE_RE.match(seg_text or "")
    if not m:
        return None, False
    if m.group("num1"):
        val = int(m.group("num1"))
        return (val if 1 <= val <= 50 else None), True
    if m.group("num2"):
        val = int(m.group("num2"))
        return (val if 1 <= val <= 50 else None), True
    if m.group("cn"):
        return _parse_cn_rank(m.group("cn")), True
    return None, True


_COMPANY_NAME_HINT_RE = re.compile(
    r"(有限公司|有限责任公司|股份有限公司|集团|制造厂|机械厂|材料厂|设备厂|科技厂|制品厂|加工厂|生产厂|剂厂|化工|药业|矿业|实业|高科|科技|精密|自动化|重工|阀门|陶瓷|新材|Co\.|Ltd|Inc|Corp)",
    re.IGNORECASE,
)

_NON_COMPANY_PREFIXES = (
    "要", "先", "再", "看", "查", "选", "问", "核", "避", "防", "注", "建", "记", "判", "确", "对", "比",
    "第", "一", "二", "三", "四", "五", "如何", "怎么", "什么", "是否", "需要", "建议", "注意", "步骤", "阶段",
    "方法", "原因", "问题", "总结", "结论", "优势", "缺点", "价格", "报价", "参数", "指标", "标准", "认证", "资质",
)


def discover_untracked_competitors(
    answer_text: str,
    entities: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """从编号排行中自动发现排在前列但尚未入库的真实陌生同行企业（严格过滤非企业步骤词）。"""
    tracked_terms: set[str] = set()
    for ent in entities:
        for t in [ent.get("name"), *(ent.get("aliases") or ()), *(ent.get("negative_aliases") or ())]:
            clean = str(t or "").strip().lower()
            if len(clean) >= 2:
                tracked_terms.add(clean)

    discovered: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    implicit_rank = 0
    for line in re.split(r"[\r\n]+", answer_text or ""):
        m = _UNTRACKED_CANDIDATE_RE.match(line)
        if not m:
            continue
        rank = (
            int(m.group(1))
            if m.group(1)
            else int(m.group(2))
            if m.group(2)
            else _parse_cn_rank(m.group(3) or "")
        )
        candidate = (m.group(4) or "").strip(" *-—·【】[]《》\"'")
        cand_low = candidate.lower()
        if not candidate or len(candidate) < 3 or cand_low in seen_names:
            continue
        # 必须具备明确的企业/品牌命名特征，且不能是操作步骤/建议类短语
        if not _COMPANY_NAME_HINT_RE.search(candidate):
            continue
        if candidate.startswith(_NON_COMPANY_PREFIXES):
            continue
        if any(term in cand_low or cand_low in term for term in tracked_terms):
            continue
        implicit_rank += 1
        seen_names.add(cand_low)
        discovered.append({"rank_position": rank or implicit_rank, "candidate_name": candidate})
    return discovered


class EntityMentionJudgment(BaseModel):
    """单条回答针对单个追踪实体的判定输出（含第一级三率防倒挂硬校验）。"""

    entity_id: str
    entity_name: str
    is_mentioned: bool
    rank_position: int | None = None
    is_recommended: bool = False
    stance: Literal["positive", "neutral", "negative"] = "neutral"
    matched_alias: str | None = None
    excluded_by_negative_alias: bool = False
    evidence_snippet: str = ""

    @model_validator(mode="after")
    def enforce_consistency_level1(self) -> "EntityMentionJudgment":
        """第一级防倒挂约束：推荐必先提及，未提及必无位次，负面必不推荐。"""
        if self.is_recommended and not self.is_mentioned:
            raise ValueError("第一级防倒挂校验失败：is_recommended=True 时 is_mentioned 必须为 True")
        if self.rank_position is not None and not self.is_mentioned:
            raise ValueError("第一级防倒挂校验失败：未提及实体不可设置 rank_position")
        if self.rank_position is not None and self.rank_position < 1:
            raise ValueError("rank_position 必须为 >= 1 的正整数")
        if self.stance == "negative" and self.is_recommended:
            raise ValueError("第一级防倒挂校验失败：负面立场实体不可同时标为 is_recommended=True")
        return self


def _strip_negative_aliases(text: str, negative_aliases: Sequence[str]) -> tuple[str, bool]:
    """从工作副本中抹去负向别名（以空白占位保持字符偏移不变），防止同名他厂误触发。"""
    cleaned = text
    hit = False
    for neg in sorted({str(n).strip() for n in negative_aliases if str(n).strip()}, key=len, reverse=True):
        pattern = re.compile(re.escape(neg), re.IGNORECASE)
        if pattern.search(cleaned):
            hit = True
            cleaned = pattern.sub(lambda m: " " * len(m.group(0)), cleaned)
    return cleaned, hit


def _find_best_positive_match(
    sanitized_text: str,
    candidates: Sequence[str],
    fuzzy_threshold: int,
) -> tuple[int, str] | None:
    """返回 (首次命中偏移, 匹配到的别名)；精确匹配优先，长词支持 rapidfuzz 模糊兜底。"""
    lowered_text = sanitized_text.lower()
    ordered = sorted(
        {str(c).strip() for c in candidates if len(str(c).strip()) >= 2},
        key=len,
        reverse=True,
    )

    earliest_pos: int | None = None
    earliest_alias: str | None = None

    # 1. 精确子串扫描（记录最靠前的首次出现位置）
    for alias in ordered:
        idx = lowered_text.find(alias.lower())
        if idx != -1 and (earliest_pos is None or idx < earliest_pos):
            earliest_pos = idx
            earliest_alias = alias

    if earliest_pos is not None and earliest_alias is not None:
        return earliest_pos, earliest_alias

    # 2. 模糊匹配兜底（仅对长度 >= 5 的完整企业名/品牌词做滑窗比对，防止短词误匹配）
    long_aliases = [a for a in ordered if len(a) >= 5]
    if not long_aliases or len(sanitized_text) < 5:
        return None

    best_score = 0.0
    best_pos: int | None = None
    best_alias: str | None = None
    for alias in long_aliases:
        alias_len = len(alias)
        alias_low = alias.lower()
        for win_len in (alias_len - 1, alias_len, alias_len + 1):
            if win_len < 4 or win_len > len(lowered_text):
                continue
            for start in range(0, len(lowered_text) - win_len + 1):
                window = lowered_text[start : start + win_len]
                if "  " in window:
                    continue
                score = fuzz.ratio(alias_low, window)
                if score >= fuzzy_threshold and score > best_score:
                    best_score = score
                    best_pos = start
                    best_alias = alias

    if best_pos is not None and best_alias is not None:
        return best_pos, best_alias
    return None


def _split_lines_with_spans(text: str) -> list[tuple[int, int, str]]:
    """按换行与句号拆分句子并保留原文字符区间。"""
    spans: list[tuple[int, int, str]] = []
    start = 0
    for match in re.finditer(r"[\n\r]+|[。！？!?]+", text):
        end = match.end()
        seg = text[start:end]
        if seg.strip():
            spans.append((start, end, seg))
        start = end
    if start < len(text) and text[start:].strip():
        spans.append((start, len(text), text[start:]))
    return spans


def judge_entities_in_answer(
    answer_text: str,
    entities: Sequence[Mapping[str, Any]],
    *,
    fuzzy_threshold: int = 88,
    judge_rules: Mapping[str, Any] | None = None,
) -> list[EntityMentionJudgment]:
    """对单条 AI 回答判定全部追踪实体的提及、位次、推荐与立场。"""
    rules = judge_rules or {}
    rec_kws = [str(k).lower() for k in (rules.get("recommend_keywords") or ())]
    neg_kws = [str(k).lower() for k in (rules.get("negative_keywords") or ())]
    intro_kws = [str(k).lower() for k in (rules.get("intro_recommend_markers") or ())]

    text = answer_text or ""
    sentence_spans = _split_lines_with_spans(text)

    preliminary: list[dict[str, Any]] = []
    for ent in entities:
        ent_id = str(ent.get("id") or "")
        ent_name = str(ent.get("name") or "")
        aliases = list(ent.get("aliases") or [])
        negative_aliases = list(ent.get("negative_aliases") or [])

        sanitized_text, neg_hit = _strip_negative_aliases(text, negative_aliases)
        match = _find_best_positive_match(
            sanitized_text,
            [ent_name, *aliases],
            fuzzy_threshold=fuzzy_threshold,
        )

        if match is None:
            preliminary.append(
                {
                    "entity_id": ent_id,
                    "entity_name": ent_name,
                    "is_mentioned": False,
                    "first_pos": None,
                    "is_recommended": False,
                    "stance": "neutral",
                    "matched_alias": None,
                    "excluded_by_negative_alias": neg_hit,
                    "evidence_snippet": "",
                }
            )
            continue

        first_pos, matched_alias = match

        # 收集所有命中该实体的句子，并剔除仅包含负向别名（同名他厂）的从句，避免负面语境串句误伤
        matched_indices: list[int] = []
        filtered_clauses: list[str] = []
        for s_idx, (s_start, s_end, raw_seg) in enumerate(sentence_spans):
            sub_sanitized = sanitized_text[s_start:s_end]
            if _find_best_positive_match(sub_sanitized, [ent_name, *aliases], fuzzy_threshold) is not None:
                matched_indices.append(s_idx)
                for clause in re.split(r"[，,；;]+", raw_seg):
                    c_sanitized, c_neg_hit = _strip_negative_aliases(clause, negative_aliases)
                    c_pos_hit = _find_best_positive_match(
                        c_sanitized, [ent_name, *aliases], fuzzy_threshold
                    )
                    if c_neg_hit and c_pos_hit is None:
                        continue
                    filtered_clauses.append(clause)

        if not matched_indices:
            snippet = text[max(0, first_pos - 30) : min(len(text), first_pos + 70)].strip()
            context_segments = [snippet]
        else:
            context_segments = filtered_clauses or [sentence_spans[i][2] for i in matched_indices]
            snippet = sentence_spans[matched_indices[0]][2].strip()[:160]

        combined_ctx = " ".join(context_segments).lower()
        has_negative = any(kw in combined_ctx for kw in neg_kws)

        if has_negative:
            stance: Literal["positive", "neutral", "negative"] = "negative"
            is_recommended = False
        else:
            has_rec_kw = any(kw in combined_ctx for kw in rec_kws)
            is_list_rec = False
            explicit_rank: int | None = None
            for idx in matched_indices:
                seg_text = sentence_spans[idx][2]
                parsed_rank, is_list_line = _extract_explicit_list_rank(seg_text)
                if parsed_rank is not None and explicit_rank is None:
                    explicit_rank = parsed_rank
                if is_list_line:
                    # 向上跳过同组连续列表项，回溯查找列表前的推荐引导语（最多回溯 12 行）
                    header_idx = idx - 1
                    steps = 0
                    while header_idx >= 0 and steps < 12:
                        _, prev_is_list = _extract_explicit_list_rank(sentence_spans[header_idx][2])
                        if not prev_is_list:
                            break
                        header_idx -= 1
                        steps += 1
                    intro_start = max(0, header_idx - 1) if header_idx >= 0 else 0
                    intro_end = header_idx + 1 if header_idx >= 0 else 0
                    prev_ctx = " ".join(
                        sentence_spans[j][2] for j in range(intro_start, intro_end)
                    ).lower()
                    if any(mk in prev_ctx for mk in intro_kws) or any(
                        mk in prev_ctx for mk in rec_kws
                    ):
                        is_list_rec = True
                        break
            is_recommended = bool(has_rec_kw or is_list_rec)
            stance = "positive" if is_recommended else "neutral"

        preliminary.append(
            {
                "entity_id": ent_id,
                "entity_name": ent_name,
                "is_mentioned": True,
                "first_pos": first_pos,
                "explicit_rank": explicit_rank if not has_negative else None,
                "is_recommended": is_recommended,
                "stance": stance,
                "matched_alias": matched_alias,
                "excluded_by_negative_alias": False,
                "evidence_snippet": snippet,
            }
        )

    # 优先使用行首真实列表序号（防未录入竞品导致我方位次虚高），否则按首次提及偏移分配 1, 2, 3...
    mentioned_sorted = sorted(
        [item for item in preliminary if item["is_mentioned"] and item["first_pos"] is not None],
        key=lambda x: int(x["first_pos"]),
    )
    rank_by_id: dict[str, int] = {}
    used_ranks: set[int] = set()
    for rel_idx, item in enumerate(mentioned_sorted, start=1):
        exp_r = item.get("explicit_rank")
        if isinstance(exp_r, int) and exp_r >= rel_idx and exp_r not in used_ranks:
            assigned_rank = exp_r
        else:
            assigned_rank = rel_idx
            while assigned_rank in used_ranks:
                assigned_rank += 1
        used_ranks.add(assigned_rank)
        rank_by_id[item["entity_id"]] = assigned_rank

    results: list[EntityMentionJudgment] = []
    for item in preliminary:
        results.append(
            EntityMentionJudgment(
                entity_id=item["entity_id"],
                entity_name=item["entity_name"],
                is_mentioned=item["is_mentioned"],
                rank_position=rank_by_id.get(item["entity_id"]) if item["is_mentioned"] else None,
                is_recommended=item["is_recommended"],
                stance=item["stance"],
                matched_alias=item["matched_alias"],
                excluded_by_negative_alias=item["excluded_by_negative_alias"],
                evidence_snippet=item["evidence_snippet"],
            )
        )
    return results

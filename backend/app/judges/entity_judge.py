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
    r"^\s*(?:\d{1,2}\s*[\.、\)）]|[（(]\d{1,2}[）)]|[一二三四五六七八九十]{1,2}\s*、|[-*•●])\s+"
)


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
            for idx in matched_indices:
                seg_text = sentence_spans[idx][2]
                if _NUMBERED_LIST_LINE_RE.match(seg_text):
                    # 检查前 2 行是否有推荐引导语
                    prev_ctx = " ".join(
                        sentence_spans[j][2] for j in range(max(0, idx - 2), idx)
                    ).lower()
                    if any(mk in prev_ctx for mk in intro_kws) or any(mk in prev_ctx for mk in rec_kws):
                        is_list_rec = True
                        break
                    # 无引导词但以编号排行形式列出多个厂商时也属于候选推荐位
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
                "is_recommended": is_recommended,
                "stance": stance,
                "matched_alias": matched_alias,
                "excluded_by_negative_alias": False,
                "evidence_snippet": snippet,
            }
        )

    # 按首次提及字符偏移分配推荐/出现位次 1, 2, 3...
    mentioned_sorted = sorted(
        [item for item in preliminary if item["is_mentioned"] and item["first_pos"] is not None],
        key=lambda x: int(x["first_pos"]),
    )
    rank_by_id = {item["entity_id"]: idx for idx, item in enumerate(mentioned_sorted, start=1)}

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

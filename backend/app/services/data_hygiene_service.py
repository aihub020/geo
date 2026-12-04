"""工作区数据治理、同行实体归一化去重、免费本地重判与诚实告警模块。

严格遵循工程底线：
1. 100% 跨行业通用，禁止任何单一行业或测试企业硬编码；
2. 所有数据库操作强制携带 workspace_id 过滤，严禁跨企业串台；
3. 严禁篡改 answer_records 原文（Append-only），仅对实体归属与本地判定做无损补齐；
4. 所有告警与数据透明标签实事求是，绝不报喜不报忧。
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Citation,
    Entity,
    EntityRole,
    FactCard,
    MentionStance,
)
from app.judges.entity_judge import judge_entities_in_answer
from app.services import fact_service, judge_service, workspace_service

# 通用中国企业名称后缀（按长度降序，用于剥离组织形式与泛业务尾词）
_ORG_SUFFIXES = (
    "开发制品有限公司", "制品有限公司", "材料有限公司", "环保科技有限公司",
    "新材料科技有限公司", "新材料有限公司", "科技有限公司", "装备有限公司",
    "机械有限公司", "实业有限公司", "制造有限公司", "化工有限公司", "矿业有限公司",
    "有限责任公司", "股份有限公司", "集团有限公司", "有限公司",
    "开发制品厂", "制品加工厂", "矿产品加工厂", "加工厂", "制品厂", "制造厂", "材料厂", "设备厂", "机械厂",
    "集团", "公司",
)

# 行政区划字尾剥离（如“临江市”→“临江”，“吉林省”→“吉林”，“嵊州市”→“嵊州”）
_ADMIN_UNIT_RE = re.compile(r"(省|市|县|区)")

# 判定离线演练/模拟假监控样本的特征
_MOCK_WATCH_MARKERS = ("example-competitor.local", "离线演练", "example.com")

# 误拼电话噪音特征（例如把 4 位前置数字与手机号前 8 位用空格拼出的非法座机）
_DIRTY_PHONE_RE = re.compile(r"\b0\d{3}\s+\d{8}\b")


def normalize_company_name(name: str) -> str:
    """将中国企业全称/简称归一化为核心比对串，用于跨行业同行去重。"""
    s = re.sub(r"[\s()（）\[\]【】·\-—_]+", "", (name or "").strip())
    if not s:
        return ""
    # 连续剥离末尾组织形式后缀
    changed = True
    while changed:
        changed = False
        for suf in _ORG_SUFFIXES:
            if s.endswith(suf) and len(s) - len(suf) >= 3:
                s = s[: -len(suf)]
                changed = True
                break
    # 剥离行政区划单字（如 省/市/县/区）
    s = _ADMIN_UNIT_RE.sub("", s)
    return s.lower()


def is_same_company_entity(name_a: str, name_b: str) -> bool:
    """判断两个企业名称（含全称与简称）是否指向同一家同行。"""
    raw_a = (name_a or "").strip().lower()
    raw_b = (name_b or "").strip().lower()
    if not raw_a or not raw_b:
        return False
    if raw_a == raw_b:
        return True

    norm_a = normalize_company_name(name_a)
    norm_b = normalize_company_name(name_b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True

    # 允许短核心名是长核心名的前缀/子串（至少 4 个字符，避免 2 字地名误合并）
    shorter, longer = (norm_a, norm_b) if len(norm_a) <= len(norm_b) else (norm_b, norm_a)
    if len(shorter) >= 4 and shorter in longer:
        return True
    return False


def _choose_canonical_entity(group: list[Entity]) -> Entity:
    """在一组重复同行实体中挑选最正式的主实体（优先标准工商全称）。"""
    formal_suffixes = ("有限公司", "集团", "加工厂", "制品厂", "制造厂")
    return sorted(
        group,
        key=lambda e: (
            1 if any(e.name.endswith(s) for s in formal_suffixes) else 0,
            len(e.name),
            len(e.aliases or []),
        ),
        reverse=True,
    )[0]


def deduplicate_workspace_competitors(db: Session, workspace_id: str) -> dict[str, Any]:
    """按 workspace_id 合并工作区内重复的同行实体，无损迁移 aliases/mentions/citations。"""
    workspace_service.get_workspace(db, workspace_id)
    competitors = list(
        db.scalars(
            select(Entity)
            .where(Entity.workspace_id == workspace_id, Entity.role == EntityRole.COMPETITOR)
            .order_by(Entity.created_at.asc())
        ).all()
    )
    if len(competitors) <= 1:
        return {"merged_groups": 0, "removed_entities": 0, "remaining_competitors": len(competitors)}

    # 聚类：两两满足 is_same_company_entity 归入同一组
    groups: list[list[Entity]] = []
    for ent in competitors:
        placed = False
        for grp in groups:
            if any(is_same_company_entity(ent.name, member.name) for member in grp):
                grp.append(ent)
                placed = True
                break
        if not placed:
            groups.append([ent])

    merged_groups = 0
    removed_entities = 0
    merged_details: list[dict[str, Any]] = []

    for grp in groups:
        if len(grp) <= 1:
            continue
        merged_groups += 1
        primary = _choose_canonical_entity(grp)
        others = [e for e in grp if e.id != primary.id]

        # 合并 aliases / domains / anchors
        alias_pool: list[str] = []
        for a in [primary.name, *(primary.aliases or [])]:
            if a and a not in alias_pool:
                alias_pool.append(a)
        domain_pool: list[str] = list(primary.domains or [])
        merged_anchors = dict(primary.anchors or {})

        # 预先加载主实体已有的 AnswerMention，使用内存映射防止 3+ 重复实体合并时触发唯一约束冲突
        primary_mentions_by_key: dict[tuple[str, str], AnswerMention] = {
            (pm.answer_record_id, pm.judge_version): pm
            for pm in db.scalars(
                select(AnswerMention).where(
                    AnswerMention.workspace_id == workspace_id,
                    AnswerMention.entity_id == primary.id,
                )
            ).all()
        }

        for dup in others:
            for a in [dup.name, *(dup.aliases or [])]:
                if a and a not in alias_pool:
                    alias_pool.append(a)
            for d in dup.domains or []:
                if d and d not in domain_pool:
                    domain_pool.append(d)
            for k, v in (dup.anchors or {}).items():
                if k not in merged_anchors or not merged_anchors[k]:
                    merged_anchors[k] = v

            # 迁移 Citation.matched_entity_id（强制 workspace_id 过滤）
            dup_cites = list(
                db.scalars(
                    select(Citation).where(
                        Citation.workspace_id == workspace_id,
                        Citation.matched_entity_id == dup.id,
                    )
                ).all()
            )
            for c in dup_cites:
                c.matched_entity_id = primary.id

            # 迁移 AnswerMention（内存去重 + 合并更强信号，杜绝 UNIQUE 冲突）
            dup_mentions = list(
                db.scalars(
                    select(AnswerMention).where(
                        AnswerMention.workspace_id == workspace_id,
                        AnswerMention.entity_id == dup.id,
                    )
                ).all()
            )
            for dm in dup_mentions:
                mkey = (dm.answer_record_id, dm.judge_version)
                existing = primary_mentions_by_key.get(mkey)
                if existing is None:
                    dm.entity_id = primary.id
                    primary_mentions_by_key[mkey] = dm
                else:
                    if dm.is_mentioned and not existing.is_mentioned:
                        existing.is_mentioned = True
                        existing.rank_position = dm.rank_position
                        existing.stance = dm.stance
                    if dm.is_recommended and not existing.is_recommended:
                        existing.is_recommended = True
                    db.delete(dm)

            db.flush()
            db.delete(dup)
            removed_entities += 1

        # 从 alias_pool 中去掉主名称自身之外保留所有历史简称（便于规则匹配）
        primary.aliases = alias_pool
        primary.domains = domain_pool
        primary.anchors = merged_anchors
        merged_details.append(
            {
                "kept_name": primary.name,
                "merged_names": [o.name for o in others],
                "aliases_count": len(alias_pool),
            }
        )

    db.flush()
    return {
        "merged_groups": merged_groups,
        "removed_entities": removed_entities,
        "remaining_competitors": len(competitors) - removed_entities,
        "details": merged_details,
    }


def rejudge_workspace_answers_locally(db: Session, workspace_id: str) -> dict[str, Any]:
    """对工作区已有历史 AI 回答执行本地零成本实体重判，解决新入库/合并后同行提及率为 0 的问题。"""
    workspace_service.get_workspace(db, workspace_id)
    records = list(
        db.scalars(
            select(AnswerRecord)
            .where(AnswerRecord.workspace_id == workspace_id)
            .order_by(AnswerRecord.created_at.asc())
        ).all()
    )
    if not records:
        return {"records_checked": 0, "mentions_created": 0, "mentions_updated": 0}

    entities = list(
        db.scalars(select(Entity).where(Entity.workspace_id == workspace_id)).all()
    )
    entity_dicts = [
        {
            "id": e.id,
            "name": e.name,
            "role": e.role.value,
            "aliases": list(e.aliases or []),
            "negative_aliases": list(e.negative_aliases or []),
            "domains": list(e.domains or []),
        }
        for e in entities
    ]
    bundle = get_config_bundle()
    prompt_cfg = judge_service.load_judge_prompt_config()
    judge_version = str(prompt_cfg.get("version") or "v1.0.0").strip()
    judge_rules = prompt_cfg.get("rules") or {}

    record_ids = [r.id for r in records]
    existing_map: dict[tuple[str, str], AnswerMention] = {
        (am.answer_record_id, am.entity_id): am
        for am in db.scalars(
            select(AnswerMention).where(
                AnswerMention.workspace_id == workspace_id,
                AnswerMention.answer_record_id.in_(record_ids),
                AnswerMention.judge_version == judge_version,
            )
        ).all()
    }

    created = 0
    updated = 0
    for rec in records:
        judgments = judge_entities_in_answer(
            answer_text=rec.answer_text,
            entities=entity_dicts,
            fuzzy_threshold=bundle.settings.judge.entity_fuzzy_threshold,
            judge_rules=judge_rules,
        )
        for j in judgments:
            existing = existing_map.get((rec.id, j.entity_id))
            if existing is None:
                db.add(
                    AnswerMention(
                        workspace_id=workspace_id,
                        answer_record_id=rec.id,
                        entity_id=j.entity_id,
                        is_mentioned=j.is_mentioned,
                        rank_position=j.rank_position,
                        is_recommended=j.is_recommended,
                        stance=MentionStance(j.stance),
                        claim_checks=[],
                        judge_version=judge_version,
                    )
                )
                created += 1
            else:
                # 仅当实体新增别名后能更准确命中时刷新（不破坏已有的 claim_checks）
                if (
                    existing.is_mentioned != j.is_mentioned
                    or existing.is_recommended != j.is_recommended
                    or existing.rank_position != j.rank_position
                ):
                    existing.is_mentioned = j.is_mentioned
                    existing.is_recommended = j.is_recommended
                    existing.rank_position = j.rank_position
                    existing.stance = MentionStance(j.stance)
                    updated += 1

    db.flush()
    return {
        "records_checked": len(records),
        "mentions_created": created,
        "mentions_updated": updated,
    }


def purge_mock_and_dirty_workspace_data(db: Session, workspace_id: str) -> dict[str, Any]:
    """物理清除工作区内残留的离线演练假样本与含噪声电话的脏事实卡。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})

    watches = list(cfg.get("competitor_watches") or [])
    clean_watches: list[dict[str, Any]] = []
    removed_mock_watches = 0
    for w in watches:
        blob = f"{w.get('url', '')} {w.get('last_diff', '')} {w.get('note', '')}"
        if any(m in blob for m in _MOCK_WATCH_MARKERS):
            removed_mock_watches += 1
        else:
            clean_watches.append(w)
    if removed_mock_watches > 0:
        cfg["competitor_watches"] = clean_watches
        ws.whitelabel_config = cfg

    dirty_facts_removed = fact_service.purge_dirty_fact_cards(db, workspace_id)

    # 清洗含误拼假座机（如 "0495 13894086"）的旧电话事实卡
    cleaned_phone_facts = 0
    phone_facts = list(
        db.scalars(
            select(FactCard).where(
                FactCard.workspace_id == workspace_id,
                FactCard.attribute == "官方联系电话",
            )
        ).all()
    )
    for pf in phone_facts:
        if _DIRTY_PHONE_RE.search(pf.raw_value or ""):
            parts = [p.strip() for p in (pf.raw_value or "").split("/") if p.strip()]
            good_parts = [p for p in parts if not _DIRTY_PHONE_RE.search(p)]
            if good_parts:
                pf.raw_value = " / ".join(good_parts)
                cleaned_phone_facts += 1
            else:
                db.delete(pf)
                cleaned_phone_facts += 1

    db.flush()
    return {
        "removed_mock_watches": removed_mock_watches,
        "dirty_facts_removed": dirty_facts_removed,
        "cleaned_phone_facts": cleaned_phone_facts,
    }


def run_workspace_hygiene_cleanup(db: Session, workspace_id: str) -> dict[str, Any]:
    """一键工作区数据治理总入口（清理离线假样本 + 同行去重合并 + 历史 AI 回答免费本地重判）。"""
    mock_res = purge_mock_and_dirty_workspace_data(db, workspace_id)
    dedup_res = deduplicate_workspace_competitors(db, workspace_id)
    rejudge_res = rejudge_workspace_answers_locally(db, workspace_id)
    db.commit()
    return {
        "workspace_id": workspace_id,
        "cleaned_at": datetime.now(timezone.utc).isoformat(),
        "mock_and_dirty_cleanup": mock_res,
        "competitor_dedup": dedup_res,
        "local_rejudge": rejudge_res,
    }


def build_diagnosis_transparency_and_warnings(
    *,
    now_iso: str,
    site_crawl: dict[str, Any],
    platform_probe: dict[str, Any],
    citation_map: dict[str, Any],
    latest_ai_run_at: str | None,
    ai_answer_count: int,
    engines_health: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """生成全站数据透明标签（来源/时间/真伪）与诚实告警列表，绝不报喜不报忧。"""
    warnings: list[dict[str, Any]] = []
    platforms = list(platform_probe.get("platforms") or [])
    ai_unmeasured = [p["name"] for p in platforms if p.get("category") == "ai" and p.get("score") is None]

    if not site_crawl.get("reachable"):
        warnings.append(
            {
                "code": "SITE_UNREACHABLE",
                "level": "error",
                "title": "企业官网未连通，未能采集官网内容",
                "detail": f"目标网址 {site_crawl.get('target_url') or '未填写'} 无法访问，当前缺少官网一手资料。",
                "action_hint": "请检查企业资料中的官网地址是否可正常打开。",
            }
        )
    elif not (site_crawl.get("products") or []):
        warnings.append(
            {
                "code": "SITE_NO_PRODUCTS_EXTRACTED",
                "level": "warn",
                "title": "官网已连通，但未自动提取到主营产品清单",
                "detail": "官网产品页排版较特殊（如纯图片展示），自动提取产品数为 0。",
                "action_hint": "建议在「企业知识库」手动补充 2~5 个核心产品名称，后续词库与诊断会更准。",
            }
        )

    if platform_probe.get("search_available") is False:
        warnings.append(
            {
                "code": "PUBLIC_SEARCH_UNAVAILABLE",
                "level": "error",
                "title": "公开搜索引擎未就绪，各平台覆盖数未实际探测",
                "detail": str(platform_probe.get("search_error") or "公开检索请求失败或被限流"),
                "action_hint": "无需购买付费 API，可启动自带的免费开源搜索引擎：docker compose up -d searxng",
            }
        )

    if ai_unmeasured:
        warnings.append(
            {
                "code": "AI_PLATFORMS_NOT_MEASURED",
                "level": "warn",
                "title": f"{len(ai_unmeasured)} 个主流 AI 对话平台尚未实测",
                "detail": f"本次「一键刷新」仅做官网与公开网页采集，{'、'.join(ai_unmeasured)} 尚未发起真实问答测试，因此无 AI 排名分数。",
                "action_hint": "请前往「AI 排名与纠错监测」发起联网实测，或使用浏览器采集插件一键回传真实 AI 回答。",
            }
        )

    if engines_health:
        offline_optional: list[str] = []
        label_map = {
            "searxng": "公开搜索引擎 (SearXNG)",
            "changedetection": "同行改版监控 (changedetection.io)",
            "rsshub": "行业动态信号 (RSSHub)",
        }
        for key, label in label_map.items():
            if (engines_health.get(key) or {}).get("status") != "online":
                offline_optional.append(label)
        if offline_optional:
            warnings.append(
                {
                    "code": "OPTIONAL_OPEN_SOURCE_ENGINES_OFFLINE",
                    "level": "info",
                    "title": f"{len(offline_optional)} 个免费开源增强引擎未启动",
                    "detail": f"未启动：{'、'.join(offline_optional)}。这些工具均无需购买付费 API，由本地 Docker 免费运行。",
                    "action_hint": "如需完整能力，请在项目根目录运行：docker compose up -d searxng changedetection rsshub",
                }
            )

    transparency = {
        "site_crawl": {
            "source_type": "live_crawl" if site_crawl.get("reachable") else "not_measured",
            "label": "🟢 本次实时抓取" if site_crawl.get("reachable") else "⚪ 官网未连通",
            "captured_at": now_iso,
            "target_url": site_crawl.get("target_url") or "",
        },
        "platform_probe": {
            "source_type": "live_search" if platform_probe.get("search_available", True) else "not_measured",
            "label": "🟢 本次公开检索" if platform_probe.get("search_available", True) else "🔴 公开检索未就绪",
            "captured_at": now_iso,
        },
        "ai_platforms": {
            "source_type": "historical_ai_run" if ai_answer_count > 0 else "not_measured",
            "label": f"🟡 历史实测（共 {ai_answer_count} 条）" if ai_answer_count > 0 else "⚪ 尚未实测",
            "captured_at": latest_ai_run_at,
            "is_fresh": False,
        },
        "citation_map": {
            "source_type": "historical_ai_run" if int(citation_map.get("total_cited_urls") or 0) > 0 else "not_measured",
            "label": "🟡 汇总自历史 AI 实测引用" if int(citation_map.get("total_cited_urls") or 0) > 0 else "⚪ 暂无 AI 引用记录",
            "captured_at": latest_ai_run_at,
        },
    }
    return transparency, warnings

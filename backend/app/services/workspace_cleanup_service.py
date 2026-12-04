"""工作区连根级联删除与测试脏数据清理服务（独立拆分自 workspace_service）。"""

from __future__ import annotations

import shutil
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerRecord,
    Base,
    Entity,
    EntityRole,
    Question,
    Workspace,
)

_DIRTY_TEST_WORKSPACE_NAMES: frozenset[str] = frozenset(
    {
        "模拟公司",
        "测试智能分选设备厂",
        "V6测试精密过滤厂",
        "V6Citation空测厂",
    }
)


def _remove_workspace_storage_dirs(workspace_ids: list[str]) -> int:
    """物理删除指定工作区在 data/assets 与 data/exports 下的存储目录。"""
    removed = 0
    for ws_id in workspace_ids:
        clean_id = (ws_id or "").strip()
        if not clean_id:
            continue
        for folder in ("assets", "exports"):
            target = REPO_ROOT / "data" / folder / clean_id
            if target.exists() and target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
                removed += 1
    return removed


def _purge_orphan_storage_dirs(valid_workspace_ids: set[str]) -> int:
    """清理 data/assets 与 data/exports 下已无对应工作区的孤儿目录。"""
    removed = 0
    for folder in ("assets", "exports"):
        base_dir = REPO_ROOT / "data" / folder
        if not base_dir.exists() or not base_dir.is_dir():
            continue
        for child in base_dir.iterdir():
            if child.is_dir() and child.name not in valid_workspace_ids:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
    return removed


def _core_delete_workspaces(db: Session, workspace_ids: list[str]) -> int:
    """按表拓扑逆序执行 Core SQL 删除工作区及全部 16 张关联子表数据（绕过不可变 ORM 钩子与 RESTRICT）。"""
    if not workspace_ids:
        return 0

    conn = db.connection()
    for tbl in reversed(Base.metadata.sorted_tables):
        if tbl.name == "workspaces":
            continue
        if "workspace_id" in tbl.c:
            conn.execute(tbl.delete().where(tbl.c.workspace_id.in_(workspace_ids)))
        elif "question_id" in tbl.c:
            q_sub = select(Question.id).where(Question.workspace_id.in_(workspace_ids))
            conn.execute(tbl.delete().where(tbl.c.question_id.in_(q_sub)))

    res = conn.execute(
        Workspace.__table__.delete().where(Workspace.__table__.c.id.in_(workspace_ids))
    )
    return int(res.rowcount or len(workspace_ids))


def delete_workspace(db: Session, workspace_id: str) -> None:
    """连根删除客户工作区：级联清理全部关联子表数据及 assets/exports 目录。"""
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise AppError(
            code=ErrorCode.NOT_FOUND,
            message=f"工作区不存在: {workspace_id}",
            http_status=404,
        )

    _core_delete_workspaces(db, [workspace_id])
    db.commit()
    _remove_workspace_storage_dirs([workspace_id])


def batch_delete_workspaces(db: Session, workspace_ids: list[str]) -> dict[str, Any]:
    """批量连根删除多个工作区及其关联子表数据与本地存储目录。"""
    normalized_ids = list(dict.fromkeys(wid.strip() for wid in workspace_ids if wid and wid.strip()))
    if not normalized_ids:
        return {"deleted_ids": [], "deleted_count": 0}

    existing_ids = list(
        db.scalars(select(Workspace.id).where(Workspace.id.in_(normalized_ids))).all()
    )
    if not existing_ids:
        return {"deleted_ids": [], "deleted_count": 0}

    deleted_count = _core_delete_workspaces(db, existing_ids)
    db.commit()
    _remove_workspace_storage_dirs(existing_ids)
    return {
        "deleted_ids": existing_ids,
        "deleted_count": deleted_count,
    }


def cleanup_dirty_workspace_data(db: Session) -> dict[str, Any]:
    """幂等清洗测试垃圾工作区、重复分身、自嗨/字典垃圾采购词、残缺假同行及孤儿目录。"""
    bundle = get_config_bundle()
    benchmark_brands: set[str] = set()
    spaced_brand_typos: set[str] = set()
    pack_prod_roots: set[str] = set()
    for pack in bundle.industry_packs.values():
        if pack.benchmark_enterprise and pack.benchmark_enterprise.brand_name:
            bname = pack.benchmark_enterprise.brand_name.strip()
            benchmark_brands.add(bname)
            if len(bname) >= 4:
                spaced_brand_typos.add(f"{bname[:-1]} {bname[-1]}")
            for alias in pack.benchmark_enterprise.aliases:
                al = alias.strip()
                if al and len(al) >= 2 and bname.startswith(al):
                    tail = bname[len(al) :].strip()
                    if tail:
                        pack_prod_roots.add(tail)
        for prod in pack.seed_keywords.products:
            if prod.strip():
                pack_prod_roots.add(prod.strip())

    dirty_names = set(_DIRTY_TEST_WORKSPACE_NAMES) | spaced_brand_typos
    primary_benchmark_id = "1c0f0d08-668a-4edd-9b6c-68202b7d9a00"

    all_ws = list(db.scalars(select(Workspace)).all())
    ws_to_delete: list[str] = []
    benchmark_candidates: list[Workspace] = []

    for w in all_ws:
        if w.name.strip() in dirty_names:
            ws_to_delete.append(w.id)
        elif w.name.strip() in benchmark_brands:
            benchmark_candidates.append(w)

    # 合并同业标杆企业重复分身：保留主工作区（优先 1c0f0d08...，否则按 answer_records 最多）
    kept_benchmark: Workspace | None = None
    if benchmark_candidates:
        benchmark_candidates.sort(
            key=lambda w: (
                1 if w.id == primary_benchmark_id else 0,
                int(
                    db.scalar(
                        select(func.count(AnswerRecord.id)).where(
                            AnswerRecord.workspace_id == w.id
                        )
                    )
                    or 0
                ),
            ),
            reverse=True,
        )
        kept_benchmark = benchmark_candidates[0]
        for dup in benchmark_candidates[1:]:
            ws_to_delete.append(dup.id)

        hook = dict(kept_benchmark.contact_hook or {})
        if not str(hook.get("website") or "").strip():
            hook["website"] = "http://chinagzt.com"
            kept_benchmark.contact_hook = hook

    deleted_ws_count = 0
    if ws_to_delete:
        deleted_ws_count = _core_delete_workspaces(db, ws_to_delete)

    # 清理剩余工作区中的自嗨词与字典/游戏垃圾词（仅删除未被 answer_records 引用的词，保护不可变存证）
    garbage_q_patterns = (
        "怎么读",
        "拼音",
        "新华字典",
        "古诗词",
        "森空岛",
        "汉典",
        *(f"的{root}" for root in sorted(pack_prod_roots)),
    )
    deleted_q_ids: list[str] = []
    remaining_ws = list(db.scalars(select(Workspace)).all())
    ws_name_map = {w.id: w.name.replace(" ", "") for w in remaining_ws}
    referenced_q_ids = set(db.scalars(select(AnswerRecord.question_id).distinct()).all())

    for q in db.scalars(select(Question)).all():
        txt = (q.text or "").strip()
        wname = ws_name_map.get(q.workspace_id, "")
        is_self_hype = bool(wname and wname in txt)
        is_garbage = any(p in txt for p in garbage_q_patterns)
        if (is_self_hype or is_garbage) and q.id not in referenced_q_ids:
            deleted_q_ids.append(q.id)

    deleted_q_count = 0
    if deleted_q_ids:
        res_q = db.execute(delete(Question).where(Question.id.in_(deleted_q_ids)))
        deleted_q_count = int(res_q.rowcount or len(deleted_q_ids))

    # 清理残缺假同行名与黄页混杂假域名
    bad_entity_names = {
        "材料有限公司",
        "有限公司",
        "科技有限公司",
        *(f"{root}材料有限公司" for root in pack_prod_roots),
    }
    bad_domain_tokens = (
        "sogou.com/link",
        "steelcn.cn",
        "51sole.com",
        "007swz.com",
        "baidu.com/link",
    )
    deleted_e_count = 0
    cleaned_domains_count = 0

    for ent in list(db.scalars(select(Entity)).all()):
        ename = (ent.name or "").strip()
        if ename in bad_entity_names or (ent.role == EntityRole.COMPETITOR and len(ename) < 3):
            db.delete(ent)
            deleted_e_count += 1
            continue
        if ent.domains:
            new_domains = [
                d
                for d in ent.domains
                if not any(tok in str(d).lower() for tok in bad_domain_tokens)
            ]
            if len(new_domains) != len(ent.domains):
                ent.domains = new_domains
                cleaned_domains_count += 1

    db.commit()

    valid_ws_ids = {w.id for w in remaining_ws}
    removed_dirs = _remove_workspace_storage_dirs(ws_to_delete) + _purge_orphan_storage_dirs(
        valid_ws_ids
    )

    return {
        "deleted_workspaces": deleted_ws_count,
        "deleted_questions": deleted_q_count,
        "deleted_entities": deleted_e_count,
        "cleaned_entity_domains": cleaned_domains_count,
        "removed_storage_dirs": removed_dirs,
        "kept_primary_workspace_id": kept_benchmark.id if kept_benchmark else None,
    }

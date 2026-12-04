#!/usr/bin/env python3
"""GEO 工作台仓库机械门禁脚本（防巨石文件、防孤儿组件、防硬编码污染、防字段回归）。

用法：
  python scripts/repo_guard.py            # 过渡模式（允许清单内待拆分存量巨石文件，但拦截所有新增违规）
  python scripts/repo_guard.py --strict   # 严格模式（Sprint 1 完成后启用，所有红线零容忍）
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MAX_LINES = 500

# 过渡期存量巨石文件白名单（已清空，全仓单文件严格 <= 500 行）
LEGACY_BIG_FILES: set[str] = set()

INDUSTRY_LEAK_PATTERN = re.compile(
    r"硅藻土|森大|助滤剂|diatomite|过滤助剂|滤饼层|滤液浊度|板框压滤|Celite|渗透率（达西）|304L\?",
    re.IGNORECASE,
)

FORBIDDEN_FRONTEND_PATTERNS = [
    (
        re.compile(r"tl\?\.\s*points\b"),
        "效果对比页禁止读取 tl?.points（后端 /metrics/timeline 真实字段为 run_points）",
    ),
    (
        re.compile(r"diffData\?\.\s*items\b"),
        "效果对比页禁止读取 diffData?.items（后端 /metrics/diff 真实字段为 question_comparisons）",
    ),
    (
        re.compile(r"coveredCount\s*/\s*Math\.max\(\s*totalProbed"),
        "首页禁止前端私自用公式拼装全网健康分（必须读取后端正式口径）",
    ),
    (
        re.compile(r"Math\.random\s*\("),
        "反作弊红线：前端禁止使用 Math.random() 伪造分数、趋势或样本数据",
    ),
    (
        re.compile(r"已模拟|模拟成功"),
        "反作弊红线：前端禁止使用“已模拟/模拟成功”伪造业务执行结果",
    ),
    (
        re.compile(r"dry_run\s*:\s*true"),
        "反作弊红线：前端业务按钮禁止硬编码 dry_run: true 替代真实接口执行",
    ),
    (
        re.compile(r"\blatest_full_diagnosis\b"),
        "反暗账红线：前端禁止读取 whitelabel_config.latest_full_diagnosis 暗账，必须调用后端正规接口",
    ),
]

FORBIDDEN_BACKEND_PATTERNS = [
    (
        re.compile(r'or\s*["\']https?://example\.com'),
        "反作弊红线：后端禁止在缺少真实官网时兜底虚构 https://example.com",
    ),
    (
        re.compile(r'generation_mode\s*=\s*["\'](?:offline_template|offline_structured)["\']'),
        "Fail-Closed 红线：后端严禁在在线生成失败时静默降级为 offline_template / offline_structured 敷衍，必须直接报错中止",
    ),
    (
        re.compile(r'["\']latest_full_diagnosis["\']'),
        "反暗账红线：后端严禁读写 whitelabel_config['latest_full_diagnosis'] JSON 业务暗账，所有模块必须从 21 张正规表实时读取",
    ),
]

FAKE_URL_PATTERN = re.compile(
    r"virtual://|(?:https?://)?(?:[a-z0-9-]+\.)?example\.(?:com|org|net|cn)\b",
    re.IGNORECASE,
)

TEXT_SNAPSHOT_EXTS = {".txt", ".md", ".html", ".htm", ".json", ".csv", ".xml", ".yaml", ".yml"}


def rel_posix(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def check_file_sizes(strict: bool) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    scan_dirs = [REPO_ROOT / "backend" / "app", REPO_ROOT / "frontend" / "src"]
    for base in scan_dirs:
        if not base.exists():
            continue
        for fp in sorted(base.rglob("*")):
            if not fp.is_file():
                continue
            if fp.suffix not in {".py", ".ts", ".tsx"}:
                continue
            rel = rel_posix(fp)
            if "alembic/versions/" in rel or rel.endswith("vite-env.d.ts"):
                continue
            line_count = sum(1 for _ in fp.open("r", encoding="utf-8", errors="ignore"))
            if line_count > MAX_LINES:
                msg = f"[巨石文件] {rel} 共 {line_count} 行（上限 {MAX_LINES} 行）"
                if strict or rel not in LEGACY_BIG_FILES:
                    errors.append(msg)
                else:
                    warnings.append(f"{msg}（存量待拆分）")
    return errors, warnings


def check_orphan_components() -> list[str]:
    errors: list[str] = []
    fe_src = REPO_ROOT / "frontend" / "src"
    comp_dir = fe_src / "components"
    if not comp_dir.exists():
        return errors

    all_ts_files = [p for p in fe_src.rglob("*") if p.is_file() and p.suffix in {".ts", ".tsx"}]
    all_texts = {p: p.read_text(encoding="utf-8", errors="ignore") for p in all_ts_files}

    for comp in sorted(comp_dir.rglob("*.tsx")):
        stem = comp.stem
        import_re = re.compile(rf'from\s+["\'][^"\']*(?:/|\./){re.escape(stem)}["\']')
        used = any(import_re.search(txt) for fp, txt in all_texts.items() if fp != comp)
        if not used:
            errors.append(f"[孤儿组件] {rel_posix(comp)} 在前端代码中 0 引用，请接入或物理删除")
    return errors


def check_industry_leaks() -> list[str]:
    errors: list[str] = []
    targets: list[Path] = []
    app_dir = REPO_ROOT / "backend" / "app"
    if app_dir.exists():
        targets.extend(sorted(app_dir.rglob("*.py")))
        tpl_dir = app_dir / "templates"
        if tpl_dir.exists():
            targets.extend(sorted(tpl_dir.rglob("*.j2")))
    audit_yaml = REPO_ROOT / "config" / "audit_rules.yaml"
    if audit_yaml.exists():
        targets.append(audit_yaml)

    for fp in targets:
        rel = rel_posix(fp)
        if "alembic/" in rel:
            continue
        for idx, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if INDUSTRY_LEAK_PATTERN.search(line):
                errors.append(f"[行业硬编码泄漏] {rel}:{idx} 命中禁用测试企业/单行业词 -> {stripped[:80]}")
    return errors


def check_forbidden_frontend_regressions() -> list[str]:
    errors: list[str] = []
    fe_src = REPO_ROOT / "frontend" / "src"
    if not fe_src.exists():
        return errors

    for fp in sorted(fe_src.rglob("*.ts*")):
        if not fp.is_file():
            continue
        text = fp.read_text(encoding="utf-8", errors="ignore")
        for pat, reason in FORBIDDEN_FRONTEND_PATTERNS:
            if pat.search(text):
                errors.append(f"[回归红线] {rel_posix(fp)} -> {reason}")
    return errors


def check_forbidden_backend_patterns() -> list[str]:
    errors: list[str] = []
    be_app = REPO_ROOT / "backend" / "app"
    if not be_app.exists():
        return errors
    for fp in sorted(be_app.rglob("*.py")):
        if not fp.is_file():
            continue
        text = fp.read_text(encoding="utf-8", errors="ignore")
        for pat, reason in FORBIDDEN_BACKEND_PATTERNS:
            if pat.search(text):
                errors.append(f"[反作弊红线] {rel_posix(fp)} -> {reason}")
    return errors


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def check_database_integrity(db_path: Path | None = None, repo_root: Path | None = None) -> list[str]:
    """扫描正式库（SQLite）反造假硬门禁：
    1. 无人工签收时间却标为 VERIFIED 的 FactCard；
    2. source_excerpt 在原文快照找不到的 FactCard；
    3. citations 为空却标 search_triggered=True 的 answer_records；
    4. 含 example.* / virtual:// 的假链接；
    5. workspaces.whitelabel_config 残留 latest_full_diagnosis 暗账。
    """
    errors: list[str] = []
    root = repo_root or REPO_ROOT
    target_db = db_path or (root / "data" / "geo.db")
    if not target_db.exists() or not target_db.is_file():
        return errors

    conn = sqlite3.connect(str(target_db))
    conn.row_factory = sqlite3.Row
    try:
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

        # 1. 无人工签收时间却标为 VERIFIED 的 FactCard
        if "fact_cards" in tables:
            bad_verified = conn.execute(
                """
                SELECT id, subject, attribute, status, signed_at
                FROM fact_cards
                WHERE lower(CAST(status AS TEXT)) = 'verified'
                  AND (signed_at IS NULL OR trim(CAST(signed_at AS TEXT)) = '')
                """
            ).fetchall()
            for row in bad_verified:
                errors.append(
                    f"[正式库反造假] FactCard({row['id']})「{row['subject']}·{row['attribute']}」"
                    "标为 VERIFIED 却缺少 signed_at 人工签收时间"
                )

        # 2. source_excerpt 在原文快照找不到的 FactCard
        if {"fact_cards", "source_documents"}.issubset(tables):
            excerpt_rows = conn.execute(
                """
                SELECT fc.id, fc.subject, fc.attribute, fc.source_excerpt, sd.storage_path
                FROM fact_cards fc
                LEFT JOIN source_documents sd ON fc.source_doc_id = sd.id
                WHERE fc.source_excerpt IS NOT NULL AND trim(fc.source_excerpt) != ''
                """
            ).fetchall()
            snapshot_cache: dict[str, str | None] = {}
            for row in excerpt_rows:
                excerpt = _norm_ws(str(row["source_excerpt"] or ""))
                storage = str(row["storage_path"] or "").strip()
                if not excerpt:
                    continue
                if not storage:
                    errors.append(
                        f"[正式库反造假] FactCard({row['id']}) 有 source_excerpt 但关联文档 storage_path 为空"
                    )
                    continue
                if FAKE_URL_PATTERN.search(storage):
                    errors.append(
                        f"[正式库反造假] FactCard({row['id']}) 关联文档 storage_path 含假路径 -> {storage}"
                    )
                    continue
                if storage not in snapshot_cache:
                    p = Path(storage)
                    if not p.is_absolute():
                        p = (root / storage).resolve()
                    if not p.exists() or not p.is_file():
                        snapshot_cache[storage] = None
                    elif p.suffix.lower() in TEXT_SNAPSHOT_EXTS:
                        snapshot_cache[storage] = _norm_ws(p.read_text(encoding="utf-8", errors="ignore"))
                    else:
                        snapshot_cache[storage] = "__BINARY_OK__"
                snap_text = snapshot_cache[storage]
                if snap_text is None:
                    errors.append(
                        f"[正式库反造假] FactCard({row['id']}) 的原文快照文件不存在 -> {storage}"
                    )
                elif snap_text != "__BINARY_OK__" and excerpt not in snap_text:
                    errors.append(
                        f"[正式库反造假] FactCard({row['id']}) 的 source_excerpt 在原文快照({storage})中找不到匹配原文"
                    )

        # 3. citations 为空却标 search_triggered=True 的 answer_records
        if {"answer_records", "citations"}.issubset(tables):
            fake_search_rows = conn.execute(
                """
                SELECT ar.id, ar.run_id
                FROM answer_records ar
                LEFT JOIN citations c ON c.answer_record_id = ar.id
                WHERE ar.search_triggered = 1
                GROUP BY ar.id
                HAVING COUNT(c.id) = 0
                """
            ).fetchall()
            for row in fake_search_rows:
                errors.append(
                    f"[正式库反造假] AnswerRecord({row['id']}, run={row['run_id']}) "
                    "标为 search_triggered=True 但 citations 为空"
                )

        # 4. 含 example.* / virtual:// 的假链接扫描
        url_checks = [
            ("citations", ["raw_url", "normalized_url", "final_url", "domain"]),
            ("source_documents", ["storage_path", "filename"]),
            ("action_logs", ["published_url"]),
            ("evidence_items", ["url"]),
            ("presence_audits", ["evidence_urls"]),
            ("entities", ["domains"]),
            ("workspaces", ["contact_hook"]),
        ]
        for table, cols in url_checks:
            if table not in tables:
                continue
            existing_cols = {
                r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            valid_cols = [c for c in cols if c in existing_cols]
            if not valid_cols:
                continue
            col_sql = ", ".join(valid_cols)
            for row in conn.execute(f"SELECT id, {col_sql} FROM {table}").fetchall():
                for c in valid_cols:
                    val = str(row[c] or "")
                    m = FAKE_URL_PATTERN.search(val)
                    if m:
                        errors.append(
                            f"[正式库反造假] 表 {table}({row['id']}).{c} 含禁用假链接 -> {m.group(0)}"
                        )

        # 5. workspaces.whitelabel_config 禁止残留 latest_full_diagnosis 暗账
        if "workspaces" in tables:
            for row in conn.execute("SELECT id, name, whitelabel_config FROM workspaces").fetchall():
                raw_cfg = str(row["whitelabel_config"] or "")
                if "latest_full_diagnosis" in raw_cfg:
                    errors.append(
                        f"[正式库反暗账] Workspace({row['id']}·{row['name']}) 的 whitelabel_config "
                        "残留 latest_full_diagnosis 暗账"
                    )
    finally:
        conn.close()
    return errors


def check_unused_api_endpoints_ratio() -> list[str]:
    warnings: list[str] = []
    api_cfg = REPO_ROOT / "frontend" / "src" / "config" / "apiConfig.ts"
    fe_src = REPO_ROOT / "frontend" / "src"
    if not api_cfg.exists():
        return warnings

    cfg_text = api_cfg.read_text(encoding="utf-8", errors="ignore")
    keys = [
        k
        for k in re.findall(r"^\s+([A-Za-z0-9_]+)\s*:", cfg_text, re.M)
        if k not in {"HEALTH_TIMEOUT_MS", "DEFAULT_TIMEOUT_MS", "LIVE_AI_TIMEOUT_MS"}
    ]
    # 仅统计现役页面与核心服务（排除孤儿目录外全部文件）
    active_text = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in fe_src.rglob("*.ts*")
        if p.is_file() and p != api_cfg
    )
    unused = [k for k in keys if not re.search(rf"API_ENDPOINTS\.{re.escape(k)}\b", active_text)]
    if keys:
        ratio = len(unused) / len(keys)
        if ratio > 0.25:
            warnings.append(
                f"[接口闲置偏高] apiConfig.ts 共 {len(keys)} 个端点，仍有 {len(unused)} 个未被调用（{ratio:.0%}）"
            )
    return warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="GEO 工作台仓库机械门禁检查")
    parser.add_argument("--strict", action="store_true", help="严格模式：存量巨石文件同样判红灯失败")
    parser.add_argument("--root", type=str, default=None, help="可选：指定待检查的项目根目录")
    args = parser.parse_args()

    global REPO_ROOT
    if args.root:
        REPO_ROOT = Path(args.root).resolve()

    errors: list[str] = []
    warnings: list[str] = []

    size_errs, size_warns = check_file_sizes(strict=args.strict)
    errors.extend(size_errs)
    warnings.extend(size_warns)
    errors.extend(check_orphan_components())
    errors.extend(check_industry_leaks())
    errors.extend(check_forbidden_frontend_regressions())
    errors.extend(check_forbidden_backend_patterns())
    errors.extend(check_database_integrity())
    warnings.extend(check_unused_api_endpoints_ratio())

    print(f"=== GEO 仓库机械门禁检查 ({'STRICT 严格模式' if args.strict else '标准模式'}) ===")
    print(f"检查目录: {REPO_ROOT}")
    if warnings:
        print(f"\n[警告 {len(warnings)} 项]")
        for w in warnings:
            print(f"  WARN: {w}")

    if errors:
        print(f"\n[拦截失败 {len(errors)} 项 — 必须修复后才能交付]")
        for e in errors[:50]:
            print(f"  FAIL: {e}")
        if len(errors) > 50:
            print(f"  ... 其余 {len(errors) - 50} 项已省略，请修复后重跑")
        return 1

    print("\nALL CHECKS PASSED (0 项红线违规)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
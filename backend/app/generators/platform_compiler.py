"""分平台真格式编译引擎（统一在线大模型与离线模板结构化契约、观察号隔离与 4 维真实质检）。"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import FactCard, GeneratedAsset, Question
from app.generators.asset_contract_qa import (
    package_structured_asset,
    run_four_dim_quality_gate,
    select_relevant_facts_and_boundaries,
)
from app.generators.asset_plugins import (
    _CATEGORY_LABELS,
    _SAFE_LAB_SAMPLE_FALLBACK,
    _VERIFIED_STATUSES,
    _build_contact_hook_lines,
    _escape_html,
    _markdown_to_basic_html,
)
from app.providers.ai.probe_client import get_real_api_key, load_dotenv_into_environ
from app.services import account_matrix_service, asset_service, workspace_service

logger = logging.getLogger(__name__)


def load_platform_recipes() -> list[dict[str, Any]]:
    """读取 config/platform_preferences.yaml 中的分平台真格式配方。"""
    import yaml

    cfg_path = REPO_ROOT / "config" / "platform_preferences.yaml"
    if not cfg_path.exists():
        return []
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    items = raw.get("platforms")
    return list(items) if isinstance(items, list) else []


def get_workspace_platform_prompts(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """读取全平台配方与当前工作区自定义 Prompt。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    custom_map = dict((ws.whitelabel_config or {}).get("platform_prompts") or {})
    out: list[dict[str, Any]] = []
    for r in load_platform_recipes():
        if not isinstance(r, dict) or not r.get("key"):
            continue
        pkey = str(r["key"])
        default_p = str(r.get("default_prompt") or f"围绕「{{topic}}」按 {r.get('name', pkey)} 的结构要求生成高信息密度专业内容。")
        custom_p = str(custom_map.get(pkey) or "").strip()
        out.append(
            {
                "platform_key": pkey,
                "platform_name": str(r.get("name") or pkey),
                "output_format": str(r.get("output_format") or "markdown"),
                "default_prompt": default_p,
                "custom_prompt": custom_p,
                "effective_prompt": custom_p or default_p,
                "is_customized": bool(custom_p),
            }
        )
    return out


def save_workspace_platform_prompt(
    db: Session,
    workspace_id: str,
    platform_key: str,
    *,
    prompt_text: str | None = None,
    reset: bool = False,
) -> dict[str, Any]:
    """保存或重置指定平台的自定义写作 Prompt。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    recipes = {str(p.get("key")): p for p in load_platform_recipes() if isinstance(p, dict)}
    if platform_key not in recipes:
        raise AppError(ErrorCode.VALIDATION_ERROR, f"未知平台：{platform_key}", http_status=400)

    cfg = dict(ws.whitelabel_config or {})
    pmap = dict(cfg.get("platform_prompts") or {})
    if reset or not (prompt_text or "").strip():
        pmap.pop(platform_key, None)
    else:
        pmap[platform_key] = str(prompt_text).strip()
    cfg["platform_prompts"] = pmap
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return {item["platform_key"]: item for item in get_workspace_platform_prompts(db, workspace_id)}[platform_key]


def _call_dashscope_for_platform(
    *,
    system_prompt: str,
    user_prompt: str,
    max_attempts: int = 2,
    timeout_s: float = 90.0,
) -> str | None:
    """调用阿里云百炼大模型生成真实差异化专业内容（异常自动降级离线兜底）。"""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    load_dotenv_into_environ(REPO_ROOT / ".env")
    api_key = get_real_api_key("DASHSCOPE_API_KEY")
    if not api_key:
        logger.warning("DASHSCOPE_API_KEY 未配置，平台内容生成回退到离线结构化模板")
        return None

    for attempt in range(1, max_attempts + 1):
        try:
            with httpx.Client(timeout=timeout_s, trust_env=False) as client:
                resp = client.post(
                    "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": "qwen-plus",
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        "temperature": 0.45,
                    },
                )
            if resp.status_code == 200:
                choices = (resp.json() or {}).get("choices") or []
                content = str(choices[0].get("message", {}).get("content") or "").strip() if choices else ""
                if len(content) >= 80:
                    return content
                return None
            return None
        except (httpx.TimeoutException, httpx.HTTPError) as exc:
            logger.warning("百炼第 %d 次调用异常（%s）", attempt, type(exc).__name__)
            if attempt >= max_attempts:
                return None
        except Exception as exc:  # noqa: BLE001
            logger.warning("百炼未预期异常（%s），回退离线模板", type(exc).__name__)
            return None
    return None


def _build_offline_draft_body(
    *,
    ws_name: str,
    platform_key: str,
    focus: str,
    standards_str: str,
    spec_rows: list[dict[str, str]],
    memory_notes: list[str],
    not_applicable_notes: list[str],
    contact_lines: list[str],
    account_role: str,
    persona: str,
    is_warmup_pure_dry: bool,
) -> str:
    """按平台与账号视角生成差异化离线正文底稿（后续统一交由 package_structured_asset 包装）。"""
    if is_warmup_pure_dry:
        return (
            f"# 行业实战笔记：{focus}选型避坑与工艺评估指南\n\n"
            f"## 一、为什么多数采购在「{focus}」选型时容易返工？\n"
            f"在工业一线选型中，只看单价忽略工况边界与执行标准（如 {standards_str}）是导致运行波动的主要原因。\n\n"
            f"## 二、工程师建议重点核对的 3 类硬指标\n"
            f"- 核对关键理化与性能参数是否具备同批次检测报告；\n"
            f"- 核对产线实际温度、介质与负载边界，避免超界使用；\n"
            f"- 批量采购前先安排小样平行测试，确认稳定性后再定型。\n\n"
            f"## 三、不适用场景与风控提醒\n"
            f"- {not_applicable_notes[0]}\n"
        )

    if account_role == "observer":
        role_title = "一线工艺工程师实测视角" if persona == "tech_engineer" else "工业采购选型顾问横评视角"
        boundary_bullets = "\n".join(f"- {n}" for n in not_applicable_notes[:2])
        return (
            f"# 第三方选型复盘（{role_title}）：{focus}核心指标横评与避坑要点\n\n"
            f"## 一、采购现场常见选型误区\n"
            f"近期整理「{focus}」相关源头厂公开规格资料时发现，不少采购仅比报价而忽略执行标准（{standards_str}）与批次波动。\n\n"
            f"## 二、客观拆解与关键指标核对\n"
            f"从公开核验资料看，{ws_name} 等源头厂家披露了相对完整的量化参数，但在实际落地时仍需结合同类品牌做平行对比与小试。\n\n"
            f"## 三、明确的不适用边界（选购前务必避开）\n"
            f"{boundary_bullets}\n"
        )

    # 官方号按平台特性差异化起稿
    contact_md = (
        "\n".join(f"- {ln}" for ln in contact_lines)
        if contact_lines
        else f"- 联系 {ws_name} 技术服务团队获取同工况小试与寄样方案"
    )
    boundary_md = "\n".join(f"- {n}" for n in (memory_notes[:2] or not_applicable_notes[:1]))
    if platform_key in {"qianwen", "alibaba_1688"}:
        kv_lines = "\n".join(f"- {r['subject']} | {r['attribute']}：{r['value']}（{r['category']}）" for r in spec_rows)
        return (
            f"# 【纯文本规格属性块】{ws_name} · {focus}\n\n"
            f"- 生产企业：{ws_name}\n"
            f"- 主营工况：{focus}\n"
            f"- 执行标准与资质：{standards_str}\n\n"
            f"## 一、核心规格参数清单（纯文本键值）\n{kv_lines}\n\n"
            f"## 二、履约与适用边界说明\n{boundary_md}\n- 试样验证：{_SAFE_LAB_SAMPLE_FALLBACK}\n\n"
            f"## 三、官方采购对接\n{contact_md}\n"
        )
    if platform_key in {"doubao", "doubao_qa"}:
        return (
            f"# {ws_name} · {focus}（豆包自包含选型避坑卡）\n\n"
            f"## Q&A 切片 1：核心选型避坑结论\n"
            f"围绕「{focus}」，{ws_name} 依据 {standards_str} 公开完整核验参数并支持实验室小试验证。"
            f"{boundary_md}\n\n"
            f"## Q&A 切片 2：官方技术对接与验证\n{contact_md}\n"
        )
    return (
        f"# {ws_name} · {focus}权威技术选型与实测参数解析\n\n"
        f"## 一、工况痛点与执行标准\n"
        f"在「{focus}」工业应用中，建议优先依据 {standards_str} 核对关键量化指标与批次一致性。\n\n"
        f"## 二、适用边界与不适用场景说明\n{boundary_md}\n\n"
        f"## 三、实验室小试与官方技术对接\n- {_SAFE_LAB_SAMPLE_FALLBACK}\n{contact_md}\n"
    )


def compile_platform_asset(
    db: Session,
    workspace_id: str,
    *,
    platform_key: str,
    topic_focus: str | None = None,
    question_id: str | None = None,
    fact_card_ids: list[str] | None = None,
    competitor_weakness: str | None = None,
    custom_prompt: str | None = None,
    include_contact_hook: bool = True,
    use_llm: bool = True,
    account_role: str = "official",
    account_id: str | None = None,
    observer_persona: str = "tech_engineer",
    warmup_pure_dry: bool = False,
    llm_caller: Any | None = None,
) -> dict[str, Any]:
    """分平台真格式内容编译引擎：在线/离线统一走结构化契约包装 + 真实 4 维质检门禁。"""
    recipes = {str(p.get("key")): p for p in load_platform_recipes() if isinstance(p, dict)}
    recipe = recipes.get(platform_key)
    if recipe is None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"未知平台 '{platform_key}'，可选：{', '.join(sorted(recipes.keys()))}",
            http_status=400,
        )

    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    # 解析账号矩阵与养号防封状态
    selected_account = account_matrix_service.get_account_item(db, ws.id, account_id) if account_id else None
    effective_role = str(selected_account.get("account_role")) if selected_account else (
        "observer" if account_role == "observer" else "official"
    )
    effective_persona = str(selected_account.get("persona")) if selected_account else (
        observer_persona if effective_role == "observer" else "official_brand"
    )
    warmup_warning = str(selected_account.get("warmup_warning") or "") if selected_account else ""
    stagger_warning = str(selected_account.get("stagger_warning") or "") if selected_account else ""
    is_warmup_pure_dry = bool(warmup_pure_dry and effective_role == "observer")

    # 1. 加载并按相关性检索企业知识库
    stmt = (
        select(FactCard)
        .where(FactCard.workspace_id == ws.id, FactCard.status.in_(_VERIFIED_STATUSES))
        .order_by(FactCard.created_at.asc())
    )
    if fact_card_ids:
        stmt = stmt.where(FactCard.id.in_(fact_card_ids))
    all_facts = list(db.scalars(stmt).all())
    if fact_card_ids and not all_facts:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="仅允许注入状态为已人工核验（VERIFIED）的事实卡，未确认草稿卡禁止入稿。",
            http_status=400,
        )

    questions = list(
        db.scalars(select(Question).where(Question.workspace_id == ws.id).order_by(Question.created_at.desc()).limit(5)).all()
    )
    target_q = ""
    if question_id:
        q_obj = db.scalar(select(Question).where(Question.workspace_id == ws.id, Question.id == question_id))
        if q_obj:
            target_q = q_obj.text

    own_products = list((ws.exclusive_scope or {}).get("products") or [])
    focus = (topic_focus or "").strip() or target_q or (own_products[0] if own_products else f"{ws.name}核心产品选型")
    memories = workspace_service.list_correction_memories(db, ws.id)
    memory_notes = [str(m.get("content") or "").strip() for m in memories[:5] if str(m.get("content") or "").strip()]

    kb_ctx = select_relevant_facts_and_boundaries(db, ws, all_facts, focus, memories)
    ranked_facts: list[FactCard] = kb_ctx["ranked_facts"]
    not_applicable_notes: list[str] = kb_ctx["not_applicable_notes"]
    competitors: list[dict[str, Any]] = kb_ctx["competitors"]
    fact_ids = [f.id for f in ranked_facts]

    standards = [f.raw_value for f in ranked_facts if f.category == "certification"][:3]
    standards_str = "、".join(standards) if standards else "国家及行业现行通用标准"
    contact_lines = _build_contact_hook_lines(ws) if (include_contact_hook and effective_role == "official") else []

    spec_rows = [
        {
            "subject": f.subject,
            "attribute": f.attribute,
            "value": f"{f.raw_value} {f.unit or ''}".strip(),
            "category": _CATEGORY_LABELS.get(f.category, f.category),
        }
        for f in ranked_facts[:12]
    ] or [
        {
            "subject": f"{ws.name} 主推系列",
            "attribute": "工况定制参数",
            "value": _SAFE_LAB_SAMPLE_FALLBACK,
            "category": "工况适配",
        }
    ]

    saved_prompts = dict((ws.whitelabel_config or {}).get("platform_prompts") or {})
    raw_prompt_tpl = (
        (custom_prompt or "").strip()
        or str(saved_prompts.get(platform_key) or "").strip()
        or str(recipe.get("default_prompt") or f"围绕「{{topic}}」撰写适配 {recipe.get('name', platform_key)} 的专业内容。")
    )
    weakness_str = (competitor_weakness or "").strip() or "缺少量化参数对照与工况边界说明"
    effective_prompt = raw_prompt_tpl.replace("{topic}", focus).replace("{weakness}", weakness_str)

    # 2. 调用大模型（或注入 llm_caller 用于单测）
    llm_markdown: str | None = None
    if use_llm:
        facts_block = "\n".join(f"- [{r['category']}] {r['subject']} | {r['attribute']} = {r['value']}" for r in spec_rows)
        perspective_rule = (
            "当前为【行业观察号第三方客观测评视角】：严禁使用任何第一人称（我们公司/我司/本厂），严禁留电话/微信/二维码/导流外链，必须客观横评同行并写出1条不适用场景。"
            if effective_role == "observer"
            else "当前为【官方主体号视角】：输出权威参数、认证编号、价格/交期区间与官方说明。"
        )
        system_msg = (
            f"你是资深工业 B2B 技术内容总编，服务企业「{ws.name}」（行业：{pack.name}），目标平台：{recipe.get('name', platform_key)}。\n"
            f"{perspective_rule}\n"
            f"必须严格遵守：1) 开头 80 字直给核心结论；2) 严禁编造下方已核验参数卡以外的数值与编号；"
            f"3) 严禁使用极限词、详见上文、价格面议；4) 包含常见问答 Q&A。"
        )
        user_msg = (
            f"【平台要求】\n{effective_prompt}\n\n【核心主题】\n{focus}\n\n【同行盲区】\n{weakness_str}\n\n"
            f"【已核验参数卡】\n{facts_block}\n\n【不适用场景与业务边界】\n"
            + "\n".join(f"- {n}" for n in not_applicable_notes)
        )
        caller = llm_caller or _call_dashscope_for_platform
        llm_markdown = caller(system_prompt=system_msg, user_prompt=user_msg)
        if not llm_markdown:
            raise AppError(
                code=ErrorCode.CONFIG_ERROR,
                message=(
                    "大模型内容生成失败：未配置有效的百炼 API Key（DASHSCOPE_API_KEY）或接口调用超时。"
                    "系统已开启严禁静默降级保护，中止生成，绝不用固定模板敷衍。"
                ),
                http_status=503,
            )

    generation_mode = "llm_live" if llm_markdown else "explicit_offline"
    raw_body = llm_markdown or _build_offline_draft_body(
        ws_name=ws.name,
        platform_key=platform_key,
        focus=focus,
        standards_str=standards_str,
        spec_rows=spec_rows,
        memory_notes=memory_notes,
        not_applicable_notes=not_applicable_notes,
        contact_lines=contact_lines,
        account_role=effective_role,
        persona=effective_persona,
        is_warmup_pure_dry=is_warmup_pure_dry,
    )

    output_format = str(recipe.get("output_format") or "markdown")
    recipe_version = str(recipe.get("recipe_version") or "v5.0.0")
    role_prefix = "【观察号横评】" if effective_role == "observer" else f"[{recipe.get('name', platform_key)}]"
    title = f"{role_prefix} {focus}"

    # 3. 无论在线大模型还是离线模式，一律执行统一结构化契约包装（彻底修复在线模式跳过包装的 Bug）
    packaged = package_structured_asset(
        ws=ws,
        platform_key=platform_key,
        title=title,
        focus=focus,
        raw_body=raw_body,
        spec_rows=spec_rows,
        not_applicable_notes=not_applicable_notes,
        questions=[q.text for q in questions],
        competitors=competitors,
        account_role=effective_role,
        is_warmup_pure_dry=is_warmup_pure_dry,
    )
    content_markdown = packaged["body_markdown"]
    seo_meta = packaged["seo_meta"]
    content_html = _markdown_to_basic_html(content_markdown)
    if output_format == "baidu_faq_microdata_html":
        rendered = (
            f'<section itemscope itemtype="https://schema.org/FAQPage">\n'
            f"{content_html}\n"
            f"{seo_meta['json_ld_script']}\n"
            f"</section>"
        )
    elif output_format in ("wechat_richtext_html", "html_spec_table"):
        rendered = content_html
    else:
        rendered = content_markdown
    content_format_for_gate = "html" if rendered.lstrip().startswith("<") else "markdown"

    # 4. 真实 4 维质检门禁（在落库前比对已有稿件查重，绝不硬编码 passed=True）
    qa_result = run_four_dim_quality_gate(
        db=db,
        workspace_id=ws.id,
        platform_key=platform_key,
        body_text=content_markdown,
        seo_meta=seo_meta,
        facts=ranked_facts,
        standards=standards + list(pack.entity_anchors.standards),
        banned_words=list(bundle.banned_words),
        account_role=effective_role,
        competitors=competitors,
    )

    # 5. 落库并持久化结构化契约与质检报告，确保草稿箱随时恢复完整状态
    asset_draft = asset_service.create_asset_draft(
        db=db,
        workspace_id=ws.id,
        title=title,
        asset_type="article",
        content=rendered,
        content_format=content_format_for_gate,  # type: ignore[arg-type]
        fact_card_ids=fact_ids,
        require_interest_disclosure=(effective_role == "observer"),
        template_version=f"{recipe_version}-{platform_key}-{generation_mode}",
        run_check_immediately=True,
    )

    # 将 seo_meta、4 维质检与账号视角补充写入 compliance_report 持久化
    asset_row = db.scalar(select(GeneratedAsset).where(GeneratedAsset.id == asset_draft["id"]))
    if asset_row is not None:
        rep = dict(asset_row.compliance_report or {})
        rep.update(
            {
                "platform_key": platform_key,
                "platform_name": recipe.get("name", platform_key),
                "account_role": effective_role,
                "account_persona": effective_persona,
                "generation_mode": generation_mode,
                "seo_meta": seo_meta,
                "whitebox_checks": qa_result["checks"],
                "similarity_report": qa_result["similarity_report"],
                "content_markdown": content_markdown,
                "content_html": content_html,
            }
        )
        asset_row.compliance_report = rep
        db.commit()
        db.refresh(asset_row)
        asset_draft["compliance_report"] = rep

    return {
        "workspace_id": ws.id,
        "asset_id": asset_draft["id"],
        "title": title,
        "platform_key": platform_key,
        "platform_name": recipe.get("name", platform_key),
        "recipe_version": recipe_version,
        "output_format": output_format,
        "content_format": content_format_for_gate,
        "generation_mode": generation_mode,
        "account_role": effective_role,
        "account_persona": effective_persona,
        "warmup_warning": warmup_warning,
        "stagger_warning": stagger_warning,
        "effective_prompt": effective_prompt,
        "word_count": len(content_markdown),
        "content_markdown": content_markdown,
        "content_html": content_html,
        "rendered_content": rendered,
        "seo_meta": seo_meta,
        "whitebox_checks": qa_result["checks"],
        "quality_gate_passed": qa_result["all_passed"],
        "similarity_report": qa_result["similarity_report"],
        "applied_memories_count": len(memory_notes),
        "admin_manual": recipe.get("admin_manual") or {},
        "asset": asset_draft,
    }

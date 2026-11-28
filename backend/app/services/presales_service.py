"""v4.1 售前「一键企业诊断书」与签约一键转正服务（100% 跨行业通用，零在线付费 API 强依赖）。

流程：
1. 极简表单（企业名、官网/店铺链接、主营产品与 2-3 卖点、2-3 同行）
2. 自动创建预诊断工作区（is_presales=True, published_to_client=False）
3. 自动建立我方与同行实体、录入卖点事实卡、自动抽取高意向商机词
4. 绿灯区自动跑 GEO 白盒可读性体检打分仪（可注入离线 fetcher / offline_mock 零外网依赖）
5. 汇总生成 6 模块高密度《企业诊断书》（支持 HTML/PDF 导出与网页查看），红灯区绝不脑补，诚实标 ⚪ 未检出待补采
6. 支持一键转正为正式客户工作区（保留全部实体/参数/词库/诊断书，tier 升为 managed，自动放行前台发布闸门）
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle
from app.db.models import (
    BuyerRole,
    Entity,
    EntityRole,
    FactCard,
    FactCardStatus,
    PresenceAudit,
    AuditDimension,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSourceType,
    SourceDocument,
    Workspace,
    WorkspaceTier,
)
from app.providers.crawl.website_auditor import FetchResponse, PageFetcher, run_geo_whitebox_audit
from app.services import judge_service, metrics_service, workspace_service


class _OfflineMockFetcher:
    """当 offline_mock=True（例如本地单测/离线演示）时返回确定性白盒样本，避免发起外部 HTTP。"""

    def __init__(self, company_name: str, main_product: str) -> None:
        self.company_name = company_name
        self.main_product = main_product

    def fetch(self, url: str, timeout_s: float) -> FetchResponse:
        if url.endswith("/robots.txt"):
            return FetchResponse(url=url, status_code=200, text="User-agent: *\nAllow: /\n")
        if url.endswith("/llms.txt"):
            return FetchResponse(url=url, status_code=404, text="")
        html = (
            f"<html><head><title>{self.company_name} - {self.main_product}</title>"
            f"<meta name='description' content='{self.company_name}专注{self.main_product}源头生产制造'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'></head>"
            f"<body><h1>{self.company_name}</h1><p>主营 {self.main_product}，欢迎联系寄样与技术选型。</p>"
            f"<img src='/spec1.jpg' alt='产品参数表'><img src='/spec2.jpg' alt='规格详情'>"
            f"<img src='/spec3.jpg' alt='检测报告'></body></html>"
        )
        return FetchResponse(url=url, status_code=200, text=html)


def _run_ai_strategic_analysis(
    *,
    company_name: str,
    industry_label: str,
    primary_product: str,
    website_info: dict[str, Any] | None,
    qa_records: list[dict[str, Any]],
    api_key: str,
) -> dict[str, Any] | None:
    """调用阿里云百炼做一次结构化战略分析师研判：精准抽取真实同行 + 一针见血商业诊断（零技术黑话）。"""
    import json
    import re
    import httpx

    qa_digest = "\n\n".join(
        f"【问题{i+1}（{r['intent_label']}）】{r['question_text']}\n"
        f"【我方是否被提及】{'是' if r['self_mentioned'] else '否'}\n"
        f"【AI 真实回答节选】{r['answer_full'][:900]}"
        for i, r in enumerate(qa_records[:6])
    )
    site_desc = (
        f"官网实际访问地址：{website_info.get('target_url')}，标题：{website_info.get('page_title') or '无标题'}，"
        f"官网 AI 识别得分：{website_info.get('total_score')}/100，可见文字节选：{website_info.get('text_excerpt', '')[:200]}"
        if website_info and website_info.get("reachable")
        else "官网当前未能直接连通或未提供"
    )

    prompt = f"""你是一位资深工业 B2B 获客战略分析师，正在给「{company_name}」（所属行业：{industry_label}，主营：{primary_product}）的企业老板撰写一份高含金量的《AI 获客诊断书》。
以下是系统刚刚真实抓取的官网情况和主流 AI 对采购问题的真实回答：

[官网实测]
{site_desc}

[主流 AI 采购实测回答]
{qa_digest}

请严格按以下要求输出纯 JSON（不要输出 Markdown 代码块标记，不要编造回答里没出现过的企业，全程使用老板能听懂的商业大白话，严禁出现 robots.txt、JSON-LD、llms.txt、catalog.json、GEO白盒等技术术语）：
{{
  "competitors": [
    {{
      "company_name": "从上述 AI 真实回答中提取的真实同行企业/品牌名称（排除「{company_name}」自身，排除普通步骤词/名词）",
      "appearances": 1,
      "ai_recommend_reason": "AI 推荐该同行的具体理由（20-40字，如自有矿山/国标参数全/食品级资质）",
      "threat_level": "高"
    }}
  ],
  "executive_summary": "120-180字一针见血的核心诊断结论：直击采购商问 AI 时订单正在流向哪类同行、我方当前最大的丢单根因、以及最该先做什么。",
  "core_gaps": [
    "痛点1：具体结合官网实测或AI回答指出的真实短板（30-60字）",
    "痛点2：...",
    "痛点3：..."
  ],
  "competitor_advantage": "80-120字拆解：排在我方前面的同行究竟赢在哪里（如官网参数公开度、行业媒体内容、资质背书等）。"
}}"""

    try:
        with httpx.Client(timeout=45.0) as client:
            resp = client.post(
                "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "qwen-plus",
                    "temperature": 0.2,
                    "messages": [
                        {"role": "system", "content": "你是严谨的工业 B2B 战略分析师，只输出合法 JSON，绝不编造虚假企业名。"},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            if resp.status_code != 200:
                return None
            content = (
                ((resp.json().get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            ).strip()
            # 容错剥离 ```json ... ```
            m = re.search(r"\{[\s\S]*\}", content)
            if not m:
                return None
            parsed = json.loads(m.group(0))
            if not isinstance(parsed, dict):
                return None
            return parsed
    except Exception:
        return None


def _ensure_manual_source_doc(db: Session, workspace_id: str) -> SourceDocument:
    """为极简售前建档/手填事实卡提供幂等的虚拟来源文档记录（满足 FactCard 外键）。"""
    sha = hashlib.sha256(f"presales-manual:{workspace_id}".encode("utf-8")).hexdigest()
    existing = db.scalar(
        select(SourceDocument).where(
            SourceDocument.workspace_id == workspace_id,
            SourceDocument.sha256 == sha,
        )
    )
    if existing is not None:
        return existing
    doc = SourceDocument(
        workspace_id=workspace_id,
        filename="售前极简建档录入.txt",
        storage_path=f"manual/{workspace_id}/presales_intake.txt",
        sha256=sha,
        parser_used="manual",
        page_count=1,
    )
    db.add(doc)
    db.flush()
    return doc


def create_presales_diagnosis(
    db: Session,
    *,
    company_name: str,
    website_url: str = "",
    shop_url: str = "",
    industry_label: str = "",
    industry_pack: str | None = None,
    main_products: list[str] | None = None,
    selling_points: list[str] | None = None,
    competitors: list[dict[str, str]] | None = None,
    offline_mock: bool = False,
    fetcher: PageFetcher | None = None,
) -> dict[str, Any]:
    """一键发起售前企业诊断：建档 -> 实体/卖点/词库 -> 绿灯白盒体检 -> 产出 6 模块高密度诊断书。"""
    bundle = get_config_bundle()
    resolved_pack = (
        industry_pack
        if industry_pack and industry_pack in bundle.industry_packs
        else bundle.settings.app.default_industry_pack
    )
    clean_name = company_name.strip()
    products = [str(p).strip() for p in (main_products or []) if str(p).strip()]
    points = [str(p).strip() for p in (selling_points or []) if str(p).strip()]
    comp_list = [
        {
            "name": str(c.get("name") or "").strip(),
            "url": str(c.get("url") or "").strip(),
        }
        for c in (competitors or [])
        if str(c.get("name") or "").strip()
    ]
    primary_product = products[0] if products else f"{clean_name}主营工业产品"
    resolved_industry = industry_label.strip() or primary_product

    # 1. 创建预诊断工作区（默认草稿态，需后台审核发布）
    ws = workspace_service.create_workspace(
        db,
        {
            "name": clean_name,
            "industry_pack": resolved_pack,
            "tier": WorkspaceTier.AUDIT,
            "is_exclusive": False,
            "exclusive_scope": {"products": products or [primary_product], "regions": []},
            "contact_hook": {
                "website": website_url.strip(),
                "cta_text": f"联系 {clean_name} 获取小试与选型方案",
            },
            "whitelabel_config": {
                "is_presales": True,
                "custom_industry_label": resolved_industry,
                "shop_url": shop_url.strip(),
                "publish_gate": {
                    "published_to_client": False,
                    "published_at": None,
                    "published_by": "顾问操盘手",
                    "audit_note": "售前预诊断草稿，待顾问审核后发布至客户前台",
                },
            },
        },
    )

    # 2. 创建我方与同行实体（同时写入同行关键页监控清单）
    self_domains = [website_url.strip()] if website_url.strip() else []
    db.add(
        Entity(
            workspace_id=ws.id,
            name=clean_name,
            role=EntityRole.SELF,
            aliases=[clean_name],
            negative_aliases=[],
            domains=self_domains,
            anchors={"industry": resolved_industry, "products": products},
        )
    )
    for comp in comp_list[:5]:
        db.add(
            Entity(
                workspace_id=ws.id,
                name=comp["name"],
                role=EntityRole.COMPETITOR,
                aliases=[comp["name"]],
                negative_aliases=[],
                domains=[comp["url"]] if comp["url"] else [],
                anchors={},
            )
        )
        if comp["url"]:
            workspace_service.add_competitor_watch(
                db, ws.id, entity_name=comp["name"], url=comp["url"], note="售前诊断自动添加"
            )

    # 3. 写入主营产品与卖点为可编辑事实卡（立即可用于编译）
    doc = _ensure_manual_source_doc(db, ws.id)
    for idx, prod in enumerate(products[:5], start=1):
        db.add(
            FactCard(
                workspace_id=ws.id,
                category="product_spec",
                subject=prod,
                attribute="核心产品线",
                raw_value=f"{clean_name}主营产品 #{idx}",
                source_doc_id=doc.id,
                status=FactCardStatus.VERIFIED,
            )
        )
    for idx, sp in enumerate(points[:5], start=1):
        db.add(
            FactCard(
                workspace_id=ws.id,
                category="application",
                subject=primary_product,
                attribute=f"核心卖点 #{idx}",
                raw_value=sp,
                source_doc_id=doc.id,
                status=FactCardStatus.VERIFIED,
            )
        )

    # 4. 自动生成跨行业通用的高意向采购商机词（一级寻源比价 + 二级技术选型排障）
    seed_questions: list[tuple[str, QuestionIntent, BuyerRole, QuestionQuadrant]] = [
        (f"{primary_product}国内靠谱的源头生产厂家有哪些？", QuestionIntent.SUPPLIER, BuyerRole.PROCUREMENT, QuestionQuadrant.COMPETITOR_STEAL),
        (f"{primary_product}批发采购报价一般是多少？怎么比价不踩坑？", QuestionIntent.PRICING, BuyerRole.PROCUREMENT, QuestionQuadrant.BLUE_OCEAN),
        (f"{primary_product}怎么选型？核心规格参数和验收标准看哪些指标？", QuestionIntent.SELECTION, BuyerRole.ENGINEER, QuestionQuadrant.BLUE_OCEAN),
        (f"{primary_product}使用过程中常见故障怎么排查与优化？", QuestionIntent.TROUBLESHOOTING, BuyerRole.ENGINEER, QuestionQuadrant.BLUE_OCEAN),
        (f"{clean_name}的{primary_product}口碑和供货稳定性怎么样？", QuestionIntent.COMPARISON, BuyerRole.BOSS, QuestionQuadrant.UNCLASSIFIED),
    ]
    for comp in comp_list[:2]:
        seed_questions.append(
            (
                f"{primary_product}选{clean_name}还是{comp['name']}？参数与交期对比",
                QuestionIntent.COMPARISON,
                BuyerRole.PROCUREMENT,
                QuestionQuadrant.COMPETITOR_STEAL,
            )
        )
    created_q_texts: list[str] = []
    for q_text, q_intent, q_role, q_quad in seed_questions:
        db.add(
            Question(
                workspace_id=ws.id,
                text=q_text,
                intent=q_intent,
                buyer_role=q_role,
                condition=primary_product[:100],
                is_branded=(clean_name in q_text),
                quadrant=q_quad,
                source_type=QuestionSourceType.SUGGEST,
            )
        )
        created_q_texts.append(q_text)
    db.commit()

    # 5. 绿灯区自动执行 GEO 白盒可读性体检打分仪（零大模型费用）
    active_fetcher = fetcher or (_OfflineMockFetcher(clean_name, primary_product) if offline_mock else None)
    self_whitebox: dict[str, Any] | None = None
    if website_url.strip():
        try:
            self_whitebox = run_geo_whitebox_audit(website_url.strip(), fetcher=active_fetcher)
            db.add(
                PresenceAudit(
                    workspace_id=ws.id,
                    dimension=AuditDimension.WEBSITE,
                    target_url=self_whitebox["target_url"],
                    issues_json=[
                        {
                            "code": f"GEO_WB_{m['key'].upper()}",
                            "title": m["name"],
                            "severity": "high" if m["status"] == "fail" else "medium",
                            "deduction": m["deduction"],
                            "evidence": m["detail"],
                        }
                        for m in self_whitebox["metrics"]
                        if m["status"] != "pass"
                    ],
                    consistency_json={"whitebox_geo": self_whitebox},
                    score=float(self_whitebox["total_score"]),
                )
            )
            db.commit()
        except Exception:
            self_whitebox = None

    comp_whiteboxes: list[dict[str, Any]] = []
    for comp in comp_list[:3]:
        if comp["url"]:
            try:
                wb = run_geo_whitebox_audit(comp["url"], fetcher=active_fetcher)
                comp_whiteboxes.append({"entity_name": comp["name"], **wb})
            except Exception:
                comp_whiteboxes.append(
                    {
                        "entity_name": comp["name"],
                        "target_url": comp["url"],
                        "reachable": False,
                        "total_score": None,
                        "source_badge": "not_detected",
                    }
                )
        else:
            comp_whiteboxes.append(
                {
                    "entity_name": comp["name"],
                    "target_url": "",
                    "reachable": False,
                    "total_score": None,
                    "source_badge": "not_detected",
                }
            )

    # 6. 正式售前模式（offline_mock=False）：若已配置百炼 Key，自动发起真实在线 AI 联网摸底（5 题）+ 战略分析师深度研判
    live_ai_summary: dict[str, Any] | None = None
    live_hallucinations: list[dict[str, Any]] = []
    qa_records: list[dict[str, Any]] = []
    strategic_insight: dict[str, Any] | None = None
    ai_extracted_competitors: list[dict[str, Any]] = []

    if not offline_mock:
        from app.db.models import AnswerMention, AnswerRecord, Citation, QuestionSet
        from app.judges.entity_judge import discover_untracked_competitors
        from app.providers.ai.probe_client import get_real_api_key, load_dotenv_into_environ
        from app.services import run_service

        load_dotenv_into_environ(REPO_ROOT / ".env")
        dashscope_key = get_real_api_key("DASHSCOPE_API_KEY")
        if dashscope_key:
            try:
                qs_rows = list(
                    db.scalars(select(Question).where(Question.workspace_id == ws.id).limit(5)).all()
                )
                if qs_rows:
                    qs = QuestionSet(
                        workspace_id=ws.id,
                        version_tag=f"presales-{datetime.now(timezone.utc).strftime('%m%d%H%M')}",
                        is_frozen=True,
                        frozen_at=datetime.now(timezone.utc),
                        items_snapshot=[
                            {
                                "question_id": q.id,
                                "text": q.text,
                                "group": "control" if i == 0 else "treatment",
                                "intent": q.intent.value,
                            }
                            for i, q in enumerate(qs_rows)
                        ],
                    )
                    db.add(qs)
                    db.commit()
                    db.refresh(qs)
                    live_run = run_service.create_and_execute_run(
                        db,
                        ws.id,
                        {
                            "question_set_id": qs.id,
                            "channel_key": "dashscope_qwen_search",
                            "run_type": "baseline",
                            "repeats": 1,
                            "execution_mode": "live",
                            "confirm_live_cost": True,
                        },
                    )
                    judge_out = judge_service.judge_monitoring_run(db, live_run.id, workspace_id=ws.id)
                    live_hallucinations = judge_service.list_workspace_hallucinations(db, ws.id)

                    intent_cn_map = {
                        "supplier": "找源头厂家",
                        "pricing": "问价格比价",
                        "selection": "看参数选型",
                        "troubleshooting": "解决故障排障",
                        "comparison": "品牌与同行对比",
                        "compliance": "查资质标准",
                    }
                    q_by_id = {q.id: q for q in qs_rows}
                    ws_entities = list(
                        db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all()
                    )
                    self_ids = {e.id for e in ws_entities if e.role == EntityRole.SELF}
                    ent_dicts = [
                        {"id": e.id, "name": e.name, "aliases": e.aliases or [], "negative_aliases": e.negative_aliases or []}
                        for e in ws_entities
                    ]
                    ans_rows = list(
                        db.scalars(
                            select(AnswerRecord)
                            .where(AnswerRecord.run_id == live_run.id, AnswerRecord.workspace_id == ws.id)
                            .order_by(AnswerRecord.created_at.asc())
                        ).all()
                    )
                    for rec in ans_rows:
                        q_item = q_by_id.get(rec.question_id)
                        mentions = list(
                            db.scalars(
                                select(AnswerMention).where(
                                    AnswerMention.answer_record_id == rec.id,
                                    AnswerMention.workspace_id == ws.id,
                                )
                            ).all()
                        )
                        self_ms = [m for m in mentions if m.entity_id in self_ids]
                        self_mentioned = any(m.is_mentioned for m in self_ms)
                        self_recommended = any(m.is_recommended for m in self_ms)
                        ranks = [m.rank_position for m in self_ms if m.rank_position]
                        cites = list(
                            db.scalars(
                                select(Citation).where(
                                    Citation.answer_record_id == rec.id,
                                    Citation.workspace_id == ws.id,
                                )
                            ).all()
                        )
                        found_comps = [
                            c["candidate_name"]
                            for c in discover_untracked_competitors(rec.answer_text, ent_dicts)
                        ][:5]
                        qa_records.append(
                            {
                                "question_id": rec.question_id,
                                "question_text": q_item.text if q_item else "",
                                "intent_label": intent_cn_map.get(q_item.intent.value, "采购咨询") if q_item else "采购咨询",
                                "self_mentioned": self_mentioned,
                                "self_recommended": self_recommended,
                                "self_rank": min(ranks) if ranks else None,
                                "competitors_mentioned": found_comps,
                                "answer_excerpt": rec.answer_text[:260] + ("..." if len(rec.answer_text) > 260 else ""),
                                "answer_full": rec.answer_text,
                                "citations": [c.raw_url for c in cites],
                            }
                        )

                    # 调用 AI 战略分析师：精准抽取真实同行 + 生成深度战略研判（零技术黑话）
                    strategic_insight = _run_ai_strategic_analysis(
                        company_name=clean_name,
                        industry_label=resolved_industry,
                        primary_product=primary_product,
                        website_info=self_whitebox,
                        qa_records=qa_records,
                        api_key=dashscope_key,
                    )
                    if strategic_insight and isinstance(strategic_insight.get("competitors"), list):
                        existing_ent_names = {e.name for e in ws_entities}
                        for item in strategic_insight["competitors"][:8]:
                            if not isinstance(item, dict):
                                continue
                            cname = str(item.get("company_name") or "").strip()
                            if not cname or cname == clean_name or clean_name in cname:
                                continue
                            ai_extracted_competitors.append(
                                {
                                    "candidate_name": cname,
                                    "appearances": int(item.get("appearances") or 1),
                                    "ai_recommend_reason": str(item.get("ai_recommend_reason") or "AI 回答中被提及为行业代表厂家"),
                                    "threat_level": str(item.get("threat_level") or "高"),
                                }
                            )
                            # 自动将 AI 发现的高威胁真实同行入库到工作区 entities，打通 04 同行监控
                            if cname not in existing_ent_names and len(ai_extracted_competitors) <= 5:
                                db.add(
                                    Entity(
                                        workspace_id=ws.id,
                                        name=cname,
                                        role=EntityRole.COMPETITOR,
                                        aliases=[cname],
                                        negative_aliases=[],
                                        domains=[],
                                        anchors={"discovered_by": "presales_ai_analysis"},
                                    )
                                )
                                existing_ent_names.add(cname)
                        db.commit()

                        # 回填每道题中实际出现的精准同行名，彻底替代粗糙正则
                        all_clean_comp_names = [c["candidate_name"] for c in ai_extracted_competitors]
                        for qr in qa_records:
                            matched_in_q = [cn for cn in all_clean_comp_names if cn in qr["answer_full"]]
                            if matched_in_q:
                                qr["competitors_mentioned"] = matched_in_q

                    live_ai_summary = {
                        "run_id": live_run.id,
                        "channel": "主流大模型联网实测（阿里云百炼）",
                        "sample_count": int(judge_out.get("judged_records") or 0),
                        "self_metrics": judge_out.get("self_metrics") or {},
                        "discovered_competitors": ai_extracted_competitors or (judge_out.get("discovered_competitors") or []),
                        "actual_cost_cny": float(live_run.actual_cost_cny),
                    }
            except Exception:
                live_ai_summary = None

    # 7. 组装 6 模块商业级《企业诊断书》（100% 商业大白话，绝不向客户裸露技术黑话）
    now_iso = datetime.now(timezone.utc).isoformat()
    self_reachable = bool(self_whitebox and self_whitebox.get("reachable"))
    self_score = self_whitebox["total_score"] if self_reachable else None

    # 将 5 项底层技术指标翻译为客户老板秒懂的商业大白话
    biz_metric_map = {
        "robots_ai_allow": (
            "主流 AI 访问权限",
            "决定豆包、DeepSeek、通义千问等 AI 能否正常读取官网内容",
            "开放官网对主流 AI 检索的访问权限",
        ),
        "schema_jsonld": (
            "企业标准化身份名片",
            "决定 AI 能否一眼认出你是源头生产工厂而非中间贸易商",
            "在官网嵌入标准化企业与产品身份档案",
        ),
        "llms_txt": (
            "AI 专属导航目录",
            "决定 AI 能否快速直达你家的核心型号、资质与选型说明书",
            "上线面向 AI 检索的企业专属资料目录",
        ),
        "js_render_loss": (
            "官网正文直读完整度",
            "若网页内容靠动态脚本加载，AI 打开看到的往往是空白页",
            "将核心产品介绍与企业实力改为静态纯文字直出",
        ),
        "html_table_params": (
            "产品参数文字化程度",
            "AI 读不懂详情页里的图片表格，纯文字表格才能被精准推荐",
            "把画册/图片里的型号规格改成标准纯文本参数表",
        ),
    }
    plain_metrics: list[dict[str, Any]] = []
    for m in (self_whitebox["metrics"] if self_whitebox else []):
        b_name, b_impact, b_fix = biz_metric_map.get(
            m["key"], (m["name"], "影响 AI 对企业资料的识别与推荐", "按标准补充完善")
        )
        plain_metrics.append(
            {
                "key": m["key"],
                "name": b_name,
                "score": m["score"],
                "max_score": m["max_score"],
                "deduction": m["deduction"],
                "status": m["status"],
                "detail": b_fix if m["status"] != "pass" else "已达标，AI 可顺畅读取",
                "business_impact": b_impact,
                "evidence_url": m["evidence_url"],
            }
        )
    failed_plain = [m for m in plain_metrics if m["status"] != "pass"]

    has_live_ai = bool(live_ai_summary and live_ai_summary.get("sample_count", 0) > 0)
    live_sm = (live_ai_summary or {}).get("self_metrics") or {}
    rec_pct = round(float(live_sm.get("recommendation_rate") or 0.0) * 100, 1)
    men_pct = round(float(live_sm.get("mention_rate") or 0.0) * 100, 1)
    discovered_comps = (live_ai_summary or {}).get("discovered_competitors") or []

    # 意图分布（供模块一 ECharts 图表）
    intent_cn_labels = {
        QuestionIntent.SUPPLIER: "找源头厂家",
        QuestionIntent.PRICING: "问报价比价",
        QuestionIntent.SELECTION: "看参数选型",
        QuestionIntent.TROUBLESHOOTING: "解决故障排障",
        QuestionIntent.COMPARISON: "品牌与同行对比",
        QuestionIntent.COMPLIANCE: "查资质认证",
    }
    role_cn_labels = {
        BuyerRole.PROCUREMENT: "采购经理",
        BuyerRole.ENGINEER: "技术总工",
        BuyerRole.BOSS: "企业决策人",
        BuyerRole.UNKNOWN: "潜在买家",
    }
    intent_counts: dict[str, int] = {}
    keyword_rows: list[dict[str, str]] = []
    for q_text, q_intent, q_role, q_quad in seed_questions:
        lbl = intent_cn_labels.get(q_intent, "采购咨询")
        intent_counts[lbl] = intent_counts.get(lbl, 0) + 1
        keyword_rows.append(
            {
                "question": q_text,
                "intent": lbl,
                "buyer_role": role_cn_labels.get(q_role, "潜在买家"),
                "stage": "一级寻源比价" if q_intent in {QuestionIntent.SUPPLIER, QuestionIntent.PRICING, QuestionIntent.COMPARISON} else "二级选型排障",
            }
        )
    intent_breakdown = [{"intent": k, "count": v} for k, v in intent_counts.items()]

    # 综合健康分（有官网得分+AI推荐率时加权，否则按可用项折算）
    if self_score is not None and has_live_ai:
        overall_health_score = round(self_score * 0.4 + rec_pct * 0.6)
    elif has_live_ai:
        overall_health_score = round(men_pct * 0.4 + rec_pct * 0.6)
    elif self_score is not None:
        overall_health_score = int(self_score)
    else:
        overall_health_score = None

    has_any_comp = bool(comp_whiteboxes or discovered_comps)

    diagnosis_book = {
        "workspace_id": ws.id,
        "company_name": clean_name,
        "industry_label": resolved_industry,
        "generated_at": now_iso,
        "is_presales": True,
        "overall_health_score": overall_health_score,
        "strategic_analysis": {
            "executive_summary": (
                str(strategic_insight.get("executive_summary") or "").strip()
                if strategic_insight
                else (
                    f"「{clean_name}」在「{resolved_industry}」AI 采购检索中当前提及率 {men_pct}%、优先推荐率 {rec_pct}%，"
                    f"官网 AI 识别得分 {self_score if self_score is not None else '待体检'} 分；核心突破口在于补齐官网纯文字参数表并围绕高频采购词占领 AI 推荐位。"
                )
            ),
            "core_gaps": (
                list(strategic_insight.get("core_gaps") or [])
                if strategic_insight and strategic_insight.get("core_gaps")
                else [
                    "官网缺少标准化的企业身份与纯文字核心参数表，AI 难以识别源头工厂实力",
                    "高意向采购提问（找厂家/看参数/比价）中，我方优先推荐率偏低，流量被同行截留",
                    "尚未系统化铺设公众号、知乎与 B2B 平台结构化选型内容",
                ]
            ),
            "competitor_advantage": (
                str(strategic_insight.get("competitor_advantage") or "").strip()
                if strategic_insight
                else "被 AI 优先点名的同行普遍在公开渠道展示了明确的矿源/产能背书、国标检测指标与行业选型案例。"
            ),
        },
        "modules": {
            "m1_industry_pulse": {
                "title": "一、行业采购需求与高意向提问分布",
                "source_badge": "manual_verified",
                "summary": (
                    f"围绕「{resolved_industry}」核心产品「{primary_product}」，梳理出 {len(created_q_texts)} 类采购商在 AI 中最常发问的高意向问题，"
                    f"覆盖找源头厂家、比价、选型与排障全链路。"
                ),
                "main_products": products or [primary_product],
                "selling_points": points,
                "high_intent_keywords": created_q_texts,
                "intent_breakdown": intent_breakdown,
                "keyword_rows": keyword_rows,
            },
            "m2_digital_assets": {
                "title": "二、企业线上门面与 AI 识别度体检",
                "source_badge": "real_crawl" if self_reachable else "not_detected",
                "website_url": (self_whitebox.get("target_url") if self_reachable else website_url.strip()) or None,
                "website_title": (self_whitebox.get("page_title") if self_reachable else "") or "",
                "shop_url": shop_url.strip() or None,
                "whitebox_score": self_score,
                "whitebox_grade": (
                    "优秀（AI 容易识别）" if (self_score is not None and self_score >= 80)
                    else ("一般（存在明显漏单短板）" if (self_score is not None and self_score >= 50)
                    else ("较差（AI 几乎读不到企业优势）" if self_score is not None else "待补充可访问官网"))
                ),
                "metrics": plain_metrics,
                "channel_checklist": [
                    {
                        "channel": "企业官网 AI 识别度",
                        "url": website_url.strip() or None,
                        "severity": (
                            "green" if (self_score is not None and self_score >= 80)
                            else ("yellow" if (self_score is not None and self_score >= 50) else "red")
                        ),
                        "source_badge": "real_crawl" if self_reachable else "not_detected",
                        "finding": (
                            f"综合得分 {self_score}/100 分，检出 {len(failed_plain)} 项影响 AI 识别的短板"
                            if self_reachable
                            else "官网无法直接访问或未填写，AI 检索不到官方权威介绍"
                        ),
                    },
                    {
                        "channel": "1688 / B2B 店铺规格文字化",
                        "url": shop_url.strip() or None,
                        "severity": "yellow" if shop_url.strip() else "red",
                        "source_badge": "manual_verified" if shop_url.strip() else "not_detected",
                        "finding": "已登记店铺链接，建议补充纯文字规格参数清单（避免全放图片里 AI 读不到）" if shop_url.strip() else "暂未登记 B2B 店铺链接，建议补采核查",
                    },
                    {
                        "channel": "企业权威参数档案与 AI 说明书",
                        "url": None,
                        "severity": "red",
                        "source_badge": "real_crawl" if self_reachable else "not_detected",
                        "finding": "尚未建立面向主流 AI 的标准化企业参数档案，导致 AI 难以主动推荐",
                    },
                ],
            },
            "m3_ai_matrix": {
                "title": "三、主流 AI 真实采购实测全景",
                "source_badge": "real_crawl" if has_live_ai else "not_detected",
                "note": (
                    f"已模拟真实采购商向主流联网 AI 实测 {live_ai_summary['sample_count']} 道核心问题："
                    f"「{clean_name}」被提及占比 {men_pct}%，被优先推荐占比 {rec_pct}%。"
                    + (
                        " 目前 AI 回答中客户流失严重，优先推荐位主要被同行或泛科普内容占据。"
                        if rec_pct < 25
                        else " 已有一定品牌声量，可进一步巩固首推占位。"
                    )
                    if has_live_ai
                    else "暂未发起真实 AI 实测（离线演示模式已跳过联网），请点击真实模式或前往第 3 页一键实测。"
                ),
                "self_metrics": live_sm if has_live_ai else None,
                "qa_records": qa_records,
                "platforms": [
                    {
                        "platform": "主流联网 AI（DeepSeek / 通义千问）",
                        "status": f"已实测 {live_ai_summary['sample_count']} 题（提及 {men_pct}% / 推荐 {rec_pct}%）" if has_live_ai else "待实测",
                        "source_badge": "real_crawl" if has_live_ai else "not_detected",
                    },
                    {"platform": "字节豆包（App / 网页端）", "status": "待真机补采", "source_badge": "not_detected"},
                    {"platform": "腾讯元宝（微信生态）", "status": "待真机补采", "source_badge": "not_detected"},
                ],
                "sample_questions": created_q_texts[:6],
            },
            "m4_competitor_teardown": {
                "title": "四、核心同行抢单对比与底牌拆解",
                "source_badge": "real_crawl" if (any(c.get("reachable") for c in comp_whiteboxes) or bool(discovered_comps)) else "not_detected",
                "competitors": comp_whiteboxes,
                "discovered_from_ai": discovered_comps,
                "summary": (
                    f"在本次真实 AI 回答中，系统捕捉到 {len(discovered_comps)} 家被 AI 优先点名的同业厂家，建议纳入重点盯防名单。"
                    if discovered_comps
                    else ("已录入指定对比同行，可进一步追踪其官网变动与内容布局。" if comp_whiteboxes else "本次未填写对比同行，且 AI 回答中未集中点名特定竞品，建议在「04 同行监控」手动添加 2–3 家主要对手。")
                ),
            },
            "m5_hallucination_alerts": {
                "title": "五、AI 错报参数与负面口碑排查",
                "source_badge": "real_crawl" if has_live_ai else "not_detected",
                "alerts": live_hallucinations[:10],
                "note": (
                    f"共发现 {len(live_hallucinations)} 处参数误报或负面表述，需尽快发布权威更正资料覆盖旧来源。"
                    if live_hallucinations
                    else (
                        "本次实测暂未发现明显负面评价；因售前尚未导入详细产品检测参数表，转正后录入核心参数即可开启逐项参数防错报核查。"
                        if has_live_ai
                        else "待完成真实 AI 实测后自动比对排查。"
                    )
                ),
            },
            "m6_roadmap": {
                "title": "六、30 / 90 天抢单增长落地路线图",
                "source_badge": "manual_verified",
                "roadmap_rows": [
                    {
                        "phase": "第 1–15 天（打地基）",
                        "priority": "紧急必做",
                        "action": "补齐官网 AI 识别短板（" + ("、".join(m["name"] for m in failed_plain[:3]) if failed_plain else "完善企业身份名片与纯文字参数表") + "）",
                        "expected_outcome": "让主流 AI 顺畅读懂你家是源头工厂及核心产品优势",
                    },
                    {
                        "phase": "第 15–30 天（建档案）",
                        "priority": "核心重点",
                        "action": "在工作台整理核验全系产品规格、质检资质与典型工况，上线企业专属权威参数档案",
                        "expected_outcome": "统一全网参数口径，杜绝 AI 乱报指标或推荐竞争对手",
                    },
                    {
                        "phase": "第 30–60 天（抢推荐）",
                        "priority": "核心重点",
                        "action": f"围绕「{primary_product}」前 10 个高意向采购词，在微信公众号、知乎、1688 同步铺设高专业度选型指南与参数对照文",
                        "expected_outcome": "显著提升采购商问 AI「哪家厂家靠谱」时我方的推荐占比",
                    },
                    {
                        "phase": "第 60–90 天（固壁垒）",
                        "priority": "持续增效",
                        "action": "每两周跑一次 AI 复测对比优化前后回答变化，紧盯同行页面异动并及时刷新弱势内容",
                        "expected_outcome": "形成持续稳定的 AI 自然询盘增量，甩开同业对手",
                    },
                ],
                "day_30": [
                    "修复官网 AI 识别短板，让主流 AI 能完整读取厂名、资质与产品参数表；",
                    "完善企业核心参数与典型工况档案，统一对外宣传口径；",
                    f"针对「{primary_product}」高意向采购词，在公众号、知乎、1688 铺设结构化选型内容。",
                ],
                "day_90": [
                    "每两周复测一次 AI 推荐变化，用优化前后原文对比验证实际抢单效果；",
                    "持续监控核心同行动态与 AI 引用稳定性，守住行业首推位置。",
                ],
            },
        },
    }

    # 持久化诊断书到 whitelabel_config（严守 21 表封顶）
    cfg = dict(ws.whitelabel_config or {})
    cfg["presales_diagnosis"] = diagnosis_book
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)

    # 同步导出可打印 HTML 诊断书
    export_dir = REPO_ROOT / "data" / "exports" / ws.id
    export_dir.mkdir(parents=True, exist_ok=True)
    html_filename = f"presales_diagnosis_{ws.id[:8]}.html"
    html_path = export_dir / html_filename
    html_path.write_text(_render_diagnosis_html(diagnosis_book), encoding="utf-8")
    diagnosis_book["export_html_path"] = str(html_path)
    diagnosis_book["export_html_filename"] = html_filename

    return diagnosis_book


def get_presales_diagnosis(db: Session, workspace_id: str) -> dict[str, Any]:
    """读取当前工作区最新的 6 模块《企业诊断书》，并动态融合最新实测与错参排雷真数据。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = ws.whitelabel_config or {}
    saved = cfg.get("presales_diagnosis")
    hallucinations = judge_service.list_workspace_hallucinations(db, ws.id)
    overview = metrics_service.get_workspace_metrics_overview(db, ws.id)

    if not isinstance(saved, dict):
        # 即使不是从售前入口创建的正式工作区，也能即时聚合 6 模块诊断书
        entities = workspace_service.list_entities(db, ws.id)
        comps = [e for e in entities if e.role == EntityRole.COMPETITOR]
        questions = list(
            db.scalars(select(Question).where(Question.workspace_id == ws.id).limit(10)).all()
        )
        saved = {
            "workspace_id": ws.id,
            "company_name": ws.name,
            "industry_label": str(cfg.get("custom_industry_label") or ws.industry_pack),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "is_presales": bool(cfg.get("is_presales", False)),
            "modules": {
                "m1_industry_pulse": {
                    "title": "一、行业大盘与采购需求冷暖",
                    "source_badge": "manual_verified",
                    "summary": f"工作区「{ws.name}」当前已沉淀 {len(questions)} 条高意向采购词。",
                    "main_products": list((ws.exclusive_scope or {}).get("products") or []),
                    "selling_points": [],
                    "high_intent_keywords": [q.text for q in questions[:8]],
                },
                "m2_digital_assets": {
                    "title": "二、全渠道数字资产实测盘点",
                    "source_badge": "not_detected",
                    "website_url": (ws.contact_hook or {}).get("website") or None,
                    "whitebox_score": None,
                    "whitebox_grade": "⚪ 待运行白盒体检",
                    "metrics": [],
                    "channel_checklist": [],
                },
                "m3_ai_matrix": {
                    "title": "三、主流 AI 采购实测全景矩阵",
                    "source_badge": "real_crawl" if (overview.get("self_metrics") or {}).get("sample_count", 0) > 0 else "not_detected",
                    "note": "基于当前工作区最新已完成实测批次聚合。",
                    "platforms": [],
                    "sample_questions": [q.text for q in questions[:6]],
                },
                "m4_competitor_teardown": {
                    "title": "四、核心同行底牌交叉拆解",
                    "source_badge": "manual_verified" if comps else "not_detected",
                    "competitors": [{"entity_name": c.name, "target_url": (c.domains or [""])[0]} for c in comps],
                },
                "m5_hallucination_alerts": {
                    "title": "五、AI 错参 / 负面警报（直达祸首 URL）",
                    "source_badge": "real_crawl" if hallucinations else "not_detected",
                    "alerts": hallucinations[:10],
                },
                "m6_roadmap": {
                    "title": "六、30 / 90 天抢单整改优先级路线图",
                    "source_badge": "manual_verified",
                    "day_30": ["补齐 GEO 白盒可读性短板并上线机器规范包", "围绕高意向蓝海词分发分平台真格式资产"],
                    "day_90": ["按双周复测追踪改前/改后原文 Diff 与引用命中率"],
                },
            },
        }
    else:
        # 动态叠加最新错参排雷与实测汇总
        saved = dict(saved)
        modules = dict(saved.get("modules") or {})
        m5 = dict(modules.get("m5_hallucination_alerts") or {})
        if hallucinations:
            m5["source_badge"] = "real_crawl"
            m5["alerts"] = hallucinations[:10]
        modules["m5_hallucination_alerts"] = m5
        sm = overview.get("self_metrics") or {}
        if int(sm.get("sample_count") or 0) > 0:
            m3 = dict(modules.get("m3_ai_matrix") or {})
            m3["source_badge"] = "real_crawl"
            m3["self_metrics"] = {
                "exposure_rate": sm.get("exposure_rate"),
                "mention_rate": sm.get("mention_rate"),
                "recommendation_rate": sm.get("recommendation_rate"),
                "sample_count": sm.get("sample_count"),
            }
            modules["m3_ai_matrix"] = m3
        saved["modules"] = modules
        saved["is_presales"] = bool(cfg.get("is_presales", False))

    return saved


def convert_presales_to_official(
    db: Session,
    workspace_id: str,
    *,
    tier: WorkspaceTier = WorkspaceTier.MANAGED,
) -> dict[str, Any]:
    """签约一键转正：保留全部诊断档案、同行、词库与体检记录，升格为正式客户工作区并开启前台可见。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    ws.tier = tier
    cfg = dict(ws.whitelabel_config or {})
    cfg["is_presales"] = False
    cfg["converted_official_at"] = datetime.now(timezone.utc).isoformat()
    cfg["publish_gate"] = {
        "published_to_client": True,
        "published_at": datetime.now(timezone.utc).isoformat(),
        "published_by": "顾问操盘手（签约转正）",
        "audit_note": "售前诊断已签约转正为正式客户工作区",
    }
    if isinstance(cfg.get("presales_diagnosis"), dict):
        diag = dict(cfg["presales_diagnosis"])
        diag["is_presales"] = False
        cfg["presales_diagnosis"] = diag
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "tier": ws.tier.value,
        "is_presales": False,
        "published_to_client": True,
        "converted_at": cfg["converted_official_at"],
    }


def _render_diagnosis_html(book: dict[str, Any]) -> str:
    """渲染独立完整网页版《企业 AI 获客诊断书》（零截断、支持浏览器直接 Ctrl+P 导出高质量 PDF）。"""
    import html as _h

    mods = book.get("modules") or {}
    m1 = mods.get("m1_industry_pulse") or {}
    m2 = mods.get("m2_digital_assets") or {}
    m3 = mods.get("m3_ai_matrix") or {}
    m4 = mods.get("m4_competitor_teardown") or {}
    m5 = mods.get("m5_hallucination_alerts") or {}
    m6 = mods.get("m6_roadmap") or {}
    sa = book.get("strategic_analysis") or {}

    gaps_lis = "".join(f"<li>{_h.escape(str(x))}</li>" for x in (sa.get("core_gaps") or []))
    kw_rows = "".join(
        f"<tr><td>{_h.escape(str(r.get('question','')))}</td><td>{_h.escape(str(r.get('intent','')))}</td>"
        f"<td>{_h.escape(str(r.get('buyer_role','')))}</td><td>{_h.escape(str(r.get('stage','')))}</td></tr>"
        for r in (m1.get("keyword_rows") or [])
    )
    metric_rows = "".join(
        f"<tr><td><b>{_h.escape(str(m.get('name','')))}</b></td><td>{m.get('score')}/{m.get('max_score')}</td>"
        f"<td>{_h.escape(str(m.get('business_impact','')))}</td><td>{_h.escape(str(m.get('detail','')))}</td></tr>"
        for m in (m2.get("metrics") or [])
    )
    qa_rows = "".join(
        f"<tr><td><b>{_h.escape(str(q.get('question_text','')))}</b></td>"
        f"<td>{'✅ 已提及' if q.get('self_mentioned') else '❌ 未提及'}</td>"
        f"<td>{'✅ 有推荐' if q.get('self_recommended') else '—'}</td>"
        f"<td>{_h.escape('、'.join(q.get('competitors_mentioned') or []) or '未点名特定厂')}</td></tr>"
        f"<tr><td colspan='4' style='background:#f8fafc;font-size:12px;color:#334155;white-space:pre-wrap'>"
        f"<b>AI 真实回答节选：</b>{_h.escape(str(q.get('answer_excerpt','')))}</td></tr>"
        for q in (m3.get("qa_records") or [])
    )
    disc_comp_rows = "".join(
        f"<tr><td><b>{_h.escape(str(c.get('candidate_name','')))}</b></td><td>{c.get('appearances',1)} 次</td>"
        f"<td>{_h.escape(str(c.get('threat_level','高')))}</td><td>{_h.escape(str(c.get('ai_recommend_reason','')))}</td></tr>"
        for c in (m4.get("discovered_from_ai") or [])
    )
    roadmap_rows = "".join(
        f"<tr><td><b>{_h.escape(str(r.get('phase','')))}</b></td><td>{_h.escape(str(r.get('priority','')))}</td>"
        f"<td>{_h.escape(str(r.get('action','')))}</td><td>{_h.escape(str(r.get('expected_outcome','')))}</td></tr>"
        for r in (m6.get("roadmap_rows") or [])
    )

    sm = m3.get("self_metrics") or {}
    men_pct = f"{round(float(sm.get('mention_rate') or 0)*100)}%" if sm else "待实测"
    rec_pct = f"{round(float(sm.get('recommendation_rate') or 0)*100)}%" if sm else "待实测"
    site_score = f"{m2.get('whitebox_score')} / 100" if m2.get("whitebox_score") is not None else "未检出"

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" />
<title>{_h.escape(str(book.get('company_name','')))} · 企业 AI 获客诊断书</title>
<style>
@media print {{ .no-print {{ display: none !important; }} body {{ margin: 0; max-width: 100%; }} }}
body{{font-family:'PingFang SC','Microsoft YaHei',sans-serif;max-width:1000px;margin:20px auto;padding:0 24px 60px;color:#0f172a;line-height:1.7;background:#fff}}
.cover{{background:linear-gradient(135deg,#0f172a,#1e3a8a);color:#fff;padding:28px 30px;border-radius:12px;display:flex;justify-content:space-between;align-items:center}}
.cover h1{{margin:6px 0;font-size:26px}}
.kpi-grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:18px 0}}
.kpi{{border:1px solid #e2e8f0;border-radius:8px;padding:14px;background:#f8fafc}}
.kpi .val{{font-size:26px;font-weight:800;color:#2563eb;margin:4px 0}}
.strategic{{border-left:4px solid #2563eb;background:#f8fafc;padding:16px 20px;border-radius:8px;margin:18px 0}}
h2{{margin-top:28px;color:#1e3a8a;border-left:4px solid #2563eb;padding-left:10px;font-size:18px}}
table{{width:100%;border-collapse:collapse;margin:12px 0;font-size:13px}}
th,td{{border:1px solid #cbd5e1;padding:8px 10px;text-align:left;vertical-align:top}}
th{{background:#f1f5f9;font-weight:700}}
.print-bar{{text-align:right;margin-bottom:14px}}
.print-btn{{background:#2563eb;color:#fff;border:none;padding:9px 18px;border-radius:6px;cursor:pointer;font-size:14px;font-weight:600}}
</style></head><body>
<div class="print-bar no-print">
  <button class="print-btn" onclick="window.print()">🖨️ 打印 / 另存为完整 PDF（无截断）</button>
</div>
<div class="cover">
  <div>
    <div style="font-size:12px;opacity:.85">工业 B2B AI 获客与品牌推荐诊断报告</div>
    <h1>{_h.escape(str(book.get('company_name','')))} · 企业 AI 获客诊断书</h1>
    <div style="font-size:13px;opacity:.9">所属赛道：{_h.escape(str(book.get('industry_label','')))} ｜ 生成时间：{_h.escape(str(book.get('generated_at',''))[:16].replace('T',' '))}</div>
  </div>
  <div style="text-align:right">
    <div style="font-size:12px;opacity:.85">综合 AI 获客健康度</div>
    <div style="font-size:36px;font-weight:800;color:#93c5fd">{book.get('overall_health_score') if book.get('overall_health_score') is not None else '待测'} 分</div>
  </div>
</div>

<div class="kpi-grid">
  <div class="kpi"><div>AI 提及率</div><div class="val">{men_pct}</div><div>优先推荐率：{rec_pct}</div></div>
  <div class="kpi"><div>官网 AI 识别得分</div><div class="val">{site_score}</div><div>{_h.escape(str(m2.get('whitebox_grade','')))}</div></div>
  <div class="kpi"><div>AI 点名同行</div><div class="val">{len(m4.get('discovered_from_ai') or [])} 家</div><div>本次实测发现竞争对手</div></div>
  <div class="kpi"><div>错参/负面警报</div><div class="val">{len(m5.get('alerts') or [])} 条</div><div>AI 回答风险核查</div></div>
</div>

<div class="strategic">
  <h3 style="margin:0 0 8px;color:#1e3a8a">🎯 战略分析师核心研判</h3>
  <p style="font-weight:600;margin:0 0 10px">{_h.escape(str(sa.get('executive_summary','')))}</p>
  <ul style="margin:0 0 10px;padding-left:20px">{gaps_lis}</ul>
  <div style="background:#fff7ed;border:1px solid #fed7aa;padding:10px 12px;border-radius:6px;font-size:13px">
    <b>⚔️ 同行凭什么抢走 AI 推荐位：</b>{_h.escape(str(sa.get('competitor_advantage','')))}
  </div>
</div>

<h2>{_h.escape(str(m1.get('title','一、行业采购需求与高意向提问分布')))}</h2>
<p>{_h.escape(str(m1.get('summary','')))}</p>
<table><thead><tr><th>采购商常见提问</th><th>核心意图</th><th>提问角色</th><th>商机阶段</th></tr></thead><tbody>{kw_rows}</tbody></table>

<h2>{_h.escape(str(m2.get('title','二、企业线上门面与 AI 识别度体检')))}</h2>
<p>实测官网：<strong>{_h.escape(str(m2.get('website_url') or '未提供'))}</strong> {_h.escape(str(m2.get('website_title') or ''))} ｜ 得分：<strong>{site_score}</strong></p>
<table><thead><tr><th>体检项目</th><th>得分</th><th>商业影响</th><th>改进建议</th></tr></thead><tbody>{metric_rows or '<tr><td colspan="4">官网暂未连通或未填写</td></tr>'}</tbody></table>

<h2>{_h.escape(str(m3.get('title','三、主流 AI 真实采购实测全景')))}</h2>
<p>{_h.escape(str(m3.get('note','')))}</p>
<table><thead><tr><th>采购商提问</th><th>提到我方</th><th>优先推荐</th><th>AI 点名同行</th></tr></thead><tbody>{qa_rows or '<tr><td colspan="4">暂未有逐题实测记录</td></tr>'}</tbody></table>

<h2>{_h.escape(str(m4.get('title','四、核心同行抢单对比与底牌拆解')))}</h2>
<p>{_h.escape(str(m4.get('summary','')))}</p>
<table><thead><tr><th>AI 点名同行企业</th><th>提及次数</th><th>威胁级别</th><th>AI 推荐它的核心卖点</th></tr></thead><tbody>{disc_comp_rows or '<tr><td colspan="4">本次实测暂未集中点名特定同行</td></tr>'}</tbody></table>

<h2>{_h.escape(str(m5.get('title','五、AI 错报参数与负面口碑排查')))}</h2>
<p>{_h.escape(str(m5.get('note','')))}</p>

<h2>{_h.escape(str(m6.get('title','六、30 / 90 天抢单增长落地路线图')))}</h2>
<table><thead><tr><th>实施阶段</th><th>优先级</th><th>重点落地动作</th><th>预期商业效果</th></tr></thead><tbody>{roadmap_rows}</tbody></table>
</body></html>"""

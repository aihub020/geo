"""第 3/5 步：跨行业通用真实同行发现、同行网页扒皮、蓝海机会挖掘与 AI 引用信源逆向图谱。"""

from __future__ import annotations

from collections import Counter
import re
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.db.models import AnswerRecord, Citation, Question
from app.judges.entity_judge import discover_untracked_competitors
from app.providers.crawl.website_auditor import PageFetcher, extract_competitor_page_markdown
from app.providers.search.direct_web_searcher import SmartSearchClient
from app.providers.search.searxng_client import SearchHit, SearchTransport
from app.services import data_hygiene_service
from app.services.diagnosis_site_quality import _CERT_PATTERN, _clean_text

_GENERIC_COMPANY_RE = re.compile(
    r"([\u4e00-\u9fa5]{2,14}?(?:有限责任公司|股份有限公司|有限公司|集团有限公司|制造有限公司|科技有限公司|实业有限公司|装备有限公司|机械有限公司|新材料有限公司|集团|制造厂|机械厂|设备厂|材料厂|工厂))"
)

_GENERIC_BAD_PREFIXES = (
    "这是", "一家", "国内", "国外", "中国", "专业", "著名", "知名", "大型", "小型",
    "优质", "高纯", "普通", "常规", "国产", "进口", "选择", "推荐", "联系", "咨询",
    "关于", "查看", "更多", "包括", "例如", "比如", "主要", "核心", "行业", "目前",
)

_GENERIC_BAD_SUBSTRINGS = (
    "选型", "指标", "标准", "优点", "缺点", "建议", "注意", "参数", "应用", "区别",
    "采购指南", "排行榜", "多少钱", "怎么选", "有限公司官网", "有限责任公司官网",
)


_GENERIC_BAD_EXACT = {
    "材料有限公司", "科技有限公司", "实业有限公司",
    "制造有限公司", "机械有限公司", "设备有限公司", "环保科技有限公司",
}


def _dynamic_bad_entity_names() -> set[str]:
    names = set(_GENERIC_BAD_EXACT)
    for pack in get_config_bundle().industry_packs.values():
        for prod in pack.seed_keywords.products:
            names.add(f"{prod}材料有限公司")
            names.add(f"{prod}有限公司")
    return names


def extract_generic_company_entities(
    text: str,
    *,
    self_terms: set[str] | None = None,
) -> list[str]:
    """100% 跨行业通用的中国工业企业名称抽取器（排除我方品牌子串与残缺通用后缀词）。"""
    if not text:
        return []
    lower_self = {s.lower().strip() for s in (self_terms or set()) if s and len(s.strip()) >= 2}
    found: list[str] = []
    seen: set[str] = set()
    for seg in re.split(r"[与和及、，,；;。：:\s/()（）【】\[\]]+", text):
        if len(seg) < 4:
            continue
        for m in _GENERIC_COMPANY_RE.finditer(seg):
            cname = m.group(1).strip()
            # 去掉前缀动词/虚词
            for pref in _GENERIC_BAD_PREFIXES:
                if cname.startswith(pref) and len(cname) - len(pref) >= 4:
                    cname = cname[len(pref):]
            if len(cname) < 5 or len(cname) > 22:
                continue
            if cname in _dynamic_bad_entity_names():
                continue
            if any(bad in cname for bad in _GENERIC_BAD_SUBSTRINGS):
                continue
            c_low = cname.lower()
            if any(st in c_low or c_low in st for st in lower_self):
                continue
            if cname not in seen:
                seen.add(cname)
                found.append(cname)
    return found


def dissect_competitor_page(url: str, *, fetcher: PageFetcher | None = None) -> dict[str, Any]:
    """一键扒皮同行高排名网页：剥离标题套路、字数、表格数、问答点与对手漏掉的盲区。"""
    crawled = extract_competitor_page_markdown(url, fetcher=fetcher)
    md = str(crawled.get("markdown") or "")
    title = str(crawled.get("title") or "")
    headings = list(crawled.get("headings") or [])
    word_count = int(crawled.get("word_count") or len(md))

    # 统计表格数与问答点数
    table_count = len(re.findall(r"^\|.+\|\s*$", md, re.M)) // 3
    faq_count = len(re.findall(r"(?:[？?]|Q\d*[:：]|常见问题|FAQ|问[:：])", md, re.I))

    # 识别对手漏掉的盲区（用于一键改写生成超越稿）
    blind_spots: list[str] = []
    if table_count == 0 and not re.search(r"\d+(?:\.\d+)?\s*(?:mm|μm|℃|MPa|kg|t|%|kW|rpm)", md, re.I):
        blind_spots.append("缺少结构化纯文字规格参数表（我方可用 Markdown/HTML 参数对照表直接碾压）")
    if not _CERT_PATTERN.search(md):
        blind_spots.append("未明确展示权威检测报告与资质认证编号（我方可亮出实测检测报告与认证背书）")
    if not re.search(r"(?:寄样|样品|小试|试用|打样)", md):
        blind_spots.append("缺少免费寄样/小试验证钩子（我方可突出按具体工况定向寄样验证）")
    if faq_count == 0:
        blind_spots.append("缺少买家高频排障与选型问答（FAQ）段落，AI 难以直接摘录回答")
    if not re.search(r"(?:交期|发货|现货|质保|售后)", md):
        blind_spots.append("未写明现货交期与售后质保承诺，采购商决策信任度不足")

    # 标题套路拆解
    if re.search(r"(?:哪家好|推荐|排行榜|十大|厂家)", title):
        title_pattern = "寻源推荐/榜单型标题"
    elif re.search(r"(?:怎么选|选型|指南|对比|区别|参数)", title):
        title_pattern = "技术选型/参数对比型标题"
    elif re.search(r"(?:价格|多少钱|报价)", title):
        title_pattern = "价格/比价吸引型标题"
    else:
        title_pattern = "常规品牌/产品介绍型标题"

    return {
        "url": crawled.get("url") or url,
        "engine": crawled.get("engine") or "httpx+lxml",
        "title": title,
        "title_pattern": title_pattern,
        "word_count": word_count,
        "table_count": table_count,
        "faq_count": faq_count,
        "headings": headings[:12],
        "blind_spots": blind_spots,
        "markdown_excerpt": md[:1200],
    }


def discover_real_competitors_generic(
    *,
    core_products: list[str],
    self_terms: set[str],
    existing_answers: list[AnswerRecord] | None = None,
    search_client: SearchTransport | None = None,
    fetcher: PageFetcher | None = None,
    max_competitors: int = 5,
) -> list[dict[str, Any]]:
    """第 3 步：100% 跨行业通用同行发现算法（搜索前排 + B2B 同品类 + AI 回答行首编号）。"""
    searcher = search_client or SmartSearchClient()
    comp_stats: dict[str, dict[str, Any]] = {}

    def _record_comp(name: str, url: str = "", domain: str = "", rank: int | None = None) -> None:
        st = comp_stats.setdefault(
            name,
            {
                "name": name,
                "appear_count": 0,
                "best_rank": None,
                "sample_domains": [],
                "sample_url": "",
                "page_dissection": None,
            },
        )
        st["appear_count"] += 1
        if rank is not None and (st["best_rank"] is None or rank < st["best_rank"]):
            st["best_rank"] = rank
        if domain and domain not in st["sample_domains"]:
            st["sample_domains"].append(domain)
        if url and not st["sample_url"]:
            st["sample_url"] = url

    # 1. 用提取出的核心产品词跑真实搜索前 2 页 + B2B 同品类厂家
    search_offline = False
    for prod in [p for p in core_products if p][:2]:
        if search_offline:
            break
        for q in (f"{prod} 源头厂家 生产厂家", f"{prod} 厂家 1688 爱采购"):
            resp = searcher.search(q, max_results=15)
            if not resp.available:
                search_offline = True
                break
            for idx, hit in enumerate(resp.hits, start=1):
                blob = f"{hit.title} {hit.content}"
                for cname in extract_generic_company_entities(blob, self_terms=self_terms):
                    _record_comp(cname, url=hit.url, domain=hit.domain, rank=idx)

    # 2. 结合已有 AI 采样回答中的行首编号与通用企业实体
    tracked_self = [{"name": t, "aliases": []} for t in self_terms]
    for rec in (existing_answers or []):
        text = rec.answer_text or ""
        for item in discover_untracked_competitors(text, tracked_self):
            cand = str(item.get("candidate_name") or "").strip()
            if len(cand) >= 4 and not any(st in cand.lower() for st in self_terms):
                _record_comp(cand, rank=item.get("rank_position"))
        for cname in extract_generic_company_entities(text, self_terms=self_terms):
            _record_comp(cname)

    ranked = sorted(
        comp_stats.values(),
        key=lambda x: (-int(x["appear_count"]), int(x["best_rank"] or 99)),
    )[:max_competitors]

    # 对前 3 家有真实落地页 URL 的同行自动扒皮摘要
    for comp in ranked[:3]:
        if comp["sample_url"]:
            try:
                comp["page_dissection"] = dissect_competitor_page(comp["sample_url"], fetcher=fetcher)
            except Exception:
                comp["page_dissection"] = None

    return ranked


def discover_dynamic_blue_ocean_opportunities(
    *,
    company_name: str,
    core_products: list[str],
    website_crawl: dict[str, Any],
    competitors: list[dict[str, Any]],
    search_client: SearchTransport | None = None,
    db: Session | None = None,
    workspace_id: str | None = None,
) -> list[dict[str, Any]]:
    """第 5 步：严格基于「已有真实买家需求词 + AI 实测回答中尚无固定头部推荐企业」计算蓝海机会卡，严禁拿词根硬拼假蓝海词。"""
    if db is None or not workspace_id:
        return []
    from app.services import opportunity_service

    opp_res = opportunity_service.analyze_workspace_opportunities(db, workspace_id)
    cards: list[dict[str, Any]] = []
    for card in opp_res.get("cards") or []:
        meta = card.get("scores_json") or {}
        cards.append(
            {
                "product": core_products[0] if core_products else company_name,
                "direction": str(meta.get("question_text") or card.get("title") or ""),
                "search_query": str(meta.get("question_text") or ""),
                "evidence_note": str(card.get("summary") or ""),
                "opportunity_score": round(float(card.get("total_score") or 0.0) * 100.0, 1),
                "score_note": "基于真实买家需求词与 AI 实测回答无固定头部推荐企业计算",
                "why_fit": str(meta.get("gap_summary") or ""),
                "first_step": (card.get("recommended_actions") or [""])[0],
                "evidence_urls": [
                    {"title": ev.get("excerpt", "")[:60], "url": ev.get("url") or "", "domain": ""}
                    for ev in (card.get("evidence_items") or [])
                    if ev.get("url")
                ],
                "signal_available": True,
            }
        )
    return cards


def build_citation_map(
    db: Session,
    workspace_id: str,
    *,
    official_url: str = "",
    competitors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """100% 真实 AI 引用信源逆向图谱（Citation Map）：只统计非品牌采购题下 AI 回答的真实 Citation 外部链接。"""
    official_host = urlparse(official_url).netloc.lower().removeprefix("www.") if official_url else ""
    comp_hosts = {
        urlparse(str(c.get("sample_url") or "")).netloc.lower().removeprefix("www.")
        for c in (competitors or [])
        if c.get("sample_url")
    }

    def _classify_domain(dom: str) -> str:
        d = dom.lower()
        if official_host and (d == official_host or d.endswith(f".{official_host}")):
            return "我方官网及商铺"
        if d in comp_hosts:
            return "同行官网"
        if any(k in d for k in ("zhihu.com", "mp.weixin.qq.com", "sohu.com", "baijiahao", "toutiao.com", "xiaohongshu", "douyin", "bilibili")):
            return "知乎/公众号等自媒体"
        if any(k in d for k in ("1688.com", "b2b.baidu.com", "hc360.com", "china.cn", "11467.com", "made-in-china")):
            return "1688/爱采购等B2B"
        if any(k in d for k in ("baike.baidu.com", "baike.sogou.com", "qcc.com", "tianyancha.com", "aiqicha")):
            return "标准/百科/工商"
        return "行业垂直/第三方网站"

    stmt = (
        select(Citation, Question.text)
        .join(AnswerRecord, Citation.answer_record_id == AnswerRecord.id)
        .join(Question, AnswerRecord.question_id == Question.id)
        .where(
            AnswerRecord.workspace_id == workspace_id,
            Question.is_branded.is_(False),
        )
    )
    rows = db.execute(stmt).all()
    if not rows:
        return {
            "total_cited_urls": 0,
            "unique_domains": 0,
            "top_domains": [],
            "category_breakdown": [],
            "top_urls": [],
            "empty_reason": "尚未采集 AI 联网回答，请点击上方『一键发起 AI 联网实测』获取真实 AI 引用网站榜单",
        }

    dom_counter: Counter[str] = Counter()
    dom_samples: dict[str, list[dict[str, str]]] = {}
    url_counter: Counter[str] = Counter()
    url_meta: dict[str, dict[str, str]] = {}

    for cit, q_text in rows:
        raw_url = str(cit.normalized_url or cit.raw_url or "").strip()
        dom = str(cit.domain or urlparse(raw_url).netloc.lower().removeprefix("www.")).strip()
        if not dom or not raw_url:
            continue
        dom_counter[dom] += 1
        dom_samples.setdefault(dom, [])
        if len(dom_samples[dom]) < 3 and all(s["url"] != raw_url for s in dom_samples[dom]):
            dom_samples[dom].append({"title": f"引用自：{str(q_text or '')[:36]}", "url": raw_url})
        url_counter[raw_url] += 1
        if raw_url not in url_meta:
            url_meta[raw_url] = {
                "title": f"AI 回答引用：{str(q_text or '')[:42]}",
                "url": raw_url,
                "domain": dom,
                "category": _classify_domain(dom),
                "engine": "ai_citation",
            }

    total_hits = sum(dom_counter.values()) or 1
    cat_counter: Counter[str] = Counter()
    top_domains: list[dict[str, Any]] = []
    for dom, cnt in dom_counter.most_common(12):
        cat = _classify_domain(dom)
        cat_counter[cat] += cnt
        top_domains.append(
            {
                "domain": dom,
                "category": cat,
                "hit_count": cnt,
                "share_pct": round(cnt / total_hits * 100.0, 1),
                "sample_urls": dom_samples.get(dom, []),
            }
        )

    top_urls = [{**url_meta[u], "hit_count": c} for u, c in url_counter.most_common(15)]
    category_breakdown = [
        {"category": cat, "count": cnt, "share_pct": round(cnt / total_hits * 100.0, 1)}
        for cat, cnt in cat_counter.most_common()
    ]
    return {
        "total_cited_urls": sum(dom_counter.values()),
        "unique_domains": len(dom_counter),
        "category_breakdown": category_breakdown,
        "top_domains": top_domains,
        "top_urls": top_urls,
        "empty_reason": None,
    }


def _extract_main_domain(url_or_host: str) -> str:
    """提取官网主域名（去掉协议、www. 与端口）用于去重匹配。"""
    raw = (url_or_host or "").strip().lower()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"http://{raw}"
    from urllib.parse import urlparse

    host = (urlparse(raw).hostname or "").strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host

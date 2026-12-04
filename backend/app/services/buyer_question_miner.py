"""免费多源真买家五要素长句词库挖掘与清洗模块（零额外付费搜索接口依赖）。

核心职责：
1. 调用项目自带免 Docker 多引擎搜索器 SmartSearchClient / DirectWebSearcher，
   定向抓取知乎问答、百度知道、1688 采购问答、行业社区里带问号的买家真实求助句与 AI 相关追问；
2. 过滤字典拼音、学生作业、游戏股票、城市闲聊等脏词；
3. 按买家真实提问 5 要素（买家身份/行业、具体工况/规格、预算/采购量、地域/交期、避坑顾虑）
   做结构化清洗与组装，输出 3 类真实问法：
   - short_decision（短决策句）
   - long_help（长段求助句）
   - verify_challenge（反问核验句）
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

import httpx

from app.core.config import REPO_ROOT, get_config_bundle
from app.db.models import BuyerRole, QuestionIntent, QuestionQuadrant, QuestionSourceType
from app.metrics.quadrant import score_purchase_intent_funnel
from app.providers.ai.probe_client import get_real_api_key, load_dotenv_into_environ
from app.providers.search.direct_web_searcher import SmartSearchClient
from app.providers.search.searxng_client import SearchHit, SearchTransport

SuggestFetcher = Callable[[str], list[str]]

_INTENT_MODIFIERS = ("厂家", "价格", "多少钱", "哪家好", "怎么选", "故障", "平替", "标准")

_HARD_GARBAGE_TOKENS: tuple[str, ...] = (
    "怎么读", "拼音", "新华字典", "古诗词", "森空岛", "手游", "攻略", "皮肤", "股票",
    "涨停", "作文", "造句", "近义词", "反义词", "读音", "作业", "试卷", "课后题",
    "如何评价", "天气", "旅游", "美食", "房价", "招聘", "面试",
    "烧脑", "冷知识", "趣闻", "科普小课堂", "搞笑", "段子", "百科知识",
)

_CLICKBAIT_PREFIX_RE = re.compile(
    r"^(?:【[^】]{1,12}】|\[[^\]]{1,12}\]|(?:烧脑问题|干货|科普|必看|重磅|揭秘|涨知识|一文读懂|深度解析|每日一问)\s*[｜|：:！!—\-]\s*)+",
    re.IGNORECASE,
)

_QUESTION_CUES: tuple[str, ...] = (
    "？", "?", "怎么", "如何", "哪家", "推荐", "区别", "故障", "选型",
    "避坑", "多少钱", "值得", "靠谱", "有没有", "是不是", "需要注意",
)

_SITE_SUFFIX_RE = re.compile(
    r"\s*(?:[-_|—·｜/]|--)\s*(?:知乎|百度知道|百度贴吧|哔哩哔哩|bilibili|b站|搜狐|搜狐号|百家号|1688|阿里巴巴|CSDN|简书|微博|今日头条|抖音|小红书|爱采购|中国制造网|搜狗问问|360问答|豆瓣|悟空问答|腾讯网|网易|新浪|凤凰网|企查查|天眼查|爱企查|顺企网|黄页88|慧聪网|马可波罗|中国供应商).*$",
    re.IGNORECASE,
)

# 5 要素规则词典（通用跨行业）
_ELEMENT_PATTERNS: dict[str, tuple[str, ...]] = {
    "role_industry": ("厂", "采购", "工程师", "车间", "食品", "化工", "医药", "电子", "新能源", "制造", "水处理", "汽车", "加工", "贸易", "老板"),
    "spec_condition": ("规格", "参数", "型号", "材质", "温度", "压力", "精度", "耐腐蚀", "食品级", "国标", "标准", "工况", "尺寸", "流量", "功率", "纯度"),
    "budget_volume": ("预算", "多少钱", "报价", "价格", "单价", "批量", "起订", "吨", "台", "套", "万", "便宜", "性价比", "成本"),
    "region_delivery": ("交期", "发货", "现货", "定制", "周期", "寄样", "华东", "华南", "江苏", "广东", "山东", "浙江", "河北", "上海", "国内", "附近", "周边"),
    "risk_concern": ("避坑", "靠谱", "踩坑", "虚标", "以次充好", "质保", "售后", "认证", "检测报告", "故障", "漏", "耐用", "寿命", "真实", "源头", "贴牌"),
}

QUESTION_STYLE_LABELS: dict[str, str] = {
    "short_decision": "短决策句",
    "long_help": "长段求助句",
    "verify_challenge": "反问核验句",
}


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def is_garbage_question(text: str, company_name: str = "") -> bool:
    """判定是否为字典拼音、学生作业、游戏股票、城市闲聊或含本厂名的无效词。"""
    t = _clean_text(text)
    if len(t) < 5 or len(t) > 160:
        return True
    clean_company = _clean_text(company_name).replace(" ", "")
    if clean_company and len(clean_company) >= 2 and clean_company in t.replace(" ", ""):
        return True
    return any(tok in t for tok in _HARD_GARBAGE_TOKENS)


def detect_five_elements(text: str) -> dict[str, list[str]]:
    """识别问题中命中的买家 5 要素。"""
    t = _clean_text(text)
    matched: dict[str, list[str]] = {}
    for key, kws in _ELEMENT_PATTERNS.items():
        hits = [kw for kw in kws if kw in t]
        if hits:
            matched[key] = hits[:3]
    return matched


def classify_question_style(text: str) -> str:
    """将买家提问归类为 3 类真实问法：短决策句 / 长段求助句 / 反问核验句。"""
    t = _clean_text(text)
    verify_cues = ("真的", "是不是", "有没有", "怎么判断", "如何区分", "会不会", "值不值", "避坑", "贴牌", "虚标", "检测报告")
    if any(cue in t for cue in verify_cues):
        return "verify_challenge"
    if len(t) >= 28 or len(detect_five_elements(t)) >= 3:
        return "long_help"
    return "short_decision"


def _dedupe_product_root(company_name: str, product: str) -> str:
    """词根去重：杜绝品牌名与产品词重复拼接。"""
    p = _clean_text(product)
    c = _clean_text(company_name)
    if c and p.startswith(c) and len(p) > len(c) + 1:
        p = p[len(c) :].lstrip("的 ")
    return p or product


def _infer_intent_and_role(text: str) -> tuple[QuestionIntent, BuyerRole]:
    if any(k in text for k in ("价格", "报价", "多少钱", "费用", "成本", "预算", "起订")):
        return QuestionIntent.PRICING, BuyerRole.PROCUREMENT
    if any(k in text for k in ("故障", "报错", "异常", "排查", "维修", "堵塞", "漏", "不稳定")):
        return QuestionIntent.TROUBLESHOOTING, BuyerRole.ENGINEER
    if any(k in text for k in ("选型", "怎么选", "参数", "规格", "指标", "型号", "工况")):
        return QuestionIntent.SELECTION, BuyerRole.ENGINEER
    if any(k in text for k in ("平替", "对比", "区别", "vs", "替代", "哪个好", "值不值")):
        return QuestionIntent.COMPARISON, BuyerRole.ENGINEER
    if any(k in text for k in ("标准", "认证", "检测", "资质", "国标", "合规")):
        return QuestionIntent.COMPLIANCE, BuyerRole.ENGINEER
    return QuestionIntent.SUPPLIER, BuyerRole.PROCUREMENT


_SUGGEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}


def _default_suggest_fetch(
    query: str,
    *,
    client: httpx.Client | None = None,
) -> list[dict[str, str]]:
    """免费请求百度/搜狗/1688 下拉联想接口（原样保存联想原词并附带来源凭证，零付费 API 费用）。"""
    results: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(item: str, channel: str, source_url: str) -> None:
        s = _clean_text(item)
        if len(s) >= 4 and s not in seen:
            seen.add(s)
            results.append({"text": s, "source_evidence": f"{channel}:{source_url}"})

    def _run(http_client: httpx.Client) -> None:
        try:
            r = http_client.get("https://suggestion.baidu.com/su", params={"wd": query, "action": "opensearch"})
            if r.status_code == 200 and r.text:
                data = json.loads(r.text)
                req_url = str(r.request.url)
                if isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list):
                    for item in data[1][:10]:
                        _add(str(item), "baidu_suggest", req_url)
        except Exception:
            pass
        try:
            r_sug = http_client.get("https://www.baidu.com/sugrec", params={"prod": "pc", "wd": query})
            if r_sug.status_code == 200 and r_sug.text:
                data_sug = json.loads(r_sug.text)
                req_url = str(r_sug.request.url)
                for row in (data_sug.get("g") or [])[:10]:
                    if isinstance(row, dict) and row.get("q"):
                        _add(str(row["q"]), "baidu_sugrec", req_url)
        except Exception:
            pass
        try:
            r2 = http_client.get("https://www.sogou.com/suggnew/ajajjson", params={"key": query, "type": "web"})
            if r2.status_code == 200 and r2.text:
                req_url = str(r2.request.url)
                m = re.search(r"window\.sogou\.sug\((\[[\s\S]*\])", r2.text)
                if m:
                    arr = json.loads(m.group(1))
                    if isinstance(arr, list) and len(arr) >= 2 and isinstance(arr[1], list):
                        for item in arr[1][:6]:
                            _add(str(item), "sogou_suggest", req_url)
        except Exception:
            pass
        try:
            r3 = http_client.get("https://suggest.1688.com/bin/suggest", params={"q": query, "type": "offer"})
            if r3.status_code == 200 and r3.text.strip().startswith("{"):
                req_url = str(r3.request.url)
                data3 = json.loads(r3.text)
                for row in (data3.get("result") or [])[:6]:
                    if isinstance(row, list) and row:
                        _add(str(row[0]), "1688_suggest", req_url)
                    elif isinstance(row, dict) and row.get("q"):
                        _add(str(row["q"]), "1688_suggest", req_url)
        except Exception:
            pass

    try:
        if client is not None:
            _run(client)
        else:
            with httpx.Client(timeout=3.0, headers=_SUGGEST_HEADERS, follow_redirects=True, trust_env=False) as own_client:
                _run(own_client)
    except Exception:
        pass
    return results


def _clean_qa_title(raw_title: str) -> str:
    """清洗问答标题尾部的站点后缀（如 '- 哔哩哔哩'、'- 知乎' 等）。"""
    cleaned = _clean_text(raw_title)
    prev = None
    while cleaned != prev:
        prev = cleaned
        cleaned = _SITE_SUFFIX_RE.sub("", cleaned).strip(" -_|—·｜/")
    return cleaned


def fetch_free_buyer_qa_questions(
    product_root: str,
    *,
    search_client: SearchTransport | None = None,
    max_per_source: int = 8,
) -> list[dict[str, str]]:
    """免 Docker 多源抓取知乎/百度知道/1688/行业社区带问号的真实买家求助句（强绑定源 URL）。"""
    root = _clean_text(product_root)
    if not root:
        return []
    client = search_client or SmartSearchClient()
    queries = [
        f"{root} 哪家靠谱 怎么选 避坑 知乎",
        f"{root} 故障 怎么解决 选型 百度知道",
        f"{root} 采购 源头厂家 报价 1688",
        f"{root} 选型 参数 标准 常见追问",
    ]
    collected: list[dict[str, str]] = []
    seen: set[str] = set()
    for q in queries:
        try:
            resp = client.search(q, max_results=max_per_source)
        except Exception:
            continue
        for hit in resp.hits:
            hit_url = _clean_text(hit.url)
            if not hit_url or not hit_url.startswith(("http://", "https://")):
                continue
            raw_title = _clean_qa_title(hit.title)
            if raw_title and any(cue in raw_title for cue in _QUESTION_CUES):
                if 6 <= len(raw_title) <= 120 and raw_title not in seen:
                    seen.add(raw_title)
                    collected.append({"text": raw_title, "source_evidence": f"qa_url:{hit_url}"})
            # 从摘要中提取带问号的买家追问句
            snippet = _clean_text(hit.content)
            for sent in re.split(r"[。！!；;\n]+", snippet):
                s = _clean_qa_title(sent)
                if ("？" in s or "?" in s) and root[:2] in s and 8 <= len(s) <= 120 and s not in seen:
                    seen.add(s)
                    collected.append({"text": s, "source_evidence": f"qa_url:{hit_url}"})
    return collected


def _filter_and_classify_with_llm(
    candidates: list[tuple[str, QuestionSourceType]],
    company_name: str,
) -> dict[str, dict[str, str]]:
    """可选：仅当开启 allow_paid_ai 时用轻量模型辅助质检。"""
    load_dotenv_into_environ(REPO_ROOT / ".env")
    api_key = get_real_api_key("DASHSCOPE_API_KEY")
    if not api_key or not candidates:
        return {}
    batch = [t for t, _ in candidates[:30]]
    prompt = (
        f"你是工业 B2B 采购意图质检员（当前企业名：{company_name}，严禁保留含该企业名的词）。\n"
        "过滤字典拼音、学生作业、游戏股票与无关词，对保留项标注 intent 与 buyer_role。\n"
        '输出 JSON：{"items": [{"text": "...", "keep": true, "intent": "...", "buyer_role": "..."}]}\n'
        f"候选词：\n{json.dumps(batch, ensure_ascii=False)}"
    )
    try:
        with httpx.Client(timeout=15.0, trust_env=False) as client:
            resp = client.post(
                "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": "qwen-turbo",
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                },
            )
        if resp.status_code == 200:
            parsed = json.loads(resp.json()["choices"][0]["message"]["content"])
            out: dict[str, dict[str, str]] = {}
            for it in parsed.get("items") or []:
                if isinstance(it, dict) and it.get("text"):
                    out[str(it["text"]).strip()] = {
                        "keep": "1" if it.get("keep", True) else "0",
                        "intent": str(it.get("intent") or ""),
                        "buyer_role": str(it.get("buyer_role") or ""),
                    }
            return out
    except Exception:
        pass
    return {}


def mine_real_purchase_keywords(
    *,
    company_name: str,
    core_products: list[str],
    search_hits: list[SearchHit] | None = None,
    suggest_fetcher: SuggestFetcher | None = None,
    search_client: SearchTransport | None = None,
    target_industry: str = "",
    region: str = "",
    max_keywords: int = 24,
) -> list[dict[str, Any]]:
    """多源免费挖掘真买家词库（严禁模板拼词；无真实搜索/联想结果时诚实返回 0 条）。"""
    cleaned_roots: list[str] = []
    clean_company = _clean_text(company_name).replace(" ", "")
    for prod in core_products:
        root = _dedupe_product_root(company_name, prod)
        if root and root.replace(" ", "") != clean_company and root not in cleaned_roots:
            cleaned_roots.append(root)
    if not cleaned_roots:
        return []

    candidates: list[tuple[str, QuestionSourceType, str]] = []
    seen_texts: set[str] = set()

    def _add_candidate(text: str, src: QuestionSourceType, evidence: str) -> None:
        raw_t = _clean_text(text)
        ev = _clean_text(evidence)
        if not ev or is_garbage_question(raw_t, company_name=company_name):
            return
        # 下拉联想原词原样保存不篡改；QA 问答句去除标题党前缀与站点尾巴
        t = raw_t if src == QuestionSourceType.SUGGEST else _CLICKBAIT_PREFIX_RE.sub("", _clean_qa_title(raw_t)).strip()
        if t in seen_texts or is_garbage_question(t, company_name=company_name):
            return
        seen_texts.add(t)
        candidates.append((t, src, ev))

    # 1. 路 A：百度/搜狗/1688 搜索框下拉联想原词（原样保存不篡改）
    if suggest_fetcher is not None:
        for root in cleaned_roots[:2]:
            for mod in _INTENT_MODIFIERS[:4]:
                q_seed = f"{root} {mod}"
                for sug in suggest_fetcher(q_seed):
                    if isinstance(sug, dict):
                        _add_candidate(
                            str(sug.get("text") or ""),
                            QuestionSourceType.SUGGEST,
                            str(sug.get("source_evidence") or f"suggest:{q_seed}"),
                        )
                    else:
                        _add_candidate(str(sug), QuestionSourceType.SUGGEST, f"suggest:{q_seed}")
    else:
        with httpx.Client(timeout=3.0, headers=_SUGGEST_HEADERS, follow_redirects=True, trust_env=False) as http_client:
            for root in cleaned_roots[:2]:
                for q_seed in [root, *(f"{root} {mod}" for mod in _INTENT_MODIFIERS[:4])]:
                    for sug_item in _default_suggest_fetch(q_seed, client=http_client):
                        _add_candidate(
                            sug_item["text"],
                            QuestionSourceType.SUGGEST,
                            sug_item["source_evidence"],
                        )

    # 2. 路 B：免 Docker 多引擎搜索知乎/百度知道/1688/行业社区真买家求助句（清洗站点尾巴并强绑定源 URL）
    if suggest_fetcher is None or search_client is not None:
        for root in cleaned_roots[:2]:
            for qa_item in fetch_free_buyer_qa_questions(root, search_client=search_client):
                _add_candidate(qa_item["text"], QuestionSourceType.QA, qa_item["source_evidence"])

    # 3. 已有搜索命中中的带问号/痛点标题（强绑定源 URL）
    for hit in search_hits or []:
        hit_url = _clean_text(hit.url)
        if not hit_url or not hit_url.startswith(("http://", "https://")):
            continue
        title = _clean_qa_title(hit.title)
        if any(k in title for k in _QUESTION_CUES):
            _add_candidate(title, QuestionSourceType.QA, f"qa_url:{hit_url}")

    if not candidates:
        return []

    diag_bundle = get_config_bundle()
    allow_paid_ai = bool(getattr(diag_bundle.settings.budget, "allow_paid_ai", False))
    llm_verdicts = (
        _filter_and_classify_with_llm([(t, s) for t, s, _ in candidates], company_name)
        if (suggest_fetcher is None and search_client is None and allow_paid_ai)
        else {}
    )

    graded: list[dict[str, Any]] = []
    valid_intents = {e.value for e in QuestionIntent}
    valid_roles = {e.value for e in BuyerRole}
    intent_kw_cfg = diag_bundle.settings.quadrant.intent_keywords.model_dump()

    for text, src, evidence in candidates:
        verdict = llm_verdicts.get(text)
        if verdict and verdict.get("keep") == "0":
            continue
        funnel = score_purchase_intent_funnel(text, intent_keywords=intent_kw_cfg)
        tier = str(funnel.get("tier") or "")
        is_rejected = tier == "tier3_waste"
        # QA 问答句必须确属采购意图（过滤非采购科普句）
        if src == QuestionSourceType.QA and is_rejected:
            continue
        intent, role = _infer_intent_and_role(text)
        if verdict:
            if verdict.get("intent") in valid_intents:
                intent = QuestionIntent(verdict["intent"])
            if verdict.get("buyer_role") in valid_roles:
                role = BuyerRole(verdict["buyer_role"])
        # 尚未经过 AI 真实回答实测前，不拍脑袋预判“空白易抢/同行霸榜”，一律诚实标记待实测
        if is_rejected:
            quad = QuestionQuadrant.DROP
            grade_label = "⚪ 无效科普淘汰词"
        else:
            quad = QuestionQuadrant.UNCLASSIFIED
            grade_label = "🟡 待 AI 实测分层"

        style = classify_question_style(text)
        five_el = detect_five_elements(text)
        graded.append(
            {
                "text": text,
                "source_type": src.value,
                "source_evidence": evidence,
                "intent": intent.value,
                "buyer_role": role.value,
                "quadrant": quad.value,
                "grade_label": grade_label,
                "question_style": style,
                "question_style_label": QUESTION_STYLE_LABELS[style],
                "five_elements": five_el,
                "five_element_count": len(five_el),
                "commercial_score": float(funnel.get("intent_score") or 0.5),
                "is_rejected": is_rejected,
            }
        )

    graded.sort(
        key=lambda x: (
            x["is_rejected"],
            -int(x["five_element_count"]),
            -float(x["commercial_score"]),
        )
    )
    return graded[:max_keywords]

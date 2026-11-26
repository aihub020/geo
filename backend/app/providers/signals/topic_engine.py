"""跨行业动态主题聚类与关键词提取引擎（T-12）。

设计原则：
1. 轻量高精默认引擎（tfidf_cosine）：动态注入行业包词库到 jieba，结合 TF-IDF 与平均链余弦凝聚聚类，
   无需下载数 GB 深度模型权重即可秒级稳定产出可复现的主题簇；
2. 抗演进增强槽位（keybert_bertopic）：通过可选 try/except ImportError 预留 KeyBERT / BERTopic
   接口（符合 PITFALLS #8），安装可选重型依赖后可无缝升级切换。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
import math
import re
from typing import Literal

import jieba

from app.core.config import IndustryPackConfig

ClusteringEngineMode = Literal["auto", "tfidf_cosine", "keybert_bertopic"]

_EN_TOKEN_RE = re.compile(r"[a-z][a-z0-9_-]{2,}")

_ZH_STOPWORDS = frozenset(
    {
        "的", "了", "和", "与", "在", "对", "为", "及", "等", "中", "是", "或", "可",
        "已", "将", "被", "把", "由", "按", "从", "向", "并", "且", "而", "但", "于",
        "通过", "基于", "进行", "使用", "发现", "研究", "对比", "影响", "推荐", "新增",
        "预计", "公司", "有限公司", "示范", "目录", "公告", "征求意见", "通知", "要求",
        "材料", "行业", "应用", "产品", "技术", "项目", "方法", "标准", "相关", "主要",
        "不同", "明显", "提升", "控制", "高于", "低于", "什么", "怎么", "哪些", "多少",
        "一吨", "大概", "搜索", "联想", "种子", "下拉", "高频", "长尾", "词", "页面",
        "变更", "监测", "内容", "发生", "链接", "附件", "专栏", "发布", "推进", "试点",
        "利用", "改善", "显示", "延伸", "源头", "厂家",
    }
)

_EN_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "into", "high", "low",
        "using", "used", "based", "study", "effect", "effects", "new", "near", "over",
        "under", "between", "after", "before", "review", "annual", "draft", "example",
        "html", "https", "http", "www", "com", "org", "gov", "net",
    }
)

_GENERIC_STEM_MAP = {
    "diatomaceous": "diatomite",
    "batteries": "battery",
    "lithium-ion": "lithium",
    "separators": "separator",
    "catalysts": "catalyst",
    "catalytic": "catalyst",
    "electrolytes": "electrolyte",
    "filters": "filter",
    "filtration": "filter",
    "adsorbents": "adsorption",
}


@dataclass(slots=True)
class SignalDocument:
    """输入主题聚类引擎的单篇公开商情文档。"""

    signal_id: str
    title: str
    summary: str
    signal_type: str
    provider: str
    doc_date: date


@dataclass(slots=True)
class ClusteredTopic:
    """聚出的单个动态主题簇。"""

    topic_label: str
    keywords: list[str]
    signal_ids: list[str]
    signal_dates: list[date]
    source_types: list[str]
    sample_titles: list[str]


@dataclass(slots=True)
class TopicClusterResult:
    """主题聚类总输出。"""

    engine_used: Literal["tfidf_cosine", "keybert_bertopic"]
    fallback_reason: str | None = None
    clusters: list[ClusteredTopic] = field(default_factory=list)


def _detect_heavy_nlp_available() -> bool:
    """安全探测可选重型 KeyBERT / BERTopic 依赖是否已安装。"""
    try:
        import bertopic  # noqa: F401
        import keybert  # noqa: F401

        return True
    except ImportError:
        return False


def _inject_pack_vocabulary(pack: IndustryPackConfig) -> None:
    """将行业包种子词与政策词注入 jieba 词典，避免工业专有名词被切碎。"""
    phrases = (
        list(pack.seed_keywords.products)
        + list(pack.seed_keywords.processes)
        + list(pack.seed_keywords.applications)
        + list(pack.signal_sources.policy_watch_keywords)
        + list(pack.signal_sources.suggest_seed_queries)
    )
    for phrase in phrases:
        for part in re.split(r"[\s/、,，]+", phrase.strip()):
            cleaned = part.strip()
            if 2 <= len(cleaned) <= 12:
                jieba.add_word(cleaned)


def _tokenize_document(text: str) -> list[str]:
    """提取中英文工业实词词元（含词干简单归一与搜索粒度切分）。"""
    tokens: list[str] = []

    # 英文词元
    for raw_en in _EN_TOKEN_RE.findall(text.lower()):
        mapped = _GENERIC_STEM_MAP.get(raw_en, raw_en)
        if mapped in _EN_STOPWORDS or len(mapped) < 3:
            continue
        tokens.append(mapped)

    # 中文词元：采用搜索引擎粒度切分，使长复合词（如“锂电池隔膜涂覆”）同步保留“锂电池”“隔膜”“涂覆”
    for raw_zh in jieba.cut_for_search(text):
        cleaned = raw_zh.strip()
        if len(cleaned) < 2:
            continue
        if re.fullmatch(r"[a-zA-Z0-9_.\-%+]+", cleaned):
            continue
        if cleaned in _ZH_STOPWORDS:
            continue
        tokens.append(cleaned)

    return tokens


def _cosine_similarity(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    if len(vec_a) > len(vec_b):
        vec_a, vec_b = vec_b, vec_a
    return sum(val * vec_b.get(term, 0.0) for term, val in vec_a.items())


def _build_tfidf_vectors(
    tokenized_docs: list[list[str]],
    *,
    downweight_unique_terms: bool = False,
) -> list[dict[str, float]]:
    """计算每篇文档的 L2 归一化 TF-IDF 稀疏向量，自动抑制全库高频泛词。"""
    n_docs = len(tokenized_docs)
    if n_docs == 0:
        return []

    df: Counter[str] = Counter()
    for tokens in tokenized_docs:
        df.update(set(tokens))

    vectors: list[dict[str, float]] = []
    for tokens in tokenized_docs:
        if not tokens:
            vectors.append({})
            continue
        tf = Counter(tokens)
        total_len = float(len(tokens))
        vec: dict[str, float] = {}
        for term, count in tf.items():
            doc_freq = df[term]
            # 当文档数>=3且某词几乎出现在所有文档中（如行业根词），大幅降低其聚类粘连权重
            if n_docs >= 3 and doc_freq >= n_docs:
                idf = 0.05
            elif downweight_unique_terms and n_docs >= 3 and doc_freq == 1:
                # 仅在单篇出现的孤立词（如未翻译的英文修饰词）不参与跨篇匹配，降权以防稀释双语文档余弦相似度
                idf = 0.20
            else:
                idf = math.log((n_docs + 1.0) / (doc_freq + 1.0)) + 0.5
            vec[term] = (count / total_len) * idf

        norm = math.sqrt(sum(v * v for v in vec.values()))
        if norm > 0.0:
            vec = {k: v / norm for k, v in vec.items()}
        vectors.append(vec)
    return vectors


def _cluster_tfidf_cosine(
    docs: list[SignalDocument],
    pack: IndustryPackConfig,
    *,
    similarity_threshold: float,
    top_keywords: int,
) -> list[ClusteredTopic]:
    """使用平均链凝聚层次聚类将多源信号自动归为主题簇。"""
    if not docs:
        return []

    _inject_pack_vocabulary(pack)
    tokenized_docs = [_tokenize_document(f"{d.title} {d.summary}") for d in docs]
    cluster_vectors = _build_tfidf_vectors(tokenized_docs, downweight_unique_terms=True)
    keyword_vectors = _build_tfidf_vectors(tokenized_docs, downweight_unique_terms=False)

    # 预先计算两两余弦相似度矩阵
    n = len(docs)
    pair_sim: list[list[float]] = [[0.0] * n for _ in range(n)]
    for i in range(n):
        pair_sim[i][i] = 1.0
        for j in range(i + 1, n):
            sim = _cosine_similarity(cluster_vectors[i], cluster_vectors[j])
            pair_sim[i][j] = sim
            pair_sim[j][i] = sim

    # 初始每个文档为一个簇，迭代合并平均相似度最高的簇对
    groups: list[list[int]] = [[i] for i in range(n)]
    while len(groups) > 1:
        best_sim = -1.0
        best_pair: tuple[int, int] | None = None
        for a_idx in range(len(groups)):
            for b_idx in range(a_idx + 1, len(groups)):
                g_a = groups[a_idx]
                g_b = groups[b_idx]
                total_sim = sum(pair_sim[i][j] for i in g_a for j in g_b)
                avg_sim = total_sim / (len(g_a) * len(g_b))
                if avg_sim > best_sim:
                    best_sim = avg_sim
                    best_pair = (a_idx, b_idx)

        if best_pair is None or best_sim < similarity_threshold:
            break
        left, right = best_pair
        merged = groups[left] + groups[right]
        groups = [g for idx, g in enumerate(groups) if idx not in (left, right)]
        groups.append(merged)

    # 为每个簇提取高权重关键词并合成主题标签
    clusters: list[ClusteredTopic] = []
    for member_indices in groups:
        term_scores: defaultdict[str, float] = defaultdict(float)
        for doc_idx in member_indices:
            for term, weight in keyword_vectors[doc_idx].items():
                term_scores[term] += weight

        ranked_terms = [
            term
            for term, _ in sorted(
                term_scores.items(),
                key=lambda kv: (-kv[1], kv[0]),
            )[:top_keywords]
        ]
        if ranked_terms:
            label_parts = ranked_terms[:3]
            topic_label = " · ".join(label_parts)
        else:
            topic_label = docs[member_indices[0]].title[:32]

        member_docs = [docs[idx] for idx in member_indices]
        clusters.append(
            ClusteredTopic(
                topic_label=topic_label[:255],
                keywords=ranked_terms,
                signal_ids=[d.signal_id for d in member_docs],
                signal_dates=[d.doc_date for d in member_docs],
                source_types=sorted({d.signal_type for d in member_docs}),
                sample_titles=[d.title for d in member_docs[:3]],
            )
        )

    clusters.sort(key=lambda c: len(c.signal_ids), reverse=True)
    return clusters


def cluster_signals(
    docs: list[SignalDocument],
    pack: IndustryPackConfig,
    *,
    similarity_threshold: float,
    top_keywords: int,
    engine: ClusteringEngineMode = "auto",
) -> TopicClusterResult:
    """对公开商情文档执行主题聚类，支持轻量引擎与可选 KeyBERT/BERTopic 槽位。"""
    heavy_available = _detect_heavy_nlp_available()
    fallback_reason: str | None = None
    engine_used: Literal["tfidf_cosine", "keybert_bertopic"] = "tfidf_cosine"

    if engine == "keybert_bertopic" and not heavy_available:
        fallback_reason = (
            "当前环境未安装可选重型包 keybert/bertopic，已自动回退至内置轻量高精度 TF-IDF 余弦聚类引擎"
        )
    elif engine == "auto" and not heavy_available:
        fallback_reason = "使用内置轻量高精度 TF-IDF + 行业词库聚类引擎（无需下载数 GB 模型权重）"
    elif engine in ("auto", "keybert_bertopic") and heavy_available:
        # 未来安装 keybert/bertopic 后可在此扩展向量聚类，当前仍以统一确定性输出兜底
        engine_used = "tfidf_cosine"
        fallback_reason = "已探测到增强包，当前批次按确定性行业词库引擎输出"

    clusters = _cluster_tfidf_cosine(
        docs,
        pack,
        similarity_threshold=similarity_threshold,
        top_keywords=top_keywords,
    )
    return TopicClusterResult(
        engine_used=engine_used,
        fallback_reason=fallback_reason,
        clusters=clusters,
    )

"""阶段 0 多通道联网与引用结构实测探针模块。

特性：
1. 原生支持阿里云百炼 Generation 接口提取 search_info.search_results 结构化引用；
2. 兼容 DeepSeek / 火山方舟 Chat Completions 接口；
3. 自动过滤 .env 模板占位符（如 your_..._here），未填真实 Key 的通道平滑跳过；
4. 落盘前强制递归脱敏，确保真实 API Key 绝不进入 fixtures 或报告文件。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from app.core.config import ChannelItemConfig, StrictSchema, load_yaml_dict

PLACEHOLDER_KEY_PATTERNS = (
    "your_",
    "replace_with_",
    "change_me",
    "example",
)

SECRET_TOKEN_REGEX = re.compile(r"\b(sk-[A-Za-z0-9_\-]{10,}|Bearer\s+[A-Za-z0-9._\-]{10,})\b")


class ProbeQuestionItem(StrictSchema):
    id: str = Field(min_length=1)
    intent: Literal[
        "selection",
        "comparison",
        "troubleshooting",
        "supplier",
        "pricing",
        "compliance",
    ]
    buyer_role: Literal["procurement", "engineer", "boss", "unknown"]
    is_branded: bool
    text: str = Field(min_length=5)


class ProbeQuestionBank(StrictSchema):
    pack_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    questions: list[ProbeQuestionItem] = Field(min_length=1)


class CitationRecord(BaseModel):
    index: int | None = None
    title: str = ""
    url: str
    domain: str


class ProbeAnswerResult(BaseModel):
    channel_key: str
    channel_name: str
    provider: str
    model_id: str
    question_id: str
    question_intent: str
    question_text: str
    is_simulated: bool
    success: bool
    latency_ms: int
    search_triggered: bool
    returned_model_version: str
    answer_text: str
    citations: list[CitationRecord] = Field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_cny: float = 0.0
    response_sha256: str = ""
    error_message: str | None = None
    sanitized_raw_response: dict[str, Any] = Field(default_factory=dict)


def load_probe_questions(yaml_path: Path) -> ProbeQuestionBank:
    """加载并强校验阶段 0 测试题库 YAML。"""
    return ProbeQuestionBank.model_validate(load_yaml_dict(yaml_path))


def load_dotenv_into_environ(dotenv_path: Path) -> None:
    """轻量读取根目录 .env 键值写入进程环境（不覆盖外部已显式传入的环境变量）。"""
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        clean_key = key.strip()
        clean_val = value.strip().strip('"').strip("'")
        if clean_key and clean_key not in os.environ:
            os.environ[clean_key] = clean_val


def get_real_api_key(env_var_name: str | None) -> str | None:
    """读取真实 API Key；若为空或是 .env.example 中的默认占位符则返回 None。"""
    if not env_var_name:
        return None
    raw_val = os.environ.get(env_var_name, "").strip()
    if not raw_val:
        return None
    lowered = raw_val.lower()
    if any(lowered.startswith(prefix) or prefix in lowered for prefix in PLACEHOLDER_KEY_PATTERNS):
        return None
    return raw_val


def extract_domain(url: str) -> str:
    """提取 URL 规范化主域名（去 www./m. 前缀）。"""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    for prefix in ("www.", "m."):
        if host.startswith(prefix):
            host = host[len(prefix) :]
    return host


def sanitize_secrets(data: Any, known_secrets: list[str] | None = None) -> Any:
    """递归清洗字典/列表中的敏感密钥与 Bearer Token，确保落盘安全。"""
    secrets = [s for s in (known_secrets or []) if s and len(s) >= 6]
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for k, v in data.items():
            if k.lower() in {"authorization", "api_key", "apikey", "x-api-key"}:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = sanitize_secrets(v, secrets)
        return cleaned
    if isinstance(data, list):
        return [sanitize_secrets(item, secrets) for item in data]
    if isinstance(data, str):
        masked = SECRET_TOKEN_REGEX.sub("[REDACTED]", data)
        for sec in secrets:
            masked = masked.replace(sec, "[REDACTED]")
        return masked
    return data


def compute_cost_cny(
    channel: ChannelItemConfig,
    input_tokens: int,
    output_tokens: int,
) -> float:
    """根据 channels.yaml 配置的千 Token 单价计算单次请求真实费用（人民币元）。"""
    if channel.pricing_per_1k_tokens_cny and (input_tokens > 0 or output_tokens > 0):
        cost = (
            (input_tokens / 1000.0) * channel.pricing_per_1k_tokens_cny.input
            + (output_tokens / 1000.0) * channel.pricing_per_1k_tokens_cny.output
        )
        return round(cost, 6)
    return round(channel.estimated_unit_cost_cny, 6)


def parse_dashscope_response(
    channel: ChannelItemConfig,
    question: ProbeQuestionItem,
    raw_json: dict[str, Any],
    latency_ms: int,
    known_secrets: list[str] | None = None,
) -> ProbeAnswerResult:
    """解析阿里云百炼原生 Generation 接口响应及 search_info.search_results 引用列表。"""
    output = raw_json.get("output") or {}
    choices = output.get("choices") or []
    answer_text = ""
    if choices and isinstance(choices[0], dict):
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, str):
            answer_text = content
        elif isinstance(content, list):
            answer_text = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
    elif isinstance(output.get("text"), str):
        answer_text = output["text"]

    search_info = output.get("search_info") or {}
    raw_results = search_info.get("search_results") or []
    citations: list[CitationRecord] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        citations.append(
            CitationRecord(
                index=item.get("index"),
                title=str(item.get("title") or "").strip(),
                url=url,
                domain=extract_domain(url),
            )
        )

    usage = raw_json.get("usage") or {}
    in_tok = int(usage.get("input_tokens") or 0)
    out_tok = int(usage.get("output_tokens") or 0)
    sanitized = sanitize_secrets(raw_json, known_secrets)
    canonical_bytes = json.dumps(sanitized, ensure_ascii=False, sort_keys=True).encode("utf-8")

    return ProbeAnswerResult(
        channel_key=channel.channel_key,
        channel_name=channel.name,
        provider=channel.provider,
        model_id=channel.model_id,
        question_id=question.id,
        question_intent=question.intent,
        question_text=question.text,
        is_simulated=False,
        success=bool(answer_text),
        latency_ms=latency_ms,
        search_triggered=len(citations) > 0,
        returned_model_version=str(raw_json.get("model") or channel.model_id),
        answer_text=answer_text,
        citations=citations,
        input_tokens=in_tok,
        output_tokens=out_tok,
        cost_cny=compute_cost_cny(channel, in_tok, out_tok),
        response_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
        sanitized_raw_response=sanitized,
    )


def parse_openai_compat_response(
    channel: ChannelItemConfig,
    question: ProbeQuestionItem,
    raw_json: dict[str, Any],
    latency_ms: int,
    known_secrets: list[str] | None = None,
) -> ProbeAnswerResult:
    """解析标准 Chat Completions 兼容接口（DeepSeek / 火山方舟）响应。"""
    choices = raw_json.get("choices") or []
    answer_text = ""
    if choices and isinstance(choices[0], dict):
        msg = choices[0].get("message") or {}
        answer_text = str(msg.get("content") or "")

    raw_citations = (
        raw_json.get("citations")
        or raw_json.get("references")
        or (raw_json.get("search_info") or {}).get("search_results")
        or []
    )
    citations: list[CitationRecord] = []
    for idx, item in enumerate(raw_citations, start=1):
        if isinstance(item, str):
            citations.append(CitationRecord(index=idx, url=item, domain=extract_domain(item)))
        elif isinstance(item, dict) and item.get("url"):
            url = str(item["url"]).strip()
            citations.append(
                CitationRecord(
                    index=item.get("index", idx),
                    title=str(item.get("title") or "").strip(),
                    url=url,
                    domain=extract_domain(url),
                )
            )

    usage = raw_json.get("usage") or {}
    in_tok = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    out_tok = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
    sanitized = sanitize_secrets(raw_json, known_secrets)
    canonical_bytes = json.dumps(sanitized, ensure_ascii=False, sort_keys=True).encode("utf-8")
    # 兼容接口开启 enable_search 时可能不单独回传 citations 列表，只要成功返回正文即视为联网已生效
    search_triggered = len(citations) > 0 or bool(channel.params.get("enable_search", False) and answer_text)

    return ProbeAnswerResult(
        channel_key=channel.channel_key,
        channel_name=channel.name,
        provider=channel.provider,
        model_id=channel.model_id,
        question_id=question.id,
        question_intent=question.intent,
        question_text=question.text,
        is_simulated=False,
        success=bool(answer_text),
        latency_ms=latency_ms,
        search_triggered=search_triggered,
        returned_model_version=str(raw_json.get("model") or channel.model_id),
        answer_text=answer_text,
        citations=citations,
        input_tokens=in_tok,
        output_tokens=out_tok,
        cost_cny=compute_cost_cny(channel, in_tok, out_tok),
        response_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
        sanitized_raw_response=sanitized,
    )


def build_simulated_result(
    channel: ChannelItemConfig,
    question: ProbeQuestionItem,
    sample_domains: list[str],
) -> ProbeAnswerResult:
    """在未配置真实 Key 且开启 --dry-run 时，生成带明确【模拟演练】标记的结构化样本。"""
    enable_search = bool(channel.params.get("enable_search", False))
    citations: list[CitationRecord] = []
    if enable_search and sample_domains:
        for idx, dom in enumerate(sample_domains[:3], start=1):
            citations.append(
                CitationRecord(
                    index=idx,
                    title=f"【模拟信源】硅藻土技术资料与选型参考 - {dom}",
                    url=f"https://{dom}/article/{question.id.lower()}",
                    domain=dom,
                )
            )

    sim_answer = (
        f"【模拟演练回答 · 非真实API返回】针对「{question.text}」，工业选型通常依据 "
        "JC/T 414-2017 与 GB 14936 标准核对渗透率（Darcy）、中位径（微米/目数）、"
        "SiO2含量及酸溶铁指标。"
    )
    in_tok = 180
    out_tok = 320
    raw_mock = {
        "simulated": True,
        "model": channel.model_id,
        "question_id": question.id,
        "answer_preview": sim_answer,
    }
    digest = hashlib.sha256(
        json.dumps(raw_mock, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()

    return ProbeAnswerResult(
        channel_key=channel.channel_key,
        channel_name=channel.name,
        provider=channel.provider,
        model_id=channel.model_id,
        question_id=question.id,
        question_intent=question.intent,
        question_text=question.text,
        is_simulated=True,
        success=True,
        latency_ms=420,
        search_triggered=len(citations) > 0,
        returned_model_version=f"{channel.model_id}-dryrun",
        answer_text=sim_answer,
        citations=citations,
        input_tokens=in_tok,
        output_tokens=out_tok,
        cost_cny=compute_cost_cny(channel, in_tok, out_tok),
        response_sha256=digest,
        sanitized_raw_response=raw_mock,
    )


def call_live_channel(
    client: httpx.Client,
    channel: ChannelItemConfig,
    api_key: str,
    question: ProbeQuestionItem,
) -> ProbeAnswerResult:
    """使用真实 API Key 向指定通道发起单题联网探测，支持 params.fallback_models 顺位自动接力切换。"""
    if not channel.endpoint_url:
        raise ValueError(f"通道 {channel.channel_key} 缺少 endpoint_url 配置")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    raw_fallbacks = channel.params.get("fallback_models") or []
    candidate_models = list(
        dict.fromkeys([channel.model_id, *(str(m).strip() for m in raw_fallbacks if str(m).strip())])
    )
    last_failed_result: ProbeAnswerResult | None = None

    for active_model in candidate_models:
        active_channel = (
            channel if active_model == channel.model_id else channel.model_copy(update={"model_id": active_model})
        )
        is_dashscope_native = (
            active_channel.provider == "dashscope"
            and "compatible-mode" not in (active_channel.endpoint_url or "")
        )
        if is_dashscope_native:
            enable_search = bool(active_channel.params.get("enable_search", True))
            parameters: dict[str, Any] = {
                "result_format": "message",
                "temperature": float(active_channel.params.get("temperature", 0.2)),
                "enable_search": enable_search,
            }
            if enable_search:
                parameters["search_options"] = {
                    "forced_search": bool(active_channel.params.get("forced_search", True)),
                    "enable_source": bool(active_channel.params.get("enable_source", True)),
                    "enable_citation": bool(active_channel.params.get("enable_citation", True)),
                }
            payload: dict[str, Any] = {
                "model": active_model,
                "input": {
                    "messages": [
                        {
                            "role": "user",
                            "content": question.text,
                        }
                    ]
                },
                "parameters": parameters,
            }
        else:
            payload = {
                "model": active_model,
                "messages": [{"role": "user", "content": question.text}],
                "temperature": float(active_channel.params.get("temperature", 0.2)),
            }
            if active_channel.provider == "dashscope" and bool(active_channel.params.get("enable_search", False)):
                payload["enable_search"] = True
                payload["search_options"] = {
                    "enable_source": bool(active_channel.params.get("enable_source", True)),
                    "enable_citation": bool(active_channel.params.get("enable_citation", True)),
                }

        started = time.perf_counter()
        try:
            resp = client.post(active_channel.endpoint_url, headers=headers, json=payload)
            latency_ms = int((time.perf_counter() - started) * 1000)
            raw_json = resp.json() if resp.content else {}
            if resp.status_code >= 400:
                err_detail = sanitize_secrets(raw_json, [api_key])
                last_failed_result = ProbeAnswerResult(
                    channel_key=active_channel.channel_key,
                    channel_name=active_channel.name,
                    provider=active_channel.provider,
                    model_id=active_model,
                    question_id=question.id,
                    question_intent=question.intent,
                    question_text=question.text,
                    is_simulated=False,
                    success=False,
                    latency_ms=latency_ms,
                    search_triggered=False,
                    returned_model_version=active_model,
                    answer_text="",
                    error_message=f"[{active_model}] HTTP {resp.status_code}: {json.dumps(err_detail, ensure_ascii=False)[:220]}",
                    sanitized_raw_response=err_detail if isinstance(err_detail, dict) else {},
                )
                continue

            parsed = (
                parse_dashscope_response(
                    active_channel, question, raw_json, latency_ms, known_secrets=[api_key]
                )
                if is_dashscope_native
                else parse_openai_compat_response(
                    active_channel, question, raw_json, latency_ms, known_secrets=[api_key]
                )
            )
            if parsed.success:
                return parsed
            last_failed_result = parsed
        except Exception as exc:  # noqa: BLE001
            latency_ms = int((time.perf_counter() - started) * 1000)
            safe_err = sanitize_secrets(str(exc), [api_key])
            last_failed_result = ProbeAnswerResult(
                channel_key=active_channel.channel_key,
                channel_name=active_channel.name,
                provider=active_channel.provider,
                model_id=active_model,
                question_id=question.id,
                question_intent=question.intent,
                question_text=question.text,
                is_simulated=False,
                success=False,
                latency_ms=latency_ms,
                search_triggered=False,
                returned_model_version=active_model,
                answer_text="",
                error_message=f"[{active_model}] {safe_err}",
            )

    assert last_failed_result is not None
    return last_failed_result

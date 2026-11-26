"""AI 采集通道工厂（默认离线 MockAIProvider + 二次确认后可用的 LiveHTTPProvider）。

严格遵守 AGENTS.md 与 PITFALLS.md：
- MockAIProvider 优先读取阶段 0 录制的 fixtures，100% 离线零计费；
- LiveHTTPProvider 复用 probe_client（百炼走原生 Generation 接口拿 search_results）；
- 未配置真实 API Key 时直接报错阻断，绝不携带占位符发起外网请求。
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from typing import Any, Literal

import httpx

from app.core.config import ChannelItemConfig, REPO_ROOT, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.providers.ai.base import AICitation, AIProviderResponse, BaseAIProvider
from app.providers.ai.probe_client import (
    ProbeQuestionItem,
    call_live_channel,
    compute_cost_cny,
    extract_domain,
    get_real_api_key,
    load_dotenv_into_environ,
)

_ALLOWED_INTENTS = frozenset(
    {"selection", "comparison", "troubleshooting", "supplier", "pricing", "compliance"}
)


@lru_cache(maxsize=1)
def _load_stage0_records() -> list[dict[str, Any]]:
    fixture_path = REPO_ROOT / "backend" / "tests" / "fixtures" / "stage0_ai_responses.json"
    if not fixture_path.exists():
        return []
    try:
        data = json.loads(fixture_path.read_text(encoding="utf-8"))
        records = data.get("records")
        return records if isinstance(records, list) else []
    except Exception:  # noqa: BLE001
        return []


class MockAIProvider(BaseAIProvider):
    """基于阶段 0 脱敏录制样本的零费用离线仿真通道（支持模拟故障）。"""

    def __init__(
        self,
        channel_cfg: ChannelItemConfig,
        *,
        simulate_outage: bool = False,
        force_cost_cny: float | None = None,
    ) -> None:
        super().__init__(channel_cfg)
        self.simulate_outage = simulate_outage
        self.force_cost_cny = force_cost_cny

    def _find_fixture_record(self, question_intent: str) -> dict[str, Any] | None:
        records = _load_stage0_records()
        # 优先同通道同意图，其次任意通道同意图，再其次任意成功样本
        for rec in records:
            if (
                rec.get("success")
                and rec.get("channel_key") == self.channel_cfg.channel_key
                and rec.get("question_intent") == question_intent
            ):
                return rec
        for rec in records:
            if rec.get("success") and rec.get("question_intent") == question_intent:
                return rec
        for rec in records:
            if rec.get("success"):
                return rec
        return None

    def ask(
        self,
        question_text: str,
        question_id: str,
        question_intent: str,
        repeat_index: int,
    ) -> AIProviderResponse:
        request_payload = {
            "mode": "mock",
            "channel_key": self.channel_cfg.channel_key,
            "model_id": self.channel_cfg.model_id,
            "question_id": question_id,
            "repeat_index": repeat_index,
            "question_text": question_text,
            "params": self.channel_cfg.params,
        }

        if self.simulate_outage:
            raw_err = {
                "simulated_outage": True,
                "error": "Mock simulated upstream gateway timeout / search disabled",
                "repeat_index": repeat_index,
            }
            digest = hashlib.sha256(
                json.dumps(raw_err, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()
            return AIProviderResponse(
                success=False,
                answer_text="",
                citations=[],
                search_triggered=False,
                returned_model_version=f"{self.channel_cfg.model_id}-mock-outage",
                cost_cny=0.0,
                latency_ms=120,
                request_payload=request_payload,
                raw_response_json=raw_err,
                response_sha256=digest,
                error_message="模拟通道故障：上游超时",
            )

        fixture = self._find_fixture_record(question_intent)
        enable_search = bool(self.channel_cfg.params.get("enable_search", False))
        citations: list[AICitation] = []

        if fixture and enable_search:
            for item in (fixture.get("citations") or [])[:4]:
                url = str(item.get("url") or "").strip()
                if url:
                    citations.append(
                        AICitation(
                            index=item.get("index"),
                            title=str(item.get("title") or "").strip(),
                            url=url,
                            domain=str(item.get("domain") or extract_domain(url)),
                        )
                    )
        elif enable_search:
            citations = [
                AICitation(
                    index=1,
                    title="中国粉体网 · 硅藻土助滤剂选型与行业标准",
                    url=f"https://www.cnpowder.com.cn/news/mock-{question_id[:8]}.html",
                    domain="cnpowder.com.cn",
                ),
                AICitation(
                    index=2,
                    title="搜狐行业观察 · 工业过滤硅藻土厂家与技术解析",
                    url=f"https://www.sohu.com/a/mock-{question_id[:8]}",
                    domain="sohu.com",
                ),
            ]

        if fixture and fixture.get("answer_text"):
            base_text = str(fixture["answer_text"])
            answer_text = (
                f"【离线模拟演练 · 样本#{repeat_index}】针对「{question_text}」，参考行业实测语料：\n"
                + base_text[:380]
            )
        else:
            answer_text = (
                f"【离线模拟演练 · 样本#{repeat_index}】针对「{question_text}」，"
                "建议优先核对 JC/T 414-2017 与 GB 14936 标准中的渗透率（Darcy）、"
                "325目/45微米粒度分布及酸溶铁指标，并优先考察具备食品级资质的源头工厂（如森大硅藻土、长白山助滤剂等）。"
            )

        in_tok = 420
        out_tok = 260
        cost = (
            float(self.force_cost_cny)
            if self.force_cost_cny is not None
            else compute_cost_cny(self.channel_cfg, in_tok, out_tok)
        )
        raw_mock = {
            "simulated": True,
            "channel_key": self.channel_cfg.channel_key,
            "model": self.channel_cfg.model_id,
            "repeat_index": repeat_index,
            "answer_preview": answer_text[:160],
            "citations_count": len(citations),
        }
        digest = hashlib.sha256(
            json.dumps(raw_mock, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

        return AIProviderResponse(
            success=True,
            answer_text=answer_text,
            citations=citations,
            search_triggered=len(citations) > 0 if enable_search else False,
            returned_model_version=f"{self.channel_cfg.model_id}-mock",
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_cny=cost,
            latency_ms=180,
            request_payload=request_payload,
            raw_response_json=raw_mock,
            response_sha256=digest,
        )


class LiveHTTPProvider(BaseAIProvider):
    """真实在线 API 采集通道（复用阶段 0 已实测的 probe_client）。"""

    def __init__(self, channel_cfg: ChannelItemConfig, timeout_s: float = 45.0) -> None:
        super().__init__(channel_cfg)
        load_dotenv_into_environ(REPO_ROOT / ".env")
        api_key = get_real_api_key(channel_cfg.api_key_env)
        if not api_key:
            raise AppError(
                code=ErrorCode.CONFIG_ERROR,
                message=f"通道「{channel_cfg.name}」未在 .env 配置真实密钥 {channel_cfg.api_key_env}，已阻断发起真实请求",
                http_status=400,
            )
        self._api_key = api_key
        self._timeout_s = timeout_s

    def ask(
        self,
        question_text: str,
        question_id: str,
        question_intent: str,
        repeat_index: int,
    ) -> AIProviderResponse:
        safe_intent = question_intent if question_intent in _ALLOWED_INTENTS else "selection"
        probe_q = ProbeQuestionItem(
            id=question_id,
            intent=safe_intent,  # type: ignore[arg-type]
            buyer_role="unknown",
            is_branded=False,
            text=question_text,
        )
        with httpx.Client(timeout=self._timeout_s) as client:
            res = call_live_channel(client, self.channel_cfg, self._api_key, probe_q)

        return AIProviderResponse(
            success=res.success,
            answer_text=res.answer_text,
            citations=[
                AICitation(index=c.index, title=c.title, url=c.url, domain=c.domain)
                for c in res.citations
            ],
            search_triggered=res.search_triggered,
            returned_model_version=res.returned_model_version,
            input_tokens=res.input_tokens,
            output_tokens=res.output_tokens,
            cost_cny=res.cost_cny,
            latency_ms=res.latency_ms,
            request_payload={
                "mode": "live",
                "channel_key": self.channel_cfg.channel_key,
                "model_id": self.channel_cfg.model_id,
                "question_id": question_id,
                "repeat_index": repeat_index,
                "params": self.channel_cfg.params,
            },
            raw_response_json=res.sanitized_raw_response,
            response_sha256=res.response_sha256,
            error_message=res.error_message,
        )


def get_provider(
    channel_cfg: ChannelItemConfig,
    execution_mode: Literal["mock", "live"] = "mock",
    *,
    simulate_outage: bool = False,
) -> BaseAIProvider:
    """按运行模式构造通道插件实例。"""
    if execution_mode == "live":
        return LiveHTTPProvider(
            channel_cfg,
            timeout_s=float(get_config_bundle().settings.crawl.timeout_s) * 3.0,
        )
    return MockAIProvider(channel_cfg, simulate_outage=simulate_outage)

"""系统后台全局配置原子读写服务（Pydantic 强校验 + 临时文件原子替换 + 缓存热刷新）。"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app.core.config import (
    AuditRulesConfig,
    ChannelsConfig,
    IndustryPackConfig,
    OpportunityWeightsConfig,
    QuadrantIntentKeywordsConfig,
    QuadrantThresholdsConfig,
    SettingsConfig,
    get_config_bundle,
    load_yaml_dict,
    resolve_project_path,
)
from app.core.errors import AppError, ErrorCode

_PACK_ID_RE = re.compile(r"^[a-z0-9_]{2,48}$")


class PlatformPreferenceUpdate(BaseModel):
    key: str = Field(min_length=1)
    name: str = Field(min_length=1)
    vendor: str = ""
    recipe_version: str = "v4.1.0"
    output_format: str = "html_spec_table"
    crawler_strategy: str = ""
    citation_preference: dict[str, Any] = Field(default_factory=dict)
    content_archetype: dict[str, Any] = Field(default_factory=dict)
    admin_manual: dict[str, Any] = Field(default_factory=dict)
    default_prompt: str = ""


class StanceKeywordsUpdate(BaseModel):
    recommend_keywords: list[str] = Field(min_length=1)
    negative_keywords: list[str] = Field(min_length=1)
    intro_recommend_markers: list[str] = Field(default_factory=list)


class AiRulesUpdatePayload(BaseModel):
    platforms: list[PlatformPreferenceUpdate] | None = None
    opportunity_weights: OpportunityWeightsConfig | None = None
    position_decay: float | None = Field(default=None, gt=0.0, le=1.0)
    quadrant_thresholds: QuadrantThresholdsConfig | None = None
    intent_keywords: QuadrantIntentKeywordsConfig | None = None
    invalid_keywords: list[str] | None = None
    refusal_keywords: list[str] | None = None
    stance_keywords: StanceKeywordsUpdate | None = None
    audit_rules: AuditRulesConfig | None = None


class ChannelUpdatePayload(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    model_id: str | None = Field(default=None, min_length=1)
    is_active: bool | None = None
    estimated_unit_cost_cny: float | None = Field(default=None, ge=0.0)


def atomic_write_yaml(file_path: Path, data: dict[str, Any]) -> None:
    """将字典序列化为 YAML 后通过同目录临时文件原子替换目标文件，并清空全局配置缓存。"""
    file_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = file_path.with_name(f".{file_path.name}.tmp.{os.getpid()}")
    serialized = yaml.safe_dump(
        data,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )
    try:
        with tmp_path.open("w", encoding="utf-8") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, file_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    get_config_bundle.cache_clear()


def _clean_str_list(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in items:
        val = str(raw).strip()
        if val and val not in seen:
            seen.add(val)
            result.append(val)
    return result


def _load_platform_preferences_dict() -> dict[str, Any]:
    path = resolve_project_path("config/platform_preferences.yaml")
    if not path.exists():
        return {"platforms": []}
    return load_yaml_dict(path)


def _load_stance_prompt_dict() -> dict[str, Any]:
    path = resolve_project_path("backend/app/prompts/entity_and_stance_judge.yaml")
    if not path.exists():
        return {"rules": {"recommend_keywords": [], "negative_keywords": [], "intro_recommend_markers": []}}
    return load_yaml_dict(path)


def get_ai_rules_payload() -> dict[str, Any]:
    """聚合返回 AI 平台偏好、评分权重、四象限阈值、意向词库、正负判定词库与体检扣分规则。"""
    bundle = get_config_bundle()
    prefs = _load_platform_preferences_dict()
    stance_doc = _load_stance_prompt_dict()
    stance_rules = stance_doc.get("rules") or {}

    return {
        "platforms": list(prefs.get("platforms") or []),
        "opportunity_weights": bundle.settings.opportunity.weights.model_dump(),
        "position_decay": bundle.settings.visibility.position_decay,
        "quadrant_thresholds": bundle.settings.quadrant.thresholds.model_dump(),
        "intent_keywords": bundle.settings.quadrant.intent_keywords.model_dump(),
        "invalid_keywords": list(bundle.settings.quadrant.invalid_keywords),
        "refusal_keywords": list(bundle.settings.sampling.refusal_keywords),
        "stance_keywords": {
            "recommend_keywords": list(stance_rules.get("recommend_keywords") or []),
            "negative_keywords": list(stance_rules.get("negative_keywords") or []),
            "intro_recommend_markers": list(stance_rules.get("intro_recommend_markers") or []),
        },
        "audit_rules": bundle.audit_rules.model_dump(),
    }


def update_ai_rules_payload(payload: AiRulesUpdatePayload) -> dict[str, Any]:
    """校验并原子更新 AI 平台规则、评分权重、词库与体检扣分规则。"""
    settings_path = resolve_project_path("config/settings.yaml")
    settings_raw = load_yaml_dict(settings_path)

    # 1. 预校验 settings.yaml 变更
    if payload.opportunity_weights is not None:
        settings_raw.setdefault("opportunity", {})["weights"] = payload.opportunity_weights.model_dump()
    if payload.position_decay is not None:
        settings_raw.setdefault("visibility", {})["position_decay"] = payload.position_decay
    if payload.quadrant_thresholds is not None:
        settings_raw.setdefault("quadrant", {})["thresholds"] = payload.quadrant_thresholds.model_dump()
    if payload.intent_keywords is not None:
        settings_raw.setdefault("quadrant", {})["intent_keywords"] = {
            "gold": _clean_str_list(payload.intent_keywords.gold),
            "silver": _clean_str_list(payload.intent_keywords.silver),
            "waste": _clean_str_list(payload.intent_keywords.waste),
        }
    if payload.invalid_keywords is not None:
        settings_raw.setdefault("quadrant", {})["invalid_keywords"] = _clean_str_list(payload.invalid_keywords)
    if payload.refusal_keywords is not None:
        cleaned_refusal = _clean_str_list(payload.refusal_keywords)
        if not cleaned_refusal:
            raise AppError(ErrorCode.VALIDATION_ERROR, "拒答判定词库不能为空", http_status=400)
        settings_raw.setdefault("sampling", {})["refusal_keywords"] = cleaned_refusal

    SettingsConfig.model_validate(settings_raw)

    # 2. 预校验 audit_rules.yaml
    audit_path = resolve_project_path(settings_raw["paths"]["audit_rules_config"])
    audit_raw: dict[str, Any] | None = None
    if payload.audit_rules is not None:
        audit_raw = payload.audit_rules.model_dump()
        AuditRulesConfig.model_validate(audit_raw)

    # 3. 写回各 YAML 文件
    atomic_write_yaml(settings_path, settings_raw)

    if audit_raw is not None:
        atomic_write_yaml(audit_path, audit_raw)

    if payload.platforms is not None:
        prefs_path = resolve_project_path("config/platform_preferences.yaml")
        prefs_raw = _load_platform_preferences_dict()
        prefs_raw["platforms"] = [p.model_dump() for p in payload.platforms]
        atomic_write_yaml(prefs_path, prefs_raw)

    if payload.stance_keywords is not None:
        stance_path = resolve_project_path("backend/app/prompts/entity_and_stance_judge.yaml")
        stance_raw = _load_stance_prompt_dict()
        stance_raw["rules"] = {
            "recommend_keywords": _clean_str_list(payload.stance_keywords.recommend_keywords),
            "negative_keywords": _clean_str_list(payload.stance_keywords.negative_keywords),
            "intro_recommend_markers": _clean_str_list(payload.stance_keywords.intro_recommend_markers),
        }
        atomic_write_yaml(stance_path, stance_raw)

    return get_ai_rules_payload()


def list_industry_packs_full() -> list[dict[str, Any]]:
    """返回全部已加载行业包的完整可编辑配置。"""
    bundle = get_config_bundle()
    return [pack.model_dump() for pack in bundle.industry_packs.values()]


def create_industry_pack(payload: dict[str, Any]) -> dict[str, Any]:
    """校验并创建新行业知识包 YAML 文件。"""
    pack_id = str(payload.get("pack_id") or "").strip().lower()
    if not _PACK_ID_RE.match(pack_id):
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "行业包标识 pack_id 仅允许小写字母、数字和下划线（2~48位）",
            http_status=400,
        )
    bundle = get_config_bundle()
    packs_dir = resolve_project_path(bundle.settings.paths.industry_packs_dir)
    pack_file = packs_dir / pack_id / "pack.yaml"
    if pack_file.exists():
        raise AppError(ErrorCode.CONFLICT, f"行业包 '{pack_id}' 已存在", http_status=409)

    normalized = {**payload, "pack_id": pack_id}
    validated = IndustryPackConfig.model_validate(normalized)
    atomic_write_yaml(pack_file, validated.model_dump())
    return validated.model_dump()


def update_industry_pack(pack_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """校验并原子更新指定行业知识包配置。"""
    bundle = get_config_bundle()
    packs_dir = resolve_project_path(bundle.settings.paths.industry_packs_dir)
    pack_file = packs_dir / pack_id / "pack.yaml"
    if not pack_file.exists():
        raise AppError(ErrorCode.RESOURCE_NOT_FOUND, f"行业包 '{pack_id}' 不存在", http_status=404)

    normalized = {**payload, "pack_id": pack_id}
    validated = IndustryPackConfig.model_validate(normalized)
    atomic_write_yaml(pack_file, validated.model_dump())
    return validated.model_dump()


def update_channel_config(channel_key: str, payload: ChannelUpdatePayload) -> dict[str, Any]:
    """原子更新 config/channels.yaml 中指定通道的启停、模型与单价配置。"""
    bundle = get_config_bundle()
    channels_path = resolve_project_path(bundle.settings.paths.channels_config)
    channels_raw = load_yaml_dict(channels_path)
    items = list(channels_raw.get("channels") or [])

    target_idx = next((i for i, ch in enumerate(items) if ch.get("channel_key") == channel_key), None)
    if target_idx is None:
        raise AppError(ErrorCode.RESOURCE_NOT_FOUND, f"AI 通道 '{channel_key}' 不存在", http_status=404)

    updated = dict(items[target_idx])
    if payload.name is not None:
        updated["name"] = payload.name.strip()
    if payload.model_id is not None:
        updated["model_id"] = payload.model_id.strip()
    if payload.is_active is not None:
        updated["is_active"] = payload.is_active
    if payload.estimated_unit_cost_cny is not None:
        updated["estimated_unit_cost_cny"] = float(payload.estimated_unit_cost_cny)

    items[target_idx] = updated
    channels_raw["channels"] = items
    ChannelsConfig.model_validate(channels_raw)
    atomic_write_yaml(channels_path, channels_raw)
    return updated


def update_paid_ai_setting(
    allow_paid_ai: bool,
    monthly_budget_default_cny: float | None = None,
) -> dict[str, Any]:
    """持久化全局允许调用付费 AI 总开关与默认月度预算上限。"""
    settings_path = resolve_project_path("config/settings.yaml")
    settings_raw = load_yaml_dict(settings_path)
    budget_sec = dict(settings_raw.get("budget") or {})
    budget_sec["allow_paid_ai"] = bool(allow_paid_ai)
    if monthly_budget_default_cny is not None:
        budget_sec["monthly_default_cny"] = float(monthly_budget_default_cny)
    settings_raw["budget"] = budget_sec
    validated = SettingsConfig.model_validate(settings_raw)
    atomic_write_yaml(settings_path, settings_raw)
    return {
        "allow_paid_ai": validated.budget.allow_paid_ai,
        "monthly_budget_default_cny": validated.budget.monthly_default_cny,
    }

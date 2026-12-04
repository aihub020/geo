"""全局零硬编码配置与行业包强校验加载器（Pydantic v2）。

职责：
1. 加载并校验 .env 环境变量、config/settings.yaml、config/channels.yaml、config/theme_tokens.yaml；
2. 自动扫描并强校验 config/industry_packs/<pack_id>/pack.yaml（支持跨行业知识包热插拔）；
3. 校验 SQLite 业务库与 Huey 队列库物理分离约束、权重和为 1.0 约束及禁止明文 API Key 红线。
"""

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

def _detect_repo_root() -> Path:
    """动态定位项目根目录（兼容宿主机 backend/app 与 Docker 容器 /app/app 两种目录层级）。"""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "config" / "settings.yaml").exists():
            return parent
    for parent in here.parents:
        if (parent / "alembic.ini").exists():
            return parent
    return here.parents[3]


REPO_ROOT = _detect_repo_root()


def resolve_project_path(raw_path: str | Path, base_root: Path = REPO_ROOT) -> Path:
    """将相对路径稳健解析为绝对路径（兼容仓库根目录、backend 目录与 Docker 容器内运行）。"""
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    cwd_path = (Path.cwd() / candidate).resolve()
    if cwd_path.exists():
        return cwd_path
    return (base_root / candidate).resolve()


def load_yaml_dict(file_path: Path) -> dict[str, Any]:
    """安全读取 YAML 文件并确保顶层为字典。"""
    if not file_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {file_path}")
    with file_path.open("r", encoding="utf-8") as fh:
        content = yaml.safe_load(fh)
    if not isinstance(content, dict):
        raise ValueError(f"配置文件顶层必须为键值映射对象: {file_path}")
    return content



from app.core.config_settings_schemas import *  # noqa: F401,F403
from app.core.config_pack_schemas import *  # noqa: F401,F403

# ==============================================================================
# 5. 环境变量与全局配置聚合包
# ==============================================================================


class EnvSettings(BaseSettings):
    """从环境变量或 .env 加载运行期环境参数。"""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    config_dir: str = "./config"
    database_url: str = "sqlite:///./data/geo.db"
    huey_db_path: str = "./data/huey.db"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    rsshub_base_url: str | None = None
    changedetection_base_url: str | None = None
    changedetection_api_key: str | None = None

    @model_validator(mode="after")
    def ensure_sqlite_db_separation(self) -> "EnvSettings":
        """强制校验 SQLite 模式下业务库与 Huey 队列库不能指向同一文件（PITFALLS #3）。"""
        if self.database_url.startswith("sqlite:///"):
            sqlite_path = self.database_url.replace("sqlite:///", "", 1)
            biz_file = Path(sqlite_path).name
            huey_file = Path(self.huey_db_path).name
            if biz_file == huey_file:
                raise ValueError(
                    f"SQLite 业务库 ({biz_file}) 与 Huey 队列库 ({huey_file}) 严禁共用同一文件"
                )
        return self


class AIBotEntry(StrictSchema):
    name: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    ua_substrings: list[str] = Field(min_length=1)


class AIBotUserAgentsConfig(StrictSchema):
    domestic_ai_and_search_bots: list[AIBotEntry] = Field(default_factory=list)
    global_ai_bots: list[AIBotEntry] = Field(default_factory=list)


class AuditThresholdsConfig(StrictSchema):
    first_response_sla_mins: int = Field(ge=1, le=1440)
    min_followup_target: int = Field(ge=1, le=20)
    max_crawl_sample_pages: int = Field(ge=1, le=50)
    min_visible_text_chars: int = Field(ge=10, le=5000)
    min_social_monthly_posts: int = Field(ge=1, le=100)
    min_seo_indexed_pages: int = Field(ge=1, le=1000)


class InquiryMaskingConfig(StrictSchema):
    phone_placeholder: str = Field(min_length=1)
    email_placeholder: str = Field(min_length=1)
    person_placeholder: str = Field(min_length=1)
    company_placeholder: str = Field(min_length=1)
    social_placeholder: str = Field(min_length=1)


class AuditRuleItem(StrictSchema):
    code: str = Field(min_length=1)
    dimension: Literal["website", "seo", "b2b", "wiki", "registry", "social", "process"]
    severity: Literal["critical", "high", "medium", "low"]
    title: str = Field(min_length=1)
    business_impact: str = Field(min_length=1)
    deduction: int = Field(ge=0, le=100)
    recommendation: str = Field(min_length=1)


class WhiteboxWeightsConfig(StrictSchema):
    robots_ai_allow: int = Field(default=25, ge=0, le=100)
    schema_jsonld: int = Field(default=25, ge=0, le=100)
    js_render_loss: int = Field(default=25, ge=0, le=100)
    html_table_params: int = Field(default=25, ge=0, le=100)
    llms_txt_bonus: int = Field(default=5, ge=0, le=20)
    max_sample_product_pages: int = Field(default=4, ge=0, le=20)


class AuditRulesConfig(StrictSchema):
    thresholds: AuditThresholdsConfig
    whitebox_weights: WhiteboxWeightsConfig = Field(default_factory=WhiteboxWeightsConfig)
    masking: InquiryMaskingConfig
    rules: list[AuditRuleItem] = Field(min_length=1)

    @model_validator(mode="after")
    def ensure_unique_rule_codes(self) -> "AuditRulesConfig":
        seen: set[str] = set()
        for rule in self.rules:
            if rule.code in seen:
                raise ValueError(f"audit_rules.yaml 存在重复问题码: {rule.code}")
            seen.add(rule.code)
        return self


class AppConfigBundle(BaseModel):
    """已完成全部校验的系统只读配置总成。"""

    env: EnvSettings
    settings: SettingsConfig
    channels: ChannelsConfig
    theme_tokens: ThemeTokensConfig
    industry_packs: dict[str, IndustryPackConfig]
    banned_words: list[str]
    compliance_rules: ComplianceRulesConfig
    ai_bot_user_agents: AIBotUserAgentsConfig
    audit_rules: AuditRulesConfig


def _load_banned_words(file_path: Path) -> list[str]:
    if not file_path.exists():
        raise FileNotFoundError(f"广告法禁用词文件不存在: {file_path}")
    words: list[str] = []
    for line in file_path.read_text(encoding="utf-8").splitlines():
        cleaned = line.strip()
        if cleaned and not cleaned.startswith("#"):
            words.append(cleaned)
    if not words:
        raise ValueError("广告法禁用词清单不能为空")
    return words


def _load_industry_packs(packs_dir: Path) -> dict[str, IndustryPackConfig]:
    if not packs_dir.exists() or not packs_dir.is_dir():
        raise FileNotFoundError(f"行业包目录不存在: {packs_dir}")
    packs: dict[str, IndustryPackConfig] = {}
    for sub in sorted(packs_dir.iterdir()):
        if not sub.is_dir():
            continue
        pack_file = sub / "pack.yaml"
        if not pack_file.exists():
            continue
        pack = IndustryPackConfig.model_validate(load_yaml_dict(pack_file))
        if pack.pack_id != sub.name:
            raise ValueError(
                f"行业包目录名 '{sub.name}' 与 pack.yaml 中 pack_id '{pack.pack_id}' 不一致"
            )
        packs[pack.pack_id] = pack
    if not packs:
        raise ValueError(f"未在 {packs_dir} 下发现任何有效行业包")
    return packs


def load_config_bundle(
    config_dir_override: str | Path | None = None,
    env_override: EnvSettings | None = None,
) -> AppConfigBundle:
    """加载并强校验全部配置文件，任一配置不合法即抛出异常阻断启动。"""
    env = env_override or EnvSettings()
    config_root = resolve_project_path(config_dir_override or env.config_dir)
    base_root = config_root.parent

    settings = SettingsConfig.model_validate(load_yaml_dict(config_root / "settings.yaml"))

    channels_path = resolve_project_path(settings.paths.channels_config, base_root=base_root)
    channels = ChannelsConfig.model_validate(load_yaml_dict(channels_path))

    theme_path = resolve_project_path(settings.ui.theme_tokens, base_root=base_root)
    theme_tokens = ThemeTokensConfig.model_validate(load_yaml_dict(theme_path))

    packs_dir = resolve_project_path(settings.paths.industry_packs_dir, base_root=base_root)
    industry_packs = _load_industry_packs(packs_dir)

    if settings.app.default_industry_pack not in industry_packs:
        raise ValueError(
            f"默认行业包 '{settings.app.default_industry_pack}' 未在 {packs_dir} 中找到"
        )

    banned_words_path = resolve_project_path(settings.paths.banned_words_file, base_root=base_root)
    banned_words = _load_banned_words(banned_words_path)
    compliance_rules = ComplianceRulesConfig.model_validate(
        load_yaml_dict(resolve_project_path(settings.paths.compliance_rules_config, base_root=base_root))
    )

    # 同时验证 URL 规范化、AI 爬虫 UA 与体检规则配置文件存在且格式合法
    load_yaml_dict(resolve_project_path(settings.paths.url_normalize_config, base_root=base_root))
    ai_bot_user_agents = AIBotUserAgentsConfig.model_validate(
        load_yaml_dict(resolve_project_path(settings.paths.ai_bot_ua_config, base_root=base_root))
    )
    audit_rules = AuditRulesConfig.model_validate(
        load_yaml_dict(resolve_project_path(settings.paths.audit_rules_config, base_root=base_root))
    )

    return AppConfigBundle(
        env=env,
        settings=settings,
        channels=channels,
        theme_tokens=theme_tokens,
        industry_packs=industry_packs,
        banned_words=banned_words,
        compliance_rules=compliance_rules,
        ai_bot_user_agents=ai_bot_user_agents,
        audit_rules=audit_rules,
    )


@lru_cache(maxsize=1)
def get_config_bundle() -> AppConfigBundle:
    """获取进程内缓存的全局配置单例。"""
    return load_config_bundle()

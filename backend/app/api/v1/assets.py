"""交付资产管理与发布前强制合规闸门 REST API 路由（T-14）。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse, AppError, ErrorCode
from app.db import get_db
from app.generators import asset_generator, directory_compiler
from app.generators.compliance_gate import AssetContentFormat
from app.services import asset_service

router = APIRouter(tags=["交付资产与合规闸门"])

AssetTypeLiteral = Literal[
    "audit_report_fast",
    "audit_report_deep",
    "directory_page",
    "article",
    "site_fix_pack",
    "marketing_plan",
    "process_sop",
    "monthly_report",
]


class AssetDraftCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    asset_type: AssetTypeLiteral = "article"
    content: str
    content_format: AssetContentFormat = "markdown"
    fact_card_ids: list[str] = Field(default_factory=list)
    require_interest_disclosure: bool = False
    run_check_immediately: bool = True


class AssetComplianceCheckRequest(BaseModel):
    workspace_id: str | None = None
    updated_content: str | None = None
    fact_card_ids: list[str] | None = None
    content_format: AssetContentFormat | None = None
    require_interest_disclosure: bool | None = None


class AssetStatusTransitionRequest(BaseModel):
    status: Literal["draft", "compliance_failed", "ready", "published", "archived"]


class AssetGenerateRequest(BaseModel):
    asset_type: Literal["article", "site_fix_pack", "marketing_plan", "process_sop"]
    title: str | None = None
    topic_focus: str | None = None
    fact_card_ids: list[str] | None = None
    question_ids: list[str] | None = None
    require_interest_disclosure: bool = False
    include_contact_hook: bool = True
    target_platform: str | None = None


@router.get(
    "/assets/generators",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def get_asset_generators() -> ApiResponse[list[dict[str, Any]]]:
    """获取全部已注册交付物编译插件元信息。"""
    return ApiResponse(data=asset_generator.list_supported_generators())


@router.get(
    "/assets/platform-recipes",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def get_platform_recipes() -> ApiResponse[list[dict[str, Any]]]:
    """获取分平台真格式编译配方与后台专属三段式使用说明书（来自 config/platform_preferences.yaml）。"""
    return ApiResponse(data=asset_generator.load_platform_recipes())


class PlatformCompileRequest(BaseModel):
    platform_key: str = Field(min_length=1, max_length=64)
    topic: str | None = None
    topic_focus: str | None = None
    question_id: str | None = None
    competitor_weakness: str | None = None
    custom_prompt: str | None = None
    custom_notes: str | None = None
    fact_card_ids: list[str] | None = None
    include_contact_hook: bool = True


class PlatformPromptUpdateRequest(BaseModel):
    custom_prompt: str | None = None
    reset: bool = False


@router.get(
    "/workspaces/{workspace_id}/platform-prompts",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_workspace_platform_prompts(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """查看工作区各平台默认/自定义写作 Prompt 列表。"""
    return ApiResponse(data=asset_generator.get_workspace_platform_prompts(db, workspace_id))


@router.put(
    "/workspaces/{workspace_id}/platform-prompts/{platform_key}",
    response_model=ApiResponse[dict[str, Any]],
)
def update_workspace_platform_prompt(
    workspace_id: str,
    platform_key: str,
    payload: PlatformPromptUpdateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """修改或重置指定平台的写作 Prompt 模板。"""
    return ApiResponse(
        data=asset_generator.save_workspace_platform_prompt(
            db,
            workspace_id,
            platform_key,
            prompt_text=payload.custom_prompt,
            reset=payload.reset,
        )
    )


@router.post(
    "/workspaces/{workspace_id}/assets/site-fix-pack",
    response_model=ApiResponse[dict[str, Any]],
)
def generate_site_fix_pack_bundle_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """生成官网傻瓜复制 5 件套成品代码（HTML 表格、纠错 TDK、JSON-LD、robots.txt、llms.txt/catalog.json）。"""
    return ApiResponse(data=asset_generator.build_site_fix_pack_bundle(db, workspace_id))


@router.post(
    "/workspaces/{workspace_id}/assets/compile-platform",
    response_model=ApiResponse[dict[str, Any]],
)
def compile_platform_asset_endpoint(
    workspace_id: str,
    payload: PlatformCompileRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """分平台真格式内容编译接口（统一由 asset_generator 驱动）。"""
    data = asset_generator.compile_platform_asset(
        db=db,
        workspace_id=workspace_id,
        platform_key=payload.platform_key,
        topic_focus=payload.topic_focus or payload.topic,
        question_id=payload.question_id,
        fact_card_ids=payload.fact_card_ids,
        competitor_weakness=payload.competitor_weakness,
        custom_prompt=payload.custom_prompt or payload.custom_notes,
        include_contact_hook=payload.include_contact_hook,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/assets/generate",
    response_model=ApiResponse[dict[str, Any]],
)
def generate_workspace_asset(
    workspace_id: str,
    payload: AssetGenerateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """基于已核验事实卡编译交付物资产并强制运行合规闸门。"""
    data = asset_generator.generate_workspace_asset(
        db=db,
        workspace_id=workspace_id,
        asset_type=payload.asset_type,
        title=payload.title,
        topic_focus=payload.topic_focus,
        fact_card_ids=payload.fact_card_ids,
        question_ids=payload.question_ids,
        require_interest_disclosure=payload.require_interest_disclosure,
        include_contact_hook=payload.include_contact_hook,
        target_platform=payload.target_platform,
    )
    return ApiResponse(data=data)


class OmniPackGenerateRequest(BaseModel):
    topic_focus: str | None = None
    fact_card_ids: list[str] | None = None
    include_contact_hook: bool = True


class ComparisonMatrixGenerateRequest(BaseModel):
    domestic_model: str = Field(min_length=1, max_length=128)
    import_benchmark: str = Field(min_length=1, max_length=128)
    application: str = Field(min_length=1, max_length=128)
    comparison_rows: list[dict[str, str]] | None = None
    fact_card_ids: list[str] | None = None


@router.post(
    "/workspaces/{workspace_id}/assets/generate-omni-pack",
    response_model=ApiResponse[dict[str, Any]],
)
def generate_omni_channel_pack_endpoint(
    workspace_id: str,
    payload: OmniPackGenerateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """三层弹性「一源四态」同源编译：一次生成爱采购/公众号/知乎/抖音 4 套异构发布稿。"""
    data = asset_generator.generate_omni_channel_pack(
        db=db,
        workspace_id=workspace_id,
        topic_focus=payload.topic_focus,
        fact_card_ids=payload.fact_card_ids,
        include_contact_hook=payload.include_contact_hook,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/assets/generate-comparison-matrix",
    response_model=ApiResponse[dict[str, Any]],
)
def generate_comparison_matrix_endpoint(
    workspace_id: str,
    payload: ComparisonMatrixGenerateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """生成《国产平替进口牌号对标矩阵》结构化对比稿并过合规闸门。"""
    data = asset_generator.generate_import_replacement_matrix(
        db=db,
        workspace_id=workspace_id,
        domestic_model=payload.domestic_model,
        import_benchmark=payload.import_benchmark,
        application=payload.application,
        comparison_rows=payload.comparison_rows,
        fact_card_ids=payload.fact_card_ids,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/assets",
    response_model=ApiResponse[dict[str, Any]],
)
def create_asset_draft(
    workspace_id: str,
    payload: AssetDraftCreateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """创建交付物草稿并默认立即运行一次合规闸门检查。"""
    data = asset_service.create_asset_draft(
        db=db,
        workspace_id=workspace_id,
        title=payload.title,
        asset_type=payload.asset_type,
        content=payload.content,
        content_format=payload.content_format,
        fact_card_ids=payload.fact_card_ids,
        require_interest_disclosure=payload.require_interest_disclosure,
        run_check_immediately=payload.run_check_immediately,
    )
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/assets",
    response_model=ApiResponse[dict[str, Any]],
)
def list_workspace_assets(
    workspace_id: str,
    asset_type: AssetTypeLiteral | None = Query(default=None),
    status: Literal["draft", "compliance_failed", "ready", "published", "archived"] | None = Query(
        default=None
    ),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """按工作区隔离列出全部交付资产及合规状态汇总。"""
    data = asset_service.list_workspace_assets(
        db=db,
        workspace_id=workspace_id,
        asset_type=asset_type,
        status=status,
    )
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/assets/{asset_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def get_workspace_asset_detail(
    workspace_id: str,
    asset_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取单条交付资产的正文内容与合规报告详情。"""
    data = asset_service.get_workspace_asset_detail(
        db=db,
        workspace_id=workspace_id,
        asset_id=asset_id,
    )
    return ApiResponse(data=data)


@router.post(
    "/assets/{asset_id}/compliance-check",
    response_model=ApiResponse[dict[str, Any]],
)
def run_asset_compliance_check(
    asset_id: str,
    payload: AssetComplianceCheckRequest | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """对资产执行/复检合规闸门（支持提交修订后正文）。"""
    req = payload or AssetComplianceCheckRequest()
    data = asset_service.run_asset_compliance_check(
        db=db,
        asset_id=asset_id,
        workspace_id=req.workspace_id,
        updated_content=req.updated_content,
        fact_card_ids=req.fact_card_ids,
        content_format=req.content_format,
        require_interest_disclosure=req.require_interest_disclosure,
    )
    return ApiResponse(data=data)


@router.patch(
    "/workspaces/{workspace_id}/assets/{asset_id}/status",
    response_model=ApiResponse[dict[str, Any]],
)
def transition_asset_status(
    workspace_id: str,
    asset_id: str,
    payload: AssetStatusTransitionRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """流转资产状态（未过合规闸门或含 [待确认] 严禁进入 ready / published）。"""
    data = asset_service.transition_asset_status(
        db=db,
        workspace_id=workspace_id,
        asset_id=asset_id,
        target_status=payload.status,
    )
    return ApiResponse(data=data)


class DirectoryCompileRequest(BaseModel):
    slug: str | None = None
    status: Literal["draft", "online", "degraded", "offline"] | None = None


class DirectoryIndexSubmissionRequest(BaseModel):
    platform_key: str = Field(min_length=1)
    submitted: bool


@router.get(
    "/workspaces/{workspace_id}/directory",
    response_model=ApiResponse[dict[str, Any]],
)
def get_workspace_directory(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """查询当前工作区 L1 档案库静态编译状态、产物预览与索引提交清单。"""
    data = directory_compiler.get_workspace_directory_status(db=db, workspace_id=workspace_id)
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/directory/compile",
    response_model=ApiResponse[dict[str, Any]],
)
def compile_workspace_directory(
    workspace_id: str,
    payload: DirectoryCompileRequest | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """编译或降级/下线当前工作区 L1 档案页并重建全站目录与 catalog.json。"""
    req = payload or DirectoryCompileRequest()
    data = directory_compiler.compile_workspace_directory(
        db=db,
        workspace_id=workspace_id,
        slug=req.slug,
        target_status=req.status,
    )
    return ApiResponse(data=data)


@router.patch(
    "/workspaces/{workspace_id}/directory/index-submissions",
    response_model=ApiResponse[dict[str, Any]],
)
def patch_directory_index_submission(
    workspace_id: str,
    payload: DirectoryIndexSubmissionRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """更新指定站长平台的 L1 档案页索引提交状态。"""
    data = directory_compiler.update_index_submission(
        db=db,
        workspace_id=workspace_id,
        platform_key=payload.platform_key,
        submitted=payload.submitted,
    )
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/directory/preview/{file_kind}",
    response_model=ApiResponse[dict[str, str]],
)
def preview_directory_artifact(
    workspace_id: str,
    file_kind: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """读取指定静态编译产物正文内容。"""
    alias_map = {
        "html": "html",
        "markdown": "markdown",
        "schema_jsonld": "schema_jsonld",
        "nlweb_mcp": "nlweb_mcp",
        "catalog": "catalog_json",
        "catalog_json": "catalog_json",
        "robots": "robots_txt",
        "robots_txt": "robots_txt",
        "sitemap": "sitemap_xml",
        "sitemap_xml": "sitemap_xml",
        "llms": "llms_txt",
        "llms_txt": "llms_txt",
        "nginx": "nginx_gone_conf",
        "nginx_gone_conf": "nginx_gone_conf",
    }
    resolved_key = alias_map.get(file_kind)
    if resolved_key is None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"未知预览文件类型 '{file_kind}'",
            http_status=400,
        )
    status_data = directory_compiler.get_workspace_directory_status(db=db, workspace_id=workspace_id)
    previews = status_data.get("previews") or {}
    return ApiResponse(data={"file_kind": resolved_key, "content": str(previews.get(resolved_key, ""))})


class CounterAttackRequest(BaseModel):
    competitor_url: str = Field(min_length=4, max_length=1024)
    question_text: str = Field(min_length=2, max_length=500)


class DirectoryPushRequest(BaseModel):
    platform_key: str = Field(default="bing_indexnow", min_length=1)
    api_token: str = Field(default="")
    dry_run: bool = False


class NginxLogIngestRequest(BaseModel):
    log_lines: list[str] = Field(min_length=1)


@router.post(
    "/workspaces/{workspace_id}/assets/generate-counter-attack",
    response_model=ApiResponse[dict[str, Any]],
)
def generate_counter_attack_endpoint(
    workspace_id: str,
    payload: CounterAttackRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """同行偷家区一键拆解榜首网页并生成超纲反超稿。"""
    return ApiResponse(
        data=asset_generator.generate_counter_attack_article(
            db=db,
            workspace_id=workspace_id,
            competitor_url=payload.competitor_url,
            question_text=payload.question_text,
        )
    )


@router.post(
    "/workspaces/{workspace_id}/directory/push-index",
    response_model=ApiResponse[dict[str, Any]],
)
def push_directory_index_endpoint(
    workspace_id: str,
    payload: DirectoryPushRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """L1 档案页站长主动推送（支持必应 IndexNow 与百度站长 API）。"""
    return ApiResponse(
        data=directory_compiler.push_directory_index_urls(
            db=db,
            workspace_id=workspace_id,
            platform_key=payload.platform_key,
            api_token=payload.api_token,
            dry_run=payload.dry_run,
        )
    )


@router.post(
    "/workspaces/{workspace_id}/directory/ingest-bot-logs",
    response_model=ApiResponse[dict[str, Any]],
)
def ingest_directory_bot_logs_endpoint(
    workspace_id: str,
    payload: NginxLogIngestRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """解析 Nginx 访问日志点亮 L1 站点真实 AI 爬虫来访雷达（bot_hits_30d）。"""
    return ApiResponse(
        data=directory_compiler.ingest_nginx_bot_hits(
            db=db,
            workspace_id=workspace_id,
            log_lines=payload.log_lines,
        )
    )

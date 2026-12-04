"""工作区扩展操作路由：发布闸门、纠偏记忆、同行监控、售前诊断、深度诊断与对比矩阵。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db.session import get_db
from app.services import (
    full_diagnosis_service,
    presales_service,
    workspace_service,
)

router = APIRouter(tags=["workspaces"])

class PublishGateUpdate(BaseModel):
    published_to_client: bool
    published_by: str = "顾问操盘手"
    audit_note: str = ""


class CorrectionMemoryCreate(BaseModel):
    category: str = Field(default="boundary", max_length=64)
    content: str = Field(min_length=1, max_length=1000)
    source: str = Field(default="人工维护", max_length=64)


class CorrectionMemoryUpdate(BaseModel):
    category: str | None = Field(default=None, max_length=64)
    content: str | None = Field(default=None, min_length=1, max_length=1000)


class CompetitorWatchCreate(BaseModel):
    entity_name: str = Field(min_length=1, max_length=128)
    url: str = Field(min_length=3, max_length=1024)
    note: str = Field(default="", max_length=256)


class CompetitorWatchSyncRequest(BaseModel):
    mode: str = Field(default="mock")


class PresalesDiagnosisCreate(BaseModel):
    company_name: str = Field(min_length=1, max_length=128)
    website_url: str = Field(default="", max_length=512)
    shop_url: str = Field(default="", max_length=512)
    industry_label: str = Field(default="", max_length=128)
    industry_pack: str | None = None
    main_products: list[str] = Field(default_factory=list)
    selling_points: list[str] = Field(default_factory=list)
    competitors: list[dict[str, str]] = Field(default_factory=list)
    offline_mock: bool = False


@router.patch(
    "/workspaces/{workspace_id}/publish-gate",
    response_model=ApiResponse[dict[str, Any]],
)
def update_publish_gate_endpoint(
    workspace_id: str,
    body: PublishGateUpdate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """后台「草稿态 -> 审核发布到客户前台」闸门开关。"""
    return ApiResponse(
        data=workspace_service.update_publish_gate(
            db,
            workspace_id,
            published_to_client=body.published_to_client,
            published_by=body.published_by,
            audit_note=body.audit_note,
        )
    )


@router.get(
    "/workspaces/{workspace_id}/memories",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_memories_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """查询企业业务边界与人工纠偏记忆列表。"""
    return ApiResponse(data=workspace_service.list_correction_memories(db, workspace_id))


@router.post(
    "/workspaces/{workspace_id}/memories",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def create_memory_endpoint(
    workspace_id: str,
    body: CorrectionMemoryCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """新增企业业务边界或人工纠偏记忆。"""
    return ApiResponse(
        data=workspace_service.add_correction_memory(
            db, workspace_id, category=body.category, content=body.content, source=body.source
        )
    )


@router.patch(
    "/workspaces/{workspace_id}/memories/{memory_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def update_memory_endpoint(
    workspace_id: str,
    memory_id: str,
    body: CorrectionMemoryUpdate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """修改指定业务边界/人工纠偏记忆。"""
    return ApiResponse(
        data=workspace_service.update_correction_memory(
            db, workspace_id, memory_id, category=body.category, content=body.content
        )
    )


@router.delete(
    "/workspaces/{workspace_id}/memories/{memory_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_memory_endpoint(
    workspace_id: str,
    memory_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """删除指定业务边界/人工纠偏记忆。"""
    deleted = workspace_service.delete_correction_memory(db, workspace_id, memory_id)
    return ApiResponse(data={"deleted_id": deleted})


@router.get(
    "/workspaces/{workspace_id}/competitor-watches",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_competitor_watches_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """查询同行关键页监控清单（changedetection.io）。"""
    return ApiResponse(data=workspace_service.list_competitor_watches(db, workspace_id))


@router.post(
    "/workspaces/{workspace_id}/competitor-watches",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def create_competitor_watch_endpoint(
    workspace_id: str,
    body: CompetitorWatchCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """新增同行关键页监控 URL。"""
    return ApiResponse(
        data=workspace_service.add_competitor_watch(
            db, workspace_id, entity_name=body.entity_name, url=body.url, note=body.note
        )
    )


@router.delete(
    "/workspaces/{workspace_id}/competitor-watches/{watch_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_competitor_watch_endpoint(
    workspace_id: str,
    watch_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """删除同行关键页监控条目。"""
    deleted = workspace_service.delete_competitor_watch(db, workspace_id, watch_id)
    return ApiResponse(data={"deleted_id": deleted})


@router.post(
    "/workspaces/{workspace_id}/competitor-watches/sync",
    response_model=ApiResponse[dict[str, Any]],
)
def sync_competitor_watches_endpoint(
    workspace_id: str,
    body: CompetitorWatchSyncRequest | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """同步 changedetection.io 同行页面每周变动 Diff。"""
    req = body or CompetitorWatchSyncRequest()
    return ApiResponse(
        data=workspace_service.sync_competitor_watches(db, workspace_id, mode=req.mode)
    )


@router.post(
    "/workspaces/full-diagnosis",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def run_full_diagnosis_endpoint(
    body: dict[str, Any],
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """一键全网诊断（官网深爬 -> 平台探测 -> 同行发现 -> 真词挖掘 -> 蓝海机会 -> 可选 AI 实测）。"""
    from app.services import diagnostic_probe_service, full_diagnosis_service, grab_order_report_service

    summary = full_diagnosis_service.run_full_diagnosis(
        db,
        company_name=str(body.get("company_name") or ""),
        website_url=str(body.get("website_url") or ""),
        main_products=body.get("main_products"),
        industry_label=str(body.get("industry_label") or body.get("target_customers") or ""),
        industry_pack=str(body.get("industry_pack") or "general_b2b"),
        workspace_id=body.get("workspace_id"),
        enabled_platform_keys=body.get("enabled_platform_keys"),
        max_site_pages=int(body.get("max_site_pages") or 20),
    )
    enriched = grab_order_report_service.enrich_diagnosis_with_grab_order_inputs(
        db,
        summary,
        target_customers=str(body.get("target_customers") or body.get("industry_label") or ""),
        common_questions=body.get("common_questions"),
        excluded_orders=str(body.get("excluded_orders") or ""),
    )

    # 可选：同步跑一轮 AI 实测（免费入口不调用 AI；付费入口须显式确认费用）
    if bool(body.get("run_ai_probe")):
        probe = diagnostic_probe_service.run_diagnostic_probe(
            db,
            str(enriched.get("workspace_id") or ""),
            confirm_live_cost=bool(body.get("confirm_live_cost")),
            max_questions=int(body.get("probe_question_limit") or 3),
            mode=str(body.get("probe_mode") or "free"),
        )
        enriched = {**enriched, "ai_probe": probe}
    return ApiResponse(data=enriched)


@router.post(
    "/workspaces/full-diagnosis/tasks",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def start_full_diagnosis_task_endpoint(
    body: dict[str, Any],
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """提交一键诊断后台任务，立即返回 task_id；前端轮询真实进度，不再有前端硬超时。"""
    from app.services import diagnosis_task_service

    return ApiResponse(data=diagnosis_task_service.start_full_diagnosis_task(db, body))


@router.get(
    "/workspaces/full-diagnosis/tasks/{task_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def get_full_diagnosis_task_endpoint(task_id: str) -> ApiResponse[dict[str, Any]]:
    """轮询一键诊断后台任务的真实阶段进度与最终结果。"""
    from app.services import diagnosis_task_service

    return ApiResponse(data=diagnosis_task_service.get_full_diagnosis_task_status(task_id))


@router.post(
    "/workspaces/{workspace_id}/deep-crawl",
    response_model=ApiResponse[dict[str, Any]],
)
def deep_crawl_workspace_endpoint(
    workspace_id: str,
    body: dict[str, Any] | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """已有企业一键重新深度采集更新（官网多内页 + 全网 25+ 平台 + 同行 + 真采购词）。"""
    from app.services import full_diagnosis_service

    payload = body or {}
    return ApiResponse(
        data=full_diagnosis_service.run_full_diagnosis(
            db,
            workspace_id=workspace_id,
            website_url=str(payload.get("website_url") or ""),
            main_products=payload.get("main_products"),
            enabled_platform_keys=payload.get("enabled_platform_keys"),
            max_site_pages=int(payload.get("max_site_pages") or 20),
        )
    )


@router.post(
    "/workspaces/{workspace_id}/competitors/crawl-page",
    response_model=ApiResponse[dict[str, Any]],
)
def dissect_competitor_page_endpoint(
    workspace_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """同行高排名网页一键扒皮（剥离标题套路、字数、表格数、问答点与对手盲区）。"""
    from app.services import full_diagnosis_service

    workspace_service.get_workspace(db, workspace_id)
    url = str(body.get("url") or "").strip()
    return ApiResponse(data=full_diagnosis_service.dissect_competitor_page(url))


@router.get(
    "/workspaces/{workspace_id}/competitor-matrix",
    response_model=ApiResponse[dict[str, Any]],
)
def get_competitor_matrix_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取当前企业千企千面可编辑《同行综合实力对比表》。"""
    return ApiResponse(data=workspace_service.get_competitor_matrix(db, workspace_id))


@router.put(
    "/workspaces/{workspace_id}/competitor-dimensions",
    response_model=ApiResponse[dict[str, Any]],
)
def update_competitor_dimensions_endpoint(
    workspace_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """自由增、删、改、排序该企业的同行对比维度列。"""
    dims = list(body.get("dimensions") or [])
    return ApiResponse(data=workspace_service.update_competitor_dimensions(db, workspace_id, dims))


@router.patch(
    "/workspaces/{workspace_id}/entities/{entity_id}/matrix-values",
    response_model=ApiResponse[dict[str, Any]],
)
def update_entity_matrix_values_endpoint(
    workspace_id: str,
    entity_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """在线修订同行对比列数值，或自动爬取同行网页抽取填充。"""
    return ApiResponse(
        data=workspace_service.update_entity_matrix_values(
            db,
            workspace_id,
            entity_id,
            dimension_values=body.get("dimension_values"),
            auto_extract=bool(body.get("auto_extract", False)),
            target_url=body.get("target_url"),
        )
    )


@router.post(
    "/workspaces/presales-diagnosis",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def create_presales_diagnosis_endpoint(
    body: PresalesDiagnosisCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """兼容旧路径：统一调用 5 步真实全网深度诊断流水线。"""
    from app.services import presales_service

    return ApiResponse(
        data=presales_service.create_presales_diagnosis(
            db,
            company_name=body.company_name,
            website_url=body.website_url,
            shop_url=body.shop_url,
            industry_label=body.industry_label,
            industry_pack=body.industry_pack,
            main_products=body.main_products,
            selling_points=body.selling_points,
            competitors=body.competitors,
        )
    )


@router.get(
    "/workspaces/{workspace_id}/presales-diagnosis",
    response_model=ApiResponse[dict[str, Any]],
)
def get_presales_diagnosis_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取当前工作区最新 6 模块《企业诊断书》。"""
    from app.services import presales_service

    return ApiResponse(data=presales_service.get_presales_diagnosis(db, workspace_id))


@router.get("/workspaces/{workspace_id}/reports/grab-order/html")
def get_grab_order_report_html_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
):
    """独立可打印网页版《接地气版一键抢单诊断报告》（新标签页打开，Ctrl+P 导出 PDF 零截断）。"""
    from fastapi.responses import HTMLResponse
    from app.generators import grab_order_html_renderer
    from app.services import grab_order_report_service

    report = grab_order_report_service.build_grab_order_report(db, workspace_id)
    html_str = grab_order_html_renderer.render_grab_order_report_html(report)
    return HTMLResponse(content=html_str)


@router.post(
    "/workspaces/{workspace_id}/diagnostic-probe",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def run_diagnostic_probe_endpoint(
    workspace_id: str,
    body: dict[str, Any] | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """已有企业补跑一轮 AI 实测（免费入口不调用 AI；付费入口须显式确认费用）。"""
    from app.services import diagnostic_probe_service

    payload = body or {}
    return ApiResponse(
        data=diagnostic_probe_service.run_diagnostic_probe(
            db,
            workspace_id,
            confirm_live_cost=bool(payload.get("confirm_live_cost")),
            max_questions=int(payload.get("max_questions") or 3),
            mode=str(payload.get("probe_mode") or "free"),
        )
    )


@router.post(
    "/workspaces/{workspace_id}/convert-official",
    response_model=ApiResponse[dict[str, Any]],
)
def convert_presales_to_official_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """售前诊断一键转正为正式客户工作区。"""
    from app.services import presales_service

    return ApiResponse(data=presales_service.convert_presales_to_official(db, workspace_id))


@router.post(
    "/workspaces/cleanup-dirty",
    response_model=ApiResponse[dict[str, Any]],
)
def cleanup_dirty_workspaces_endpoint(
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """后台一键清理测试脏工作区、分身、自嗨垃圾词与残缺假同行。"""
    return ApiResponse(data=workspace_service.cleanup_dirty_workspace_data(db))


@router.get(
    "/workspaces/{workspace_id}/citation-map",
    response_model=ApiResponse[dict[str, Any]],
)
def get_workspace_citation_map_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """实时查询当前工作区非品牌采购题 AI 联网回答的真实 Citation Map 排行榜。"""
    from app.services import full_diagnosis_service

    ws = workspace_service.get_workspace(db, workspace_id)
    website = str((ws.contact_hook or {}).get("website") or "")
    return ApiResponse(data=full_diagnosis_service.build_citation_map(db, workspace_id, official_url=website))


@router.get(
    "/workspaces/{workspace_id}/questions/{question_id}/competitor-comparison",
    response_model=ApiResponse[dict[str, Any]],
)
def get_question_competitor_comparison_endpoint(
    workspace_id: str,
    question_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """按采购问题查看各 AI 通道最新推荐同行、我方排名、推荐原话与引用网址。"""
    return ApiResponse(
        data=workspace_service.get_question_competitor_comparison(db, workspace_id, question_id)
    )

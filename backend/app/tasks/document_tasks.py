"""资料解析 Huey 异步后台任务定义。"""

from __future__ import annotations

from app.db.session import get_session_factory
from app.tasks.huey_app import huey


@huey.task()
def parse_document_task(document_id: str, workspace_id: str) -> dict[str, object]:
    """异步执行文档解析与候选事实卡抽取，并更新 source_documents 状态。"""
    from app.services import fact_service

    session = get_session_factory()()
    try:
        result = fact_service.execute_document_parse(
            db=session,
            workspace_id=workspace_id,
            document_id=document_id,
        )
        return {
            "document_id": result["document"].id,
            "workspace_id": workspace_id,
            "parse_status": str(result["document"].parse_status),
            "extracted_count": result["extracted_count"],
        }
    finally:
        session.close()

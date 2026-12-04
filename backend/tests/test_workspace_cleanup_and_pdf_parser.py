"""验证 PDF 兜底解析（pdfplumber + RapidOCR）、工作区连根删除/批量删除与建档去重。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.session import get_db
from app.providers.crawl.website_auditor import FetchResponse
from app.providers.search.searxng_client import SearchResponse
from app.services import full_diagnosis_service


def _build_minimal_text_pdf(text: str = "SD-500 Permeability: 0.45 Darcy") -> bytes:
    """构造最小合法单页 PDF 字节流，确保 pdfplumber 可直接提取文本。"""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    header = b"%PDF-1.4\n"
    offsets: list[int] = []
    body = bytearray(header)
    for obj in objects:
        offsets.append(len(body))
        body.extend(obj)
    xref_pos = len(body)
    body.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        body.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    body.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(body)


def test_pdf_upload_and_parse_200_with_pdfplumber_fallback(
    isolated_client: TestClient,
) -> None:
    ws_res = isolated_client.post(
        "/api/v1/workspaces",
        json={"name": "PDF解析测试厂", "industry_pack": "general_b2b"},
    )
    assert ws_res.status_code == 201
    ws_id = ws_res.json()["data"]["id"]

    pdf_bytes = _build_minimal_text_pdf("Model: SD-500")
    up_res = isolated_client.post(
        f"/api/v1/workspaces/{ws_id}/documents/upload",
        files={"file": ("catalog.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_res.status_code == 201, up_res.text
    doc_id = up_res.json()["data"]["document"]["id"]

    parse_res = isolated_client.post(
        f"/api/v1/documents/{doc_id}/parse",
        json={"workspace_id": ws_id, "run_async": False},
    )
    assert parse_res.status_code == 200, parse_res.text
    doc_data = parse_res.json()["data"]["document"]
    assert doc_data["parse_status"] == "parsed"
    assert str(doc_data["parser_used"]).startswith("pdfplumber")


def test_workspace_cascade_delete_and_batch_delete(
    isolated_client: TestClient,
) -> None:
    ws1_id = isolated_client.post(
        "/api/v1/workspaces",
        json={"name": "待单删工作区", "industry_pack": "general_b2b"},
    ).json()["data"]["id"]
    ws2_id = isolated_client.post(
        "/api/v1/workspaces",
        json={"name": "待批删工作区", "industry_pack": "general_b2b"},
    ).json()["data"]["id"]

    # 为两个工作区挂上实体与事实卡（过去会触发外键 RESTRICT 409）
    for wid in (ws1_id, ws2_id):
        ent_res = isolated_client.post(
            f"/api/v1/workspaces/{wid}/entities",
            json={"name": "测试实体", "role": "self"},
        )
        assert ent_res.status_code == 201
        fact_res = isolated_client.post(
            f"/api/v1/workspaces/{wid}/facts",
            json={
                "category": "product_spec",
                "subject": "测试型号",
                "attribute": "材质",
                "raw_value": "304不锈钢",
                "status": "verified",
            },
        )
        assert fact_res.status_code == 201

    del_one = isolated_client.delete(f"/api/v1/workspaces/{ws1_id}")
    assert del_one.status_code == 200, del_one.text
    assert del_one.json()["data"]["deleted_id"] == ws1_id

    del_batch = isolated_client.post(
        "/api/v1/workspaces/batch-delete",
        json={"workspace_ids": [ws2_id]},
    )
    assert del_batch.status_code == 200, del_batch.text
    assert del_batch.json()["data"]["deleted_count"] == 1
    assert del_batch.json()["data"]["deleted_ids"] == [ws2_id]

    remaining = isolated_client.get("/api/v1/workspaces").json()["data"]
    assert remaining == []


def test_full_diagnosis_deduplicates_workspace_by_name_or_domain(
    isolated_client: TestClient,
) -> None:
    class _StubFetcher:
        def fetch(self, url: str, timeout_s: float = 15.0) -> FetchResponse:
            return FetchResponse(
                url=url,
                status_code=200,
                text="<html><title>去重机电厂</title><body><p>专注工业泵阀制造</p></body></html>",
            )

    class _StubSearcher:
        def search(self, query: str, *, engines=None, max_results: int = 10) -> SearchResponse:
            return SearchResponse(query=query, available=True, hits=[])

    gen = get_db()
    db = next(gen)
    try:
        r1 = full_diagnosis_service.run_full_diagnosis(
            db,
            company_name="测试去重机电厂",
            website_url="https://www.dedup-pump.cn",
            main_products=["离心泵"],
            fetcher=_StubFetcher(),
            search_client=_StubSearcher(),
            suggest_fetcher=lambda _kw: [],
        )
        r2 = full_diagnosis_service.run_full_diagnosis(
            db,
            company_name=" 测试去重机电厂 ",
            website_url="http://dedup-pump.cn",
            main_products=["离心泵"],
            fetcher=_StubFetcher(),
            search_client=_StubSearcher(),
            suggest_fetcher=lambda _kw: [],
        )
        assert r1["workspace_id"] == r2["workspace_id"]
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

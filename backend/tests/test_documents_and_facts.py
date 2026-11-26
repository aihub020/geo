"""T-04 核心测试：资料上传去重、Docling/Word解析、单位非线性换算、Huey队列隔离、事实核验流转与确认单导出。"""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import ErrorCode
from app.db import create_db_engine, get_db
from app.judges.unit_normalizer import (
    compare_numeric_values,
    normalize_fact_value,
    resolve_key_parameter,
)
from app.main import create_app
from app.providers.parse.document_parser import ParsedDocument, ParsedPage, ParsedTable
from app.services import fact_service
from app.tasks.huey_app import create_huey_instance


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def _build_diatomite_docx(target_path: Path) -> Path:
    """生成带多页分页符、行业规格表与证书有效期的模拟硅藻土企业资料。"""
    doc = Document()
    doc.add_heading("森大硅藻土产品技术规格书", level=1)
    doc.add_paragraph("执行标准：JC/T 414-2017，CAS号：61790-53-2，生产基地：吉林临江。")

    table = doc.add_table(rows=1, cols=7)
    headers = [
        "产品牌号",
        "加工工艺",
        "渗透率 (Darcy)",
        "粒度 (目)",
        "SiO2含量 (%)",
        "Fe2O3含量 (%)",
        "酸溶铁 (mg/kg)",
    ]
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = h

    rows = [
        ["CD-300", "助熔煅烧", "1200 mD", "325目", "91.2", "1.10", "22"],
        ["SF-600", "精细气流分级", "0.08", "600目", "92.4", "0.95", "15"],
    ]
    for r in rows:
        cells = table.add_row().cells
        for i, val in enumerate(r):
            cells[i].text = val

    doc.add_page_break()
    soon_expiry = (datetime.now(UTC).date() + timedelta(days=10)).isoformat()
    doc.add_paragraph(f"质量管理体系认证：ISO 9001，有效期至：{soon_expiry}。")
    doc.save(str(target_path))
    return target_path


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    """隔离业务库 geo.db、Huey 队列库 huey.db 与上传/导出目录。"""
    uploads_dir = tmp_path / "uploads"
    exports_dir = tmp_path / "exports"
    bundle = get_config_bundle()
    monkeypatch.setattr(bundle.settings.paths, "uploads_dir", str(uploads_dir))
    monkeypatch.setattr(bundle.settings.paths, "exports_dir", str(exports_dir))

    db_path = tmp_path / "t04_geo.db"
    command.upgrade(_make_alembic_config(db_path), "head")

    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    def _override_get_db() -> Generator:
        session = TestingSessionLocal()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    engine.dispose()


def _create_workspace(client: TestClient, name: str) -> str:
    resp = client.post(
        "/api/v1/workspaces",
        json={"name": name, "industry_pack": "diatomite", "tier": "managed"},
    )
    assert resp.status_code == 201
    return resp.json()["data"]["id"]


def test_unit_normalizer_pitfalls_1_and_2() -> None:
    """验证 PITFALLS #1（目数非线性换算）与 #2（全铁/酸溶铁严格独立）及容差比对。"""
    pack = get_config_bundle().industry_packs["diatomite"]

    # 1. 非线性查表与经验公式换算
    mesh_325 = normalize_fact_value("粒度", "325目", "目", pack)
    assert mesh_325.status == "normalized"
    assert mesh_325.normalized_value == 45.0
    assert mesh_325.normalized_unit == "micrometer"

    mesh_600 = normalize_fact_value("D50", "600 mesh", None, pack)
    assert mesh_600.status == "normalized"
    assert mesh_600.normalized_value == 23.0
    assert mesh_600.normalized_unit == "micrometer"

    mesh_450 = normalize_fact_value("粒径", "450", "目", pack)
    assert mesh_450.status == "normalized"
    assert mesh_450.normalized_value == pytest.approx(15000.0 / 450.0, rel=1e-4)
    assert mesh_450.normalized_unit == "micrometer"

    # 2. pint 线性换算（毫达西 -> 达西）
    perm = normalize_fact_value("渗透率", "1200 mD", None, pack)
    assert perm.status == "normalized"
    assert perm.normalized_value == pytest.approx(1.2)
    assert perm.normalized_unit == "darcy"

    # 3. 范围值与非数值文本
    temp_range = normalize_fact_value("耐温范围", "-40 ~ 180℃", None, pack)
    assert temp_range.status == "range"
    assert temp_range.range_min == -40.0
    assert temp_range.range_max == 180.0

    iso_text = normalize_fact_value("认证", "ISO 9001", None, pack)
    assert iso_text.status == "unparseable"
    assert iso_text.normalized_value is None

    # 4. PITFALLS #2：全铁 vs 酸溶铁必须各自独立匹配
    total_iron_param = resolve_key_parameter("全铁", pack)
    acid_iron_param = resolve_key_parameter("酸溶铁", pack)
    assert total_iron_param is not None and total_iron_param.name == "Fe2O3含量"
    assert acid_iron_param is not None and acid_iron_param.name == "酸溶铁"

    # 容差比对：1.10% vs 1.15% 在 Fe2O3 10% 容差内一致；22 mg/kg vs 1.10% 报错单位不匹配
    ok_cmp = compare_numeric_values(1.10, "percent", "1.15%", None, "Fe2O3含量", pack)
    assert ok_cmp.status == "consistent"
    mismatch_cmp = compare_numeric_values(1.10, "percent", "22 mg/kg", None, "酸溶铁", pack)
    assert mismatch_cmp.status == "unit_mismatch"


def test_huey_db_separation_and_wal_mode(tmp_path: Path) -> None:
    """验证 PITFALLS #3：Huey 队列库 huey.db 与业务库物理分离并开启 WAL 模式。"""
    huey_file = tmp_path / "isolated_huey.db"
    huey_instance = create_huey_instance(huey_file)
    assert huey_file.exists()
    assert Path(huey_instance.storage.filename) == huey_file

    conn = sqlite3.connect(str(huey_file))
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(mode).lower() == "wal"
    finally:
        conn.close()


def test_upload_dedup_parse_isolation_and_async_queue(
    isolated_env: tuple[TestClient, sessionmaker],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证上传 sha256 去重、跨工作区硬隔离、Word 抽取与 Huey 异步入队。"""
    client, _ = isolated_env
    ws_a = _create_workspace(client, "森大硅藻土")
    ws_b = _create_workspace(client, "同业对比客户B")

    docx_path = _build_diatomite_docx(tmp_path / "senda_spec.docx")
    raw_bytes = docx_path.read_bytes()

    # 1. 上传与同工作区去重
    up1 = client.post(
        f"/api/v1/workspaces/{ws_a}/documents/upload",
        files={"file": ("senda_spec.docx", raw_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert up1.status_code == 201
    assert up1.json()["data"]["deduplicated"] is False
    doc_id = up1.json()["data"]["document"]["id"]

    up2 = client.post(
        f"/api/v1/workspaces/{ws_a}/documents/upload",
        files={"file": ("senda_spec_copy.docx", raw_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert up2.status_code == 201
    assert up2.json()["data"]["deduplicated"] is True
    assert up2.json()["data"]["document"]["id"] == doc_id

    # 不同工作区上传相同 sha256 互不干扰
    up_b = client.post(
        f"/api/v1/workspaces/{ws_b}/documents/upload",
        files={"file": ("senda_spec.docx", raw_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert up_b.status_code == 201
    assert up_b.json()["data"]["deduplicated"] is False

    # 2. 跨工作区解析隔离（用 B 工作区去解析 A 的文档应返回 404）
    cross_parse = client.post(
        f"/api/v1/documents/{doc_id}/parse",
        json={"workspace_id": ws_b, "run_async": False},
    )
    assert cross_parse.status_code == 404
    assert cross_parse.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND

    # 3. 同步解析 Word 资料
    parse_resp = client.post(
        f"/api/v1/documents/{doc_id}/parse",
        json={"workspace_id": ws_a, "run_async": False},
    )
    assert parse_resp.status_code == 200
    parse_data = parse_resp.json()["data"]
    assert parse_data["document"]["parse_status"] == "parsed"
    assert parse_data["document"]["parser_used"] == "python-docx"
    assert parse_data["document"]["page_count"] >= 2
    assert parse_data["extracted_count"] >= 10

    # 验证列表查询：325目已转为45微米、全铁与酸溶铁独立、页码与摘录齐全
    facts_resp = client.get(f"/api/v1/workspaces/{ws_a}/facts")
    assert facts_resp.status_code == 200
    facts = facts_resp.json()["data"]

    cd300_mesh = next(f for f in facts if f["subject"] == "CD-300" and f["attribute"] == "粒度")
    assert cd300_mesh["normalized_value"] == 45.0
    assert cd300_mesh["normalized_unit"] == "micrometer"
    assert cd300_mesh["source_page"] == 1
    assert "CD-300" in cd300_mesh["source_excerpt"]

    cd300_fe = next(f for f in facts if f["subject"] == "CD-300" and f["attribute"] == "Fe2O3含量")
    cd300_acid = next(f for f in facts if f["subject"] == "CD-300" and f["attribute"] == "酸溶铁")
    assert cd300_fe["normalized_value"] == pytest.approx(1.10)
    assert cd300_fe["normalized_unit"] == "percent"
    assert cd300_acid["normalized_value"] == pytest.approx(22.0)
    assert cd300_acid["normalized_unit"] == "mg/kg"

    iso_fact = next(f for f in facts if "ISO 9001" in f["attribute"])
    assert iso_fact["source_page"] == 2
    assert iso_fact["is_expiring_soon"] is True

    # 4. 验证 run_async=True 投递独立 Huey 队列任务
    from app.tasks import document_tasks

    queued_calls: list[tuple[str, str]] = []

    class _FakeTaskResult:
        id = "huey-task-001"

    def _fake_enqueue(document_id: str, workspace_id: str) -> _FakeTaskResult:
        queued_calls.append((document_id, workspace_id))
        return _FakeTaskResult()

    monkeypatch.setattr(document_tasks, "parse_document_task", _fake_enqueue)
    async_resp = client.post(
        f"/api/v1/documents/{doc_id}/parse",
        json={"workspace_id": ws_a, "run_async": True},
    )
    assert async_resp.status_code == 200
    assert async_resp.json()["data"]["queued"] is True
    assert async_resp.json()["data"]["task_id"] == "huey-task-001"
    assert queued_calls == [(doc_id, ws_a)]


def test_mock_docling_pdf_parse_flow(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证注入 Mock Docling+RapidOCR 解析器时的多页 PDF 事实抽取链路。"""
    client, SessionLocal = isolated_env
    ws_id = _create_workspace(client, "森大硅藻土PDF测试")

    up_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/documents/upload",
        files={"file": ("scanned_brochure.pdf", b"%PDF-1.4 mock binary content", "application/pdf")},
    )
    assert up_resp.status_code == 201
    doc_id = up_resp.json()["data"]["document"]["id"]

    class _MockDoclingParser:
        def parse(self, file_path: Path) -> ParsedDocument:
            return ParsedDocument(
                filename=file_path.name,
                parser_used="docling+rapidocr",
                page_count=2,
                pages=[
                    ParsedPage(
                        page_number=1,
                        paragraphs=["公司主营食品级硅藻土助滤剂，标准符合 GB 14936。"],
                        tables=[
                            ParsedTable(
                                table_index=1,
                                page_number=1,
                                headers=["牌号", "渗透率 (Darcy)", "粒度 (目)"],
                                rows=[["CD-100", "0.18", "800目"]],
                            )
                        ],
                    ),
                    ParsedPage(
                        page_number=2,
                        paragraphs=["涉水批件号：粤卫水字，有效期至：2027-12-31。"],
                        tables=[],
                    ),
                ],
            )

    with SessionLocal() as db:
        result = fact_service.execute_document_parse(
            db=db,
            workspace_id=ws_id,
            document_id=doc_id,
            parser=_MockDoclingParser(),
        )
        assert result["document"].parser_used == "docling+rapidocr"
        assert result["document"].page_count == 2
        assert result["extracted_count"] >= 4

    facts = client.get(f"/api/v1/workspaces/{ws_id}/facts").json()["data"]
    cd100_mesh = next(f for f in facts if f["subject"] == "CD-100" and f["attribute"] == "粒度")
    assert cd100_mesh["normalized_value"] == 18.0
    assert cd100_mesh["normalized_unit"] == "micrometer"
    water_cert = next(f for f in facts if "涉水批件" in f["attribute"])
    assert water_cert["source_page"] == 2
    assert water_cert["expires_at"] == "2027-12-31"


def test_fact_lifecycle_expiry_alerts_and_signoff_export(
    isolated_env: tuple[TestClient, sessionmaker],
    tmp_path: Path,
) -> None:
    """验证事实卡状态机防越级、版本重算、证书过期预警与确认单导出过滤逻辑。"""
    client, _ = isolated_env
    ws_id = _create_workspace(client, "森大硅藻土核验区")
    docx_path = _build_diatomite_docx(tmp_path / "senda_verify.docx")

    doc_id = client.post(
        f"/api/v1/workspaces/{ws_id}/documents/upload",
        files={"file": ("senda_verify.docx", docx_path.read_bytes(), "application/octet-stream")},
    ).json()["data"]["document"]["id"]
    client.post(f"/api/v1/documents/{doc_id}/parse", json={"workspace_id": ws_id})

    # 未核验前导出确认单必须拦截
    empty_export = client.post(
        f"/api/v1/workspaces/{ws_id}/facts/export-signoff",
        json={"format": "html"},
    )
    assert empty_export.status_code == 400

    facts = client.get(f"/api/v1/workspaces/{ws_id}/facts").json()["data"]
    first_fact = facts[0]
    second_fact = facts[1]

    # 1. 禁止草稿越级直接签收
    illegal = client.patch(
        f"/api/v1/workspaces/{ws_id}/facts/{first_fact['id']}",
        json={"status": "client_signed", "signed_by": "王厂长"},
    )
    assert illegal.status_code == 400

    # 2. 编辑数值触发重算与版本号递增，再核验 -> 签收
    edited = client.patch(
        f"/api/v1/workspaces/{ws_id}/facts/{first_fact['id']}",
        json={"attribute": "粒度", "raw_value": "500目", "unit": "目", "status": "verified"},
    )
    assert edited.status_code == 200
    edited_data = edited.json()["data"]
    assert edited_data["version"] == 2
    assert edited_data["normalized_value"] == 25.0
    assert edited_data["normalized_unit"] == "micrometer"
    assert edited_data["status"] == "verified"

    # 缺签收人拦截
    no_signer = client.patch(
        f"/api/v1/workspaces/{ws_id}/facts/{first_fact['id']}",
        json={"status": "client_signed"},
    )
    assert no_signer.status_code == 400

    signed = client.patch(
        f"/api/v1/workspaces/{ws_id}/facts/{first_fact['id']}",
        json={"status": "client_signed", "signed_by": "张总"},
    )
    assert signed.status_code == 200
    assert signed.json()["data"]["status"] == "client_signed"
    assert signed.json()["data"]["signed_by"] == "张总"

    # 3. 人工新增已过期证书，扫描自动置为 expired 并进入预警
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    exp_fact_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/facts",
        json={
            "category": "certification",
            "subject": "森大硅藻土",
            "attribute": "旧版排污许可证",
            "raw_value": "PW-OLD-001",
            "source_doc_id": doc_id,
            "source_page": 2,
            "source_excerpt": "旧版排污许可证已过期",
            "expires_at": yesterday,
        },
    )
    assert exp_fact_resp.status_code == 201
    exp_fact_id = exp_fact_resp.json()["data"]["id"]

    # 第二条驳回，确保不进入确认单
    client.patch(
        f"/api/v1/workspaces/{ws_id}/facts/{second_fact['id']}",
        json={"status": "rejected"},
    )

    alerts_resp = client.get(f"/api/v1/workspaces/{ws_id}/facts/expiry-alerts")
    assert alerts_resp.status_code == 200
    alerts = alerts_resp.json()["data"]
    assert alerts["warn_days"] == get_config_bundle().settings.fact.cert_expiry_warn_days
    assert alerts["expired_count"] >= 1
    assert alerts["expiring_soon_count"] >= 1

    # 确认过期卡片状态已自动变为 expired
    all_facts_after = client.get(f"/api/v1/workspaces/{ws_id}/facts").json()["data"]
    exp_card = next(f for f in all_facts_after if f["id"] == exp_fact_id)
    assert exp_card["status"] == "expired"

    # 4. 导出确认单（HTML & Markdown）：只能包含 verified / client_signed（本例仅 first_fact 一条）
    html_export = client.post(
        f"/api/v1/workspaces/{ws_id}/facts/export-signoff",
        json={"format": "html"},
    )
    assert html_export.status_code == 200
    html_data = html_export.json()["data"]
    assert html_data["fact_count"] == 1
    assert Path(html_data["output_path"]).exists()
    assert "500目" in html_data["content"]
    assert "PW-OLD-001" not in html_data["content"]

    md_export = client.post(
        f"/api/v1/workspaces/{ws_id}/facts/export-signoff",
        json={"format": "markdown"},
    )
    assert md_export.status_code == 200
    md_data = md_export.json()["data"]
    assert md_data["fact_count"] == 1
    assert Path(md_data["output_path"]).exists()
    assert "《客户事实确认单》" in md_data["content"]

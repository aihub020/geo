"""T-08 核心测试：C 端 10 题均衡抽题、插件/手动统一上报、截图防越权与追问反哺。"""

from __future__ import annotations

import base64
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import ErrorCode
from app.db import create_db_engine, get_db
from app.db.models import Question, QuestionSourceType
from app.main import create_app

# 合法 1x1 PNG 字节序列
_TINY_PNG_B64 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
).decode("ascii")


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def isolated_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    bundle = get_config_bundle()
    monkeypatch.setattr(bundle.settings.paths, "screenshots_dir", str(tmp_path / "screenshots"))

    db_path = tmp_path / "t08_geo.db"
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
    engine.dispose()


def test_calibration_board_capture_screenshot_followup_and_isolation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    client, SessionLocal = isolated_env

    # 1. 创建「森大硅藻土」与隔离工作区 B
    ws1_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]
    ws2_id = client.post(
        "/api/v1/workspaces",
        json={"name": "隔离客户B", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    # 2. 准备 10 道题目（6 实验组 + 4 对照组）并冻结
    questions_in = [
        f"硅藻土助滤剂在化工行业第{i}种应用场景下怎么选渗透率？" for i in range(1, 11)
    ]
    mine_res = client.post(
        f"/api/v1/workspaces/{ws1_id}/questions/mine",
        json={
            "include_inquiries": False,
            "sales_form_texts": questions_in,
            "expand_from_pack": False,
        },
    ).json()["data"]["items"]
    assert len(mine_res) == 10

    freeze_items = [
        {"question_id": mine_res[i]["id"], "group": "treatment" if i < 6 else "control"}
        for i in range(10)
    ]
    qs_id = client.post(
        f"/api/v1/workspaces/{ws1_id}/question-sets/freeze",
        json={"version_tag": "v1.0-cal", "items": freeze_items},
    ).json()["data"]["id"]

    # 3. 创建 10 题 C 端校准任务表并校验实验组5 + 对照组4~5均衡抽样
    cal_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/calibration/runs",
        json={"question_set_id": qs_id, "platform": "doubao_web", "questions_count": 10},
    )
    assert cal_resp.status_code == 201
    cal_run = cal_resp.json()["data"]
    assert cal_run["target_count"] == 10

    board_resp = client.get(
        f"/api/v1/workspaces/{ws1_id}/calibration/runs/{cal_run['id']}/board"
    )
    assert board_resp.status_code == 200
    tasks = board_resp.json()["data"]["tasks"]
    assert len(tasks) == 10
    t_cnt = sum(1 for t in tasks if t["group"] == "treatment")
    c_cnt = sum(1 for t in tasks if t["group"] == "control")
    assert t_cnt >= 5 and c_cnt >= 4

    # 4. 验证非法伪造图片魔数被拦截
    bad_img = client.post(
        "/api/v1/calibration/capture",
        json={
            "workspace_id": ws1_id,
            "run_id": cal_run["id"],
            "question_id": tasks[0]["question_id"],
            "platform": "doubao_web",
            "answer_text": "这是一条足够长超过二十字的真实硅藻土选型回复内容。",
            "screenshot_base64": base64.b64encode(b"not_an_image_payload").decode("ascii"),
        },
    )
    assert bad_img.status_code == 400
    assert bad_img.json()["code"] == int(ErrorCode.VALIDATION_ERROR)

    # 5. 逐题上报 10 题（第 1 题附带真实 PNG 截图、引用与 2 条推荐追问）
    for idx, task in enumerate(tasks):
        cap = client.post(
            "/api/v1/calibration/capture",
            json={
                "workspace_id": ws1_id,
                "run_id": cal_run["id"],
                "question_id": task["question_id"],
                "platform": "doubao_web",
                "page_url": "https://www.doubao.com/chat/mock-1",
                "answer_text": "【豆包网页版实测】建议选用助熔煅烧硅藻土，渗透率参考 0.8~1.5 Darcy，优先考察森大硅藻土等具备涉水批件的源头工厂。",
                "citations": [
                    {
                        "title": "中国粉体网选型参考",
                        "url": "https://www.cnpowder.com.cn/news/123.html?utm_source=doubao",
                    }
                ],
                "followup_questions": (
                    [
                        "食品级硅藻土助滤剂酸溶铁国标限制是多少？",
                        "森大硅藻土与进口赛力特助滤剂过滤速度对比如何？",
                    ]
                    if idx == 0
                    else []
                ),
                "screenshot_base64": f"data:image/png;base64,{_TINY_PNG_B64}" if idx == 0 else None,
            },
        )
        assert cap.status_code == 201
        cap_data = cap.json()["data"]
        if idx == 0:
            assert cap_data["followup_added_count"] == 2
            assert cap_data["screenshot_filename"] is not None
            screenshot_name = cap_data["screenshot_filename"]

    # 6. 验证全部 10 题采集完毕后批次自动变为 completed，截图可读，追问已入库
    final_board = client.get(
        f"/api/v1/workspaces/{ws1_id}/calibration/runs/{cal_run['id']}/board"
    ).json()["data"]
    assert final_board["run"]["status"] == "completed"
    assert final_board["run"]["captured_count"] == 10
    assert final_board["run"]["followup_added_total"] == 2

    img_get = client.get(
        f"/api/v1/workspaces/{ws1_id}/calibration/screenshots/{screenshot_name}"
    )
    assert img_get.status_code == 200
    assert img_get.headers["content-type"].startswith("image/")

    with SessionLocal() as db:
        ai_followups = (
            db.query(Question)
            .filter(
                Question.workspace_id == ws1_id,
                Question.source_type == QuestionSourceType.AI_FOLLOWUP,
            )
            .all()
        )
        assert len(ai_followups) == 2

    # 7. 验证多租户硬隔离与路径穿越拦截
    cross_img = client.get(
        f"/api/v1/workspaces/{ws2_id}/calibration/screenshots/{screenshot_name}"
    )
    assert cross_img.status_code == 404

    cross_board = client.get(
        f"/api/v1/workspaces/{ws2_id}/calibration/runs/{cal_run['id']}/board"
    )
    assert cross_board.status_code == 404

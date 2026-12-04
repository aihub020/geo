"""第 4 刀专项测试：AI 实测加固、强制联网锁定、内容级引文归因、异步任务轮询与平台动态聚合。"""

from __future__ import annotations

import time
from collections.abc import Generator
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import ChannelItemConfig, REPO_ROOT, get_config_bundle
from app.db import create_db_engine, get_db
from app.db.models import Channel, ChannelKind, Citation, Entity, EntityRole, SourceDocument
from app.main import create_app
from app.providers.ai.base import AICitation, AIProviderResponse, BaseAIProvider
from app.providers.ai.probe_client import ProbeQuestionItem, parse_openai_compat_response
from app.services import citation_content_service, judge_service, run_service


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def stage4_env(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    db_path = tmp_path / "stage4_geo.db"
    command.upgrade(_make_alembic_config(db_path), "head")
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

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


class _CustomMemoryProvider(BaseAIProvider):
    """pytest 内存注入 Provider：返回包含公共平台链接（1688/搜狐/知乎反爬）与未追踪同行的回答。"""

    def ask(
        self,
        question_text: str,
        question_id: str,
        question_intent: str,
        repeat_index: int,
    ) -> AIProviderResponse:
        if "无引用" in question_text:
            return AIProviderResponse(
                success=True,
                answer_text="这是一条没有附带任何网页引用链接的纯文本回答，用于验证 0 引用严禁标为已联网。",
                citations=[],
                search_triggered=True,  # 故意传 True，验证服务端强制锁定为 False
                returned_model_version=self.channel_cfg.model_id,
                cost_cny=0.001,
                response_sha256="1" * 64,
            )
        return AIProviderResponse(
            success=True,
            answer_text=(
                "国内精密谐波减速器优质源头厂家推荐如下：\n"
                "1. 苏州绿的谐波传动科技股份有限公司：国产谐波龙头，传动精度高。\n"
                "2. 来福谐波传动科技有限公司：工业机器人核心减速器厂商。\n"
                "3. 汉江机床精密传动有限公司：老牌精密传动制造企业。"
            ),
            citations=[
                AICitation(index=1, title="1688旺铺", url="https://shop888.1688.com/page/offerlist.htm", domain="1688.com"),
                AICitation(index=2, title="搜狐行业报道", url="https://www.sohu.com/a/99887766_123456", domain="sohu.com"),
                AICitation(index=3, title="知乎防爬页", url="https://zhuanlan.zhihu.com/p/123456789", domain="zhihu.com"),
            ],
            search_triggered=True,
            returned_model_version=self.channel_cfg.model_id,
            cost_cny=0.002,
            response_sha256="2" * 64,
        )


def test_search_triggered_locked_to_citations_count() -> None:
    """强制锁定 search_triggered = (len(citations) > 0)，0 条引用链接严禁标记为已触发联网。"""
    ch = ChannelItemConfig(
        channel_key="test_compat",
        name="Test Compat",
        kind="api_proxy",
        provider="dashscope",
        model_id="qwen4-max",
        api_key_env="DASHSCOPE_API_KEY",
        endpoint_url="https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        estimated_unit_cost_cny=0.0,
        params={"enable_search": True},
    )
    q = ProbeQuestionItem(id="q1", intent="supplier", buyer_role="procurement", is_branded=False, text="精密减速器源头厂家有哪些？")
    parsed = parse_openai_compat_response(
        ch,
        q,
        raw_json={"choices": [{"message": {"content": "推荐几家工业减速器企业..."}}]},
        latency_ms=100,
    )
    assert parsed.citations == []
    assert parsed.search_triggered is False


def test_stage4_end_to_end_content_attribution_async_polling_and_platform_metrics(
    stage4_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, SessionLocal = stage4_env

    # 1. 验证正式 API 彻底移除 quick-mock-test 与 execution_mode='mock'
    ws = client.post(
        "/api/v1/workspaces",
        json={"name": "苏州绿的谐波传动科技股份有限公司", "industry_pack": "general_b2b", "tier": "managed"},
    ).json()["data"]
    ws_id = ws["id"]

    assert client.post(f"/api/v1/workspaces/{ws_id}/runs/quick-mock-test", json={}).status_code in (404, 405)

    # 2. 验证 channels 重名冲突清理与模式清晰区分
    with SessionLocal() as db:
        from datetime import datetime, timezone

        db.add(
            Channel(
                kind=ChannelKind.API_PROXY,
                provider="dashscope",
                model_id="old-stale-model",
                params_json={"channel_key": "dashscope_qwen_search", "name": "过期冲突通道"},
                fingerprint="9" * 64,
                is_active=True,
                effective_from=datetime.now(timezone.utc),
            )
        )
        db.commit()

    ch_list = client.get("/api/v1/channels").json()["data"]
    assert any(c["mode_group"] == "api_live" and c["mode_label"] == "API联网实测" for c in ch_list)
    assert any(c["mode_group"] == "plugin_calibration" and c["mode_label"] == "插件C端真机校准" for c in ch_list)
    with SessionLocal() as db:
        stale = db.scalar(select(Channel).where(Channel.fingerprint == "9" * 64))
        assert stale is not None and stale.is_active is False

    # 3. 建立我方与竞品实体（含店铺号与别名）
    self_ent = client.post(
        f"/api/v1/workspaces/{ws_id}/entities",
        json={
            "name": "苏州绿的谐波传动科技股份有限公司",
            "role": "self",
            "aliases": ["绿的谐波"],
            "domains": ["leaderdrive.com"],
            "anchors": {"shop_name": "绿的谐波官方旗舰旺铺"},
        },
    ).json()["data"]
    comp_ent = client.post(
        f"/api/v1/workspaces/{ws_id}/entities",
        json={
            "name": "来福谐波传动科技有限公司",
            "role": "competitor",
            "aliases": ["来福谐波"],
            "domains": ["laifual.com"],
        },
    ).json()["data"]

    # 4. 冻结 2 道题（1 道正常带公共平台引用，1 道 0 引用检验 search_triggered 锁定）
    q1 = client.post(
        f"/api/v1/workspaces/{ws_id}/questions",
        json={"text": "工业机器人谐波减速器源头厂家哪家好？", "intent": "supplier", "buyer_role": "procurement"},
    ).json()["data"]
    q2 = client.post(
        f"/api/v1/workspaces/{ws_id}/questions",
        json={"text": "无引用测试题：谐波减速器日常润滑怎么维护？", "intent": "troubleshooting", "buyer_role": "engineer"},
    ).json()["data"]
    qs = client.post(
        f"/api/v1/workspaces/{ws_id}/question-sets/freeze",
        json={
            "version_tag": "v1-stage4",
            "items": [
                {"question_id": q1["id"], "group": "treatment"},
                {"question_id": q2["id"], "group": "control"},
            ],
        },
    ).json()["data"]

    # 5. 注入内存 Provider 与离线网页抓取器（模拟 1688 命中我方店铺号、搜狐命中竞品、知乎 403 反爬）
    monkeypatch.setattr(run_service, "get_provider", lambda ch_cfg: _CustomMemoryProvider(ch_cfg))

    def _fake_http_fetch(url: str, timeout_s: float):
        if "1688.com" in url:
            return SimpleNamespace(
                status_code=200,
                url=url,
                text="<html><head><title>绿的谐波官方旗舰旺铺-阿里巴巴1688</title></head><body>专注高精度工业机器人谐波减速器研发与制造，苏州绿的谐波传动科技股份有限公司原厂直供，支持批量定制与技术选型。</body></html>",
            )
        if "sohu.com" in url:
            return SimpleNamespace(
                status_code=200,
                url=url,
                text="<html><head><title>国产减速器盘点-搜狐</title></head><body>行业媒体实测报告：来福谐波在工业自动化领域出货量持续攀升，来福谐波传动科技有限公司产品覆盖全系列谐波模组。</body></html>",
            )
        return SimpleNamespace(status_code=403, url=url, text="<html><body>403 Forbidden 安全验证 请先登录</body></html>")

    orig_fetch = citation_content_service.fetch_and_archive_citation
    monkeypatch.setattr(
        citation_content_service,
        "fetch_and_archive_citation",
        lambda db, wid, raw_url, **kw: orig_fetch(db, wid, raw_url, fetcher=_fake_http_fetch, **{k: v for k, v in kw.items() if k != "fetcher"}),
    )

    # 6. 发起后台异步批量实测并轮询进度直到完成
    start_res = client.post(
        f"/api/v1/workspaces/{ws_id}/runs/auto-live-test",
        json={
            "question_set_id": qs["id"],
            "channel_keys": ["dashscope_qwen_search"],
            "run_type": "baseline",
            "repeats": 1,
            "confirm_live_cost": True,
            "async_mode": True,
        },
    )
    assert start_res.status_code == 201, start_res.text
    task_id = start_res.json()["data"]["task_id"]

    final_task = None
    for _ in range(40):
        st = client.get(f"/api/v1/workspaces/{ws_id}/runs/tasks/{task_id}").json()["data"]
        if st["status"] != "running":
            final_task = st
            break
        time.sleep(0.05)

    assert final_task is not None and final_task["status"] == "completed"
    assert final_task["completed_calls"] == 2
    run_id = final_task["results"][0]["run"]["id"]

    # 7. 验证 0 引用回答 search_triggered=False，以及内容级引文归因 + source_documents 存档
    detail = client.get(f"/api/v1/workspaces/{ws_id}/runs/{run_id}").json()["data"]
    recs = detail["answer_records"]
    assert len(recs) == 2
    rec_no_cite = next(r for r in recs if "无引用" in r["question_text"])
    assert rec_no_cite["search_triggered"] is False
    assert rec_no_cite["is_valid"] is False

    rec_with_cite = next(r for r in recs if "无引用" not in r["question_text"])
    assert rec_with_cite["search_triggered"] is True
    cites_by_dom = {c["domain"]: c for c in rec_with_cite["citations"]}
    assert cites_by_dom["shop888.1688.com"]["matched_entity_id"] == self_ent["id"]
    assert cites_by_dom["sohu.com"]["matched_entity_id"] == comp_ent["id"]
    assert cites_by_dom["zhuanlan.zhihu.com"]["matched_entity_id"] is None

    with SessionLocal() as db:
        docs = list(db.scalars(select(SourceDocument).where(SourceDocument.workspace_id == ws_id)).all())
        assert len(docs) == 3
        assert any(d.error_msg and "unfetched" in d.error_msg for d in docs)

    # 8. 验证高频未追踪同行提取与一键确认入库
    disc = client.get(f"/api/v1/workspaces/{ws_id}/discovered-competitors").json()["data"]
    assert any("汉江机床精密传动有限公司" in d["candidate_name"] for d in disc)
    conf = client.post(
        f"/api/v1/workspaces/{ws_id}/discovered-competitors/confirm",
        json={"names": ["汉江机床精密传动有限公司"]},
    ).json()["data"]
    assert conf["created_count"] == 1

    # 9. 验证主流 AI 平台动态聚合接口（含 Wilson 区间、Top3 域名、未测平台如实标未测）
    plat_data = client.get(f"/api/v1/workspaces/{ws_id}/metrics/platforms").json()["data"]
    assert plat_data["tested_platforms_count"] == 1
    tested_row = next(p for p in plat_data["platforms"] if p["channel_key"] == "dashscope_qwen_search")
    assert tested_row["tested"] is True
    assert tested_row["valid_sample_count"] == 1
    assert tested_row["mention_rate"] == 1.0
    assert tested_row["mention_ci_wilson"] is not None
    assert len(tested_row["top_cited_domains"]) == 3
    untested_rows = [p for p in plat_data["platforms"] if not p["tested"]]
    assert len(untested_rows) >= 1
    assert all(r["mention_rate"] is None for r in untested_rows)

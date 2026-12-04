"""临时验收脚本：用真实数据库副本跑一次一键诊断内置 AI 快检，核对四块内容。"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

REPO = Path(r"E:/GEO")
sys.path.insert(0, str(REPO / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.db import create_db_engine, get_db  # noqa: E402
from app.main import create_app  # noqa: E402

WS_ID = "7833c85b-065f-4da1-897f-c4ff44b7c926"
src = REPO / "data" / "geo.db"
dst = Path(r"C:/Users/a/AppData/Local/Temp/geo_verify.db")
shutil.copyfile(src, dst)

engine = create_db_engine(f"sqlite:///{dst.as_posix()}")
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _override_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


app = create_app()
app.dependency_overrides[get_db] = _override_db

with TestClient(app) as client:
    before = client.get(f"/api/v1/workspaces/{WS_ID}/reports/grab-order")
    b = before.json()["data"]
    print("== 探测前 ==")
    print("block1.ran:", b["block1_ai_recommendations"]["probe"]["ran"])
    print("block1.verdict:", b["block1_ai_recommendations"]["verdict_text"])
    print("block2.strengths:", json.dumps(b["block2_enterprise_reality"]["strengths"], ensure_ascii=False))
    print("block2.gaps:", json.dumps(b["block2_enterprise_reality"]["gaps"], ensure_ascii=False))
    print("block3.items:", [i["keyword"] for i in b["block3_market_opportunities"]["items"]])
    print("block4:", [c["title"] for c in b["block4_diagnosis_conclusions"]])

    probe = client.post(
        f"/api/v1/workspaces/{WS_ID}/diagnostic-probe",
        json={"confirm_live_cost": True, "max_questions": 3},
    )
    print("\n== 快检返回 ==")
    print(probe.status_code)
    pdata = probe.json()["data"]
    print(json.dumps({k: pdata.get(k) for k in ("ran", "status", "channel_name", "question_texts", "discovered_competitors", "message")}, ensure_ascii=False, indent=1))

    after = client.get(f"/api/v1/workspaces/{WS_ID}/reports/grab-order")
    a = after.json()["data"]
    b1 = a["block1_ai_recommendations"]
    b2 = a["block2_enterprise_reality"]
    b3 = a["block3_market_opportunities"]
    b4 = a["block4_diagnosis_conclusions"]
    print("\n== 探测后块 1 ==")
    print("total:", b1["total_samples"], "self_mentioned:", b1["self_mentioned_count"])
    print("verdict:", b1["verdict_text"])
    for q in b1["self_quotes"]:
        print("-", q["question_kind"], "|", q["question_text"], "| mentioned:", q["is_self_mentioned"], "| cites:", len(q["citations"]))
        print("  原话:", (q["answer_excerpt"] or "")[:120].replace("\n", " "))
    print("同行:", [(r["name"], r["mention_count"], r["recommend_count"], r["feature_tags"]) for r in b1["ai_mentioned_competitors"]])
    print("\n== 块 2 ==")
    print("strengths:", json.dumps(b2["strengths"], ensure_ascii=False))
    print("gaps:", json.dumps(b2["gaps"], ensure_ascii=False))
    print("edges:", [(e["name"], e["why_ai_prefers"]) for e in b2["competitor_edges"]])
    print("cited_pages:", [(p["platform_label"], p["domain"]) for p in b2["cited_pages"]])
    print("citation_gap:", b2["citation_gap_note"])
    print("\n== 块 3 ==")
    print("market:", json.dumps(b3["market_summary"], ensure_ascii=False))
    for it in b3["items"]:
        print("-", it["keyword"], "|", it["kind_label"], "|", it["ai_coverage_label"])
    print("\n== 块 4 ==")
    for c in b4:
        print(c["no"], c["title"], "||", c["basis"])
    print("\n== 一致性 ==")
    print("rival_count==len(competitors):", b3["market_summary"]["rival_count"], len(b1["ai_mentioned_competitors"]))
    print("block4 len:", len(b4))
    print("block3 含百度链接:", any("baidu.com" in i["keyword"] for i in b3["items"]))
    print("block3 含拼接长词:", any(" · " in i["keyword"] for i in b3["items"]))

    html_res = client.get(f"/api/v1/workspaces/{WS_ID}/reports/grab-order/html")
    html = html_res.text
    print("\n== HTML ==", html_res.status_code, len(html))
    print("baidu s?wd 出现:", "baidu.com/s?wd=" in html)
    print("含四块标题:", all(t in html for t in ("一、企业现在在 AI 里是什么位置", "二、企业优势与短板", "三、市场格局与蓝海参考", "四、三条诊断判断")))

engine.dispose()
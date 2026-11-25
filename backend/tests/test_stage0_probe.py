"""T-01 核心测试：硅藻土 20 题题库校验、百炼引用解析、密钥脱敏、模拟规格书解析与报告生成。

严格遵守 AGENTS.md：零付费 API 调用，全部使用本地模拟响应测试真实解析与计费逻辑。
"""

from pathlib import Path

from app.core.config import load_config_bundle, resolve_project_path
from app.providers.ai.probe_client import (
    get_real_api_key,
    load_probe_questions,
    parse_dashscope_response,
    sanitize_secrets,
)
from app.providers.parse.doc_probe import probe_sample_documents
from scripts.stage0_probe import execute_stage0_probe


def test_diatomite_20_probe_questions_schema() -> None:
    """验证 20 道硅藻土真实采购测试题完整覆盖 6 大意图。"""
    q_path = resolve_project_path("config/industry_packs/diatomite/probe_questions.yaml")
    bank = load_probe_questions(q_path)

    assert bank.pack_id == "diatomite"
    assert len(bank.questions) == 20
    intents = {q.intent for q in bank.questions}
    assert intents == {
        "selection",
        "comparison",
        "troubleshooting",
        "supplier",
        "pricing",
        "compliance",
    }


def test_dashscope_citation_extraction_and_secret_redaction(monkeypatch) -> None:
    """验证阿里云百炼原生 search_info.search_results 引用提取、Token 计费与密钥脱敏。"""
    # 1. 验证占位符 Key 被正确识别为未配置
    monkeypatch.setenv("DASHSCOPE_API_KEY", "your_dashscope_api_key_here")
    assert get_real_api_key("DASHSCOPE_API_KEY") is None

    bundle = load_config_bundle()
    dashscope_ch = next(
        ch for ch in bundle.channels.channels if ch.channel_key == "dashscope_qwen_search"
    )
    q_bank = load_probe_questions(
        resolve_project_path("config/industry_packs/diatomite/probe_questions.yaml")
    )

    fake_secret = "sk-real-secret-bailian-99887766"
    mock_dashscope_raw = {
        "request_id": "req-12345",
        "debug_auth": f"Bearer {fake_secret}",
        "output": {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": "啤酒澄清过滤通常选用渗透率 0.1~1.5 Darcy 的食品级硅藻土助滤剂[1][2]。",
                    },
                }
            ],
            "search_info": {
                "search_results": [
                    {
                        "index": 1,
                        "title": "啤酒硅藻土过滤工艺选型指南 - 中国粉体网",
                        "url": "https://www.cnpowder.com.cn/news/12345.html",
                    },
                    {
                        "index": 2,
                        "title": "硅藻土助滤剂行业标准解读",
                        "url": "https://b2b.baidu.com/item/67890",
                    },
                ]
            },
        },
        "usage": {
            "input_tokens": 500,
            "output_tokens": 500,
        },
    }

    parsed = parse_dashscope_response(
        channel=dashscope_ch,
        question=q_bank.questions[0],
        raw_json=mock_dashscope_raw,
        latency_ms=850,
        known_secrets=[fake_secret],
    )

    assert parsed.success is True
    assert parsed.search_triggered is True
    assert len(parsed.citations) == 2
    assert parsed.citations[0].domain == "cnpowder.com.cn"
    assert parsed.citations[1].domain == "b2b.baidu.com"
    # 500/1000 * 0.0008 + 500/1000 * 0.0020 = 0.0004 + 0.0010 = 0.0014 元
    assert parsed.cost_cny == 0.0014

    # 验证落盘原始 JSON 中绝不残留真实密钥
    dumped_str = str(parsed.sanitized_raw_response)
    assert fake_secret not in dumped_str
    assert sanitize_secrets(f"token={fake_secret}", [fake_secret]) == "token=[REDACTED]"


def test_synthetic_diatomite_doc_probe_and_dry_run_pipeline(tmp_path: Path) -> None:
    """验证无真实客户画册时自动生成硅藻土模拟规格书解析表格，并完整产出实测报告。"""
    sample_dir = tmp_path / "sample_docs"
    docs = probe_sample_documents(sample_dir)

    assert len(docs) == 1
    assert docs[0].is_synthetic_sample is True
    assert docs[0].status == "parsed"
    assert docs[0].table_count == 1
    assert "渗透率 (Darcy)" in docs[0].extracted_tables[0].headers
    assert "酸溶铁 (mg/kg)" in docs[0].extracted_tables[0].headers

    report_file = tmp_path / "channel_report.md"
    ai_fix = tmp_path / "ai_fix.json"
    doc_fix = tmp_path / "doc_fix.json"

    summary = execute_stage0_probe(
        limit=3,
        dry_run=True,
        dotenv_path=tmp_path / "nonexistent.env",
        sample_docs_dir=sample_dir,
        ai_fixture_path=ai_fix,
        doc_fixture_path=doc_fix,
        report_output_path=report_file,
    )

    assert summary["parsed_docs"] == 1
    assert report_file.exists()
    report_content = report_file.read_text(encoding="utf-8")
    assert "阿里云百炼 · 千问联网代理" in report_content
    assert "300次采样预估总费" in report_content
    assert "simulated_diatomite_datasheet.docx" in report_content

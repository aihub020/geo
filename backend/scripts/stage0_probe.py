"""阶段 0 多通道 API 与硅藻土资料解析一键实测脚本（T-01）。

用法示例：
1. 真实测试已配置 Key 的通道（如已在 .env 填入百炼 DASHSCOPE_API_KEY）：
   python backend/scripts/stage0_probe.py
2. 快速省钱冒烟（只跑前 5 题）：
   python backend/scripts/stage0_probe.py --limit 5
3. 纯离线模拟演练（无需任何 Key，验证全流程与报告格式）：
   python backend/scripts/stage0_probe.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import AppConfigBundle, load_config_bundle, resolve_project_path  # noqa: E402
from app.providers.ai.probe_client import (  # noqa: E402
    ProbeAnswerResult,
    ProbeQuestionItem,
    build_simulated_result,
    call_live_channel,
    get_real_api_key,
    load_dotenv_into_environ,
    load_probe_questions,
)
from app.providers.parse.doc_probe import (  # noqa: E402
    DocumentProbeResult,
    dump_parsed_docs_fixture,
    probe_sample_documents,
)


def render_channel_report(
    bundle: AppConfigBundle,
    questions: list[ProbeQuestionItem],
    channel_status_rows: list[dict[str, str]],
    results: list[ProbeAnswerResult],
    doc_results: list[DocumentProbeResult],
    is_dry_run: bool,
) -> str:
    """生成面向非技术业务负责人的白话版《阶段 0 通道与资料解析实测报告》。"""
    now_str = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    mode_badge = (
        "⚠️ **当前为离线模拟演练模式（`--dry-run`）**：以下接口数据为模拟样本，填入 `.env` 中的真实百炼 Key 后重跑即可替换为真实实测数据。"
        if is_dry_run
        else "✅ **真实 API 联网实测模式**：已使用本地 `.env` 中配置的真实密钥完成在线请求与计费统计。"
    )

    # 汇总全部抓到的引用域名排行
    domain_counter: Counter[str] = Counter()
    for res in results:
        for cit in res.citations:
            if cit.domain:
                domain_counter[cit.domain] += 1

    lines: list[str] = [
        "# 阶段 0 · 大模型通道联网引用与资料解析实测报告（T-01）",
        "",
        f"- **生成时间**：{now_str}",
        f"- **测试行业包**：{bundle.industry_packs['diatomite'].name}（`diatomite`）",
        f"- **本次实测题数**：{len(questions)} 题",
        f"- **运行模式说明**：{mode_badge}",
        "",
        "---",
        "",
        "## 一、各采集通道连通性、引用能力与真实成本汇总",
        "",
        "> 💡 **老板看数指南**：重点看两件事——① **平均返回参考网页数**（大于 0 说明该接口能直接告诉我们 AI 抄了哪个网站，这是我们后续铺稿的靶心）；② **标准体检报告预估总成本**（按 60 题 × 重复 5 次 = 300 次调用测算，确认远低于快速体检 ≤10 元 / 深度 ≤50 元的成本红线）。",
        "",
        "| 通道名称 | 状态 | 成功题数 | 联网返回引用率 | 平均每题引用网页数 | 平均响应耗时 | 单题实测均价 | 300次采样预估总费 |",
        "|---|---|---|---|---|---|---|---|",
    ]

    for row in channel_status_rows:
        lines.append(
            f"| {row['name']} | {row['status']} | {row['success_ratio']} | "
            f"{row['search_rate']} | {row['avg_citations']} | {row['avg_latency']} | "
            f"{row['avg_unit_cost']} | {row['est_300_cost']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 二、AI 回答硅藻土问题时最爱引用的网站排名（Top 10 信源靶心）",
            "",
        ]
    )

    if domain_counter:
        lines.extend(
            [
                "| 排名 | 被 AI 引用的网站域名 | 命中次数 | 对我们的业务指导意义 |",
                "|---|---|---|---|",
            ]
        )
        for rank, (dom, cnt) in enumerate(domain_counter.most_common(10), start=1):
            lines.append(
                f"| 第 {rank} 名 | `{dom}` | {cnt} 次 | 高频信源靶点，优先排查我方客户在该平台是否有准确资料 |"
            )
    else:
        lines.append("> 本轮暂无联网引用域名返回（请确认已配置支持联网引用的通道 Key，如阿里云百炼 `DASHSCOPE_API_KEY`）。")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 三、目标企业「森大硅藻土」相关性与同行卡位摸底（关键业务洞察）",
            "",
        ]
    )

    bench = bundle.industry_packs["diatomite"].benchmark_enterprise
    target_name = bench.brand_name if bench else "森大硅藻土"
    target_aliases = bench.aliases if bench else ["森大", "森大硅藻土"]
    competitors = bench.sample_competitors if bench else []

    ok_all = [r for r in results if r.success]
    mentioned_records = [
        r for r in ok_all if any(alias in r.answer_text for alias in target_aliases)
    ]
    supplier_records = [r for r in ok_all if r.question_intent == "supplier"]

    if ok_all:
        mention_pct = len(mentioned_records) / len(ok_all) * 100.0
        lines.append(
            f"- **检测目标企业**：**{target_name}**（识别别名：{'、'.join(target_aliases)}）"
        )
        lines.append(
            f"- **整体提及率**：在全部 {len(ok_all)} 道行业采购与技术题中，共被提及 **{len(mentioned_records)} 题（{mention_pct:.1f}%）**；"
            f"在 {len(supplier_records)} 道直接「找源头厂家」商机题中命中 **{sum(1 for r in supplier_records if r in mentioned_records)} / {len(supplier_records)} 题**。"
        )
        lines.append("")
        if supplier_records:
            lines.extend(
                [
                    "| 题号 | 找厂家商机问题 | 「森大硅藻土」是否上榜 | 同场抢位的主要同行厂家 | 支撑推荐的引用网站 |",
                    "|---|---|---|---|---|",
                ]
            )
            for sr in supplier_records:
                hit_flag = "✅ 已上榜" if sr in mentioned_records else "❌ 未上榜（空白流失）"
                hit_comps = [c for c in competitors if c in sr.answer_text]
                comp_str = "、".join(hit_comps) if hit_comps else "见回答正文"
                dom_str = "、".join(dict.fromkeys(c.domain for c in sr.citations[:4] if c.domain))
                lines.append(
                    f"| {sr.question_id} | {sr.question_text} | {hit_flag} | {comp_str} | `{dom_str}` |"
                )
            lines.append("")

    lines.extend(
        [
            "---",
            "",
            "## 四、找厂家商机题与技术题实测抽样明细",
            "",
        ]
    )

    # 优先展示全部 supplier 找厂家题 + 前 2 道技术选型题，直观呈现企业相关性
    prioritized_samples = supplier_records + [
        r for r in ok_all if r.question_intent != "supplier"
    ][:2]
    ok_samples = prioritized_samples[:6]
    if not ok_samples:
        lines.append("> 暂无成功返回样本。请检查 `.env` 中的 API Key 是否填写正确且账户有可用额度。")
    else:
        for sample in ok_samples:
            preview = sample.answer_text.replace("\n", " ").strip()[:180]
            lines.append(f"### [{sample.question_id}] {sample.question_text}")
            lines.append(f"- **测试通道**：{sample.channel_name}（耗时 {sample.latency_ms} ms，单题花费 ¥{sample.cost_cny:.4f}）")
            lines.append(f"- **回答摘要**：{preview}...")
            if sample.citations:
                lines.append("- **抓到的真实参考网页（前 3 条）**：")
                for cit in sample.citations[:3]:
                    title_part = cit.title or cit.domain
                    lines.append(f"  - [{title_part}]({cit.url})")
            else:
                lines.append("- **抓到的参考网页**：无（该通道未返回结构化引用字段）")
            lines.append("")

    lines.extend(
        [
            "---",
            "",
            "## 五、产品参数表与资料解析链路验证",
            "",
            "> 说明：在尚未签约真实硅藻土客户、暂无企业私密 PDF 画册阶段，系统自动使用内置的《模拟硅藻土技术规格书》验证多牌号参数表格（渗透率 Darcy、目数、SiO2、全铁与酸溶铁）抽取能力；后续拿到真实企业 PDF 画册只需放入 `data/sample_docs/` 目录重跑即可。",
            "",
            "| 文件名 | 样本类型 | 使用解析器 | 解析状态 | 耗时 | 识别表格数 | 提取出的表头字段预览 |",
            "|---|---|---|---|---|---|---|",
        ]
    )

    for doc in doc_results:
        sample_tag = "内置模拟规格书" if doc.is_synthetic_sample else "真实企业文档"
        header_preview = (
            "、".join(doc.extracted_tables[0].headers[:6])
            if doc.extracted_tables
            else doc.note
        )
        lines.append(
            f"| `{doc.filename}` | {sample_tag} | `{doc.parser_used}` | {doc.status} | "
            f"{doc.elapsed_ms} ms | {doc.table_count} 张表 | {header_preview} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 六、C 端网页 / 手机 App 手动抽查核对表（选填）",
            "",
            "为了直观感受「API 接口返回的答案」与「客户自己在手机豆包 / 通义千问 App 里看到的答案」有多大差异，你可以随手复制下面 3 道题去网页端搜一下对比：",
            "",
            "| 题号 | 建议随手抽查的问题 | API 端是否返回参考网页 | 你在网页/App 看到的推荐厂家或差异备注 |",
            "|---|---|---|---|",
        ]
    )
    for q in questions[:3]:
        lines.append(f"| {q.id} | {q.text} | 待核对上表 | （可在此手填备注） |")

    lines.append("")
    return "\n".join(lines)


def execute_stage0_probe(
    limit: int = 20,
    dry_run: bool = False,
    dotenv_path: Path | None = None,
    sample_docs_dir: Path | None = None,
    ai_fixture_path: Path | None = None,
    doc_fixture_path: Path | None = None,
    report_output_path: Path | None = None,
) -> dict[str, int]:
    """执行阶段 0 完整摸底流水线并输出报告与脱敏 fixtures。"""
    load_dotenv_into_environ(dotenv_path or (REPO_ROOT / ".env"))
    bundle = load_config_bundle()

    q_file = resolve_project_path("config/industry_packs/diatomite/probe_questions.yaml")
    bank = load_probe_questions(q_file)
    selected_questions = bank.questions[: max(1, limit)]

    pack = bundle.industry_packs["diatomite"]
    sample_domains = [p.domain for p in pack.platforms.b2b[:3]]

    api_channels = [ch for ch in bundle.channels.channels if ch.kind == "api_proxy" and ch.is_active]

    configured_keys: dict[str, str] = {}
    for ch in api_channels:
        real_key = get_real_api_key(ch.api_key_env)
        if real_key:
            configured_keys[ch.channel_key] = real_key

    # 若未显式开启 dry_run，但没有任何一个真实 Key，自动降级为模拟演练并给出清晰提示
    effective_dry_run = dry_run or (len(configured_keys) == 0)

    all_results: list[ProbeAnswerResult] = []
    channel_rows: list[dict[str, str]] = []

    timeout_s = float(bundle.settings.crawl.timeout_s * 6)
    with httpx.Client(timeout=timeout_s) as http_client:
        for ch in api_channels:
            api_key = configured_keys.get(ch.channel_key)
            if not api_key and not effective_dry_run:
                channel_rows.append(
                    {
                        "name": ch.name,
                        "status": f"⏭️ 未配置 `{ch.api_key_env}`（已跳过）",
                        "success_ratio": "-",
                        "search_rate": "-",
                        "avg_citations": "-",
                        "avg_latency": "-",
                        "avg_unit_cost": "-",
                        "est_300_cost": "-",
                    }
                )
                continue

            ch_results: list[ProbeAnswerResult] = []
            for q in selected_questions:
                if effective_dry_run and not api_key:
                    res = build_simulated_result(ch, q, sample_domains)
                else:
                    assert api_key is not None
                    res = call_live_channel(http_client, ch, api_key, q)
                ch_results.append(res)
                all_results.append(res)

            ok_list = [r for r in ch_results if r.success]
            total_cnt = len(ch_results)
            ok_cnt = len(ok_list)

            if ok_cnt == 0:
                first_err = ch_results[0].error_message if ch_results else "未知错误"
                channel_rows.append(
                    {
                        "name": ch.name,
                        "status": f"❌ 调用失败（{first_err[:40]}）",
                        "success_ratio": f"0 / {total_cnt}",
                        "search_rate": "0%",
                        "avg_citations": "0",
                        "avg_latency": "-",
                        "avg_unit_cost": "-",
                        "est_300_cost": "-",
                    }
                )
            else:
                search_rate = sum(1 for r in ok_list if r.search_triggered) / ok_cnt * 100.0
                avg_cit = sum(len(r.citations) for r in ok_list) / ok_cnt
                avg_lat = sum(r.latency_ms for r in ok_list) / ok_cnt
                avg_cost = sum(r.cost_cny for r in ok_list) / ok_cnt
                status_label = "🧪 模拟演练通过" if ok_list[0].is_simulated else "✅ 真实连通"
                channel_rows.append(
                    {
                        "name": ch.name,
                        "status": status_label,
                        "success_ratio": f"{ok_cnt} / {total_cnt}",
                        "search_rate": f"{search_rate:.0f}%",
                        "avg_citations": f"{avg_cit:.1f} 条",
                        "avg_latency": f"{avg_lat:.0f} ms",
                        "avg_unit_cost": f"¥{avg_cost:.4f}",
                        "est_300_cost": f"¥{avg_cost * 300:.2f}",
                    }
                )

    docs_dir = sample_docs_dir or (REPO_ROOT / "data" / "sample_docs")
    doc_results = probe_sample_documents(docs_dir)

    ai_fix_file = ai_fixture_path or (BACKEND_DIR / "tests" / "fixtures" / "stage0_ai_responses.json")
    ai_fix_file.parent.mkdir(parents=True, exist_ok=True)
    ai_fix_file.write_text(
        json.dumps(
            {
                "is_dry_run": effective_dry_run,
                "records": [r.model_dump() for r in all_results],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    doc_fix_file = doc_fixture_path or (BACKEND_DIR / "tests" / "fixtures" / "stage0_parsed_docs.json")
    dump_parsed_docs_fixture(doc_results, doc_fix_file)

    report_md = render_channel_report(
        bundle=bundle,
        questions=selected_questions,
        channel_status_rows=channel_rows,
        results=all_results,
        doc_results=doc_results,
        is_dry_run=effective_dry_run,
    )
    rep_file = report_output_path or (REPO_ROOT / "docs" / "channel_report.md")
    rep_file.parent.mkdir(parents=True, exist_ok=True)
    rep_file.write_text(report_md, encoding="utf-8")

    return {
        "configured_live_channels": len(configured_keys),
        "total_ai_records": len(all_results),
        "parsed_docs": len(doc_results),
    }


def regenerate_report_from_local_fixture() -> None:
    """纯离线模式：仅读取本地已保存的 stage0_ai_responses.json 重新生成报告，绝不发起任何在线 AI 请求。"""
    bundle = load_config_bundle()
    q_file = resolve_project_path("config/industry_packs/diatomite/probe_questions.yaml")
    bank = load_probe_questions(q_file)

    ai_fix_file = BACKEND_DIR / "tests" / "fixtures" / "stage0_ai_responses.json"
    raw_fix = json.loads(ai_fix_file.read_text(encoding="utf-8"))
    is_dry_run = bool(raw_fix.get("is_dry_run", False))
    records = [ProbeAnswerResult.model_validate(item) for item in raw_fix.get("records", [])]

    used_q_ids = {r.question_id for r in records}
    selected_questions = [q for q in bank.questions if q.id in used_q_ids] or bank.questions

    api_channels = [ch for ch in bundle.channels.channels if ch.kind == "api_proxy" and ch.is_active]
    channel_rows: list[dict[str, str]] = []
    for ch in api_channels:
        ch_results = [r for r in records if r.channel_key == ch.channel_key and r.success]
        if not ch_results:
            channel_rows.append(
                {
                    "name": ch.name,
                    "status": f"⏭️ 未配置 `{ch.api_key_env}`（已跳过）",
                    "success_ratio": "-",
                    "search_rate": "-",
                    "avg_citations": "-",
                    "avg_latency": "-",
                    "avg_unit_cost": "-",
                    "est_300_cost": "-",
                }
            )
        else:
            cnt = len(ch_results)
            search_rate = sum(1 for r in ch_results if r.search_triggered) / cnt * 100.0
            avg_cit = sum(len(r.citations) for r in ch_results) / cnt
            avg_lat = sum(r.latency_ms for r in ch_results) / cnt
            avg_cost = sum(r.cost_cny for r in ch_results) / cnt
            channel_rows.append(
                {
                    "name": ch.name,
                    "status": "🧪 模拟演练通过" if ch_results[0].is_simulated else "✅ 真实连通",
                    "success_ratio": f"{cnt} / {cnt}",
                    "search_rate": f"{search_rate:.0f}%",
                    "avg_citations": f"{avg_cit:.1f} 条",
                    "avg_latency": f"{avg_lat:.0f} ms",
                    "avg_unit_cost": f"¥{avg_cost:.4f}",
                    "est_300_cost": f"¥{avg_cost * 300:.2f}",
                }
            )

    doc_results = probe_sample_documents(REPO_ROOT / "data" / "sample_docs")
    report_md = render_channel_report(
        bundle=bundle,
        questions=selected_questions,
        channel_status_rows=channel_rows,
        results=records,
        doc_results=doc_results,
        is_dry_run=is_dry_run,
    )
    (REPO_ROOT / "docs" / "channel_report.md").write_text(report_md, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="阶段 0 多通道 API 与硅藻土资料解析实测探针")
    parser.add_argument("--limit", type=int, default=20, help="每个通道实测的硅藻土题目数量（默认全部 20 题）")
    parser.add_argument("--dry-run", action="store_true", help="强制使用离线模拟演练模式（不消耗 API 额度）")
    parser.add_argument("--from-fixture", action="store_true", help="纯离线从本地已有存证文件重绘报告（0 次 API 调用）")
    args = parser.parse_args()

    if args.from_fixture:
        regenerate_report_from_local_fixture()
        print("[T-01 离线重绘完成] 未调用任何 AI 接口，已更新 docs/channel_report.md")
        return

    summary = execute_stage0_probe(limit=args.limit, dry_run=args.dry_run)
    print(
        f"[T-01 探针完成] 已配置真实通道数: {summary['configured_live_channels']} | "
        f"采集记录数: {summary['total_ai_records']} | "
        f"解析文档数: {summary['parsed_docs']} | "
        "报告已输出至 docs/channel_report.md"
    )


if __name__ == "__main__":
    main()

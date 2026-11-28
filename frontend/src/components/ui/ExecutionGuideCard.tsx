import React from "react";
import type { AdminTabKey, NavKey } from "../../config/navigationConfig";

export interface ExecutionProgress {
  hasRuns: boolean;
  hasFacts: boolean;
  hasAssets: boolean;
  hasDirectoryOnline: boolean;
  hasActions: boolean;
  hasRetest: boolean;
}

interface ExecutionGuideCardProps {
  progress: ExecutionProgress;
  onNavigate: (key: NavKey) => void;
  onOpenAdmin: (tab: AdminTabKey) => void;
  onOpenCostConfirm: () => void;
}

export const ExecutionGuideCard: React.FC<ExecutionGuideCardProps> = ({
  progress,
  onNavigate,
  onOpenAdmin,
  onOpenCostConfirm,
}) => {
  const steps: Array<{
    no: string;
    title: string;
    done: boolean;
    hint: string;
    actionLabel: string;
    onAction: () => void;
  }> = [
    {
      no: "1",
      title: "基线摸底与找缺口",
      done: progress.hasRuns,
      hint: progress.hasRuns
        ? "已有真实 AI 采样数据，可看诊断与幻觉排雷"
        : "先对冻结题库跑一次基线采样，摸清 AI 现状",
      actionLabel: progress.hasRuns ? "看诊断" : "发起采样",
      onAction: () => (progress.hasRuns ? onNavigate("diagnosis") : onOpenCostConfirm()),
    },
    {
      no: "2",
      title: "建事实卡（备弹药）",
      done: progress.hasFacts,
      hint: progress.hasFacts
        ? "已核验企业事实卡，可支撑合规内容生产"
        : "当前事实卡为 0：去后台 3 分钟填表或传画册建档",
      actionLabel: "去建事实卡",
      onAction: () => onOpenAdmin("facts_assets"),
    },
    {
      no: "3",
      title: "生成合规稿 & 编译 AI 档案子站",
      done: progress.hasAssets || progress.hasDirectoryOnline,
      hint: "把干货稿过广告法闸门，并编译 L1 企业 AI 档案子站",
      actionLabel: "看 AI 子站",
      onAction: () => onNavigate("directory"),
    },
    {
      no: "4",
      title: "发到高权重平台并登记 URL",
      done: progress.hasActions,
      hint: "发到官网/子站/知乎/行业媒体/百科，回台账填 URL 并提交收录",
      actionLabel: "登记 URL",
      onAction: () => onOpenAdmin("action_ledger"),
    },
    {
      no: "5",
      title: "7–14 天后同口径复测 + C 端交叉验证",
      done: progress.hasRetest,
      hint: "同冻结题库复测看 DiD 净提升，并用 C 端 10 题校准核对真实 App 效果",
      actionLabel: "看效果归因",
      onAction: () => onNavigate("performance"),
    },
  ];

  const currentIdx = steps.findIndex((s) => !s.done);
  const currentStep = currentIdx >= 0 ? steps[currentIdx] : steps[steps.length - 1];

  return (
    <section className="geo-card">
      <div className="card-head">
        <div>
          <h2>下一步优化执行路线（手把手闭环）</h2>
          <p className="sub">
            当前建议优先完成：<strong>第 {currentStep.no} 步 · {currentStep.title}</strong>
          </p>
        </div>
        <button type="button" className="geo-btn sm primary" onClick={currentStep.onAction}>
          {currentStep.actionLabel}
        </button>
      </div>
      <ul className="check-list">
        {steps.map((s, idx) => {
          const status = s.done ? "y" : idx === currentIdx ? "w" : "n";
          return (
            <li key={s.no} style={{ alignItems: "center" }}>
              <span className={`check-mk ${status}`}>
                {s.done ? "✓" : s.no}
              </span>
              <span style={{ flex: 1 }}>
                {s.title}
                <small>{s.hint}</small>
              </span>
              <button type="button" className="geo-link" onClick={s.onAction}>
                {s.actionLabel}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
};

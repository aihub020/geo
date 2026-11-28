import React from "react";
import type { AdminTabKey } from "../../config/navigationConfig";

export interface CheckRowItem {
  title: string;
  note?: string;
  status: "y" | "w" | "n";
}

export const CheckListCard: React.FC<{
  title: string;
  sub?: string;
  items: CheckRowItem[];
  foot?: string;
}> = ({ title, sub, items, foot }) => (
  <section className="geo-card">
    <div className="card-head">
      <div>
        <h2>{title}</h2>
        {sub && <p className="sub">{sub}</p>}
      </div>
    </div>
    <ul className="check-list">
      {items.map((it, idx) => (
        <li key={idx}>
          <span className={`check-mk ${it.status}`}>
            {it.status === "y" ? "✓" : it.status === "w" ? "!" : "○"}
          </span>
          <span>
            {it.title}
            {it.note && <small>{it.note}</small>}
          </span>
        </li>
      ))}
    </ul>
    {foot && (
      <div className="card-foot">
        <span>{foot}</span>
      </div>
    )}
  </section>
);

export interface HBarRowItem {
  label: string;
  pct: number;
  valueText: string;
  color: string;
  note?: string;
}

export const HBarCard: React.FC<{
  title: string;
  sub?: string;
  rows: HBarRowItem[];
  foot?: string;
  actionLabel?: string;
  onAction?: () => void;
}> = ({ title, sub, rows, foot, actionLabel, onAction }) => (
  <section className="geo-card">
    <div className="card-head">
      <div>
        <h2>{title}</h2>
        {sub && <p className="sub">{sub}</p>}
      </div>
      {actionLabel && onAction && (
        <button type="button" className="geo-link" onClick={onAction}>
          {actionLabel}
        </button>
      )}
    </div>
    <div className="stack-list">
      {rows.map((r, idx) => (
        <div key={idx}>
          <div className="bar-row">
            <span>{r.label}</span>
            <div className="bar-track">
              <i style={{ width: `${Math.max(0, Math.min(100, r.pct))}%`, background: r.color }} />
            </div>
            <span className="bar-val">{r.valueText}</span>
          </div>
          {r.note && (
            <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 4, paddingLeft: 132 }}>
              {r.note}
            </div>
          )}
        </div>
      ))}
    </div>
    {foot && (
      <div className="card-foot">
        <span>{foot}</span>
      </div>
    )}
  </section>
);

export const EmptyChartHint: React.FC<{
  title: string;
  desc: string;
  adminTab?: AdminTabKey;
  actionLabel?: string;
  onOpenAdmin?: (tab: AdminTabKey) => void;
}> = ({ title, desc, adminTab, actionLabel, onOpenAdmin }) => (
  <div className="empty-card" style={{ padding: "10px 0" }}>
    <span className="empty-ico">∅</span>
    <div>
      <h3>{title}</h3>
      <p>{desc}</p>
      {adminTab && onOpenAdmin && (
        <button
          type="button"
          className="geo-btn sm"
          onClick={() => onOpenAdmin(adminTab)}
        >
          {actionLabel ?? "前往管理员后台配置"}
        </button>
      )}
    </div>
  </div>
);

export const StatusSpecCard: React.FC<{
  items?: CheckRowItem[];
}> = ({ items }) => (
  <CheckListCard
    title="口径与状态说明"
    sub="全站统一的反黑盒与数据真实性规范"
    items={
      items ?? [
        {
          title: "指标由后端单一计算源输出",
          note: "所有百分比、区间与排名均由 backend/app/metrics/ 纯函数计算，前端不重算",
          status: "y",
        },
        {
          title: "空值不画 0，失败不入分母",
          note: "尚无有效样本时显式提示「暂无有效样本」，绝不伪造趋势点",
          status: "y",
        },
        {
          title: "前后台分离 · 数据实时联动",
          note: "在右上角「管理员后台」完成采集、核验或配置后，返回前台自动刷新",
          status: "y",
        },
      ]
    }
  />
);

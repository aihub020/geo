import React from "react";

export interface KpiCardProps {
  label: string;
  value: string;
  unit?: string;
  tagText?: string;
  tagTone?: "brand" | "ok" | "warn" | "danger" | "neutral";
  deltaText?: string;
  metaText?: string;
  onClick?: () => void;
}

export const KpiCard: React.FC<KpiCardProps> = ({
  label,
  value,
  unit,
  tagText,
  tagTone = "neutral",
  deltaText,
  metaText,
  onClick,
}) => {
  return (
    <div
      className="kpi-card"
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      onClick={onClick}
      onKeyDown={(e) => {
        if (onClick && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          onClick();
        }
      }}
    >
      <div className="kpi-top">
        <span className="kpi-label">{label}</span>
        {tagText && <span className={`geo-tag ${tagTone}`}>{tagText}</span>}
      </div>
      <div className="kpi-val">
        {value}
        {unit && <small>{unit}</small>}
      </div>
      {deltaText && <div className="kpi-delta">{deltaText}</div>}
      {metaText && <p className="kpi-meta">{metaText}</p>}
    </div>
  );
};

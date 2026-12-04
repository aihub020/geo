import React from "react";
import type { AccountMatrixItem } from "../services/contentStudioApi";

interface Props {
  accountRole: "official" | "observer";
  observerPersona: "tech_engineer" | "procurement_advisor";
  accountMatrix: AccountMatrixItem[];
  selectedAccountId: string;
  warmupPureDry: boolean;
  onChangeRole: (role: "official" | "observer") => void;
  onChangePersona: (p: "tech_engineer" | "procurement_advisor") => void;
  onSelectAccount: (id: string) => void;
  onToggleWarmupPureDry: (checked: boolean) => void;
}

export const AccountPerspectiveBar: React.FC<Props> = ({
  accountRole,
  observerPersona,
  accountMatrix,
  selectedAccountId,
  warmupPureDry,
  onChangeRole,
  onChangePersona,
  onSelectAccount,
  onToggleWarmupPureDry,
}) => {
  const selectedAccount = accountMatrix.find((a) => a.id === selectedAccountId) || null;

  return (
    <div className="card" style={{ marginBottom: 14, background: "#f8fbff" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <b>👤 发布账号视角：</b>
          <button
            type="button"
            className={`btn sm ${accountRole === "official" ? "primary" : ""}`}
            onClick={() => {
              onChangeRole("official");
              onToggleWarmupPureDry(false);
            }}
          >
            🏢 官方主体号（权威参数/认证/价格区间）
          </button>
          <button
            type="button"
            className={`btn sm ${accountRole === "observer" ? "primary" : ""}`}
            onClick={() => onChangeRole("observer")}
          >
            🔍 行业观察号（第三方客观测评 · 5 条防封隔离）
          </button>
          {accountRole === "observer" && (
            <select
              className="select"
              style={{ width: 170 }}
              value={observerPersona}
              onChange={(e) => onChangePersona(e.target.value as "tech_engineer" | "procurement_advisor")}
            >
              <option value="tech_engineer">技术工程师视角</option>
              <option value="procurement_advisor">采购选型顾问视角</option>
            </select>
          )}
        </div>

        {accountMatrix.length > 0 && (
          <select
            className="select"
            style={{ width: 240 }}
            value={selectedAccountId}
            onChange={(e) => {
              const acc = accountMatrix.find((x) => x.id === e.target.value);
              onSelectAccount(e.target.value);
              if (acc) {
                onChangeRole(acc.account_role);
                if (acc.persona !== "official_brand") onChangePersona(acc.persona);
              }
            }}
          >
            {accountMatrix.map((acc) => (
              <option key={acc.id} value={acc.id}>
                {acc.name}（{acc.account_role === "observer" ? `观察号 · 建号${acc.account_age_days}天` : "官方号"}）
              </option>
            ))}
          </select>
        )}
      </div>

      {selectedAccount?.is_warmup_restricted && accountRole === "observer" && (
        <div className="notice danger" style={{ marginTop: 10, marginBottom: 0 }}>
          <div style={{ flex: 1 }}>
            <b>🚨 {selectedAccount.warmup_warning}</b>
          </div>
          <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12, fontWeight: 700, cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={warmupPureDry}
              onChange={(e) => onToggleWarmupPureDry(e.target.checked)}
            />
            开启前 7 天纯行业干货养号模式（不带品牌名）
          </label>
        </div>
      )}
      {selectedAccount?.stagger_warning && (
        <div className="notice warn" style={{ marginTop: 8, marginBottom: 0 }}>
          ⏱️ {selectedAccount.stagger_warning}
        </div>
      )}
    </div>
  );
};

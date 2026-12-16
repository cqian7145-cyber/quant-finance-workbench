import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import { App, PRIMARY_NAV } from "../src/app/App";
import { fmtCurrency, fmtNumber, fmtPercent } from "../src/lib/format";

describe("AQUILA Workstation UI & Formatting Safeguards", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          status: "ok",
          market_session: { session_state: "REGULAR_TRADING", timezone_display: "America/New_York" },
          database: { dialect: "sqlite" },
          counts: { securities: 58, daily_bars: 17952, financial_facts: 4011, datasets: 1 },
          watchlist: [
            {
              symbol: "UNINGESTED_TEST",
              company_name: "Uningested Corp",
              latest_close: null,
              daily_change_pct: null,
              delay_status: "NO_DATA",
            },
          ],
          data_sources: [],
          recent_jobs: [],
          recent_backtests: [],
          reports: [],
        }),
      })
    );
  });

  it("displays N/A instead of fake numbers when values are null", () => {
    expect(fmtNumber(null)).toBe("N/A");
    expect(fmtCurrency(undefined)).toBe("N/A");
    expect(fmtPercent(null)).toBe("N/A");
    expect(fmtCurrency(2_500_000_000)).toBe("$2.50B");
    expect(fmtPercent(0.1234)).toBe("+12.34%");
  });

  it("exposes all 10 required primary navigation modules and simulation guardrail", async () => {
    expect(PRIMARY_NAV).toHaveLength(10);
    render(<App />);
    await screen.findByText(/Research Overview Dashboard/i);
    for (const mod of PRIMARY_NAV) {
      expect(screen.getByText(mod.label)).toBeInTheDocument();
    }
    expect(screen.getByText(/Live Broker Execution Disabled/i)).toBeInTheDocument();
  });
});

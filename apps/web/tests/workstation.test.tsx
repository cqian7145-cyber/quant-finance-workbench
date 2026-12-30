import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";
import { App, PRIMARY_NAV } from "../src/app/App";
import { apiRequest } from "../src/lib/api";
import { fmtCurrency, fmtNumber, fmtPercent } from "../src/lib/format";

describe("AQUILA Workstation UI, Motion & Formatting Safeguards", () => {
  beforeEach(() => {
    const mockPayload = {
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
      results: [
        {
          security_id: "1",
          symbol: "MSFT",
          company_name: "Microsoft Corporation",
          exchange_code: "NASDAQ",
          cik: "0000789019",
        },
      ],
    };

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        text: async () => JSON.stringify(mockPayload),
        json: async () => mockPayload,
      })
    );
  });

  it("handles non-JSON 500 error responses without body-stream-already-read TypeError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 502,
        text: async () => "Bad Gateway plain text",
      })
    );
    await expect(apiRequest("/api/v1/ai/test")).rejects.toThrow("HTTP 502: Bad Gateway plain text");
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

  it("opens global Command Palette modal on Ctrl+K shortcut", async () => {
    render(<App />);
    await screen.findByText(/Research Overview Dashboard/i);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(await screen.findByRole("dialog", { name: /Global Workstation Command Palette/i })).toBeInTheDocument();
  });

  it("distinguishes Local Backend API from Gemini AI Engine and opens Gemini Settings dialog", async () => {
    render(<App />);
    await screen.findByText(/Research Overview Dashboard/i);
    expect(screen.getByText(/Local Backend API:/i)).toBeInTheDocument();
    const geminiBtn = screen.getByRole("button", { name: /Set Gemini API Key/i });
    fireEvent.click(geminiBtn);
    const dialog = await screen.findByRole("dialog", { name: /Gemini & AI Engine Configuration/i });
    expect(dialog).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Gemini 4 Hydrogen/i })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Gemini 4 Neon/i })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Gemini 4 Carbon/i })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Gemini 3\.5 Flash-Lite/i })).toBeInTheDocument();
  });

  it("synchronizes URL query state and updates Research Copilot active ticker context", async () => {
    window.history.pushState(null, "", "/?module=company&symbol=NVDA&tab=valuation");
    render(<App />);
    expect(await screen.findByText(/Active Ticker:/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Audit NVDA Evidence/i })).toBeInTheDocument();
    expect(await screen.findByText(/5-Year TTM DCF & Per-Share Intrinsic Value Bridge/i)).toBeInTheDocument();
    window.history.pushState(null, "", "/");
  });
});

import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  CheckCircle2,
  ExternalLink,
  KeyRound,
  Lock,
  Server,
  Sparkles,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import { apiRequest } from "../lib/api";
import { AnimatedTabs } from "./ui/AnimatedTabs";
import { Badge } from "./ui/Badge";
import { Button } from "./ui/Button";
import { Input, Select } from "./ui/Input";

interface AiConfigModalProps {
  open: boolean;
  onClose: () => void;
  onUpdated: () => void;
}

export const AiConfigModal: React.FC<AiConfigModalProps> = ({ open, onClose, onUpdated }) => {
  const [provider, setProvider] = useState<"gemini" | "openai_compatible" | "local_deterministic">("gemini");
  const [geminiModel, setGeminiModel] = useState("gemini-2.5-flash");
  const [openaiModel, setOpenaiModel] = useState("deepseek-chat");
  const [openaiBase, setOpenaiBase] = useState("https://api.deepseek.com/v1");
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [statusInfo, setStatusInfo] = useState<any>(null);

  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testResult, setTestResult] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  const loadConfig = async () => {
    setError(null);
    setTestResult(null);
    try {
      const cfg = await apiRequest<any>("/api/v1/ai/config");
      setStatusInfo(cfg);
      if (cfg.provider) setProvider(cfg.provider);
      if (cfg.provider === "gemini" && cfg.model) setGeminiModel(cfg.model);
      if (cfg.provider === "openai_compatible") {
        if (cfg.model) setOpenaiModel(cfg.model);
        if (cfg.api_base) setOpenaiBase(cfg.api_base);
      }
      setApiKeyInput("");
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    if (open) {
      loadConfig();
    }
  }, [open]);

  const activeModel = provider === "gemini" ? geminiModel : openaiModel;

  const handleTest = async () => {
    setTesting(true);
    setError(null);
    setTestResult(null);
    try {
      const res = await apiRequest<any>("/api/v1/ai/test", {
        method: "POST",
        body: JSON.stringify({
          provider,
          model: activeModel,
          api_key: apiKeyInput.trim() || null,
          api_base: provider === "openai_compatible" ? openaiBase.trim() : null,
        }),
      });
      setTestResult(res);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      const updated = await apiRequest<any>("/api/v1/ai/config", {
        method: "POST",
        body: JSON.stringify({
          provider,
          model: activeModel,
          api_key: apiKeyInput.trim() || null,
          api_base: provider === "openai_compatible" ? openaiBase.trim() : null,
          clear_key: false,
        }),
      });
      setStatusInfo(updated);
      setApiKeyInput("");
      onUpdated();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const handleClearKey = async () => {
    setSaving(true);
    setError(null);
    setTestResult(null);
    try {
      const updated = await apiRequest<any>("/api/v1/ai/config", {
        method: "POST",
        body: JSON.stringify({
          provider,
          model: activeModel,
          clear_key: true,
        }),
      });
      setStatusInfo(updated);
      setApiKeyInput("");
      onUpdated();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const geminiModels = statusInfo?.supported_gemini_models || [
    { id: "gemini-2.5-flash", label: "Gemini 2.5 Flash (Recommended · Fast Institutional Synthesis)" },
    { id: "gemini-2.5-pro", label: "Gemini 2.5 Pro (Deep Multi-Filing & Quant Reasoning)" },
    { id: "gemini-2.5-flash-lite", label: "Gemini 2.5 Flash-Lite (Ultra-Low Latency Copilot)" },
    { id: "gemini-2.0-flash", label: "Gemini 2.0 Flash (Stable General Purpose)" },
  ];

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="fixed inset-0 bg-slate-950/75 backdrop-blur-sm"
          />

          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label="Gemini & AI Engine Configuration"
            initial={{ opacity: 0, scale: 0.96, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 6 }}
            transition={{ type: "spring", bounce: 0.14, duration: 0.3 }}
            className="relative z-10 w-full max-w-xl overflow-hidden rounded-2xl border border-sky-500/30 bg-popover/95 p-5 shadow-[0_24px_64px_-12px_rgba(0,0,0,0.85),0_0_36px_-8px_rgba(56,189,248,0.25)] backdrop-blur-xl text-xs space-y-4"
          >
            {/* Header */}
            <div className="flex items-start justify-between border-b border-border/80 pb-3.5">
              <div className="flex items-center gap-2.5">
                <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-sky-400/35 bg-sky-500/15 text-sky-400 shadow-glow-cyan">
                  <Sparkles className="h-4 w-4" />
                </span>
                <div>
                  <h2 className="text-sm font-semibold text-foreground">
                    Google Gemini &amp; AI Research Engine Configuration
                  </h2>
                  <p className="text-[11px] text-muted-foreground">
                    Connect Gemini API for evidence-grounded equity research &amp; Copilot synthesis
                  </p>
                </div>
              </div>
              <button
                onClick={onClose}
                className="rounded-lg p-1 text-muted-foreground hover:bg-accent hover:text-foreground"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Clear Two-Layer Status Distinction */}
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <div className="rounded-xl border border-border/80 bg-muted/35 p-3">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-foreground">
                    <Server className="h-3.5 w-3.5 text-emerald-400" /> Local Backend API
                  </span>
                  <Badge variant="emerald" pulse>
                    CONNECTED
                  </Badge>
                </div>
                <p className="mt-1 text-[10.5px] text-muted-foreground leading-relaxed">
                  Local Python FastAPI quant server (`127.0.0.1:8000`) serving SEC, FRED, Qlib &amp; Parquet data.
                </p>
              </div>

              <div className="rounded-xl border border-border/80 bg-muted/35 p-3">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-foreground">
                    <Sparkles className="h-3.5 w-3.5 text-sky-400" /> AI LLM Engine
                  </span>
                  <Badge variant={statusInfo?.configured ? "cyan" : "amber"} pulse={Boolean(statusInfo?.configured)}>
                    {statusInfo?.configured ? "LLM ACTIVE" : "RULE FALLBACK"}
                  </Badge>
                </div>
                <p className="mt-1 text-[10.5px] text-muted-foreground leading-relaxed">
                  {statusInfo?.mode_label || "Set Gemini API Key below to activate Gemini reasoning."}
                </p>
              </div>
            </div>

            {/* Provider Selector */}
            <div className="space-y-1.5">
              <span className="text-[11px] font-medium text-muted-foreground">Active AI Provider</span>
              <AnimatedTabs
                layoutId="ai-provider-modal-tabs"
                size="xs"
                className="w-full grid grid-cols-3"
                activeTab={provider}
                onChange={setProvider}
                tabs={[
                  { id: "gemini", label: "Google Gemini API" },
                  { id: "openai_compatible", label: "OpenAI-Compatible" },
                  { id: "local_deterministic", label: "Offline Rule Mode" },
                ]}
              />
            </div>

            {provider === "gemini" && (
              <div className="space-y-3 rounded-xl border border-sky-500/20 bg-sky-500/[0.04] p-3.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-sky-400">Native Google Gemini REST v1beta</span>
                  <a
                    href="https://aistudio.google.com/app/apikey"
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-[11px] text-sky-400 hover:underline"
                  >
                    Get API Key in Google AI Studio <ExternalLink className="h-3 w-3" />
                  </a>
                </div>

                <label className="block space-y-1">
                  <span className="text-muted-foreground">Gemini Model</span>
                  <Select
                    value={geminiModel}
                    onChange={(e) => setGeminiModel(e.target.value)}
                    className="font-mono"
                  >
                    {geminiModels.map((m: any) => (
                      <option key={m.id} value={m.id}>
                        {m.label}
                      </option>
                    ))}
                  </Select>
                </label>

                <label className="block space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1 text-muted-foreground">
                      <KeyRound className="h-3 w-3" /> Gemini API Key
                    </span>
                    {statusInfo?.masked_key && statusInfo?.provider === "gemini" && (
                      <span className="font-mono text-[10.5px] text-emerald-400">
                        Stored ({statusInfo.key_source}): {statusInfo.masked_key}
                      </span>
                    )}
                  </div>
                  <Input
                    type="password"
                    autoComplete="off"
                    value={apiKeyInput}
                    onChange={(e) => setApiKeyInput(e.target.value)}
                    placeholder={
                      statusInfo?.masked_key && statusInfo?.provider === "gemini"
                        ? "Leave blank to keep stored key, or paste new AIza... key"
                        : "Paste your Google Gemini API Key (AIzaSy...)"
                    }
                    className="font-mono"
                  />
                </label>
              </div>
            )}

            {provider === "openai_compatible" && (
              <div className="space-y-3 rounded-xl border border-border/80 bg-muted/30 p-3.5">
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <label className="space-y-1">
                    <span className="text-muted-foreground">API Base URL</span>
                    <Input
                      value={openaiBase}
                      onChange={(e) => setOpenaiBase(e.target.value)}
                      placeholder="https://api.deepseek.com/v1"
                      className="font-mono"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-muted-foreground">Model Name</span>
                    <Input
                      value={openaiModel}
                      onChange={(e) => setOpenaiModel(e.target.value)}
                      placeholder="deepseek-chat"
                      className="font-mono"
                    />
                  </label>
                </div>
                <label className="block space-y-1">
                  <span className="text-muted-foreground">API Key</span>
                  <Input
                    type="password"
                    autoComplete="off"
                    value={apiKeyInput}
                    onChange={(e) => setApiKeyInput(e.target.value)}
                    placeholder="sk-..."
                    className="font-mono"
                  />
                </label>
              </div>
            )}

            {provider === "local_deterministic" && (
              <div className="rounded-xl border border-border/80 bg-muted/30 p-3.5 text-muted-foreground leading-relaxed">
                Runs 100% offline without calling external LLM APIs. Read-only tools gather verified SEC XBRL facts, FRED macro series, daily bars, and backtest metrics into a deterministic template.
              </div>
            )}

            {/* Security Notice */}
            <div className="flex items-start gap-2 rounded-lg border border-border/60 bg-background/50 px-3 py-2 text-[10.5px] text-muted-foreground">
              <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
              <span>
                Keys saved here are stored locally in git-ignored <code className="font-mono">data/ai_provider_config.json</code> (or read from <code className="font-mono">GEMINI_API_KEY</code> in <code className="font-mono">.env</code>), sent via <code className="font-mono">x-goog-api-key</code> header, and never returned raw to the browser.
              </span>
            </div>

            {error && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-rose-400">
                {error}
              </div>
            )}

            {testResult && (
              <div className="flex items-center justify-between rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-3.5 py-2.5 text-emerald-300">
                <span className="inline-flex items-center gap-1.5 font-medium">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  Connected to <code className="font-mono">{testResult.provider}:{testResult.model}</code>
                </span>
                <span className="font-mono text-[11px]">
                  {testResult.latency_ms}ms · "{testResult.reply_excerpt}"
                </span>
              </div>
            )}

            {/* Actions */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/80 pt-3">
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" loading={testing} onClick={handleTest}>
                  <Zap className="h-3.5 w-3.5 text-amber-400" /> Test Connection
                </Button>
                {statusInfo?.masked_key && provider !== "local_deterministic" && (
                  <Button variant="ghost" size="sm" onClick={handleClearKey} className="text-rose-400">
                    <Trash2 className="h-3.5 w-3.5" /> Clear Key
                  </Button>
                )}
              </div>

              <div className="flex items-center gap-2">
                <Button variant="ghost" size="sm" onClick={onClose}>
                  Close
                </Button>
                <Button variant="primary" size="sm" loading={saving} onClick={handleSave}>
                  Save &amp; Activate
                </Button>
              </div>
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
};

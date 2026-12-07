"use client";

import { useId, useState } from "react";

export type Option = { value: string; label: string; group: string; hint?: string };
type Mode = "all" | "pick";
type Status = { kind: "idle" | "sending" | "sent" | "error"; message?: string };

function Picker({ legend, allLabel, options, mode, setMode, picked, setPicked }: {
  legend: string; allLabel: string; options: Option[]; mode: Mode; setMode: (m: Mode) => void;
  picked: Set<string>; setPicked: (s: Set<string>) => void;
}) {
  const id = useId();
  const groups = [...new Set(options.map((o) => o.group))];
  const toggle = (v: string) => {
    const next = new Set(picked);
    if (next.has(v)) next.delete(v); else next.add(v);
    setPicked(next);
  };
  return (
    <fieldset className="pick">
      <legend>{legend}</legend>
      <div className="pick-modes">
        <label><input type="radio" name={`${id}-m`} checked={mode === "all"} onChange={() => setMode("all")} /> {allLabel}</label>
        <label><input type="radio" name={`${id}-m`} checked={mode === "pick"} onChange={() => setMode("pick")} /> Let me choose</label>
      </div>
      {mode === "pick" && (
        <div className="pick-list">
          {groups.map((g) => (
            <div key={g} className="pick-group">
              <p className="pick-head">{g}</p>
              {options.filter((o) => o.group === g).map((o) => (
                <label key={o.value} className="pick-item">
                  <input type="checkbox" checked={picked.has(o.value)} onChange={() => toggle(o.value)} />
                  {" "}{o.label}{o.hint && <span className="muted small"> ({o.hint})</span>}
                </label>
              ))}
            </div>
          ))}
        </div>
      )}
    </fieldset>
  );
}

export default function AlertForm({ places, foods }: { places: Option[]; foods: Option[] }) {
  const [email, setEmail] = useState("");
  const [pm, setPm] = useState<Mode>("all");
  const [fm, setFm] = useState<Mode>("all");
  const [pp, setPp] = useState<Set<string>>(new Set());
  const [fp, setFp] = useState<Set<string>>(new Set());
  const [status, setStatus] = useState<Status>({ kind: "idle" });

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if ((pm === "pick" && pp.size === 0) || (fm === "pick" && fp.size === 0)) {
      setStatus({ kind: "error", message: "Pick at least one place and one food, or choose all." });
      return;
    }
    setStatus({ kind: "sending" });
    const website = (new FormData(e.currentTarget).get("website") as string) ?? "";
    try {
      const r = await fetch("/api/subscribe", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, website, markets: pm === "all" ? "all" : [...pp], foods: fm === "all" ? "all" : [...fp] }),
      });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error ?? "Something went wrong. Try again in a few minutes.");
      setStatus({ kind: "sent" });
    } catch (err) {
      setStatus({ kind: "error", message: (err as Error).message });
    }
  }

  if (status.kind === "sent") {
    return (
      <div className="notice" role="status">
        <p><strong>Check your inbox.</strong> We sent a confirmation link to {email}. Alerts start once you click it.</p>
        <p className="muted small">Nothing there in a few minutes? Check your spam folder.</p>
      </div>
    );
  }
  return (
    <form className="alert-form" onSubmit={submit} noValidate>
      <label className="field">
        <span>Your email</span>
        <input type="email" required autoComplete="email" inputMode="email" value={email}
               onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
      </label>
      <Picker legend="Places" allLabel="All places" options={places} mode={pm} setMode={setPm} picked={pp} setPicked={setPp} />
      <Picker legend="Foods" allLabel="All foods" options={foods} mode={fm} setMode={setFm} picked={fp} setPicked={setFp} />
      <input type="text" name="website" tabIndex={-1} autoComplete="off" className="hp" aria-hidden="true" />
      {status.kind === "error" && <p className="form-error" role="alert">{status.message}</p>}
      <button type="submit" className="button" disabled={status.kind === "sending"}>
        {status.kind === "sending" ? "Sending…" : "Send confirmation email"}
      </button>
    </form>
  );
}

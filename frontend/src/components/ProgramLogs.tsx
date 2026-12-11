import { useCallback, useEffect, useId, useMemo, useRef, useState, type CSSProperties } from "react";
import { short } from "../lib/format";

// Program logs from the bank simulation, parsed into call frames so the console can show depth,
// group lines by top-level instruction and size each instruction by the compute it consumed.

const NAMES: Record<string, string> = {
  ComputeBudget111111111111111111111111111111: "Compute budget",
  JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4: "Jupiter aggregator v6",
  TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA: "SPL Token",
  ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL: "Associated token account",
  "11111111111111111111111111111111": "System program",
  whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc: "Orca Whirlpools",
};

const HUES = ["#5fa592", "#6fa8c4", "#c7a65a", "#b08a6a", "#9fb3a8", "#8e9fd0", "#c98d7d"];

type Kind = "invoke" | "success" | "failed" | "consumed" | "log" | "data" | "return" | "other";

interface Line {
  n: number;
  depth: number;
  kind: Kind;
  program?: string;
  text: string;
  units?: number;
  of?: number;
  ix: number;
}

interface Instruction {
  ix: number;
  program: string;
  name: string | null;
  units: number | null;
  first: number;
}

export function programName(id: string): string {
  return NAMES[id] ?? short(id);
}

function hue(id: string, order: string[]): string {
  return HUES[order.indexOf(id) % HUES.length] ?? HUES[0]!;
}

export function parseLogs(logs: string[]): { lines: Line[]; instructions: Instruction[]; programs: string[] } {
  const lines: Line[] = [];
  const instructions: Instruction[] = [];
  const programs: string[] = [];
  const stack: string[] = [];
  let ix = -1;
  logs.forEach((raw, n) => {
    let m: RegExpExecArray | null;
    if ((m = /^Program (\w+) invoke \[(\d+)\]/.exec(raw))) {
      const program = m[1]!;
      const depth = Number(m[2]);
      if (!programs.includes(program)) programs.push(program);
      if (depth === 1) {
        ix += 1;
        instructions.push({ ix, program, name: null, units: null, first: n });
      }
      stack.length = depth - 1;
      stack.push(program);
      lines.push({ n, depth: depth - 1, kind: "invoke", program, text: raw, ix });
      return;
    }
    const depth = stack.length;
    const top = instructions[ix];
    if ((m = /^Program (\w+) consumed (\d+) of (\d+) compute units/.exec(raw))) {
      const units = Number(m[2]);
      if (depth === 1 && top) top.units = units;
      lines.push({ n, depth, kind: "consumed", program: m[1], units, of: Number(m[3]), text: raw, ix });
      return;
    }
    if ((m = /^Program (\w+) (success|failed)/.exec(raw))) {
      lines.push({ n, depth, kind: m[2] as Kind, program: m[1], text: raw, ix });
      stack.pop();
      return;
    }
    if (raw.startsWith("Program log: ")) {
      const text = raw.slice(13);
      const named = /^Instruction: (.+)$/.exec(text);
      if (top && depth === 1 && !top.name) top.name = named ? named[1]! : text;
      lines.push({ n, depth, kind: "log", text, ix });
      return;
    }
    if (raw.startsWith("Program data: ")) {
      lines.push({ n, depth, kind: "data", text: raw.slice(14), ix });
      return;
    }
    if ((m = /^Program return: (\w+) (.*)$/.exec(raw))) {
      lines.push({ n, depth, kind: "return", program: m[1], text: m[2]!, ix });
      return;
    }
    lines.push({ n, depth, kind: "other", text: raw, ix });
  });
  return { lines, instructions, programs };
}

const fmt = (n: number) => n.toLocaleString("en-US");

export function ProgramLogs({ logs, computeUnits }: { logs: string[]; computeUnits?: number | null }) {
  const { lines, instructions, programs } = useMemo(() => parseLogs(logs), [logs]);
  const [open, setOpen] = useState(false);
  const [opened, setOpened] = useState(false);
  const [active, setActive] = useState(0);
  const [copied, setCopied] = useState(false);
  const tape = useRef<HTMLOListElement>(null);
  const id = useId();
  const maxUnits = Math.max(1, ...lines.map((l) => l.units ?? 0));
  const totalTop = instructions.reduce((a, i) => a + (i.units ?? 0), 0);

  useEffect(() => {
    if (open) setOpened(true);
  }, [open]);

  // The instruction rail follows whatever the reader has scrolled to inside the tape.
  const onScroll = useCallback(() => {
    const box = tape.current;
    if (!box) return;
    const probe = box.scrollTop + 12;
    let current = 0;
    for (const el of box.querySelectorAll<HTMLElement>("li[data-first]")) {
      if (el.offsetTop - box.offsetTop <= probe) current = Number(el.dataset.ix);
    }
    setActive(current);
  }, []);

  const jump = (ix: number) => {
    const box = tape.current;
    const el = box?.querySelector<HTMLElement>(`li[data-first][data-ix="${ix}"]`);
    if (!box || !el) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    box.scrollTo?.({ top: el.offsetTop - box.offsetTop - 4, behavior: reduced ? "auto" : "smooth" });
    setActive(ix);
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(logs.join("\n"));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section className="logs" data-open={open || undefined}>
      <button type="button" className="logs-toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen((v) => !v)}>
        <span className="logs-chevron" aria-hidden="true" />
        <span className="logs-heading">
          <span className="logs-title">Program logs</span>
          <span className="logs-meta">
            {logs.length} lines, {programs.length} programs, {instructions.length} instructions
            {computeUnits ? `, ${fmt(computeUnits)} compute units` : ""}
          </span>
        </span>
        <span className="logs-budget" aria-hidden="true">
          {instructions.map((ins) => (
            <span
              key={ins.ix}
              style={{ flexGrow: Math.max(ins.units ?? 0, totalTop * 0.012), background: hue(ins.program, programs) } as CSSProperties}
            />
          ))}
        </span>
      </button>

      <div id={id} className="logs-reveal" inert={!open || undefined}>
        <div className="logs-reveal-inner">
          <div className="logs-console" data-opened={opened || undefined}>
            <ol className="logs-ix" aria-label="Top-level instructions">
              {instructions.map((ins) => (
                <li key={ins.ix}>
                  <button
                    type="button"
                    aria-current={active === ins.ix ? "step" : undefined}
                    onClick={() => jump(ins.ix)}
                    style={{ "--hue": hue(ins.program, programs) } as CSSProperties}
                  >
                    <span className="logs-ix-n">{ins.ix + 1}</span>
                    <span className="logs-ix-body">
                      <span className="logs-ix-program">{programName(ins.program)}</span>
                      <span className="logs-ix-name">{ins.name ?? "No instruction log"}</span>
                    </span>
                    <span className="logs-ix-units">{ins.units != null ? fmt(ins.units) : "not logged"}</span>
                    <span className="logs-ix-bar" style={{ transform: `scaleX(${(ins.units ?? 0) / Math.max(1, totalTop)})` }} />
                  </button>
                </li>
              ))}
            </ol>
            <div className="logs-tape-wrap">
              <div className="logs-toolbar">
                <span>Simulated bank, signature verification disabled</span>
                <button type="button" className="logs-copy" onClick={copy}>
                  {copied ? "Copied" : "Copy all lines"}
                </button>
              </div>
              <ol className="logs-tape" ref={tape} onScroll={onScroll} tabIndex={0} aria-label="Log lines">
                {lines.map((l, i) => {
                  const first = instructions[l.ix]?.first === l.n;
                  return (
                    <li
                      key={l.n}
                      className={`log-${l.kind}`}
                      data-ix={l.ix}
                      data-first={first || undefined}
                      data-dim={active !== l.ix || undefined}
                      style={{ "--depth": l.depth, "--i": Math.min(i, 48) } as CSSProperties}
                    >
                      <span className="log-n">{l.n + 1}</span>
                      <span className="log-body">
                        <LineBody line={l} programs={programs} maxUnits={maxUnits} />
                      </span>
                    </li>
                  );
                })}
              </ol>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

function LineBody({ line: l, programs, maxUnits }: { line: Line; programs: string[]; maxUnits: number }) {
  switch (l.kind) {
    case "invoke":
      return (
        <>
          <span className="log-verb">invoke</span>
          <span className="log-program" title={l.program} style={{ "--hue": hue(l.program!, programs) } as CSSProperties}>
            {programName(l.program!)}
          </span>
        </>
      );
    case "consumed":
      return (
        <>
          <span className="log-verb">consumed</span>
          <span className="log-units">{fmt(l.units!)}</span>
          <span className="log-dim">of {fmt(l.of!)} units</span>
          <span className="log-meter" aria-hidden="true">
            <span style={{ transform: `scaleX(${l.units! / maxUnits})` }} />
          </span>
        </>
      );
    case "success":
      return <span className="log-ok">success</span>;
    case "failed":
      return <span className="log-fail">failed</span>;
    case "log": {
      const m = /^Instruction: (.+)$/.exec(l.text);
      return m ? (
        <>
          <span className="log-verb">instruction</span>
          <span className="log-ix-name">{m[1]}</span>
        </>
      ) : (
        <span className="log-text">{l.text}</span>
      );
    }
    case "data":
    case "return":
      return (
        <>
          <span className="log-verb">{l.kind}</span>
          <span className="log-blob" title={l.text}>
            {l.text}
          </span>
        </>
      );
    default:
      return <span className="log-text">{l.text}</span>;
  }
}

// Exact string formatting for decimal and base-unit quantities. No floating point touches a
// displayed financial figure: values are shifted, grouped and rounded as digit strings.

function group(int: string): string {
  return int.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** Round a plain decimal string half-up to at most `places` fraction digits. */
export function roundDecimal(value: string, places: number): string {
  const neg = value.startsWith("-");
  const body = neg ? value.slice(1) : value;
  const [intRaw = "0", frac = ""] = body.split(".");
  let int = intRaw.replace(/^0+(?=\d)/, "") || "0";
  if (frac.length <= places) return (neg ? "-" : "") + int + (frac ? "." + frac : "");
  let kept = frac.slice(0, places);
  if ((frac.charCodeAt(places) - 48) >= 5) {
    const digits = (int + kept).split("").map(Number);
    let i = digits.length - 1;
    while (i >= 0) {
      if (digits[i]! < 9) {
        digits[i]! += 1;
        break;
      }
      digits[i] = 0;
      i -= 1;
    }
    const joined = (i < 0 ? "1" : "") + digits.join("");
    int = joined.slice(0, joined.length - places) || "0";
    kept = places ? joined.slice(joined.length - places) : "";
  }
  return (neg ? "-" : "") + int + (kept ? "." + kept : "");
}

/** Group thousands and trim trailing fraction zeros of a decimal string. */
export function formatDecimal(value: string, maxPlaces = 6, keepZeros = false): string {
  const rounded = roundDecimal(value.trim(), maxPlaces);
  const neg = rounded.startsWith("-");
  const [int = "0", frac = ""] = (neg ? rounded.slice(1) : rounded).split(".");
  const f = keepZeros ? frac : frac.replace(/0+$/, "");
  const zero = /^[0,]*$/.test(int) && /^0*$/.test(f);
  return (neg && !zero ? "−" : "") + group(int) + (f ? "." + f : "");
}

/** Exact decimal string for an integer quantity of base units. */
export function fromRaw(raw: number | string | bigint, decimals: number): string {
  if (typeof raw === "number" && !Number.isSafeInteger(raw)) throw new RangeError("Unsafe base-unit integer");
  let s = BigInt(raw).toString();
  const neg = s.startsWith("-");
  if (neg) s = s.slice(1);
  if (decimals === 0) return (neg ? "-" : "") + s;
  s = s.padStart(decimals + 1, "0");
  const int = s.slice(0, s.length - decimals);
  const frac = s.slice(s.length - decimals).replace(/0+$/, "");
  return (neg ? "-" : "") + int + (frac ? "." + frac : "");
}

function scaled(value: string): { n: bigint; scale: number } {
  const v = value.trim();
  const neg = v.startsWith("-");
  const [int = "0", frac = ""] = (neg ? v.slice(1) : v).split(".");
  const n = BigInt((int || "0") + frac);
  return { n: neg ? -n : n, scale: frac.length };
}

/** Exact product of two decimal strings, as a plain decimal string. */
export function multiplyDecimal(a: string, b: string): string {
  const x = scaled(a);
  const y = scaled(b);
  const product = x.n * y.n;
  const scale = x.scale + y.scale;
  const neg = product < 0n;
  let digits = (neg ? -product : product).toString().padStart(scale + 1, "0");
  const int = digits.slice(0, digits.length - scale);
  const frac = scale ? digits.slice(digits.length - scale).replace(/0+$/, "") : "";
  digits = int + (frac ? "." + frac : "");
  return (neg ? "-" : "") + digits;
}

/** Exact sum of decimal strings. */
export function addDecimals(values: string[]): string {
  const parts = values.map(scaled);
  const scale = Math.max(0, ...parts.map((p) => p.scale));
  const total = parts.reduce((acc, p) => acc + p.n * 10n ** BigInt(scale - p.scale), 0n);
  return multiplyDecimal(total.toString(), scale ? "0." + "0".repeat(scale - 1) + "1" : "1");
}

/** Compact USD for headline figures, e.g. $32.81M, rounded half-up from an exact decimal. */
export function usdCompact(value: string): string {
  const [int = "0"] = value.replace("-", "").split(".");
  const units: [number, string][] = [
    [12, "T"],
    [9, "B"],
    [6, "M"],
    [3, "K"],
  ];
  for (const [exp, suffix] of units) {
    if (int.length > exp) {
      const shifted = int.slice(0, int.length - exp) + "." + int.slice(int.length - exp);
      return "$" + formatDecimal(shifted, 2, true) + suffix;
    }
  }
  return usd(value);
}

export function amount(raw: number | string | bigint, decimals: number, maxPlaces = decimals): string {
  return formatDecimal(fromRaw(raw, decimals), maxPlaces);
}

/** Exact signed difference of two base-unit integers, formatted. */
export function delta(pre: number | string, post: number | string, decimals: number, maxPlaces = decimals): string {
  const d = BigInt(post) - BigInt(pre);
  const s = formatDecimal(fromRaw(d, decimals), maxPlaces);
  return d > 0n ? "+" + s : s;
}

export function usd(value: string | null | undefined, places = 2): string {
  if (value == null) return "unavailable";
  return "$" + formatDecimal(value, places, places <= 2);
}

export function bps(value: string | null | undefined): string {
  if (value == null) return "unavailable";
  return formatDecimal(value, 1) + " bps";
}

export function percentOfFraction(fraction: string): string {
  // "0.001" → "0.1%", computed by shifting the decimal point two places on the string.
  const [int = "0", frac = ""] = fraction.split(".");
  const padded = frac.padEnd(2, "0");
  const shifted = (int === "0" ? "" : int) + padded.slice(0, 2) + (padded.length > 2 ? "." + padded.slice(2) : "");
  return formatDecimal(shifted.replace(/^0+(?=\d)/, "") || "0", 4) + "%";
}

export function short(address: string | null | undefined, head = 4, tail = 4): string {
  if (!address) return "unpublished";
  return address.length <= head + tail + 1 ? address : `${address.slice(0, head)}…${address.slice(-tail)}`;
}

const dateFmt = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const timeFmt = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
  timeZone: "UTC",
});

export function date(iso: string): string {
  return dateFmt.format(new Date(iso));
}

export function dateTime(iso: string): string {
  const d = new Date(iso);
  return `${dateFmt.format(d)}, ${timeFmt.format(d)} UTC`;
}

export function seconds(ms: number): string {
  return (ms / 1000).toFixed(ms < 10_000 ? 2 : 1) + " s";
}

export function slot(n: number | string | null | undefined): string {
  return n == null ? "no slot" : "slot " + group(String(n));
}

export function readinessLabel(r: string): string {
  return (
    {
      ready: "Ready",
      ready_with_swap: "Ready with a swap",
      ready_with_redemption: "Ready with a redemption",
      at_risk: "At risk",
      insufficient: "Insufficient",
      undetermined: "Undetermined",
      blocked: "Blocked",
      ready_at_cutoff: "Ready at cutoff",
      verified_simulation: "Verified in simulation",
      escalated: "Escalated",
    }[r] ?? r.replace(/_/g, " ")
  );
}

export function sentence(code: string): string {
  const s = code.replace(/[_-]+/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function solscanAccount(address: string): string {
  return `https://solscan.io/account/${address}`;
}

export function solscanTx(signature: string): string {
  return `https://solscan.io/tx/${signature}`;
}

/** Geometry weight only (never displayed): approximate magnitude of a decimal string. */
export function magnitude(value: string): number {
  const n = Number(value);
  return Number.isFinite(n) ? n : 0;
}

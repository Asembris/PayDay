"""Generate the README hero: an animated security-printed readiness certificate.

Run with any Python 3.10+ (standard library only):

    python docs/assets/readme/make_hero.py

Every figure printed on the certificate comes from the recorded atomic settlement
receipt in data/hardening/multiswap-reserves.json (see docs/backend-hardening.md).
"""

from __future__ import annotations

import math
from pathlib import Path

W, H = 1280, 600
PAPER, SHEET, INK, INK2, INK3 = "#e3e7e0", "#eef1eb", "#1a2a33", "#3c4c54", "#5a686e"
PLATE, FOIL, CANCEL, SIM, NIGHT = "#2e6b5b", "#a8863a", "#a83a2c", "#2a6a86", "#14232b"
SERIF = "'Bodoni Moda','Bodoni 72',Didot,'Playfair Display',Georgia,serif"
SANS = "'Schibsted Grotesk','Helvetica Neue',Arial,sans-serif"
MONO = "'JetBrains Mono',ui-monospace,Consolas,monospace"


def path(points: list[tuple[float, float]]) -> str:
    head, *rest = points
    return f"M{head[0]:.1f} {head[1]:.1f}" + "".join(f"L{x:.1f} {y:.1f}" for x, y in rest) + "Z"


def rosette(cx: float, cy: float, r: float, amp: float, lobes: int, phase: float) -> str:
    """A guilloché ring: a circle modulated by a sine, the classic banknote rosette band."""
    steps = 480
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        rr = r + amp * math.sin(lobes * t + phase)
        pts.append((cx + rr * math.cos(t), cy + rr * math.sin(t)))
    return path(pts)


def wave(y0: float, amp: float, period: float, phase: float, x0: float, x1: float) -> str:
    pts = [(x, y0 + amp * math.sin(2 * math.pi * x / period + phase)) for x in range(int(x0), int(x1) + 1, 4)]
    return f"M{pts[0][0]:.1f} {pts[0][1]:.1f}" + "".join(f"L{x:.1f} {y:.1f}" for x, y in pts[1:])


def build() -> str:
    cx, cy = 300, 300
    rings = []
    for k, (r, amp, lobes, color, op) in enumerate(
        [
            (206, 9, 48, SIM, 0.55),
            (188, 12, 36, PLATE, 0.7),
            (166, 16, 30, FOIL, 0.9),
            (140, 10, 24, PLATE, 0.6),
            (118, 7, 18, SIM, 0.5),
        ]
    ):
        strands = "".join(
            f'<path d="{rosette(cx, cy, r, amp, lobes, j * math.pi / 5)}"/>' for j in range(5)
        )
        direction = "spin" if k % 2 == 0 else "spinr"
        rings.append(
            f'<g class="{direction} ring r{k}" fill="none" stroke="{color}" stroke-width="0.7" '
            f'stroke-opacity="{op}">{strands}</g>'
        )

    ticks = "".join(
        f'<line x1="{cx + 222 * math.cos(a):.1f}" y1="{cy + 222 * math.sin(a):.1f}" '
        f'x2="{cx + (232 if i % 5 == 0 else 227) * math.cos(a):.1f}" '
        f'y2="{cy + (232 if i % 5 == 0 else 227) * math.sin(a):.1f}"/>'
        for i, a in enumerate(2 * math.pi * n / 120 for n in range(120))
    )

    bands = "".join(
        f'<path d="{wave(572 + 5 * i, 4, 90 + 7 * i, i * 0.9, 0, W)}"/>' for i in range(5)
    )
    top_bands = "".join(
        f'<path d="{wave(26 + 5 * i, 4, 70 + 9 * i, i * 1.3, 0, W)}"/>' for i in range(4)
    )

    stations = ["Read", "Price", "Route", "Simulate", "Verify"]
    sources = ["Helius RPC", "CoinGecko", "Jupiter", "Bank simulation", "Astra + rechecks"]
    sx0, sx1, sy = 600, 1180, 350
    gap = (sx1 - sx0) / (len(stations) - 1)
    station_svg = []
    for i, (name, source) in enumerate(zip(stations, sources, strict=True)):
        x = sx0 + i * gap
        station_svg.append(
            f'<g class="st s{i}"><circle cx="{x:.0f}" cy="{sy}" r="13" fill="{SHEET}" stroke="{FOIL}" '
            f'stroke-width="1.4"/><circle class="dot" cx="{x:.0f}" cy="{sy}" r="6" fill="{PLATE}"/>'
            f'<text x="{x:.0f}" y="{sy + 38}" text-anchor="middle" class="sname">{name}</text>'
            f'<text x="{x:.0f}" y="{sy + 56}" text-anchor="middle" class="ssrc">{source}</text></g>'
        )

    micro = (
        "SLOT 480,294,699 · ONE v0 MESSAGE · 302,857 COMPUTE UNITS · 312.593594396 JTO + "
        "0.658705394 JitoSOL → 98.513969 USDC · MINIMUM 98.017307 · 60 + 40 USDC CREDITED · "
        "FEE 5,000 LAMPORTS · RENT 1,508,950 LAMPORTS · SIGNED: NO · BROADCAST: NO · "
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t d">
<title id="t">Payday: before a treasury pays, Payday proves it can</title>
<desc id="d">An animated security-printed certificate. A guilloché rosette turns while five stations, Read, Price, Route, Simulate and Verify, light in order. A stamp then strikes: verified in simulation, unsigned, not broadcast. The figures come from Payday's recorded hypothetical atomic settlement at Solana slot 480,294,699.</desc>
<defs>
<radialGradient id="sheen" cx="78%" cy="0%" r="90%"><stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset=".6" stop-color="#fff" stop-opacity="0"/></radialGradient>
<linearGradient id="foil" x1="0" x2="1"><stop offset="0" stop-color="{FOIL}"/><stop offset=".45" stop-color="#d9bd73"/><stop offset=".55" stop-color="#f3e2a8"/><stop offset="1" stop-color="{FOIL}"/></linearGradient>
<pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><line x1="0" y1="0" x2="0" y2="6" stroke="{INK}" stroke-opacity=".035" stroke-width="2"/></pattern>
<clipPath id="microclip"><rect x="40" y="540" width="1200" height="20"/></clipPath>
<path id="seal-arc" d="M{cx - 248} {cy} A248 248 0 1 1 {cx + 248} {cy} A248 248 0 1 1 {cx - 248} {cy}"/>
</defs>
<style>
text{{font-family:{SANS};fill:{INK}}}
.serif{{font-family:{SERIF}}}
.mono{{font-family:{MONO}}}
.spin{{transform-origin:{cx}px {cy}px;animation:spin 120s linear infinite}}
.spinr{{transform-origin:{cx}px {cy}px;animation:spin 160s linear infinite reverse}}
@keyframes spin{{to{{transform:rotate(360deg)}}}}
.ring{{opacity:0;animation:ink 1.4s cubic-bezier(.23,1,.32,1) forwards, spin 120s linear infinite}}
.spinr.ring{{animation:ink 1.4s cubic-bezier(.23,1,.32,1) forwards, spin 160s linear infinite reverse}}
.r0{{animation-delay:.05s,0s}}.r1{{animation-delay:.2s,0s}}.r2{{animation-delay:.35s,0s}}.r3{{animation-delay:.5s,0s}}.r4{{animation-delay:.65s,0s}}
@keyframes ink{{from{{opacity:0}}to{{opacity:1}}}}
.rise{{opacity:0;animation:rise 1s cubic-bezier(.23,1,.32,1) forwards}}
@keyframes rise{{from{{opacity:0;transform:translateY(14px)}}to{{opacity:1;transform:none}}}}
.track{{stroke-dasharray:580;stroke-dashoffset:580;animation:cycle-draw 12s cubic-bezier(.77,0,.175,1) infinite}}
@keyframes cycle-draw{{0%,8%{{stroke-dashoffset:580}}52%,92%{{stroke-dashoffset:0}}100%{{stroke-dashoffset:580}}}}
.st .dot{{transform-box:fill-box;transform-origin:center;transform:scale(0);animation:light 12s infinite}}
.st .sname{{font-size:17px;font-family:{SERIF};fill:{INK3}}}
.st .ssrc{{font-size:11px;letter-spacing:.06em;fill:{INK3};text-transform:uppercase}}
.s0 .dot{{animation-name:l0}}.s1 .dot{{animation-name:l1}}.s2 .dot{{animation-name:l2}}.s3 .dot{{animation-name:l3}}.s4 .dot{{animation-name:l4}}
@keyframes l0{{0%,9%{{transform:scale(0)}}12%,92%{{transform:scale(1)}}100%{{transform:scale(0)}}}}
@keyframes l1{{0%,19%{{transform:scale(0)}}22%,92%{{transform:scale(1)}}100%{{transform:scale(0)}}}}
@keyframes l2{{0%,29%{{transform:scale(0)}}32%,92%{{transform:scale(1)}}100%{{transform:scale(0)}}}}
@keyframes l3{{0%,39%{{transform:scale(0)}}42%,92%{{transform:scale(1)}}100%{{transform:scale(0)}}}}
@keyframes l4{{0%,49%{{transform:scale(0)}}52%,92%{{transform:scale(1)}}100%{{transform:scale(0)}}}}
.stamp{{transform-origin:1055px 488px;opacity:0;animation:strike 12s cubic-bezier(.23,1,.32,1) infinite}}
@keyframes strike{{0%,55%{{opacity:0;transform:rotate(-9deg) scale(1.6)}}59%{{opacity:1;transform:rotate(-9deg) scale(.96)}}61%,92%{{opacity:1;transform:rotate(-9deg) scale(1)}}97%,100%{{opacity:0;transform:rotate(-9deg) scale(1)}}}}
.micro{{animation:scroll 40s linear infinite}}
@keyframes scroll{{to{{transform:translateX(-1290px)}}}}
.sheen{{animation:sheen 7s ease-in-out infinite}}
@keyframes sheen{{0%,100%{{transform:translateX(-30px)}}50%{{transform:translateX(30px)}}}}
.caret{{animation:blink 1.1s steps(2) infinite}}
@keyframes blink{{50%{{opacity:0}}}}
@media (prefers-reduced-motion:reduce){{
*{{animation:none!important}}
.ring,.rise,.stamp{{opacity:1!important}}
.stamp{{transform:rotate(-9deg)!important}}
.track{{stroke-dashoffset:0!important}}
.st .dot{{transform:scale(1)!important}}
}}
</style>
<rect width="{W}" height="{H}" fill="{PAPER}"/>
<rect width="{W}" height="{H}" fill="url(#hatch)"/>
<rect class="sheen" x="-40" width="{W + 80}" height="{H}" fill="url(#sheen)"/>
<rect x="16" y="16" width="{W - 32}" height="{H - 32}" fill="none" stroke="{INK}" stroke-opacity=".28"/>
<rect x="22" y="22" width="{W - 44}" height="{H - 44}" fill="none" stroke="{FOIL}" stroke-opacity=".7" stroke-width=".8"/>
<g fill="none" stroke="{PLATE}" stroke-opacity=".28" stroke-width=".8">{top_bands}</g>
<g fill="none" stroke="{FOIL}" stroke-opacity=".35" stroke-width=".8">{bands}</g>

<g stroke="{INK}" stroke-opacity=".45" stroke-width=".8">{ticks}</g>
<circle cx="{cx}" cy="{cy}" r="216" fill="none" stroke="url(#foil)" stroke-width="1.4"/>
<text class="mono" font-size="10.5" letter-spacing="3.1" fill="{INK3}"><textPath href="#seal-arc">PAYDAY · SOLANA TREASURY PAYMENT READINESS · EVERY FIGURE CITES ITS SOURCE · NEVER HOLDS A KEY · </textPath></text>
{''.join(rings)}
<circle cx="{cx}" cy="{cy}" r="96" fill="{SHEET}" stroke="{FOIL}" stroke-width="1"/>
<circle cx="{cx}" cy="{cy}" r="90" fill="none" stroke="{PLATE}" stroke-opacity=".5" stroke-dasharray="1 3"/>
<text x="{cx}" y="{cy - 22}" text-anchor="middle" font-size="11" letter-spacing="2.4" fill="{INK3}">PAY TWO RECIPIENTS</text>
<text x="{cx}" y="{cy + 20}" text-anchor="middle" class="serif" font-size="44" fill="{INK}">100</text>
<text x="{cx}" y="{cy + 44}" text-anchor="middle" font-size="13" letter-spacing="3" fill="{PLATE}">USDC</text>

<g class="rise" style="animation-delay:.15s">
<text x="600" y="92" font-size="12" letter-spacing="3.2" fill="{PLATE}">AUTONOMOUS PAYMENT-READINESS AGENT · SOLANA DAO TREASURIES</text>
</g>
<g class="rise" style="animation-delay:.3s">
<text x="596" y="178" class="serif" font-size="96" fill="{INK}" letter-spacing="-1">Payday</text>
</g>
<g class="rise" style="animation-delay:.5s">
<text x="600" y="226" class="serif" font-size="27" font-style="italic" fill="{INK2}">Before a treasury pays, Payday proves it can.</text>
<text x="600" y="262" font-size="14.5" fill="{INK3}">Reads governance and balances · prices with CoinGecko · routes through Jupiter</text>
<text x="600" y="284" font-size="14.5" fill="{INK3}">simulates the unsigned payment · a second model checks every claim</text>
</g>

<line x1="{sx0}" y1="{sy}" x2="{sx1}" y2="{sy}" stroke="{INK}" stroke-opacity=".18" stroke-width="1.2"/>
<line class="track" x1="{sx0}" y1="{sy}" x2="{sx1}" y2="{sy}" stroke="{PLATE}" stroke-width="2.2"/>
{''.join(station_svg)}

<g class="rise" style="animation-delay:.8s">
<line x1="600" y1="486" x2="900" y2="486" stroke="{INK}" stroke-opacity=".45"/>
<text x="600" y="503" font-size="10.5" letter-spacing="2.2" fill="{INK3}">AUTHORIZED SIGNATURE</text>
<text x="606" y="478" class="serif" font-size="17" font-style="italic" fill="{INK3}">none, by design<tspan class="caret" fill="{PLATE}"> |</tspan></text>
</g>

<g class="stamp">
<rect x="925" y="444" width="260" height="88" rx="4" fill="{SHEET}" fill-opacity=".55" stroke="{PLATE}" stroke-width="3"/>
<rect x="931" y="450" width="248" height="76" rx="2" fill="none" stroke="{PLATE}" stroke-width="1"/>
<text x="1055" y="479" text-anchor="middle" class="serif" font-size="24" fill="{PLATE}" letter-spacing="1">Verified</text>
<text x="1055" y="499" text-anchor="middle" font-size="11" letter-spacing="3" fill="{PLATE}">IN SIMULATION</text>
<text x="1055" y="518" text-anchor="middle" font-size="9" letter-spacing="1.2" fill="{CANCEL}">HYPOTHETICAL · UNSIGNED · NOT SENT</text>
</g>

<g clip-path="url(#microclip)"><g class="micro">
<text x="40" y="554" class="mono" font-size="9.5" letter-spacing="1.4" fill="{INK3}">{micro * 3}</text>
</g></g>
</svg>
"""


if __name__ == "__main__":
    out = Path(__file__).with_name("hero.svg")
    out.write_text(build(), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size:,} bytes)")

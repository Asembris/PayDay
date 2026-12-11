import type { SimulationCheck } from "../api/types";
import { amount, delta, short, slot } from "../lib/format";
import { DECIMALS } from "../lib/assets";

/** Pre and post balances reconciled from one unsigned bank simulation. */
export function EffectsTable({ check, labels = {} }: { check: SimulationCheck; labels?: Record<string, string> }) {
  const fx = check.effects;
  if (!fx) return null;
  return (
    <div className="effects">
      <table className="ledger ledger-wide">
        <caption>
          Balance changes in the simulated bank at {slot(check.simulation?.slot)}
          {check.simulation?.units_consumed != null ? `, ${check.simulation.units_consumed.toLocaleString("en-US")} compute units` : ""}
        </caption>
        <thead>
          <tr>
            <th scope="col">Account</th>
            <th scope="col">Asset</th>
            <th scope="col" className="num">
              Before
            </th>
            <th scope="col" className="num">
              After
            </th>
            <th scope="col" className="num">
              Change
            </th>
          </tr>
        </thead>
        <tbody>
          {fx.balances.map((b) => {
            const d = DECIMALS[b.asset] ?? 0;
            const change = BigInt(b.post_raw) - BigInt(b.pre_raw);
            return (
              <tr key={b.account + b.asset}>
                <th scope="row">
                  <a className="code" href={`https://solscan.io/account/${b.account}`} target="_blank" rel="noreferrer">
                    {short(b.account, 5, 5)}
                  </a>
                  {labels[b.account] && <span className="row-label">{labels[b.account]}</span>}
                  {fx.created_accounts.includes(b.account) && <span className="row-label">created in this message</span>}
                </th>
                <td>{b.asset}</td>
                <td className="num">{amount(b.pre_raw, d)}</td>
                <td className="num">{amount(b.post_raw, d)}</td>
                <td className={`num ${change > 0n ? "pos" : change < 0n ? "neg" : ""}`}>{delta(b.pre_raw, b.post_raw, d)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="effects-foot">
        Network fee {BigInt(fx.network_fee_lamports).toLocaleString("en-US")} lamports, account rent{" "}
        {BigInt(fx.account_rent_lamports).toLocaleString("en-US")} lamports. Signature verification was disabled; nothing was
        signed or sent.
      </p>
    </div>
  );
}

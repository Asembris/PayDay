"""Rebuild the JIP-8 investigation from named, point-in-time sources.

The repayment outcome has its own function and is never read while building CaseInputs.
"""

from __future__ import annotations

import re
from decimal import Decimal

from payday.contracts import (
    CaseInputs,
    Denomination,
    GroundTruth,
    Obligation,
    ObligationOutcome,
    ObligationStatus,
    Payee,
    PricingRule,
)
from payday.integrations.assets import ASSETS, SOL, SYSTEM
from payday.integrations.governance import executed_transfers, forum_terms
from payday.integrations.market import historical_quote
from payday.integrations.provider import ProviderError, Providers
from payday.integrations.treasury import historical_inventory
from payday.money import from_base_units, to_base_units

TREASURY = "5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF"
JITOSOL_ACCOUNT = "feeeFLLsam6xZJFc6UQFrHqkvVt4jfmVvi2BRLkUZ4i"
CUTOFF_SLOT = 304829931
CASE_ID = "jip8-tiprouter-rent-2024"
OBLIGATION_ID = "jip8-keeper-rent"


def replay_inputs(api: Providers) -> CaseInputs:
    holdings = historical_inventory(api, TREASURY, CUTOFF_SLOT, (JITOSOL_ACCOUNT,))
    cutoff = holdings.snapshot.as_of
    terms = forum_terms(api, 799, 4, cutoff)
    request = re.search(
        r"asked to unstake ([\d,]+) of the treasury.{1,3} approx\. [\d,]+ JitoSOL and transfer it to the program",
        terms.text,
    )
    if request is None or "converting into native SOL" not in terms.text:
        raise ProviderError("Cannot verify historical denomination and settlement terms")
    obligation = Obligation(
        id=OBLIGATION_ID,
        title="Fund the TipRouter keeper rent account",
        source_reference="JIP-8, post 799 revision 4",
        status=ObligationStatus.PROPOSED,
        payee=Payee(label="TipRouter keeper program"),
        denomination=Denomination.TOKEN,
        denomination_asset=ASSETS["JitoSOL"],
        amount=Decimal(request[1].replace(",", "")),
        settlement_asset=SOL,
        pricing_rule=PricingRule.REDEMPTION_PROCEEDS,
        due_condition="Contingent on adoption of the TipRouter proposal",
        evidence_ids=(terms.evidence.id,),
    )
    return CaseInputs(
        as_of_slot=CUTOFF_SLOT,
        as_of=cutoff,
        obligations=(obligation,),
        treasury=holdings.snapshot,
        evidence=(terms.evidence, *holdings.evidence),
        historical_quotes=(
            historical_quote(
                ASSETS["JitoSOL"],
                SOL,
                to_base_units(obligation.amount, ASSETS["JitoSOL"].decimals),
                cutoff,
            ),
        ),
        notes=(
            "The published quantity specifies JitoSOL to unstake. The native SOL proceeds depend on redemption terms.",
            "Archive covers native SOL and one JitoSOL account. No contemporaneous liquidity quote is available.",
        ),
    )


def replay_outcome(api: Providers) -> GroundTruth:
    result = executed_transfers(
        api,
        "8n7X2QRuPwcdseZ7RfdLJLivEkL2dGyXkSmXZEJ1DcoT",
        "3ngnHHedTWW7dC9pJYn3ySsEV5h3UckTzesNPbxSMX1PFsLm1decHizVFBrGQr1S54aMp7UCFPLs5zxJA819APN1",
        309297447,
    )
    payments = [t for t in result.transfers if t.program == SYSTEM and t.source == TREASURY]
    if len(payments) != 1 or payments[0].raw is None:
        raise ProviderError("Execution has no unique native treasury payment")
    ev = result.evidence
    return GroundTruth(
        outcomes=(
            ObligationOutcome(
                obligation_id=OBLIGATION_ID,
                executed_at=ev.observed_at,
                execution_signature=ev.locator,
                settled_asset=SOL,
                settled_amount=from_base_units(payments[0].raw, 9),
                evidence_ids=(ev.id,),
            ),
        ),
        evidence=(ev,),
        findings=(
            f"The later governance execution transferred native SOL to {payments[0].destination}. "
            "This transaction establishes the payment, not the route used to fund it.",
        ),
    )

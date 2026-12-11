"""Typed failures for requests outside supported mainnet scope."""

from typing import Literal

from payday.contracts.common import Frozen


class ScopeErrorDetail(Frozen):
    code: Literal["unsupported_asset", "unsupported_governance_program"]
    requested: str
    supported: tuple[str, ...]


class ScopeErrorResponse(Frozen):
    detail: ScopeErrorDetail


class UnsupportedScopeError(ValueError):
    def __init__(self, detail: ScopeErrorDetail):
        self.detail = detail
        super().__init__(
            f"{detail.code}: {detail.requested}. Supported: {', '.join(detail.supported)}"
        )


class UnsupportedAssetError(UnsupportedScopeError):
    def __init__(self, requested: str, supported: tuple[str, ...]):
        super().__init__(
            ScopeErrorDetail(code="unsupported_asset", requested=requested, supported=supported)
        )


class UnsupportedGovernanceProgramError(UnsupportedScopeError):
    def __init__(self, requested: str, supported: str):
        super().__init__(
            ScopeErrorDetail(
                code="unsupported_governance_program", requested=requested, supported=(supported,)
            )
        )

"""Mainnet mint allow-list. Symbols supplied by RPC or token metadata never establish identity."""

from payday.contracts import Asset

SYSTEM = "11111111111111111111111111111111"
SPL = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"  # noqa: S105 - public program ID
WSOL = "So11111111111111111111111111111111111111112"
SOL = Asset(symbol="SOL", decimals=9, coingecko_id="solana")
ASSETS = {
    a.symbol: a
    for a in (
        SOL,
        Asset(symbol="wSOL", mint=WSOL, decimals=9, coingecko_id="solana"),
        Asset(
            symbol="JTO",
            mint="jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL",
            decimals=9,
            coingecko_id="jito-governance-token",
        ),
        Asset(
            symbol="JitoSOL",
            mint="J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn",
            decimals=9,
            coingecko_id="jito-staked-sol",
        ),
        Asset(
            symbol="USDC",
            mint="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
            decimals=6,
            coingecko_id="usd-coin",
        ),
        Asset(
            symbol="PYUSD",
            mint="2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo",
            decimals=6,
            coingecko_id="paypal-usd",
        ),
    )
}
MINTS = {a.mint: a for a in ASSETS.values() if a.mint}


def verified(mint: str, decimals: int, program: str) -> Asset | None:
    asset = MINTS.get(mint)
    if (
        asset
        and decimals == asset.decimals
        and program == (TOKEN_2022 if asset.symbol == "PYUSD" else SPL)
    ):
        return asset
    return None

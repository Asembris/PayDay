// Decimals for the six assets in Payday's supported scope (docs/api-capabilities.md).
export const DECIMALS: Record<string, number> = { SOL: 9, wSOL: 9, JitoSOL: 9, JTO: 9, USDC: 6, PYUSD: 6 };

export const MINTS: Record<string, string> = {
  So11111111111111111111111111111111111111112: "wSOL",
  J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn: "JitoSOL",
  jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL: "JTO",
  EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v: "USDC",
  "2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo": "PYUSD",
};

export const COINGECKO_IDS: Record<string, string> = {
  SOL: "solana",
  JitoSOL: "jito-staked-sol",
  JTO: "jito-governance-token",
  USDC: "usd-coin",
};

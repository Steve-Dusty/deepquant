/**
 * RPC: ListCommodityQuotes -- fetches commodity prices from Finnhub (uses existing API key).
 */
import type {
  ServerContext,
  ListCommodityQuotesRequest,
  ListCommodityQuotesResponse,
  CommodityQuote,
} from '../../../../src/generated/server/worldmonitor/market/v1/service_server';
import { parseStringArray } from './_shared';
import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_KEY = 'market:commodities-bootstrap:v1';
const CACHE_TTL = 300; // 5 minutes

// Finnhub-compatible commodity symbols (forex/commodity pairs)
// Use commodity ETFs (Finnhub free tier supports US equities/ETFs)
const COMMODITY_SYMBOLS: Array<{ symbol: string; name: string; finnhubSymbol: string }> = [
  { symbol: 'GLD', name: 'Gold (GLD)', finnhubSymbol: 'GLD' },
  { symbol: 'SLV', name: 'Silver (SLV)', finnhubSymbol: 'SLV' },
  { symbol: 'USO', name: 'WTI Crude Oil (USO)', finnhubSymbol: 'USO' },
  { symbol: 'BNO', name: 'Brent Crude (BNO)', finnhubSymbol: 'BNO' },
  { symbol: 'UNG', name: 'Natural Gas (UNG)', finnhubSymbol: 'UNG' },
  { symbol: 'CPER', name: 'Copper (CPER)', finnhubSymbol: 'CPER' },
  { symbol: 'WEAT', name: 'Wheat (WEAT)', finnhubSymbol: 'WEAT' },
  { symbol: 'CORN', name: 'Corn (CORN)', finnhubSymbol: 'CORN' },
  { symbol: 'SOYB', name: 'Soybeans (SOYB)', finnhubSymbol: 'SOYB' },
  { symbol: 'DBA', name: 'Agriculture (DBA)', finnhubSymbol: 'DBA' },
];

async function fetchCommodityQuotes(): Promise<ListCommodityQuotesResponse | null> {
  const apiKey = process.env.FINNHUB_API_KEY;
  if (!apiKey) return null;

  const quotes: CommodityQuote[] = [];

  for (const c of COMMODITY_SYMBOLS) {
    try {
      const resp = await fetch(
        `https://finnhub.io/api/v1/quote?symbol=${encodeURIComponent(c.finnhubSymbol)}`,
        {
          headers: { 'User-Agent': CHROME_UA, 'X-Finnhub-Token': apiKey },
          signal: AbortSignal.timeout(8_000),
        },
      );
      if (!resp.ok) continue;
      const data = await resp.json() as { c: number; dp: number; pc: number };
      if (data.c === 0) continue;

      quotes.push({
        symbol: c.symbol,
        name: c.name,
        price: data.c,
        change: data.dp ?? 0,
        previousClose: data.pc ?? 0,
        currency: 'USD',
        sparkline: [],
      });
    } catch { continue; }

    // Rate limit
    if (quotes.length % 5 === 0) await new Promise(r => setTimeout(r, 200));
  }

  return quotes.length > 0 ? { quotes } : null;
}

export async function listCommodityQuotes(
  _ctx: ServerContext,
  req: ListCommodityQuotesRequest,
): Promise<ListCommodityQuotesResponse> {
  const symbols = parseStringArray(req.symbols);
  try {
    const result = await cachedFetchJson<ListCommodityQuotesResponse>(CACHE_KEY, CACHE_TTL, fetchCommodityQuotes);
    if (!result?.quotes?.length) return { quotes: [] };

    if (symbols.length > 0) {
      const symbolSet = new Set(symbols);
      return { quotes: result.quotes.filter(q => symbolSet.has(q.symbol) || symbolSet.has(q.name)) };
    }
    return result;
  } catch {
    return { quotes: [] };
  }
}

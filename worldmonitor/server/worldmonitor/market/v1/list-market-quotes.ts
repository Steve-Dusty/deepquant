/**
 * RPC: ListMarketQuotes -- fetches stock quotes directly from Finnhub API.
 */

import type {
  ServerContext,
  ListMarketQuotesRequest,
  ListMarketQuotesResponse,
  MarketQuote,
} from '../../../../src/generated/server/worldmonitor/market/v1/service_server';
import { parseStringArray } from './_shared';
import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_KEY = 'market:stocks-bootstrap:v1';
const CACHE_TTL = 300; // 5 minutes

const DEFAULT_SYMBOLS = [
  'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'META', 'TSLA', 'BRK.B',
  'JPM', 'V', 'UNH', 'XOM', 'MA', 'JNJ', 'PG', 'HD', 'AVGO', 'COST',
  'MRK', 'ABBV', 'CRM', 'AMD', 'NFLX', 'KO', 'PEP', 'TMO', 'LLY',
  'ORCL', 'BAC', 'DIS',
];

async function fetchFinnhubQuote(symbol: string, apiKey: string): Promise<MarketQuote | null> {
  try {
    const url = `https://finnhub.io/api/v1/quote?symbol=${encodeURIComponent(symbol)}`;
    const resp = await fetch(url, {
      headers: { 'User-Agent': CHROME_UA, 'X-Finnhub-Token': apiKey },
      signal: AbortSignal.timeout(10_000),
    });
    if (!resp.ok) return null;
    const data = await resp.json() as { c: number; dp: number; h: number; l: number; o: number; pc: number };
    if (data.c === 0 && data.h === 0 && data.l === 0) return null;
    return {
      symbol,
      name: symbol,
      display: symbol,
      price: data.c,
      change: data.dp,
      sparkline: [],
    };
  } catch {
    return null;
  }
}

async function fetchAllQuotes(): Promise<ListMarketQuotesResponse | null> {
  const apiKey = process.env.FINNHUB_API_KEY;
  if (!apiKey) return null;

  const quotes: MarketQuote[] = [];
  for (let i = 0; i < DEFAULT_SYMBOLS.length; i++) {
    const q = await fetchFinnhubQuote(DEFAULT_SYMBOLS[i]!, apiKey);
    if (q) quotes.push(q);
    // Rate limit: 30 calls/sec on free tier
    if ((i + 1) % 10 === 0) await new Promise(r => setTimeout(r, 350));
  }

  if (quotes.length === 0) return null;
  return { quotes, finnhubSkipped: false, skipReason: '', rateLimited: false };
}

export async function listMarketQuotes(
  _ctx: ServerContext,
  req: ListMarketQuotesRequest,
): Promise<ListMarketQuotesResponse> {
  const parsedSymbols = parseStringArray(req.symbols);

  try {
    const result = await cachedFetchJson<ListMarketQuotesResponse>(
      CACHE_KEY, CACHE_TTL, fetchAllQuotes,
    );

    if (!result?.quotes?.length) {
      return { quotes: [], finnhubSkipped: false, skipReason: 'No data', rateLimited: false };
    }

    if (parsedSymbols.length > 0) {
      const symbolSet = new Set(parsedSymbols);
      return { quotes: result.quotes.filter(q => symbolSet.has(q.symbol)), finnhubSkipped: false, skipReason: '', rateLimited: false };
    }

    return result;
  } catch {
    return { quotes: [], finnhubSkipped: false, skipReason: '', rateLimited: false };
  }
}

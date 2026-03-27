/**
 * RPC: ListCryptoQuotes -- fetches from CoinGecko API directly (free, no key).
 */
import type {
  ServerContext,
  ListCryptoQuotesRequest,
  ListCryptoQuotesResponse,
  CryptoQuote,
} from '../../../../src/generated/server/worldmonitor/market/v1/service_server';
import { CRYPTO_META, parseStringArray } from './_shared';
import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_KEY = 'market:crypto:v1';
const CACHE_TTL = 120; // 2 minutes

const TOP_IDS = Object.keys(CRYPTO_META).slice(0, 20);

async function fetchCryptoQuotes(): Promise<{ quotes: CryptoQuote[] } | null> {
  try {
    const ids = TOP_IDS.join(',');
    const resp = await fetch(
      `https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&ids=${ids}&order=market_cap_desc&per_page=20&page=1&sparkline=false&price_change_percentage=24h`,
      { headers: { 'User-Agent': CHROME_UA }, signal: AbortSignal.timeout(10_000) },
    );
    if (!resp.ok) return null;

    const data = await resp.json() as Array<{
      id: string; symbol: string; name: string; current_price: number;
      price_change_percentage_24h: number; market_cap: number; total_volume: number;
      image: string;
    }>;

    const quotes: CryptoQuote[] = data.map(c => ({
      id: c.id,
      symbol: c.symbol.toUpperCase(),
      name: c.name,
      price: c.current_price,
      change24h: c.price_change_percentage_24h ?? 0,
      marketCap: c.market_cap,
      volume24h: c.total_volume,
      image: c.image || '',
      sparkline: [],
    }));

    return quotes.length > 0 ? { quotes } : null;
  } catch {
    return null;
  }
}

export async function listCryptoQuotes(
  _ctx: ServerContext,
  req: ListCryptoQuotesRequest,
): Promise<ListCryptoQuotesResponse> {
  const parsedIds = parseStringArray(req.ids);
  try {
    const result = await cachedFetchJson<{ quotes: CryptoQuote[] }>(CACHE_KEY, CACHE_TTL, fetchCryptoQuotes);
    if (!result?.quotes?.length) return { quotes: [] };

    if (parsedIds.length > 0) {
      const idSet = new Set(parsedIds);
      return { quotes: result.quotes.filter(q => idSet.has(q.id) || idSet.has(q.symbol)) };
    }
    return { quotes: result.quotes };
  } catch {
    return { quotes: [] };
  }
}

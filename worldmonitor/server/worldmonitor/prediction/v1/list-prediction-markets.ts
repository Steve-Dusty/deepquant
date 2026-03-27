/**
 * ListPredictionMarkets RPC -- fetches from Polymarket Gamma API directly.
 * No API key needed — public endpoint.
 */

import {
  type MarketSource,
  type PredictionServiceHandler,
  type ServerContext,
  type ListPredictionMarketsRequest,
  type ListPredictionMarketsResponse,
  type PredictionMarket,
} from '../../../../src/generated/server/worldmonitor/prediction/v1/service_server';

import { clampInt } from '../../../_shared/constants';
import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_KEY = 'prediction:markets-bootstrap:v1';
const CACHE_TTL = 600; // 10 minutes

interface GammaMarket {
  question?: string;
  outcomePrices?: string;
  volume?: number;
  slug?: string;
  endDate?: string;
  category?: string;
}

interface BootstrapData {
  geopolitical: PredictionMarket[];
  tech: PredictionMarket[];
  finance: PredictionMarket[];
}

const TECH_CATEGORY_TAGS = ['ai', 'tech', 'crypto', 'science'];
const FINANCE_CATEGORY_TAGS = ['economy', 'fed', 'inflation', 'interest-rates', 'recession', 'trade', 'tariffs', 'debt-ceiling'];

async function fetchFromPolymarket(): Promise<BootstrapData | null> {
  try {
    const resp = await fetch('https://gamma-api.polymarket.com/markets?closed=false&limit=60&order=volume&ascending=false&active=true', {
      headers: { 'User-Agent': CHROME_UA },
      signal: AbortSignal.timeout(8_000),
    });
    if (!resp.ok) return null;

    const markets = await resp.json() as GammaMarket[];
    if (!Array.isArray(markets) || markets.length === 0) return null;

    const toMarket = (m: GammaMarket, category: string): PredictionMarket => {
      let yesPrice = 0.5;
      try {
        const prices = JSON.parse(m.outcomePrices || '[]');
        if (prices[0]) yesPrice = parseFloat(prices[0]);
      } catch { /* use default */ }

      return {
        id: m.slug || '',
        title: m.question || '',
        yesPrice,
        volume: m.volume || 0,
        url: `https://polymarket.com/event/${m.slug}`,
        closesAt: m.endDate ? Date.parse(m.endDate) : 0,
        category,
        source: 'MARKET_SOURCE_POLYMARKET' as MarketSource,
      };
    };

    const all = markets.map(m => toMarket(m, 'geopolitical'));
    return {
      geopolitical: all.slice(0, 20),
      tech: all.filter(m => TECH_CATEGORY_TAGS.some(t => m.title.toLowerCase().includes(t))).slice(0, 20),
      finance: all.filter(m => FINANCE_CATEGORY_TAGS.some(t => m.title.toLowerCase().includes(t))).slice(0, 20),
    };
  } catch {
    return null;
  }
}

export const listPredictionMarkets: PredictionServiceHandler['listPredictionMarkets'] = async (
  _ctx: ServerContext,
  req: ListPredictionMarketsRequest,
): Promise<ListPredictionMarketsResponse> => {
  try {
    const category = (req.category || '').slice(0, 50);
    const query = (req.query || '').slice(0, 100);
    const limit = clampInt(req.pageSize, 50, 1, 100);

    const bootstrap = await cachedFetchJson<BootstrapData>(
      CACHE_KEY, CACHE_TTL, fetchFromPolymarket,
    );
    if (!bootstrap) return { markets: [], pagination: undefined };

    const isTech = category && TECH_CATEGORY_TAGS.includes(category);
    const isFinance = !isTech && category && FINANCE_CATEGORY_TAGS.includes(category);
    const variant = isTech ? bootstrap.tech
      : isFinance ? (bootstrap.finance ?? bootstrap.geopolitical)
      : bootstrap.geopolitical;

    if (!variant || variant.length === 0) return { markets: [], pagination: undefined };

    let markets = variant;
    if (query) {
      const q = query.toLowerCase();
      markets = markets.filter((m) => m.title.toLowerCase().includes(q));
    }

    return { markets: markets.slice(0, limit), pagination: undefined };
  } catch {
    return { markets: [], pagination: undefined };
  }
};

/**
 * RPC: getFearGreedIndex -- fetches Fear & Greed data from Alternative.me + CNN.
 */
import type {
  ServerContext,
  GetFearGreedIndexRequest,
  GetFearGreedIndexResponse,
} from '../../../../src/generated/server/worldmonitor/market/v1/service_server';
import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_KEY = 'market:fear-greed:v1';
const CACHE_TTL = 600; // 10 minutes

async function fetchFearGreed(): Promise<GetFearGreedIndexResponse | null> {
  try {
    const resp = await fetch('https://api.alternative.me/fng/?limit=2&format=json', {
      headers: { 'User-Agent': CHROME_UA },
      signal: AbortSignal.timeout(8_000),
    });
    if (!resp.ok) return null;

    const data = await resp.json() as { data?: Array<{ value: string; value_classification: string }> };
    const entries = data.data ?? [];
    if (!entries.length) return null;

    const current = entries[0]!;
    const previous = entries[1];
    const score = parseInt(current.value, 10);
    const prevScore = previous ? parseInt(previous.value, 10) : score;

    const emptyCat = { score: 50, weight: 0, contribution: 0, degraded: true, inputsJson: '{}' };

    return {
      compositeScore: score,
      compositeLabel: current.value_classification,
      previousScore: prevScore,
      sentiment: { ...emptyCat, score },
      volatility: emptyCat,
      positioning: emptyCat,
      trend: emptyCat,
      breadth: emptyCat,
      momentum: emptyCat,
      liquidity: emptyCat,
      credit: emptyCat,
      macro: emptyCat,
      crossAsset: emptyCat,
      vix: 0, hySpread: 0, yield10y: 0, putCallRatio: 0, pctAbove200d: 0,
      cnnFearGreed: score, cnnLabel: current.value_classification,
      aaiiBull: 0, aaiiBear: 0, fedRate: '', fsiValue: 0, fsiLabel: '',
      hygPrice: 0, tltPrice: 0,
      sectorPerformance: [],
      seededAt: new Date().toISOString(),
      unavailable: false,
    };
  } catch {
    return null;
  }
}

export async function getFearGreedIndex(
  _ctx: ServerContext,
  _req: GetFearGreedIndexRequest,
): Promise<GetFearGreedIndexResponse> {
  try {
    const result = await cachedFetchJson<GetFearGreedIndexResponse>(CACHE_KEY, CACHE_TTL, fetchFearGreed);
    if (result && !result.unavailable) return result;
    return { compositeScore: 0, compositeLabel: '', unavailable: true } as GetFearGreedIndexResponse;
  } catch {
    return { compositeScore: 0, compositeLabel: '', unavailable: true } as GetFearGreedIndexResponse;
  }
}

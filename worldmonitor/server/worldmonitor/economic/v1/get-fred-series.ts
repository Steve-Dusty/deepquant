/**
 * RPC: getFredSeries -- fetches FRED time series data directly from FRED API.
 */

import type {
  ServerContext,
  GetFredSeriesRequest,
  GetFredSeriesResponse,
} from '../../../../src/generated/server/worldmonitor/economic/v1/service_server';

import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';
import { applyFredObservationLimit, fredSeedKey, normalizeFredLimit } from './_fred-shared';

const CACHE_TTL = 3600; // 1 hour

async function fetchFredSeries(seriesId: string): Promise<GetFredSeriesResponse | null> {
  const apiKey = process.env.FRED_API_KEY;
  if (!apiKey) return null;

  const headers = { 'Accept': 'application/json', 'User-Agent': CHROME_UA };

  const obsParams = new URLSearchParams({
    series_id: seriesId,
    api_key: apiKey,
    file_type: 'json',
    sort_order: 'desc',
    limit: '120',
  });

  const metaParams = new URLSearchParams({
    series_id: seriesId,
    api_key: apiKey,
    file_type: 'json',
  });

  const [obsResp, metaResp] = await Promise.allSettled([
    fetch(`https://api.stlouisfed.org/fred/series/observations?${obsParams}`, {
      headers, signal: AbortSignal.timeout(10_000),
    }).then(r => r.ok ? r.json() : null),
    fetch(`https://api.stlouisfed.org/fred/series?${metaParams}`, {
      headers, signal: AbortSignal.timeout(10_000),
    }).then(r => r.ok ? r.json() : null),
  ]);

  const obsData = obsResp.status === 'fulfilled' ? obsResp.value : null;
  if (!obsData?.observations) return null;

  const observations = (obsData.observations as Array<{ date: string; value: string }>)
    .map(o => {
      const v = parseFloat(o.value);
      return Number.isNaN(v) || o.value === '.' ? null : { date: o.date, value: v };
    })
    .filter(Boolean)
    .reverse() as Array<{ date: string; value: number }>;

  let title = seriesId, units = '', frequency = '';
  if (metaResp.status === 'fulfilled' && metaResp.value?.seriess?.[0]) {
    const meta = metaResp.value.seriess[0];
    title = meta.title || seriesId;
    units = meta.units || '';
    frequency = meta.frequency || '';
  }

  return { series: { seriesId, title, units, frequency, observations } };
}

export async function getFredSeries(
  _ctx: ServerContext,
  req: GetFredSeriesRequest,
): Promise<GetFredSeriesResponse> {
  if (!req.seriesId) return { series: undefined };
  try {
    const result = await fetchFredSeries(req.seriesId);
    if (result?.series) {
      const limit = normalizeFredLimit(req.limit);
      return { series: applyFredObservationLimit(result.series, limit) };
    }
    return { series: undefined };
  } catch (err) {
    console.error('[fred] handler error:', err);
    return { series: undefined };
  }
}

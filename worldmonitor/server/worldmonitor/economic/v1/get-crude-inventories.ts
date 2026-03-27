/**
 * RPC: getCrudeInventories -- fetches EIA crude oil inventory data directly.
 */

import type {
  ServerContext,
  GetCrudeInventoriesRequest,
  GetCrudeInventoriesResponse,
} from '../../../../src/generated/server/worldmonitor/economic/v1/service_server';

import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_KEY = 'economic:crude-inventories:v1';
const CACHE_TTL = 3600; // 1 hour

async function fetchCrudeInventories(): Promise<GetCrudeInventoriesResponse | null> {
  const apiKey = process.env.EIA_API_KEY;
  if (!apiKey) return null;

  try {
    const params = new URLSearchParams({
      api_key: apiKey,
      'facets[series][]': 'WCRSTUS1',
      frequency: 'weekly',
      'data[]': 'value',
      'sort[0][column]': 'period',
      'sort[0][direction]': 'desc',
      length: '9',
    });

    const resp = await fetch(`https://api.eia.gov/v2/petroleum/stoc/wstk/data/?${params}`, {
      headers: { 'User-Agent': CHROME_UA },
      signal: AbortSignal.timeout(10_000),
    });
    if (!resp.ok) return null;

    const data = await resp.json() as { response?: { data?: Array<{ period?: string; value?: number }> } };
    const rows = data.response?.data;
    if (!rows?.length) return null;

    const weeks: Array<{ period: string; stocksMb: number; weeklyChangeMb: number | null }> = [];
    for (let i = 0; i < Math.min(rows.length, 9); i++) {
      const row = rows[i]!;
      const stocksMb = row.value != null ? parseFloat(String(row.value)) : null;
      if (stocksMb == null || !Number.isFinite(stocksMb)) continue;

      const period = typeof row.period === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(row.period)
        ? row.period : '';

      let weeklyChangeMb: number | null = null;
      const olderRow = rows[i + 1];
      if (olderRow?.value != null) {
        const olderStocks = parseFloat(String(olderRow.value));
        if (Number.isFinite(olderStocks)) weeklyChangeMb = +(stocksMb - olderStocks).toFixed(3);
      }

      weeks.push({ period, stocksMb: +stocksMb.toFixed(3), weeklyChangeMb });
      if (weeks.length === 8) break;
    }

    if (weeks.length < 2) return null;
    return { weeks, latestPeriod: weeks[0]?.period ?? '' };
  } catch {
    return null;
  }
}

export async function getCrudeInventories(
  _ctx: ServerContext,
  _req: GetCrudeInventoriesRequest,
): Promise<GetCrudeInventoriesResponse> {
  try {
    const result = await cachedFetchJson<GetCrudeInventoriesResponse>(
      CACHE_KEY, CACHE_TTL, fetchCrudeInventories,
    );
    if (!result?.weeks?.length) return { weeks: [], latestPeriod: '' };
    return result;
  } catch {
    return { weeks: [], latestPeriod: '' };
  }
}

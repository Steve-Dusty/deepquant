/**
 * RPC: getEnergyPrices -- fetches energy prices directly from EIA API.
 */

import type {
  ServerContext,
  GetEnergyPricesRequest,
  GetEnergyPricesResponse,
} from '../../../../src/generated/server/worldmonitor/economic/v1/service_server';

import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_KEY = 'economic:energy:v1:all';
const CACHE_TTL = 1800; // 30 minutes

const EIA_COMMODITIES = [
  { commodity: 'wti', name: 'WTI Crude Oil', unit: '$/barrel', facet: 'RWTC' },
  { commodity: 'brent', name: 'Brent Crude Oil', unit: '$/barrel', facet: 'RBRTE' },
];

async function fetchEnergyPrices(): Promise<GetEnergyPricesResponse | null> {
  const apiKey = process.env.EIA_API_KEY;
  if (!apiKey) return null;

  const prices: GetEnergyPricesResponse['prices'] = [];

  for (const c of EIA_COMMODITIES) {
    try {
      const params = new URLSearchParams({
        api_key: apiKey,
        'data[]': 'value',
        frequency: 'weekly',
        'facets[series][]': c.facet,
        'sort[0][column]': 'period',
        'sort[0][direction]': 'desc',
        length: '2',
      });

      const resp = await fetch(`https://api.eia.gov/v2/petroleum/pri/spt/data/?${params}`, {
        headers: { 'User-Agent': CHROME_UA },
        signal: AbortSignal.timeout(10_000),
      });
      if (!resp.ok) continue;

      const data = await resp.json() as { response?: { data?: Array<{ period?: string; value?: number }> } };
      const rows = data.response?.data;
      if (!rows?.length) continue;

      const current = rows[0]!;
      const previous = rows[1];
      const price = current.value ?? 0;
      const prevPrice = previous?.value ?? price;
      const change = prevPrice !== 0 ? ((price - prevPrice) / prevPrice) * 100 : 0;

      prices.push({
        commodity: c.commodity,
        name: c.name,
        price,
        unit: c.unit,
        change: Math.round(change * 10) / 10,
        priceAt: current.period ? new Date(current.period).getTime() : Date.now(),
      });
    } catch {
      continue;
    }
  }

  return prices.length > 0 ? { prices } : null;
}

export async function getEnergyPrices(
  _ctx: ServerContext,
  req: GetEnergyPricesRequest,
): Promise<GetEnergyPricesResponse> {
  try {
    const result = await cachedFetchJson<GetEnergyPricesResponse>(
      CACHE_KEY, CACHE_TTL, fetchEnergyPrices,
    );
    if (!result?.prices?.length) return { prices: [] };
    if (req.commodities.length > 0) {
      return { prices: result.prices.filter(p => req.commodities.includes(p.commodity)) };
    }
    return result;
  } catch {
    return { prices: [] };
  }
}

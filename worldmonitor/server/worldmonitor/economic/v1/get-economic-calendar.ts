/**
 * RPC: getEconomicCalendar -- fetches upcoming releases from FRED API.
 */
import type {
  ServerContext,
  GetEconomicCalendarRequest,
  GetEconomicCalendarResponse,
  EconomicEvent,
} from '../../../../src/generated/server/worldmonitor/economic/v1/service_server';
import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_KEY = 'economic:econ-calendar:v1';
const CACHE_TTL = 3600; // 1 hour

async function fetchCalendar(): Promise<GetEconomicCalendarResponse | null> {
  const apiKey = process.env.FRED_API_KEY;
  if (!apiKey) return null;

  try {
    const now = new Date();
    const from = now.toISOString().slice(0, 10);
    const to = new Date(now.getTime() + 14 * 86400000).toISOString().slice(0, 10);

    const params = new URLSearchParams({
      api_key: apiKey,
      file_type: 'json',
      realtime_start: from,
      realtime_end: to,
      limit: '30',
      sort_order: 'asc',
      order_by: 'release_date',
    });

    const resp = await fetch(`https://api.stlouisfed.org/fred/releases/dates?${params}`, {
      headers: { 'User-Agent': CHROME_UA },
      signal: AbortSignal.timeout(10_000),
    });
    if (!resp.ok) return null;

    const data = await resp.json() as { release_dates?: Array<{ release_id: number; release_name: string; date: string }> };
    const releases = data.release_dates ?? [];
    if (!releases.length) return null;

    const events: EconomicEvent[] = releases.map((r, i) => ({
      id: String(r.release_id || i),
      country: 'US',
      indicator: r.release_name || '',
      date: r.date ? new Date(r.date).toISOString() : '',
      actual: '',
      previous: '',
      forecast: '',
      impact: 'medium',
      description: '',
    }));

    return {
      events,
      fromDate: from,
      toDate: to,
      total: events.length,
      unavailable: false,
    };
  } catch {
    return null;
  }
}

export async function getEconomicCalendar(
  _ctx: ServerContext,
  _req: GetEconomicCalendarRequest,
): Promise<GetEconomicCalendarResponse> {
  try {
    const result = await cachedFetchJson<GetEconomicCalendarResponse>(CACHE_KEY, CACHE_TTL, fetchCalendar);
    if (result && !result.unavailable) return result;
    return { events: [], fromDate: '', toDate: '', total: 0, unavailable: true };
  } catch {
    return { events: [], fromDate: '', toDate: '', total: 0, unavailable: true };
  }
}

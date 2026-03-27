/**
 * RPC: getGdeltTopicTimeline -- fetches GDELT GEO API for topic tone/volume.
 * No API key needed — public GDELT API.
 */

import type {
  ServerContext,
  GetGdeltTopicTimelineRequest,
  GetGdeltTopicTimelineResponse,
  GdeltTimelinePoint,
} from '../../../../src/generated/server/worldmonitor/intelligence/v1/service_server';

import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const VALID_TOPICS = new Set(['military', 'cyber', 'nuclear', 'sanctions', 'intelligence', 'maritime']);

const TOPIC_QUERIES: Record<string, string> = {
  military: 'military exercise OR troop deployment OR airstrike',
  cyber: 'cyberattack OR ransomware OR hacking',
  nuclear: 'nuclear OR uranium enrichment OR IAEA',
  sanctions: 'sanctions OR embargo OR trade restrictions',
  intelligence: 'espionage OR intelligence agency OR surveillance',
  maritime: 'naval OR maritime OR shipping lane',
};

const CACHE_TTL = 600; // 10 minutes

async function fetchTimeline(topic: string): Promise<{ tone: GdeltTimelinePoint[]; vol: GdeltTimelinePoint[] } | null> {
  const query = TOPIC_QUERIES[topic];
  if (!query) return null;

  try {
    const params = new URLSearchParams({
      query: query,
      mode: 'TimelineTone',
      format: 'json',
      TIMESPAN: '14d',
    });

    const resp = await fetch(`https://api.gdeltproject.org/api/v2/doc/doc?${params}`, {
      headers: { 'User-Agent': CHROME_UA },
      signal: AbortSignal.timeout(10_000),
    });

    if (!resp.ok) return null;
    const data = await resp.json() as { timeline?: Array<{ data?: Array<{ date: string; value: number }> }> };
    const series = data.timeline?.[0]?.data ?? [];

    const tone: GdeltTimelinePoint[] = series.map(p => ({ date: p.date, value: p.value }));

    // Volume: use TimelineVol mode
    const volParams = new URLSearchParams({
      query: query,
      mode: 'TimelineVol',
      format: 'json',
      TIMESPAN: '14d',
    });

    const volResp = await fetch(`https://api.gdeltproject.org/api/v2/doc/doc?${volParams}`, {
      headers: { 'User-Agent': CHROME_UA },
      signal: AbortSignal.timeout(10_000),
    });

    let vol: GdeltTimelinePoint[] = [];
    if (volResp.ok) {
      const volData = await volResp.json() as { timeline?: Array<{ data?: Array<{ date: string; value: number }> }> };
      vol = (volData.timeline?.[0]?.data ?? []).map(p => ({ date: p.date, value: p.value }));
    }

    return { tone, vol };
  } catch {
    return null;
  }
}

export async function getGdeltTopicTimeline(
  _ctx: ServerContext,
  req: GetGdeltTopicTimelineRequest,
): Promise<GetGdeltTopicTimelineResponse> {
  const topic = (req.topic ?? '').trim().toLowerCase();
  if (!topic || !VALID_TOPICS.has(topic)) {
    return { topic, tone: [], vol: [], fetchedAt: '', error: 'invalid topic' };
  }

  try {
    const cacheKey = `gdelt:timeline:${topic}`;
    const result = await cachedFetchJson<{ tone: GdeltTimelinePoint[]; vol: GdeltTimelinePoint[] }>(
      cacheKey, CACHE_TTL, () => fetchTimeline(topic),
    );

    if (!result) return { topic, tone: [], vol: [], fetchedAt: '', error: '' };
    return { topic, tone: result.tone, vol: result.vol, fetchedAt: new Date().toISOString(), error: '' };
  } catch {
    return { topic, tone: [], vol: [], fetchedAt: '', error: 'unavailable' };
  }
}

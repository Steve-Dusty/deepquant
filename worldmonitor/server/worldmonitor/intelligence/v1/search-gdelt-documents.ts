/**
 * RPC: searchGdeltDocuments -- fetches from Google News RSS (free, no key).
 * Replaces GDELT API which is unreliable.
 */

import type {
  ServerContext,
  SearchGdeltDocumentsRequest,
  SearchGdeltDocumentsResponse,
} from '../../../../src/generated/server/worldmonitor/intelligence/v1/service_server';

import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_TTL = 300; // 5 minutes

async function fetchGoogleNewsArticles(query: string, maxRecords: number): Promise<SearchGdeltDocumentsResponse | null> {
  try {
    const encodedQuery = encodeURIComponent(query);
    const url = `https://news.google.com/rss/search?q=${encodedQuery}&hl=en-US&gl=US&ceid=US:en`;

    const resp = await fetch(url, {
      headers: { 'User-Agent': CHROME_UA },
      signal: AbortSignal.timeout(10_000),
    });
    if (!resp.ok) return null;

    const xml = await resp.text();

    // Parse RSS items with regex (fast, no dependency)
    const items: Array<{ title: string; url: string; source: string; date: string; image: string; language: string; tone: number }> = [];
    const itemRegex = /<item>([\s\S]*?)<\/item>/g;
    let match;

    while ((match = itemRegex.exec(xml)) !== null && items.length < maxRecords) {
      const block = match[1]!;
      const title = block.match(/<title>([\s\S]*?)<\/title>/)?.[1]?.replace(/<!\[CDATA\[|\]\]>/g, '').trim() || '';
      const link = block.match(/<link>([\s\S]*?)<\/link>/)?.[1]?.trim() || '';
      const pubDate = block.match(/<pubDate>([\s\S]*?)<\/pubDate>/)?.[1]?.trim() || '';
      const source = block.match(/<source[^>]*>([\s\S]*?)<\/source>/)?.[1]?.replace(/<!\[CDATA\[|\]\]>/g, '').trim() || '';

      if (title && link) {
        items.push({
          title,
          url: link,
          source,
          date: pubDate ? new Date(pubDate).toISOString() : new Date().toISOString(),
          image: '',
          language: 'English',
          tone: 0,
        });
      }
    }

    if (items.length === 0) return null;
    return { articles: items, query, error: '' };
  } catch {
    return null;
  }
}

export async function searchGdeltDocuments(
  _ctx: ServerContext,
  req: SearchGdeltDocumentsRequest,
): Promise<SearchGdeltDocumentsResponse> {
  if (!req.query || req.query.length < 2) {
    return { articles: [], query: req.query || '', error: 'Query parameter required' };
  }

  // Strip GDELT-specific syntax that Google News doesn't understand
  const cleanQuery = req.query
    .replace(/sourcelang:\w+/gi, '')
    .replace(/\s+/g, ' ')
    .trim();

  const maxRecords = Math.min(req.maxRecords > 0 ? req.maxRecords : 10, 20);
  const cacheKey = `intel:docs:${cleanQuery.slice(0, 50)}:${maxRecords}`;

  try {
    const result = await cachedFetchJson<SearchGdeltDocumentsResponse>(
      cacheKey, CACHE_TTL, () => fetchGoogleNewsArticles(cleanQuery, maxRecords),
    );
    return result ?? { articles: [], query: req.query, error: '' };
  } catch {
    return { articles: [], query: req.query, error: '' };
  }
}

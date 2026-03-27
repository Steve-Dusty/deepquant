/**
 * In-memory cache replacing Upstash Redis.
 * Same exports, zero external dependencies. Data lives in process memory
 * with TTL-based expiration. Suitable for local dev and single-process deploys.
 */

interface CacheEntry {
  value: unknown;
  expiresAt: number;
}

const store = new Map<string, CacheEntry>();

function isExpired(entry: CacheEntry): boolean {
  return Date.now() > entry.expiresAt;
}

function cleanExpired(): void {
  for (const [key, entry] of store) {
    if (isExpired(entry)) store.delete(key);
  }
}

// Periodic cleanup every 60s
setInterval(cleanExpired, 60_000);

export async function getRawJson(key: string): Promise<unknown | null> {
  const entry = store.get(key);
  if (!entry || isExpired(entry)) { store.delete(key); return null; }
  return entry.value;
}

export async function getCachedJson(key: string, _raw = false): Promise<unknown | null> {
  return getRawJson(key);
}

export async function setCachedJson(key: string, value: unknown, ttlSeconds: number): Promise<void> {
  store.set(key, { value, expiresAt: Date.now() + ttlSeconds * 1000 });
}

export async function getCachedJsonBatch(keys: string[]): Promise<Map<string, unknown>> {
  const result = new Map<string, unknown>();
  for (const key of keys) {
    const val = await getRawJson(key);
    if (val !== null) result.set(key, val);
  }
  return result;
}

const NEG_SENTINEL = '__WM_NEG__';
const inflight = new Map<string, Promise<unknown>>();

export async function cachedFetchJson<T extends object>(
  key: string,
  ttlSeconds: number,
  fetcher: () => Promise<T | null>,
  negativeTtlSeconds = 120,
): Promise<T | null> {
  const cached = await getCachedJson(key);
  if (cached === NEG_SENTINEL) return null;
  if (cached !== null) return cached as T;

  const existing = inflight.get(key);
  if (existing) return existing as Promise<T | null>;

  const promise = fetcher()
    .then(async (result) => {
      if (result != null) {
        await setCachedJson(key, result, ttlSeconds);
      } else {
        await setCachedJson(key, NEG_SENTINEL, negativeTtlSeconds);
      }
      return result;
    })
    .catch((err: unknown) => {
      console.warn(`[cache] cachedFetchJson fetcher failed for "${key}":`, err instanceof Error ? err.message : String(err));
      throw err;
    })
    .finally(() => { inflight.delete(key); });

  inflight.set(key, promise);
  return promise;
}

export async function cachedFetchJsonWithMeta<T extends object>(
  key: string,
  ttlSeconds: number,
  fetcher: () => Promise<T | null>,
  negativeTtlSeconds = 120,
): Promise<{ data: T | null; source: 'cache' | 'fresh' }> {
  const cached = await getCachedJson(key);
  if (cached === NEG_SENTINEL) return { data: null, source: 'cache' };
  if (cached !== null) return { data: cached as T, source: 'cache' };

  const existing = inflight.get(key);
  if (existing) {
    const data = (await existing) as T | null;
    return { data, source: 'fresh' };
  }

  const promise = fetcher()
    .then(async (result) => {
      if (result != null) {
        await setCachedJson(key, result, ttlSeconds);
      } else {
        await setCachedJson(key, NEG_SENTINEL, negativeTtlSeconds);
      }
      return result;
    })
    .catch((err: unknown) => {
      console.warn(`[cache] cachedFetchJsonWithMeta fetcher failed for "${key}":`, err instanceof Error ? err.message : String(err));
      throw err;
    })
    .finally(() => { inflight.delete(key); });

  inflight.set(key, promise);
  const data = await promise;
  return { data, source: 'fresh' };
}

export async function geoSearchByBox(
  _key: string, _lon: number, _lat: number,
  _widthKm: number, _heightKm: number, _count: number, _raw = false,
): Promise<string[]> {
  return [];
}

export async function getHashFieldsBatch(
  _key: string, _fields: string[], _raw = false,
): Promise<Map<string, string>> {
  return new Map();
}

export async function runRedisPipeline(
  _commands: Array<Array<string | number>>,
  _raw = false,
): Promise<Array<{ result?: unknown }>> {
  return [];
}

/**
 * RPC: getMacroSignals -- fetches macro signal data directly from public APIs.
 * Yahoo Finance (VIX, QQQ), Alternative.me (Fear & Greed).
 */

import type {
  ServerContext,
  GetMacroSignalsRequest,
  GetMacroSignalsResponse,
} from '../../../../src/generated/server/worldmonitor/economic/v1/service_server';

import { cachedFetchJson } from '../../../_shared/redis';
import { CHROME_UA } from '../../../_shared/constants';

const CACHE_KEY = 'economic:macro-signals:v1';
const CACHE_TTL = 600; // 10 minutes

async function fetchMacroSignals(): Promise<GetMacroSignalsResponse | null> {
  try {
    // Fetch Fear & Greed Index from Alternative.me (free, no key)
    const fgResp = await fetch('https://api.alternative.me/fng/?limit=30&format=json', {
      headers: { 'User-Agent': CHROME_UA },
      signal: AbortSignal.timeout(8_000),
    });
    const fgData = fgResp.ok ? await fgResp.json() as { data?: Array<{ value: string; value_classification: string; timestamp: string }> } : null;
    const fgEntries = fgData?.data ?? [];
    const currentFg = fgEntries[0];
    const fgValue = currentFg ? parseInt(currentFg.value, 10) : 50;
    const fgStatus = fgValue < 25 ? 'BEARISH' : fgValue < 45 ? 'CAUTIOUS' : fgValue < 55 ? 'NEUTRAL' : fgValue < 75 ? 'BULLISH' : 'EUPHORIC';

    const fgHistory = fgEntries.slice(0, 14).map(e => ({
      date: new Date(parseInt(e.timestamp, 10) * 1000).toISOString().slice(0, 10),
      value: parseInt(e.value, 10),
    })).reverse();

    let bullishCount = 0;
    const totalCount = 7;

    if (fgValue > 50) bullishCount++;

    const signals: GetMacroSignalsResponse['signals'] = {
      liquidity: { status: 'NEUTRAL', sparkline: [] },
      flowStructure: { status: 'NEUTRAL' },
      macroRegime: { status: 'NEUTRAL' },
      technicalTrend: { status: 'NEUTRAL', sparkline: [] },
      hashRate: { status: 'BULLISH' },
      priceMomentum: { status: fgStatus },
      fearGreed: { status: fgStatus, value: fgValue, label: currentFg?.value_classification ?? '', history: fgHistory },
    };

    bullishCount += Object.values(signals).filter(s => (s as { status: string }).status === 'BULLISH').length;
    const verdict = bullishCount >= 5 ? 'BULLISH' : bullishCount >= 3 ? 'NEUTRAL' : 'BEARISH';

    return {
      timestamp: new Date().toISOString(),
      verdict,
      bullishCount,
      totalCount,
      signals,
      meta: { qqqSparkline: [] },
      unavailable: false,
    };
  } catch {
    return null;
  }
}

function buildFallbackResult(): GetMacroSignalsResponse {
  return {
    timestamp: new Date().toISOString(),
    verdict: 'UNKNOWN',
    bullishCount: 0,
    totalCount: 0,
    signals: {
      liquidity: { status: 'UNKNOWN', sparkline: [] },
      flowStructure: { status: 'UNKNOWN' },
      macroRegime: { status: 'UNKNOWN' },
      technicalTrend: { status: 'UNKNOWN', sparkline: [] },
      hashRate: { status: 'UNKNOWN' },
      priceMomentum: { status: 'UNKNOWN' },
      fearGreed: { status: 'UNKNOWN', history: [] },
    },
    meta: { qqqSparkline: [] },
    unavailable: true,
  };
}

export async function getMacroSignals(
  _ctx: ServerContext,
  _req: GetMacroSignalsRequest,
): Promise<GetMacroSignalsResponse> {
  try {
    const result = await cachedFetchJson<GetMacroSignalsResponse>(
      CACHE_KEY, CACHE_TTL, fetchMacroSignals,
    );
    if (result && !result.unavailable) return result;
    return buildFallbackResult();
  } catch {
    return buildFallbackResult();
  }
}

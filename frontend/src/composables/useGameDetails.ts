import type { GameDetail } from '../types/game'

const shardCache = new Map<string, Record<string, GameDetail>>()
const inflightRequests = new Map<string, Promise<Record<string, GameDetail>>>()

export async function loadGameDetail(nsuid: string): Promise<GameDetail | null> {
  const shardKey = nsuid.length >= 2 && /^\d{2}$/.test(nsuid.slice(-2)) ? nsuid.slice(-2) : '00'

  let shard = shardCache.get(shardKey)
  if (!shard) {
    let req = inflightRequests.get(shardKey)
    if (!req) {
      req = fetch(`./data/details/${shardKey}.json`, { cache: 'default' })
        .then(async (res) => {
          if (!res.ok) return {}
          return (await res.json()) as Record<string, GameDetail>
        })
        .catch(() => ({}))
        .finally(() => {
          inflightRequests.delete(shardKey)
        })
      inflightRequests.set(shardKey, req)
    }
    shard = await req
    shardCache.set(shardKey, shard)
  }

  return shard[nsuid] ?? null
}

const LANG_CODE_LABELS: Record<string, string> = {
  zh: '中文',
  en: '英文',
  ja: '日文',
  ko: '韓文',
  fr: '法文',
  de: '德文',
  es: '西班牙文',
  it: '義大利文',
  nl: '荷蘭文',
  pt: '葡萄牙文',
  ru: '俄文',
  pl: '波蘭文',
  th: '泰文',
}

export function formatLanguages(codes?: string[], raw?: string): string {
  if (raw && raw.trim()) return raw.trim()
  if (!codes || codes.length === 0) return ''
  return codes.map((c) => LANG_CODE_LABELS[c.toLowerCase()] ?? c.toUpperCase()).join('、')
}

export function formatPlayers(playersMax?: number | null, playersText?: string): string {
  if (playersText && playersText.trim()) return playersText.trim()
  if (!playersMax || playersMax <= 0) return ''
  if (playersMax === 1) return '1 人'
  return `最多 ${playersMax} 人`
}

export function formatSizeMB(sizeMB?: number | null): string {
  if (!sizeMB || sizeMB <= 0) return ''
  if (sizeMB >= 1024) {
    return `${(sizeMB / 1024).toFixed(1)} GB`
  }
  return `${sizeMB} MB`
}

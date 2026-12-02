export type PlatformType = 'switch2' | 'switch2_edition' | 'switch'

export interface Game {
  nsuid: string
  title: string
  platform: PlatformType
  publisher: string
  releaseDate: string
  imageUrl: string
  storeUrl: string
  playersMax?: number | null
  playersText?: string
  categories?: string[]
  languages?: string[]
  sizeMB?: number | null
  salesStatus: string
  currency: string
  regularPrice: number
  discountPrice: number | null
  currentPrice: number
  discountPercent: number
  discountStart: string | null
  discountEnd: string | null
  isOnSale: boolean
  allTimeLow: number | null
  isAllTimeLow: boolean
  sources: string[]
}

export interface PriceHistoryPoint {
  d: string
  p: number
  r: number
}

export interface GameDetail {
  intro?: string
  description?: string
  screenshots?: string[]
  playModes?: string[]
  controllers?: string
  languagesRaw?: string
  priceHistory?: PriceHistoryPoint[]
}

export interface GamesPayload {
  updatedAt: string
  country: string
  currency: string
  stats: {
    total: number
    onSale: number
    switch2: number
    allTimeLow: number
  }
  games: Game[]
}

export type FilterTab = 'on_sale' | 'switch2' | 'switch' | 'wishlist' | 'all'

export type PlayersFilter = 'all' | 'multiplayer' | 'party' | 'single'

export type SortOption =
  | 'discount_desc'
  | 'ending_soon'
  | 'price_asc'
  | 'price_desc'
  | 'release_desc'

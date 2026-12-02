<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  formatLanguages,
  formatPlayers,
  formatSizeMB,
  loadGameDetail,
} from '../composables/useGameDetails'
import type { Game, GameDetail } from '../types/game'

const props = defineProps<{
  game: Game
  isWishlisted: boolean
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'toggle-wishlist', nsuid: string): void
}>()

const detail = ref<GameDetail | null>(null)
const loadingDetail = ref(true)
const activeScreenshot = ref<string | null>(null)
const coverStage = ref<'proxy' | 'direct' | 'failed'>('proxy')
const failedShotUrls = ref<Record<string, 'direct' | 'failed'>>({})

async function fetchDetail(nsuid: string) {
  loadingDetail.value = true
  detail.value = null
  activeScreenshot.value = null
  coverStage.value = 'proxy'
  failedShotUrls.value = {}
  try {
    detail.value = await loadGameDetail(nsuid)
  } finally {
    loadingDetail.value = false
  }
}

watch(
  () => props.game.nsuid,
  (nsuid) => {
    void fetchDetail(nsuid)
  },
  { immediate: true }
)

function onKeyDown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    if (activeScreenshot.value) {
      activeScreenshot.value = null
    } else {
      emit('close')
    }
  }
}

onMounted(() => {
  document.body.style.overflow = 'hidden'
  window.addEventListener('keydown', onKeyDown)
})

onUnmounted(() => {
  document.body.style.overflow = ''
  window.removeEventListener('keydown', onKeyDown)
})

const displayCoverUrl = computed(() => {
  const raw = props.game.imageUrl
  if (!raw || coverStage.value === 'failed') return ''
  if (coverStage.value === 'proxy') {
    return `https://wsrv.nl/?url=${encodeURIComponent(raw)}&w=720&output=webp`
  }
  return raw
})

function onCoverError() {
  if (coverStage.value === 'proxy') {
    coverStage.value = 'direct'
  } else {
    coverStage.value = 'failed'
  }
}

function getShotUrl(raw: string, width = 640): string {
  const state = failedShotUrls.value[raw]
  if (state === 'failed') return ''
  if (state === 'direct') return raw
  return `https://wsrv.nl/?url=${encodeURIComponent(raw)}&w=${width}&output=webp`
}

function onShotError(raw: string) {
  const state = failedShotUrls.value[raw]
  if (!state) {
    failedShotUrls.value = { ...failedShotUrls.value, [raw]: 'direct' }
  } else {
    failedShotUrls.value = { ...failedShotUrls.value, [raw]: 'failed' }
  }
}

const playersLabel = computed(() =>
  formatPlayers(props.game.playersMax, props.game.playersText)
)
const languagesLabel = computed(() =>
  formatLanguages(props.game.languages, detail.value?.languagesRaw)
)
const sizeLabel = computed(() => formatSizeMB(props.game.sizeMB))

const playModeLabels = computed(() => {
  const modes = detail.value?.playModes ?? []
  const map: Record<string, string> = {
    tv: 'TV 模式',
    tabletop: '桌上模式',
    handheld: '手提模式',
  }
  return modes.map((m) => map[m] ?? m)
})

const platformLabel = computed(() => {
  switch (props.game.platform) {
    case 'switch2':
      return 'Nintendo Switch 2'
    case 'switch2_edition':
      return 'Nintendo Switch 2 Edition'
    default:
      return 'Nintendo Switch'
  }
})

const reversedHistory = computed(() => {
  const list = detail.value?.priceHistory ?? []
  return [...list].reverse().slice(0, 12)
})

function formatTwd(price: number): string {
  return `NT$ ${price.toLocaleString('zh-TW')}`
}

function formatEndDate(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return new Intl.DateTimeFormat('zh-TW', {
    timeZone: 'Asia/Taipei',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(d)
}
</script>

<template>
  <div
    class="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-3 backdrop-blur-sm sm:p-6"
    role="dialog"
    aria-modal="true"
    @click.self="emit('close')"
  >
    <div
      class="relative flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-slate-800 bg-slate-900 text-slate-100 shadow-2xl"
    >
      <!-- Close button -->
      <button
        type="button"
        aria-label="關閉詳情"
        class="absolute right-3 top-3 z-20 flex h-9 w-9 items-center justify-center rounded-full bg-slate-950/80 text-lg text-slate-300 backdrop-blur transition hover:bg-slate-800 hover:text-white"
        @click="emit('close')"
      >
        ✕
      </button>

      <!-- Scrollable body -->
      <div class="overflow-y-auto">
        <!-- Hero Cover -->
        <div class="relative aspect-video w-full bg-slate-800 sm:aspect-[21/9]">
          <img
            v-if="displayCoverUrl"
            :src="displayCoverUrl"
            :alt="game.title"
            referrerpolicy="no-referrer"
            class="h-full w-full object-cover"
            @error="onCoverError"
          />
          <div
            v-else
            class="flex h-full w-full items-center justify-center text-sm text-slate-500"
          >
            無封面圖片
          </div>
          <div
            class="pointer-events-none absolute inset-0 bg-gradient-to-t from-slate-900 via-slate-900/30 to-transparent"
          />

          <div class="absolute bottom-3 left-4 right-4 flex flex-wrap items-end justify-between gap-2">
            <div class="flex flex-wrap gap-1.5">
              <span
                class="rounded-md bg-nintendo px-2.5 py-0.5 text-xs font-semibold text-white shadow"
              >
                {{ platformLabel }}
              </span>
              <span
                v-if="game.isAllTimeLow"
                class="rounded-md bg-amber-400 px-2.5 py-0.5 text-xs font-bold text-slate-950 shadow"
              >
                🔥 歷史新低
              </span>
              <span
                v-if="game.languages?.includes('zh')"
                class="rounded-md bg-emerald-500/90 px-2.5 py-0.5 text-xs font-semibold text-slate-950 shadow"
              >
                支援中文
              </span>
            </div>

            <span
              v-if="game.isOnSale && game.discountPercent > 0"
              class="rounded-lg bg-rose-600 px-3 py-1 text-base font-extrabold text-white shadow-md"
            >
              -{{ game.discountPercent }}%
            </span>
          </div>
        </div>

        <div class="space-y-6 p-5 sm:p-6">
          <!-- Title & Actions -->
          <div class="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <h2 class="text-xl font-bold leading-snug text-white sm:text-2xl">
                {{ game.title }}
              </h2>
              <p class="mt-1 text-xs text-slate-400 sm:text-sm">
                <span v-if="game.publisher">{{ game.publisher }}</span>
                <span v-if="game.publisher && game.releaseDate"> · </span>
                <span v-if="game.releaseDate">發售日 {{ game.releaseDate }}</span>
                <span class="ml-2 text-slate-500">NSUID: {{ game.nsuid }}</span>
              </p>
            </div>

            <div class="flex shrink-0 items-center gap-2">
              <button
                type="button"
                class="inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-sm font-medium transition"
                :class="
                  isWishlisted
                    ? 'border-rose-500/50 bg-rose-500/15 text-rose-300 hover:bg-rose-500/25'
                    : 'border-slate-700 bg-slate-800 text-slate-200 hover:bg-slate-700'
                "
                @click="emit('toggle-wishlist', game.nsuid)"
              >
                <span>{{ isWishlisted ? '♥ 已收藏' : '♡ 加入願望清單' }}</span>
              </button>
              <a
                :href="game.storeUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="inline-flex items-center gap-1 rounded-xl bg-nintendo px-3.5 py-2 text-sm font-semibold text-white transition hover:brightness-110"
              >
                商店頁面 ↗
              </a>
            </div>
          </div>

          <!-- Price Box -->
          <div
            class="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-950/60 p-4"
          >
            <div>
              <div class="text-xs text-slate-400">台灣 eShop 目前售價（TWD）</div>
              <div v-if="game.isOnSale" class="mt-1 flex items-baseline gap-2.5">
                <span class="text-2xl font-extrabold text-rose-400">
                  {{ formatTwd(game.currentPrice) }}
                </span>
                <span class="text-sm text-slate-500 line-through">
                  {{ formatTwd(game.regularPrice) }}
                </span>
              </div>
              <div v-else class="mt-1 text-2xl font-bold text-slate-100">
                {{ formatTwd(game.regularPrice) }}
              </div>
              <p
                v-if="game.allTimeLow !== null && game.allTimeLow < game.regularPrice"
                class="mt-1 text-xs text-amber-300/90"
              >
                追蹤以來最低價：{{ formatTwd(game.allTimeLow) }}
              </p>
            </div>

            <div v-if="game.isOnSale && game.discountEnd" class="text-right text-xs text-slate-400">
              <div>特價截止時間</div>
              <div class="mt-0.5 font-medium text-rose-300">
                {{ formatEndDate(game.discountEnd) }}
              </div>
            </div>
          </div>

          <!-- Specs Grid -->
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div class="rounded-xl border border-slate-800/80 bg-slate-950/40 p-3.5">
              <div class="text-xs text-slate-400">👥 遊玩人數</div>
              <div class="mt-1 text-sm font-semibold text-slate-100">
                {{ playersLabel || '暫無資料' }}
              </div>
            </div>

            <div class="rounded-xl border border-slate-800/80 bg-slate-950/40 p-3.5">
              <div class="text-xs text-slate-400">🏷️ 遊戲類型</div>
              <div class="mt-1 flex flex-wrap gap-1.5">
                <template v-if="game.categories && game.categories.length > 0">
                  <span
                    v-for="cat in game.categories"
                    :key="cat"
                    class="rounded-md bg-slate-800 px-2 py-0.5 text-xs font-medium text-slate-200"
                  >
                    {{ cat }}
                  </span>
                </template>
                <span v-else class="text-sm text-slate-400">暫無資料</span>
              </div>
            </div>

            <div class="rounded-xl border border-slate-800/80 bg-slate-950/40 p-3.5">
              <div class="text-xs text-slate-400">🌐 支援語言</div>
              <div class="mt-1 text-sm text-slate-200">
                {{ languagesLabel || '暫無資料' }}
              </div>
            </div>

            <div class="rounded-xl border border-slate-800/80 bg-slate-950/40 p-3.5">
              <div class="text-xs text-slate-400">💾 所需容量</div>
              <div class="mt-1 text-sm font-semibold text-slate-100">
                {{ sizeLabel || '暫無資料' }}
              </div>
            </div>

            <div
              v-if="playModeLabels.length > 0"
              class="rounded-xl border border-slate-800/80 bg-slate-950/40 p-3.5"
            >
              <div class="text-xs text-slate-400">🎮 支援遊玩模式</div>
              <div class="mt-1 flex flex-wrap gap-1.5">
                <span
                  v-for="mode in playModeLabels"
                  :key="mode"
                  class="rounded-md bg-slate-800 px-2 py-0.5 text-xs text-slate-200"
                >
                  {{ mode }}
                </span>
              </div>
            </div>

            <div
              v-if="detail?.controllers"
              class="rounded-xl border border-slate-800/80 bg-slate-950/40 p-3.5"
            >
              <div class="text-xs text-slate-400">🕹️ 對應控制器</div>
              <div class="mt-1 text-sm text-slate-200">
                {{ detail.controllers }}
              </div>
            </div>
          </div>

          <!-- Loading state for on-demand detail -->
          <div v-if="loadingDetail" class="py-4 text-center text-xs text-slate-400">
            載入遊戲簡介與截圖中...
          </div>

          <template v-else>
            <!-- Screenshots -->
            <div v-if="detail?.screenshots && detail.screenshots.length > 0">
              <h3 class="mb-2.5 text-sm font-semibold text-slate-200">遊戲截圖</h3>
              <div class="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                <button
                  v-for="shot in detail.screenshots"
                  :key="shot"
                  type="button"
                  class="group relative aspect-video overflow-hidden rounded-lg border border-slate-800 bg-slate-950 focus:outline-none focus:ring-2 focus:ring-rose-500"
                  @click="activeScreenshot = shot"
                >
                  <img
                    v-if="getShotUrl(shot)"
                    :src="getShotUrl(shot, 480)"
                    :alt="game.title"
                    loading="lazy"
                    referrerpolicy="no-referrer"
                    class="h-full w-full object-cover transition duration-300 group-hover:scale-105"
                    @error="onShotError(shot)"
                  />
                </button>
              </div>
            </div>

            <!-- Description -->
            <div v-if="detail?.intro || detail?.description">
              <h3 class="mb-2 text-sm font-semibold text-slate-200">遊戲介紹</h3>
              <p v-if="detail.intro" class="mb-2 text-sm font-medium text-rose-300">
                {{ detail.intro }}
              </p>
              <p
                v-if="detail.description"
                class="whitespace-pre-line text-sm leading-relaxed text-slate-300"
              >
                {{ detail.description }}
              </p>
            </div>

            <!-- Price History -->
            <div v-if="reversedHistory.length > 0">
              <h3 class="mb-2 text-sm font-semibold text-slate-200">歷史價格紀錄</h3>
              <div class="overflow-hidden rounded-xl border border-slate-800">
                <table class="w-full text-left text-xs">
                  <thead class="bg-slate-950/80 text-slate-400">
                    <tr>
                      <th class="px-3.5 py-2 font-medium">日期</th>
                      <th class="px-3.5 py-2 font-medium">價格</th>
                      <th class="px-3.5 py-2 font-medium">折扣</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-slate-800/80 bg-slate-900/60">
                    <tr v-for="pt in reversedHistory" :key="pt.d">
                      <td class="px-3.5 py-2 text-slate-300">{{ pt.d }}</td>
                      <td
                        class="px-3.5 py-2 font-semibold"
                        :class="pt.p < pt.r ? 'text-rose-400' : 'text-slate-200'"
                      >
                        {{ formatTwd(pt.p) }}
                      </td>
                      <td class="px-3.5 py-2 text-slate-400">
                        <span v-if="pt.p < pt.r && pt.r > 0" class="text-rose-300">
                          -{{ Math.round((1 - pt.p / pt.r) * 100) }}%
                        </span>
                        <span v-else>原價</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </template>
        </div>
      </div>
    </div>

    <!-- Screenshot Lightbox -->
    <div
      v-if="activeScreenshot"
      class="fixed inset-0 z-[60] flex items-center justify-center bg-black/90 p-4"
      @click="activeScreenshot = null"
    >
      <img
        :src="getShotUrl(activeScreenshot, 1280)"
        :alt="game.title"
        referrerpolicy="no-referrer"
        class="max-h-[90vh] max-w-[92vw] rounded-xl object-contain shadow-2xl"
        @error="onShotError(activeScreenshot)"
      />
    </div>
  </div>
</template>

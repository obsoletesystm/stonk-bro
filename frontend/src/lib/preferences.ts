import { useState } from 'react'

// Settings that only change how this browser shows things, so they live here, not on the server
const KEY = 'stonk-bro-preferences'

export interface Preferences {
  defaultPortfolioId: number | null
  trendingWindowHours: number
  watchMaxPrice: number | null // null: the scan's own limit
  watchMinVolume: number | null
  recentSymbols: string[] // stock pages opened, newest first
}

const DEFAULTS: Preferences = { defaultPortfolioId: null, trendingWindowHours: 48, watchMaxPrice: null, watchMinVolume: null, recentSymbols: [] }

function load(): Preferences {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || '{}') }
  } catch {
    return DEFAULTS
  }
}

function save(prefs: Preferences) {
  try {
    localStorage.setItem(KEY, JSON.stringify(prefs))
  } catch {
    // storage blocked or full: the choice is not kept, and the page still works
  }
}

export function rememberSymbol(symbol: string) {
  const prefs = load()
  save({ ...prefs, recentSymbols: [symbol, ...prefs.recentSymbols.filter((s) => s !== symbol)].slice(0, 8) })
}

export function usePreferences() {
  const [prefs, setPrefs] = useState<Preferences>(load)
  const update = (patch: Partial<Preferences>) => {
    const next = { ...prefs, ...patch }
    save(next)
    setPrefs(next)
  }
  return [prefs, update] as const
}

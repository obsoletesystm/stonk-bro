import { useState } from 'react'

// Settings that only change how this browser shows things, so they live here, not on the server
const KEY = 'stonk-bro-preferences'

export interface Preferences {
  defaultPortfolioId: number | null
  trendingWindowHours: number
  watchMaxPrice: number | null // null: the scan's own limit
  watchMinVolume: number | null
}

const DEFAULTS: Preferences = { defaultPortfolioId: null, trendingWindowHours: 48, watchMaxPrice: null, watchMinVolume: null }

function load(): Preferences {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || '{}') }
  } catch {
    return DEFAULTS
  }
}

export function usePreferences() {
  const [prefs, setPrefs] = useState<Preferences>(load)
  const update = (patch: Partial<Preferences>) => {
    const next = { ...prefs, ...patch }
    localStorage.setItem(KEY, JSON.stringify(next))
    setPrefs(next)
  }
  return [prefs, update] as const
}

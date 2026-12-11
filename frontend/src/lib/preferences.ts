import { useState } from 'react'

// Settings that only change how this browser shows things, so they live here, not on the server
const KEY = 'stonk-bro-preferences'

export interface Preferences {
  birthYear: number | null // for TFSA room
  otherContributions: number // TFSA contributions made before the deposits saved here
  defaultPortfolioId: number | null
}

const DEFAULTS: Preferences = { birthYear: null, otherContributions: 0, defaultPortfolioId: null }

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

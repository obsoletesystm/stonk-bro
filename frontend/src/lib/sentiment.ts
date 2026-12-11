// Scores run from -1 to 1. The backend calls anything within 0.15 of zero neutral
export const sentimentKind = (score?: number | null) =>
  score == null ? 'unknown' : score > 0.15 ? 'positive' : score < -0.15 ? 'negative' : 'neutral'

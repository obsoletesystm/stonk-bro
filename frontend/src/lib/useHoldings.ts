import { useQuery, useQueries } from '@tanstack/react-query'
import { getPortfolios, getPortfolioPerformance } from './api'
import type { Portfolio, PortfolioPerformance } from '../types'

// Every portfolio's holdings, for the pages that show or filter by what you own
export function useHoldings(refetchInterval?: number) {
  const portfoliosQuery = useQuery({
    queryKey: ['portfolios'],
    queryFn: async () => (await getPortfolios()).data as Portfolio[],
  })
  const portfolios = portfoliosQuery.data || []
  const performances = useQueries({
    queries: portfolios.map((p) => ({
      queryKey: ['portfolio-performance', p.id],
      queryFn: async (): Promise<PortfolioPerformance> => (await getPortfolioPerformance(p.id)).data,
      refetchInterval,
    })),
  })
  const holdings = performances.flatMap((q) => q.data?.holdings || [])
  return { portfoliosQuery, portfolios, performances, holdings }
}

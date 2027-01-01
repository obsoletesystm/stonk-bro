import { useQuery } from '@tanstack/react-query'
import { getNotifications } from './api'
import type { Notifications } from '../types'

// Triggered alerts, shared by the menu badge and the Alerts page. Fetched again each minute.
export const useNotifications = () =>
  useQuery({
    queryKey: ['notifications'],
    queryFn: async () => (await getNotifications()).data as Notifications,
    refetchInterval: 60_000,
  })

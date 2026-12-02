import { useQuery } from '@tanstack/react-query'
import { useAuth } from './useAuth'
import api, { retryUnlessForbidden } from '../api'

export function useLocations() {
  const { locationsEnabled } = useAuth()
  const { data } = useQuery({
    queryKey: ['locations'],
    queryFn: () => api.get('/locations').then(r => r.data),
    enabled: locationsEnabled,
    retry: retryUnlessForbidden,
  })
  return { enabled: locationsEnabled, locations: locationsEnabled ? (data ?? []) : [] }
}

export function locationNameMap(locations) {
  return Object.fromEntries(locations.map(l => [l.id, l.name]))
}

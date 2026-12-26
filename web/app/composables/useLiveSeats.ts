import type { MaybeRefOrGetter } from 'vue'
import type { EventItem, SeatsUpdate } from '~/types/api'

export type LiveStatus = 'connecting' | 'connected' | 'reconnecting'

export const useLiveSeats = () =>
    useState<Record<number, SeatsUpdate>>('live-seats', () => ({}))

export const useLiveConnection = () =>
    useState<LiveStatus>('live-connection', () => 'connecting')

export function useFreeSeats(event: MaybeRefOrGetter<Pick<EventItem, 'id' | 'free_seats' | 'status'>>) {
    const live = useLiveSeats()
    return computed(() => {
        const { id, free_seats, status } = toValue(event)
        const update = live.value[id]
        if ((update?.status ?? status) !== 'published') return 0
        return update?.free_seats ?? free_seats
    })
}

export function useLiveStatus(event: MaybeRefOrGetter<Pick<EventItem, 'id' | 'status'>>) {
    const live = useLiveSeats()
    return computed(() => {
        const { id, status } = toValue(event)
        return live.value[id]?.status ?? status
    })
}

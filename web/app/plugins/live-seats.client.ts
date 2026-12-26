import type { SeatsUpdate } from '~/types/api'

export default defineNuxtPlugin(() => {
    const live = useLiveSeats()
    const connection = useLiveConnection()

    onNuxtReady(() => {
        useEventStream('/api/live/seats', ['snapshot', 'seats'], (type, data) => {
            if (type === 'snapshot') {
                const items: SeatsUpdate[] = JSON.parse(data)
                for (const item of items) live.value[item.event_id] = item
            }
            else {
                const item: SeatsUpdate = JSON.parse(data)
                live.value[item.event_id] = item
            }
        }, connection)
    })
})

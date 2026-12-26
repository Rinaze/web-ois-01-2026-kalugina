import type { MaybeRefOrGetter, Ref } from 'vue'
import type { LiveStatus } from '~/composables/useLiveSeats'

const HIDDEN_CLOSE_MS = 60_000

/**
 * EventSource с индикатором связи и «сонным» режимом:
 * вкладка скрыта дольше минуты — поток закрываем, показали — открываем заново
 * (сервер при подключении присылает свежий снимок, числа не расходятся).
 */
export function useEventStream(
    url: MaybeRefOrGetter<string>,
    events: string[],
    onEvent: (type: string, data: string) => void,
    statusRef?: Ref<LiveStatus>,
) {
    const status = statusRef ?? ref<LiveStatus>('connecting')
    let source: EventSource | null = null
    let hideTimer: ReturnType<typeof setTimeout> | undefined

    function connect() {
        if (!import.meta.client) return
        source?.close()
        const s = new EventSource(toValue(url))
        source = s
        status.value = 'connecting'
        s.onopen = () => {
            status.value = 'connected'
        }
        s.onerror = () => {
            if (s.readyState === EventSource.CLOSED) {
                status.value = 'reconnecting'
                setTimeout(() => {
                    if (source === s) connect()
                }, 3000)
            }
            else {
                status.value = 'reconnecting'
            }
        }
        for (const name of events) {
            s.addEventListener(name, (message) => onEvent(name, message.data))
        }
    }

    function disconnect() {
        source?.close()
        source = null
    }

    function onVisibility() {
        if (document.visibilityState === 'hidden') {
            hideTimer = setTimeout(() => {
                disconnect()
                status.value = 'reconnecting'
            }, HIDDEN_CLOSE_MS)
        }
        else {
            clearTimeout(hideTimer)
            if (!source) connect()
        }
    }

    if (import.meta.client) {
        document.addEventListener('visibilitychange', onVisibility)
        if (getCurrentInstance()) {
            onMounted(connect)
            onScopeDispose(() => {
                clearTimeout(hideTimer)
                document.removeEventListener('visibilitychange', onVisibility)
                disconnect()
            })
        }
        else {
            connect()
        }
    }

    return { status, reconnect: connect }
}

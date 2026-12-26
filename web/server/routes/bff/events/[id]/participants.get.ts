import type { Participant } from '~/types/api'

export default defineEventHandler(async (event) => {
    const id = idParam(event)
    const { status, data } = await callApi<Participant[]>(event, `/api/events/${id}/registrations`)
    if (status !== 200) {
        setResponseStatus(event, status)
        return data
    }
    return (data ?? []).map(({ user_id, full_name, created_at }) => ({ user_id, full_name, created_at }))
})

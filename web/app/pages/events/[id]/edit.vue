<script setup lang="ts">
import type { EventItem } from '~/types/api'

definePageMeta({ middleware: 'organizer' })
useSeoMeta({ title: 'Изменить мероприятие', robots: 'noindex' })

const route = useRoute()

let event: EventItem | null = null
try {
  event = await useRequestFetch()<EventItem>(`/bff/events/${route.params.id}`)
}
catch (e) {
  const status = (e as { status?: number; statusCode?: number })?.status
    ?? (e as { statusCode?: number })?.statusCode
  const missing = status === 404 || status === 403 || status === 422
  throw createError({
    status: missing ? 404 : 502,
    statusText: missing ? 'Not Found' : 'Bad Gateway',
    message: missing ? 'Такого мероприятия нет' : 'Не удалось загрузить мероприятие',
    fatal: true,
  })
}

const user = useUser()
const canEdit = computed(() => {
  const u = user.value
  if (!u || !event) return false
  return u.role === 'admin' || (u.role === 'organizer' && u.clubs.some(c => c.id === event!.club_id))
})

if (!canEdit.value) {
  throw createError({ status: 403, statusText: 'Forbidden', message: 'Вы не можете изменить это мероприятие', fatal: true })
}
</script>

<template>
  <EventForm :event="event" />
</template>

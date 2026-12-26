<script setup lang="ts">
import type { Club, EventPage } from '~/types/api'

const route = useRoute()
const config = useRuntimeConfig()

const slug = String(route.params.slug)

const { data: club, error } = await useFetch<Club>(`/api/clubs/slug/${slug}`)

if (error.value) {
  const notFound = error.value.status === 404 || error.value.status === 422
  throw createError({
    status: notFound ? 404 : 502,
    statusText: notFound ? 'Not Found' : 'Bad Gateway',
    message: notFound ? 'Такого клуба нет' : 'Не удалось загрузить клуб',
    fatal: true,
  })
}

const { data: afisha } = await useFetch<EventPage>('/api/events', {
  query: { club_id: club.value?.id, size: 100 },
})

const title = computed(() => club.value?.name ?? 'Клуб')
const description = computed(
  () => club.value?.description || `Мероприятия ${club.value?.name ?? 'клуба'}: афиша и запись онлайн.`,
)

useSeoMeta({
  title,
  description,
  ogTitle: title,
  ogDescription: description,
  ogImage: `${config.public.siteUrl}/og-default.png`,
  ogImageWidth: 1200,
  ogImageHeight: 630,
  ogUrl: `${config.public.siteUrl}/clubs/${slug}`,
  ogType: 'website',
  ogSiteName: 'WEB-ОИС',
  ogLocale: 'ru_RU',
  twitterCard: 'summary_large_image',
})
</script>

<template>
  <div v-if="club">
    <h1>{{ club.name }}</h1>
    <p v-if="club.description" class="club__description">{{ club.description }}</p>

    <p v-if="!afisha?.items.length" class="empty">У клуба пока нет мероприятий</p>

    <div v-else class="grid">
      <EventCard v-for="event in afisha.items" :key="event.id" :event="event" />
    </div>
  </div>
</template>

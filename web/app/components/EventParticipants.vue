<script setup lang="ts">
import type { Participant } from '~/types/api'

const props = defineProps<{ eventId: number }>()

const { data, status } = await useFetch<Participant[]>(`/bff/events/${props.eventId}/participants`, {
  server: false,
  immediate: true,
})
</script>

<template>
  <section v-if="status === 'success'" class="participants">
    <h2>Участники ({{ data?.length ?? 0 }})</h2>
    <p v-if="!data?.length" class="empty">Пока никто не записался.</p>
    <ol v-else class="participants__list">
      <li v-for="p in data" :key="p.user_id">
        {{ p.full_name }} — {{ formatDate(p.created_at) }}, {{ formatTime(p.created_at) }}
      </li>
    </ol>
  </section>
</template>

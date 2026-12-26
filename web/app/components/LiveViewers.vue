<script setup lang="ts">
import type { ViewersUpdate } from '~/types/api'

const props = defineProps<{ eventId: number }>()

const viewers = ref<number | null>(null)

useEventStream(`/api/live/events/${props.eventId}/viewers`, ['viewers'], (_type, data) => {
  viewers.value = (JSON.parse(data) as ViewersUpdate).viewers
})
</script>

<template>
  <p v-if="viewers !== null" class="viewers">Сейчас смотрят: {{ viewers }}</p>
</template>

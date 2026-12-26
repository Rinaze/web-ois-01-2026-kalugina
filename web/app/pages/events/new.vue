<script setup lang="ts">
import type { EventItem } from '~/types/api'

definePageMeta({ middleware: 'organizer' })
useSeoMeta({ title: 'Новое мероприятие', robots: 'noindex' })
</script>

<template>
  <EventForm />
</template>

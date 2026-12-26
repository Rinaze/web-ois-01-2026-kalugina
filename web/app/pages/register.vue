<script setup lang="ts">
import type { User } from '~/types/api'

const route = useRoute()
const user = useUser()

const fullName = ref('')
const email = ref('')
const password = ref('')

const emailError = ref('')
const passwordError = ref('')
const formError = ref('')
const pending = ref(false)

const next = computed(() => {
  const value = String(route.query.next ?? '/')
  return value.startsWith('/') && !value.startsWith('//') && !value.startsWith('/\\') ? value : '/'
})

type ApiIssue = { loc?: unknown[], msg?: string }

function fieldIssue(error: unknown, field: string): ApiIssue | null {
  const detail = (error as { data?: { detail?: unknown } } | null)?.data?.detail
  if (!Array.isArray(detail)) return null
  return (detail as ApiIssue[]).find(item =>
    Array.isArray(item.loc) && item.loc.map(String).join('.').endsWith(field),
  ) ?? null
}

async function submit() {
  emailError.value = ''
  passwordError.value = ''
  formError.value = ''
  pending.value = true
  try {
    user.value = await $fetch<User>('/bff/register', {
      method: 'POST',
      body: { full_name: fullName.value, email: email.value, password: password.value },
    })
    await navigateTo(next.value)
  }
  catch (e) {
    const status = (e as { status?: number; statusCode?: number })?.status
      ?? (e as { statusCode?: number })?.statusCode
    const detail = (e as { data?: { detail?: unknown } } | null)?.data?.detail

    if (status === 409 || (typeof detail === 'string' && detail.includes('email'))) {
      emailError.value = typeof detail === 'string' ? detail : 'Этот email уже зарегистрирован'
    }
    else if (fieldIssue(e, 'password')) {
      passwordError.value = 'Пароль — не короче 15 символов'
    }
    else if (fieldIssue(e, 'email')) {
      emailError.value = 'Проверьте адрес почты'
    }
    else {
      formError.value = apiErrorMessage(e)
    }
  }
  finally {
    pending.value = false
  }
}

useSeoMeta({ title: 'Регистрация', robots: 'noindex' })
</script>

<template>
  <form class="form" @submit.prevent="submit">
    <h1>Регистрация</h1>
    <label class="field">
      <span>Имя</span>
      <input v-model.trim="fullName" type="text" autocomplete="name" required>
    </label>
    <label class="field">
      <span>Email</span>
      <input v-model.trim="email" type="email" autocomplete="username" required>
      <p v-if="emailError" class="field__error">{{ emailError }}</p>
    </label>
    <label class="field">
      <span>Пароль</span>
      <input v-model="password" type="password" autocomplete="new-password" required minlength="15">
      <p v-if="passwordError" class="field__error">{{ passwordError }}</p>
    </label>
    <p v-if="formError" class="form__error" role="alert">{{ formError }}</p>
    <button class="button" :disabled="pending">{{ pending ? 'Регистрируем…' : 'Зарегистрироваться' }}</button>
    <p class="form__hint">Уже есть аккаунт? <NuxtLink to="/login">Войти</NuxtLink></p>
  </form>
</template>

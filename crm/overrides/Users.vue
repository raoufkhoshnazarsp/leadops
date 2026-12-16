<template>
  <div class="flex h-full flex-col gap-6 p-6 text-ink-gray-8" dir="rtl">
    <div class="flex items-start justify-between gap-4 px-2 pt-2">
      <div class="flex flex-col gap-1">
        <h2 class="text-2xl-semibold">کاربران</h2>
        <p class="text-p-base text-ink-gray-6">کاربران CRM، نقش عملیاتی و سطح دسترسی آن‌ها را مدیریت کنید.</p>
      </div>
      <Button label="افزودن کاربر" icon-left="plus" variant="solid" @click="activeSettingsPage = 'افزودن کاربر'" />
    </div>
    <div v-if="options.loading" class="mt-28 flex h-full w-full justify-center"><Button loading variant="ghost" size="2xl" /></div>
    <div v-else class="flex min-h-0 flex-col gap-4">
      <div class="flex items-center gap-2 px-2">
        <TextInput ref="searchRef" v-model="search" placeholder="جست‌وجوی نام یا ایمیل" class="w-full" :debounce="250" />
        <Select v-model="currentRole" class="shrink-0" :options="roleFilters" />
      </div>
      <ul class="divide-y divide-outline-elevation-2 overflow-y-auto px-2">
        <li v-for="user in usersList" :key="user.name" class="flex items-center justify-between py-2.5">
          <div class="flex items-center gap-3">
            <Avatar :image="user.user_image" :label="user.full_name" size="xl" />
            <div><div class="text-p-base text-ink-gray-8">{{ user.full_name }}</div><div class="text-p-sm text-ink-gray-5" dir="ltr">{{ user.name }}</div></div>
          </div>
          <div class="flex items-center gap-2">
            <span v-if="!user.enabled" class="rounded-lg bg-surface-red-1 px-2 py-1 text-p-sm text-ink-red-3">غیرفعال</span>
            <span class="rounded-lg border border-outline-gray-2 bg-surface-gray-1 px-3 py-1.5 text-p-sm text-ink-gray-7">{{ roleLabel(user.custom_team_role_fa) }}</span>
            <Button label="ویرایش" variant="subtle" @click="edit(user.name)" />
          </div>
        </li>
      </ul>
    </div>
  </div>
</template>

<script setup>
import { activeSettingsPage } from '@/composables/settings'
import { Avatar, Button, Select, TextInput, createResource } from 'frappe-ui'
import { computed, onMounted, ref } from 'vue'

const options = createResource({ url: 'crm.api.session.get_user_admin_options', auto: true })
const searchRef = ref(null)
const search = ref('')
const currentRole = ref('All')
const roleFilters = [
  { label: 'همه نقش‌ها', value: 'All' },
  { label: 'ادمین', value: 'ادمین کل' },
  { label: 'مدیر ورتیکال', value: 'مدیر ورتیکال' },
  { label: 'کارشناس جذب', value: 'کارشناس جذب' },
  { label: 'مدیر پلتفرم', value: 'مدیر پلتفرم' },
  { label: 'کارشناس پلتفرم', value: 'کارشناس پلتفرم' },
]
const roleLabel = (role) => ({ 'ادمین کل': 'ادمین', 'مدیر ورتیکال': 'مدیر ورتیکال', 'کارشناس جذب': 'کارشناس جذب', 'مدیر پلتفرم': 'مدیر پلتفرم', 'کارشناس پلتفرم': 'کارشناس پلتفرم' }[role] || role || 'تعیین‌نشده')
const usersList = computed(() => (options.data?.users || [])
  .filter((user) => !search.value || `${user.full_name} ${user.name}`.toLowerCase().includes(search.value.toLowerCase()))
  .filter((user) => currentRole.value === 'All' || user.custom_team_role_fa === currentRole.value))

function edit(email) {
  sessionStorage.setItem('leadops-edit-user', email)
  activeSettingsPage.value = 'ویرایش کاربر'
}

onMounted(() => searchRef.value?.el?.focus())
</script>

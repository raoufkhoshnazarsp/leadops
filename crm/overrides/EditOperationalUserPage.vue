<template>
  <div class="flex h-full flex-col gap-4 overflow-y-auto p-3 text-ink-gray-8 md:gap-6 md:p-6" dir="rtl">
    <div class="flex flex-col items-start justify-between gap-3 px-1 pt-1 sm:flex-row sm:gap-4 md:px-2 md:pt-2">
      <div>
        <h2 class="text-2xl-semibold">ویرایش کاربر</h2>
        <p class="mt-1 text-p-base text-ink-gray-6">مشخصات، دسترسی و جایگاه تیمی کاربر هم‌زمان به‌روزرسانی می‌شود.</p>
      </div>
      <Button label="بازگشت به کاربران" variant="subtle" @click="back" />
    </div>

    <div v-if="options.loading" class="mt-24 flex justify-center"><Button loading variant="ghost" size="2xl" /></div>
    <div v-else-if="!selected" class="mx-auto w-full max-w-2xl rounded-xl border border-outline-gray-2 bg-surface-white p-5 text-center">
      <p>کاربر انتخاب‌شده پیدا نشد.</p>
      <Button class="mt-3" label="بازگشت" @click="back" />
    </div>
    <form v-else class="mx-auto grid w-full max-w-2xl grid-cols-1 gap-4 rounded-xl border border-outline-gray-2 bg-surface-white p-4 md:grid-cols-2 md:p-5" @submit.prevent="submit">
      <FormControl v-model="form.first_name" label="نام" placeholder="نام" required />
      <FormControl v-model="form.last_name" label="نام خانوادگی" placeholder="نام خانوادگی" />
      <FormControl v-model="form.email" class="md:col-span-2" type="email" label="ایمیل سازمانی / نام کاربری" disabled description="نام کاربری پس از ساخت تغییر نمی‌کند." />
      <FormControl v-model="form.password" class="md:col-span-2" type="password" label="رمز جدید (اختیاری)" description="اگر خالی بماند، رمز فعلی تغییر نمی‌کند؛ در صورت ورود حداقل ۱۲ کاراکتر." />
      <FormControl v-model="form.team_role" type="select" label="نقش" :options="roleOptions" required />
      <FormControl v-if="form.team_role !== 'ادمین کل'" v-model="form.vertical" type="select" label="تیم سازمانی" placeholder="انتخاب تیم" :options="teamOptions" required />
      <FormControl v-if="isSpecialist" v-model="form.manager" class="md:col-span-2" type="select" label="مدیر مستقیم" placeholder="انتخاب مدیر مستقیم" :options="managerOptions" description="فقط مدیران فعال همان تیم نمایش داده می‌شوند." required />
      <div class="md:col-span-2 flex items-center justify-between rounded-lg bg-surface-gray-1 p-3">
        <div><div class="text-p-base">حساب فعال باشد</div><div class="text-p-sm text-ink-gray-5">کاربر غیرفعال امکان ورود به CRM را ندارد.</div></div>
        <Switch v-model="form.enabled" />
      </div>
      <div class="md:col-span-2 flex justify-end gap-2 pt-2">
        <Button label="انصراف" variant="subtle" type="button" @click="back" />
        <Button label="ذخیره تغییرات" variant="solid" type="submit" :loading="updateUser.loading" :disabled="!valid" />
      </div>
    </form>
  </div>
</template>

<script setup>
import { activeSettingsPage } from '@/composables/settings'
import { usersStore } from '@/stores/users'
import { Button, FormControl, Switch, createResource, toast } from 'frappe-ui'
import { computed, reactive, ref, watch } from 'vue'

const { users } = usersStore()
const email = sessionStorage.getItem('leadops-edit-user') || ''
const loaded = ref(false)
const form = reactive({ email, first_name: '', last_name: '', password: '', team_role: '', vertical: '', manager: '', enabled: true })
const options = createResource({ url: 'crm.api.session.get_user_admin_options', auto: true })
const selected = computed(() => (options.data?.users || []).find((item) => item.name === email))
const roleOptions = [
  { label: 'کارشناس جذب', value: 'کارشناس جذب' },
  { label: 'مدیر ورتیکال', value: 'مدیر ورتیکال' },
  { label: 'کارشناس پلتفرم', value: 'کارشناس پلتفرم' },
  { label: 'مدیر پلتفرم', value: 'مدیر پلتفرم' },
  { label: 'ادمین کل', value: 'ادمین کل' },
]
const verticalLabels = { Digital: 'دیجیتال', Fashion: 'مد و پوشاک', FMCG: 'کالای مصرفی', Gold: 'طلا', 'H&B': 'سلامت و زیبایی', Home: 'خانه و آشپزخانه', Services: 'خدمات', Platform: 'پلتفرم' }
const isPlatformRole = computed(() => ['مدیر پلتفرم','کارشناس پلتفرم'].includes(form.team_role))
const isSpecialist = computed(() => ['کارشناس جذب','کارشناس پلتفرم'].includes(form.team_role))
const teamOptions = computed(() => (options.data?.teams || options.data?.verticals || []).filter((value) => isPlatformRole.value ? value === 'Platform' : value !== 'Platform').map((value) => ({ label: `${verticalLabels[value] || value} — ${value}`, value })))
const managerOptions = computed(() => (options.data?.managers || [])
  .filter((item) => item.name !== email && item.custom_owning_vertical === form.vertical && item.custom_team_role_fa === (form.team_role === 'کارشناس پلتفرم' ? 'مدیر پلتفرم' : 'مدیر ورتیکال'))
  .map((item) => ({ label: `${item.full_name} — ${item.name}`, value: item.name })))
const valid = computed(() => form.first_name.trim() && (!form.password || form.password.length >= 12) && form.team_role && (form.team_role === 'ادمین کل' || form.vertical) && (!isSpecialist.value || form.manager))

watch(selected, (user) => {
  if (!user || loaded.value) return
  form.first_name = user.first_name || ''
  form.last_name = user.last_name || ''
  form.team_role = user.custom_team_role_fa || (user.role_profile_name === 'کارشناس جذب' ? 'کارشناس جذب' : 'مدیر ورتیکال')
  form.vertical = user.custom_owning_vertical || ''
  form.manager = user.custom_team_manager || ''
  form.enabled = Boolean(user.enabled)
  loaded.value = true
}, { immediate: true })
watch(() => form.vertical, () => {
  if (loaded.value && isSpecialist.value && !managerOptions.value.some((item) => item.value === form.manager)) form.manager = ''
})
watch(() => form.team_role, (role) => {
  if (role === 'ادمین کل') { form.vertical = ''; form.manager = '' }
  else if (['مدیر ورتیکال','مدیر پلتفرم'].includes(role)) form.manager = ''
  if (['مدیر پلتفرم','کارشناس پلتفرم'].includes(role)) form.vertical = 'Platform'
  else if (form.vertical === 'Platform') form.vertical = ''
})

const updateUser = createResource({
  url: 'crm.api.session.update_operational_user',
  method: 'POST',
  makeParams: () => ({ ...form, enabled: form.enabled ? 1 : 0 }),
  onSuccess(data) {
    toast.success(data?.message || 'اطلاعات کاربر ذخیره شد.')
    users.reload()
    back()
  },
  onError(error) { toast.error(error?.messages?.[0] || 'ذخیره تغییرات کاربر ناموفق بود.') },
})
function submit() { if (valid.value) updateUser.submit() }
function back() { sessionStorage.removeItem('leadops-edit-user'); activeSettingsPage.value = 'کاربران' }
</script>

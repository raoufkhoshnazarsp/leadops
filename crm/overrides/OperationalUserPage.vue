<template>
  <div class="flex h-full flex-col gap-4 overflow-y-auto p-3 text-ink-gray-8 md:gap-6 md:p-6" dir="rtl">
    <div class="flex flex-col items-start justify-between gap-3 px-1 pt-1 sm:flex-row sm:gap-4 md:px-2 md:pt-2">
      <div><h2 class="text-2xl-semibold">افزودن کاربر</h2><p class="mt-1 text-p-base text-ink-gray-6">حساب ورود، نقش و جایگاه تیمی کاربر هم‌زمان ثبت می‌شود.</p></div>
      <Button label="بازگشت به کاربران" variant="subtle" @click="activeSettingsPage = 'کاربران'" />
    </div>
    <form class="mx-auto grid w-full max-w-2xl grid-cols-1 gap-4 rounded-xl border border-outline-gray-2 bg-surface-white p-4 md:grid-cols-2 md:p-5" @submit.prevent="submit">
      <FormControl v-model="form.first_name" label="نام" placeholder="نام" required />
      <FormControl v-model="form.last_name" label="نام خانوادگی" placeholder="نام خانوادگی" />
      <FormControl v-model="form.email" class="md:col-span-2" type="email" label="ایمیل سازمانی / نام کاربری" placeholder="name@snapppay.ir" required />
      <FormControl v-model="form.password" class="md:col-span-2" type="password" label="رمز اولیه" description="حداقل ۱۲ کاراکتر؛ کاربر می‌تواند بعداً آن را تغییر دهد." required />
      <FormControl v-model="form.team_role" type="select" label="نقش" :options="roleOptions" required />
      <FormControl v-if="form.team_role !== 'ادمین کل'" v-model="form.vertical" type="select" label="تیم سازمانی" placeholder="انتخاب تیم" :options="teamOptions" required />
      <FormControl v-if="isSpecialist" v-model="form.manager" class="md:col-span-2" type="select" label="مدیر مستقیم" placeholder="انتخاب مدیر مستقیم" :options="managerOptions" description="فقط مدیران فعال همان تیم نمایش داده می‌شوند." required />
      <div class="md:col-span-2 flex justify-end gap-2 pt-2">
        <Button label="انصراف" variant="subtle" type="button" @click="activeSettingsPage = 'کاربران'" />
        <Button label="ساخت کاربر" variant="solid" type="submit" :loading="createUser.loading" :disabled="!valid" />
      </div>
    </form>
  </div>
</template>

<script setup>
import { activeSettingsPage } from '@/composables/settings'
import { usersStore } from '@/stores/users'
import { Button, FormControl, createResource, toast } from 'frappe-ui'
import { computed, reactive, watch } from 'vue'

const { users } = usersStore()
const form = reactive({ first_name: '', last_name: '', email: '', password: '', team_role: 'کارشناس جذب', vertical: '', manager: '' })
const options = createResource({ url: 'crm.api.session.get_user_admin_options', auto: true })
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
  .filter((item) => item.custom_owning_vertical === form.vertical && item.custom_team_role_fa === (form.team_role === 'کارشناس پلتفرم' ? 'مدیر پلتفرم' : 'مدیر ورتیکال'))
  .map((item) => ({ label: `${item.full_name} — ${item.name}`, value: item.name })))
const valid = computed(() => form.first_name.trim() && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim()) && form.password.length >= 12 && (form.team_role === 'ادمین کل' || form.vertical) && (!isSpecialist.value || form.manager))
watch(() => form.vertical, () => { if (!managerOptions.value.some((item) => item.value === form.manager)) form.manager = managerOptions.value[0]?.value || '' })
watch(() => form.team_role, (role) => { if (role === 'ادمین کل') { form.vertical = ''; form.manager = '' } else if (['مدیر ورتیکال','مدیر پلتفرم'].includes(role)) form.manager = ''; if (['مدیر پلتفرم','کارشناس پلتفرم'].includes(role)) form.vertical = 'Platform'; else if (form.vertical === 'Platform') form.vertical = '' })

const createUser = createResource({
  url: 'crm.api.session.create_operational_user',
  method: 'POST',
  makeParams: () => ({ ...form }),
  onSuccess(data) {
    toast.success(data?.message || 'کاربر با موفقیت ساخته شد.')
    users.reload()
    activeSettingsPage.value = 'کاربران'
  },
  onError(error) { toast.error(error?.messages?.[0] || 'ساخت کاربر ناموفق بود.') },
})
function submit() { if (valid.value) createUser.submit() }
</script>

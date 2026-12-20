<template>
  <aside ref="panelElement" class="flex shrink-0 flex-col border-r border-outline-gray-1 bg-surface-white text-ink-gray-8" dir="rtl">
    <div class="sticky top-0 z-10 flex items-start justify-between gap-2 border-b border-outline-gray-1 bg-surface-white px-4 py-3">
      <div class="min-w-0">
        <h3 class="text-lg-semibold">{{ isCreate ? 'افزودن کاربر' : 'ویرایش کاربر' }}</h3>
        <p class="truncate text-p-sm text-ink-gray-5" dir="ltr">{{ isCreate ? 'حساب جدید' : user?.name }}</p>
      </div>
      <Button label="بستن" variant="subtle" @click="requestClose" />
    </div>

    <!-- Positioned so that hidden absolutely-positioned labels inside stay within this scroll area. -->
    <div class="relative flex flex-1 flex-col gap-4 overflow-y-auto p-4">
      <div class="flex items-center gap-3">
        <FileUploader file-types="image/*" :validate-file="validateImage" @success="(file) => (form.user_image = file.file_url)">
          <template #default="{ openFileSelector, uploading }">
            <button class="relative shrink-0 rounded-full disabled:opacity-60" type="button" :disabled="uploading" title="انتخاب عکس پروفایل" @click="openFileSelector">
              <Avatar :image="form.user_image" :label="fullName || 'کاربر جدید'" size="xl" />
            </button>
          </template>
        </FileUploader>
        <div class="min-w-0">
          <div class="truncate text-base font-medium">{{ fullName || 'کاربر جدید' }}</div>
          <div class="text-p-sm text-ink-gray-5">برای تغییر عکس روی تصویر کلیک کنید (تا ۲ مگابایت).</div>
          <Button v-if="form.user_image" class="mt-1" label="حذف عکس" size="sm" variant="subtle" @click="form.user_image = ''" />
        </div>
      </div>

      <div v-if="!isCreate && user?.structure_issue" class="rounded-lg border border-outline-amber-2 bg-surface-gray-1 p-3 text-p-sm text-ink-amber-6">
        این کاربر با قوانین فعلی نقش‌ها هم‌خوان نیست: {{ user.structure_issue }}
        <span v-if="!structureDirty">برای اصلاح، نقش، تیم و مدیر مستقیم را مطابق قوانین انتخاب و ذخیره کنید.</span>
      </div>

      <section class="rounded-xl border border-outline-gray-2 p-3">
        <h4 class="mb-3 text-base font-medium">مشخصات</h4>
        <div v-if="!isCreate" class="mb-3 grid gap-3" :class="twoColumns && 'grid-cols-2'">
          <div>
            <div class="text-p-xs text-ink-gray-5">ایمیل (نام کاربری ورود)</div>
            <div class="text-p-base text-ink-gray-7" dir="ltr">{{ user?.name }}</div>
          </div>
          <div>
            <div class="text-p-xs text-ink-gray-5">نام کاربری</div>
            <div class="text-p-base text-ink-gray-7" dir="ltr">{{ user?.username || '—' }}</div>
          </div>
          <p class="text-p-xs text-ink-gray-5" :class="twoColumns && 'col-span-2'">ایمیل و نام کاربری پس از ساخت حساب تغییر نمی‌کند.</p>
        </div>
        <div class="grid gap-3" :class="twoColumns && 'grid-cols-2'">
          <FormControl v-model="form.first_name" label="نام" placeholder="نام" required />
          <FormControl v-model="form.last_name" label="نام خانوادگی" placeholder="نام خانوادگی" />
          <FormControl v-model="form.middle_name" label="نام میانی" />
          <FormControl v-model="form.mobile_no" label="موبایل" placeholder="0912..." />
          <FormControl v-model="form.phone" label="تلفن" />
          <FormControl v-model="form.language" type="select" label="زبان" :options="languageOptions" />
          <FormControl v-model="form.time_zone" :class="twoColumns && 'col-span-2'" type="select" label="منطقه زمانی" :options="timeZoneOptions" />
        </div>
      </section>

      <section class="rounded-xl border border-outline-gray-2 p-3">
        <h4 class="mb-3 text-base font-medium">نقش و جایگاه در تیم</h4>
        <div class="grid gap-3" :class="twoColumns && 'grid-cols-2'">
          <FormControl v-model="form.team_role" type="select" label="نقش" placeholder="انتخاب نقش" :options="roleOptions" :disabled="isSelf" :description="isSelf ? 'نقش حساب خودتان را نمی‌توانید تغییر دهید.' : ''" required />
          <FormControl v-if="form.team_role !== ADMIN_ROLE" v-model="form.vertical" type="select" label="تیم سازمانی" placeholder="انتخاب تیم" :options="teamOptions" required />
          <FormControl v-if="isSpecialist" v-model="form.manager" :class="twoColumns && 'col-span-2'" type="select" label="مدیر مستقیم" placeholder="انتخاب مدیر مستقیم" :options="managerOptions" description="فقط مدیران فعال همان تیم قابل انتخاب هستند." required />
        </div>
        <div class="mt-3 rounded-lg bg-surface-gray-1 p-2 text-p-sm text-ink-gray-6">
          <span>دسترسی‌های ناشی از نقش (خودکار):</span>
          <span v-for="role in selectedCrmRoles" :key="role" class="mx-1 inline-block rounded-md border border-outline-gray-2 bg-surface-white px-2 py-0.5 text-ink-gray-7" dir="ltr">{{ role }}</span>
          <span v-if="!selectedCrmRoles.length" class="text-ink-gray-5">—</span>
        </div>
      </section>

      <section class="rounded-xl border border-outline-gray-2 p-3">
        <h4 class="mb-3 text-base font-medium">ورود و امنیت</h4>
        <div class="grid grid-cols-1 gap-3">
          <FormControl v-if="isCreate" v-model="form.email" type="email" label="ایمیل سازمانی / نام کاربری" placeholder="name@snapppay.ir" description="ایمیل هم‌زمان نام کاربری ورود است و پس از ساخت تغییر نمی‌کند." required />
          <div class="flex items-center justify-between gap-2 rounded-lg bg-surface-gray-1 p-3">
            <div><div class="text-p-base">حساب فعال باشد</div><div class="text-p-sm text-ink-gray-5">کاربر غیرفعال امکان ورود به CRM را ندارد.</div></div>
            <Switch v-model="form.enabled" :disabled="isSelf" />
          </div>
          <div v-if="isSelf" class="text-p-sm text-ink-gray-5">نقش و وضعیت فعال بودن حساب خودتان را نمی‌توانید از این فرم تغییر دهید.</div>
          <div class="flex items-end gap-2">
            <FormControl v-model="form.password" class="flex-1" type="password" :label="isCreate ? 'رمز اولیه' : 'رمز جدید (اختیاری)'" :description="isCreate ? `حداقل ${minPasswordLength} کاراکتر؛ این رمز را به کاربر برسانید.` : 'اگر خالی بماند، رمز فعلی تغییر نمی‌کند. با تغییر رمز، کاربر از همه دستگاه‌ها خارج می‌شود.'" :required="isCreate" />
            <Button class="mb-1.5 shrink-0" label="ساخت رمز خودکار" variant="subtle" @click="form.password = generatePassword()" />
          </div>
          <div v-if="!isCreate" class="flex items-center justify-between gap-2 rounded-lg border border-outline-gray-2 p-3">
            <div><div class="text-p-base">آخرین ورود</div><div class="text-p-sm text-ink-gray-5">{{ fmtDate(user?.last_login) }}</div></div>
            <Button label="خروج از همه دستگاه‌ها" variant="subtle" :loading="revoke.loading" :disabled="isSelf" @click="confirmRevoke" />
          </div>
        </div>
      </section>

      <section v-if="!isCreate" class="rounded-xl border border-outline-gray-2 p-3">
        <h4 class="mb-3 text-base font-medium">فعالیت</h4>
        <dl class="grid grid-cols-2 gap-2 text-p-sm">
          <div><dt class="text-ink-gray-5">تاریخ ساخت</dt><dd>{{ fmtDate(user?.creation) }}</dd></div>
          <div><dt class="text-ink-gray-5">لیدهای باز</dt><dd>{{ user?.open_leads ?? 0 }} از {{ user?.total_leads ?? 0 }}</dd></div>
        </dl>
        <div class="mt-3">
          <div class="mb-1 text-p-sm text-ink-gray-5">زیرمجموعه‌های مستقیم ({{ reports.length }})</div>
          <ul v-if="reports.length" class="space-y-1">
            <li v-for="report in reports" :key="report.name">
              <button class="text-p-sm text-ink-gray-8 hover:underline" type="button" @click="emit('open-user', report.name)">{{ report.full_name || report.name }}</button>
              <span v-if="!report.enabled" class="mx-1 rounded bg-surface-red-1 px-1 text-p-xs text-ink-red-6">غیرفعال</span>
            </li>
          </ul>
          <div v-else class="text-p-sm text-ink-gray-5">زیرمجموعه‌ای ندارد.</div>
        </div>
      </section>

      <section v-if="!isCreate" class="rounded-xl border border-outline-gray-2 p-3">
        <h4 class="mb-3 text-base font-medium">تاریخچه تغییرات</h4>
        <div v-if="history.loading" class="flex justify-center py-4"><Spinner /></div>
        <ul v-else-if="history.data?.length" class="space-y-3">
          <li v-for="entry in history.data" :key="entry.name" class="text-p-sm">
            <div class="flex items-center justify-between gap-2">
              <span class="font-medium">{{ entry.action_label }}</span>
              <span class="text-ink-gray-5">{{ fmtDate(entry.creation) }}</span>
            </div>
            <div class="text-ink-gray-5">توسط {{ entry.actor }}</div>
            <ul class="mt-1 space-y-0.5">
              <li v-for="(change, i) in entry.changes" :key="i">
                <span class="text-ink-gray-6">{{ change.label }}:</span>
                <span class="text-ink-gray-5">{{ change.old }}</span>
                <span class="mx-1 text-ink-gray-4">←</span>
                <span>{{ change.new }}</span>
              </li>
            </ul>
          </li>
        </ul>
        <div v-else class="text-p-sm text-ink-gray-5">تغییری از این صفحه ثبت نشده است.</div>
      </section>
    </div>

    <div class="sticky bottom-0 flex justify-end gap-2 border-t border-outline-gray-1 bg-surface-white px-4 py-3">
      <Button label="انصراف" variant="subtle" @click="requestClose" />
      <Button :label="isCreate ? 'ساخت کاربر' : 'ذخیره تغییرات'" variant="solid" :loading="save.loading" :disabled="!valid || !dirty" @click="requestSave" />
    </div>

    <Dialog v-model:open="review.open" title="تأیید تغییرات" :dismissible="!save.loading">
      <template #body-content>
        <div class="space-y-3">
          <p class="text-p-base text-ink-gray-6">{{ isCreate ? 'این کاربر با مشخصات زیر ساخته می‌شود:' : 'این تغییرها با ذخیره اعمال می‌شوند:' }}</p>
          <ul class="space-y-1.5">
            <li v-for="item in review.items" :key="item.label" class="text-p-sm">
              <span class="font-medium">{{ item.label }}:</span>
              <span class="text-ink-gray-5">{{ item.old }}</span>
              <span class="mx-1 text-ink-gray-4">←</span>
              <span>{{ item.new }}</span>
            </li>
          </ul>
          <div v-if="review.specialists.length" class="rounded-lg border border-outline-amber-2 bg-surface-gray-1 p-3 text-p-sm text-ink-amber-6">
            <div class="mb-2">{{ review.specialists.length }} کارشناس دیگر نمی‌توانند زیر این کاربر بمانند. مدیر جدید آن‌ها را انتخاب کنید:</div>
            <ul class="mb-2 space-y-0.5">
              <li v-for="report in review.specialists" :key="report.name">{{ report.full_name || report.name }}</li>
            </ul>
            <Select v-model="review.transferTo" :options="specialistTargets" placeholder="انتخاب مدیر جدید" class="w-full" />
            <div v-if="!specialistTargets.length" class="mt-2 text-ink-red-6">مدیر فعال دیگری در تیم این زیرمجموعه‌ها وجود ندارد؛ ابتدا از «افزودن کاربر» یک مدیر برای آن تیم بسازید.</div>
          </div>
          <div v-if="review.managers.length" class="rounded-lg border border-outline-amber-2 bg-surface-gray-1 p-3 text-p-sm text-ink-amber-6">
            <div class="mb-2">{{ review.managers.length }} مدیر دیگر نمی‌تواند زیر این کاربر بماند. این مدیران به چه کسی گزارش دهند:</div>
            <ul class="mb-2 space-y-0.5">
              <li v-for="report in review.managers" :key="report.name">{{ report.full_name || report.name }}</li>
            </ul>
            <Select v-model="review.transferAdminTo" :options="managerTargets" class="w-full" />
          </div>
        </div>
      </template>
      <template #actions>
        <div class="flex w-full justify-end gap-2">
          <Button label="بازگشت" variant="subtle" :disabled="save.loading" @click="review.open = false" />
          <Button :label="isCreate ? 'تأیید و ساخت کاربر' : 'تأیید و ذخیره'" variant="solid" :loading="save.loading" :disabled="(review.specialists.length && !review.transferTo) || (review.managers.length && !review.transferAdminTo)" @click="submitSave" />
        </div>
      </template>
    </Dialog>

    <Dialog v-model:open="confirm.open" :title="confirm.title">
      <template #body-content>
        <p class="text-p-base text-ink-gray-6">{{ confirm.message }}</p>
      </template>
      <template #actions>
        <div class="flex w-full justify-end gap-2">
          <Button label="انصراف" variant="subtle" @click="confirm.open = false" />
          <Button :label="confirm.label" variant="solid" @click="confirm.action" />
        </div>
      </template>
    </Dialog>
  </aside>
</template>

<script setup>
import { Avatar, Button, Dialog, FileUploader, FormControl, Select, Spinner, Switch, createResource, toast } from 'frappe-ui'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

const props = defineProps({
  mode: { type: String, default: 'create' },
  user: { type: Object, default: null },
  data: { type: Object, default: () => ({}) },
  actor: { type: String, default: '' },
})
const emit = defineEmits(['close', 'saved', 'open-user', 'dirty'])

const ADMIN_ROLE = 'ادمین کل'
const ROOT_USER = 'Administrator'
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const blank = () => ({ email: '', first_name: '', last_name: '', middle_name: '', mobile_no: '', phone: '', language: 'fa', time_zone: '', user_image: '', team_role: '', vertical: '', manager: '', enabled: true, password: '' })
const fmtDate = (value) => (value ? String(value).slice(0, 16).replace('T', ' ') : '—')
const errorText = (error, fallback) => (error?.messages || []).filter(Boolean).join(' ') || error?.message || fallback

const isCreate = computed(() => props.mode === 'create')
const isSelf = computed(() => !isCreate.value && props.user?.name === props.actor)
const minPasswordLength = computed(() => props.data?.meta?.min_password_length || 12)

// Two columns when the panel is wide enough, one when it is a narrow side panel.
const panelElement = ref(null)
const panelWidth = ref(0)
const twoColumns = computed(() => panelWidth.value >= 448)
let sizeObserver
onMounted(() => {
  sizeObserver = new ResizeObserver(([entry]) => { panelWidth.value = Math.floor(entry.contentRect.width) })
  sizeObserver.observe(panelElement.value)
})
onBeforeUnmount(() => sizeObserver?.disconnect())

const roleCatalog = computed(() => props.data?.roles || [])
const roleOf = (value) => roleCatalog.value.find((role) => role.value === value)
// The manager role that leads specialists of the same team scope.
const managerRoleFor = (value) => roleCatalog.value.find((role) => role.kind === 'manager' && role.teams === roleOf(value)?.teams)?.value
const usersByName = computed(() => new Map((props.data?.users || []).map((user) => [user.name, user])))
const reports = computed(() => (props.user?.reports || []).map((name) => usersByName.value.get(name)).filter(Boolean))

const serialize = (value) => JSON.stringify(value, Object.keys(blank()))
const form = reactive(blank())
// The saved state of the form. An untouched form equals it, so the record being opened can replace it.
const baseline = ref(serialize(form))
const baselineStructure = ref('')
const filling = ref(false)
// The three fields that decide the position in the team hierarchy.
const structureOf = (value) => JSON.stringify({
  role: value.team_role,
  vertical: value.team_role === ADMIN_ROLE ? '' : value.vertical,
  manager: roleOf(value.team_role)?.kind === 'specialist' ? value.manager : '',
})

function fill(user) {
  filling.value = true
  Object.assign(form, blank())
  if (user) {
    Object.assign(form, {
      first_name: user.first_name || '', last_name: user.last_name || '', middle_name: user.middle_name || '',
      mobile_no: user.mobile_no || '', phone: user.phone || '', language: user.language || 'fa', time_zone: user.time_zone || '',
      user_image: user.user_image || '', team_role: user.team_role || '', vertical: user.custom_owning_vertical || '',
      manager: roleOf(user.team_role)?.kind === 'specialist' ? user.custom_team_manager || '' : '',
      enabled: Boolean(user.enabled),
    })
  }
  filling.value = false
  baseline.value = serialize(form)
  baselineStructure.value = structureOf(form)
}

const dirty = computed(() => serialize(form) !== baseline.value)
const structureDirty = computed(() => structureOf(form) !== baselineStructure.value)
const fullName = computed(() => [form.first_name, form.last_name].filter(Boolean).join(' '))
watch(dirty, (value) => emit('dirty', value))

// Reload the form from fresh data unless the admin has unsaved edits.
watch(() => props.user, (user) => { if (!dirty.value) fill(user) }, { immediate: true })

const selectedRole = computed(() => roleOf(form.team_role))
const isSpecialist = computed(() => selectedRole.value?.kind === 'specialist')
const selectedCrmRoles = computed(() => selectedRole.value?.crm_roles || [])
const roleOptions = computed(() => roleCatalog.value.map((role) => ({ label: role.label, value: role.value })))
const teamOptions = computed(() => (props.data?.teams || [])
  .filter((team) => (selectedRole.value?.teams === 'platform' ? team.value === 'Platform' : team.value !== 'Platform'))
  .map((team) => ({ label: team.label, value: team.value })))
const languageOptions = computed(() => (props.data?.meta?.languages || []).map((item) => ({ label: item.label, value: item.value })))
const timeZoneOptions = computed(() => [{ label: 'پیش‌فرض سامانه', value: '' }, ...(props.data?.meta?.time_zones || []).map((zone) => ({ label: zone, value: zone }))])
const managerOptions = computed(() => (props.data?.managers || [])
  .filter((item) => item.enabled && item.name !== props.user?.name && (item.custom_owning_vertical || '') === form.vertical && item.team_role === managerRoleFor(form.team_role))
  .map((item) => ({ label: `${item.full_name} — ${item.name}`, value: item.name })))

// Changing the role keeps the team and manager consistent with the rules.
watch(() => form.team_role, (role, previous) => {
  if (filling.value || role === previous) return
  if (role === ADMIN_ROLE) { form.vertical = ''; form.manager = '' }
  else if (selectedRole.value?.kind === 'manager') form.manager = ''
  if (selectedRole.value?.teams === 'platform') form.vertical = 'Platform'
  else if (form.vertical === 'Platform') form.vertical = ''
}, { flush: 'sync' })
watch(() => form.vertical, () => {
  // A stored manager that is not selectable stays untouched until the team changes.
  if (filling.value) return
  if (isSpecialist.value && !managerOptions.value.some((item) => item.value === form.manager)) form.manager = ''
}, { flush: 'sync' })

const passwordValid = computed(() => (form.password ? form.password.length >= minPasswordLength.value : !isCreate.value))
// A plain profile edit may leave an older, inconsistent position as it is.
const structureComplete = computed(() => Boolean(
  selectedRole.value
  && (form.team_role === ADMIN_ROLE || form.vertical)
  && (!isSpecialist.value || managerOptions.value.some((item) => item.value === form.manager))
))
const valid = computed(() => Boolean(
  form.first_name.trim()
  && (isCreate.value ? EMAIL_PATTERN.test(form.email.trim()) : true)
  && passwordValid.value
  && (structureDirty.value ? structureComplete.value : true)
))

// An unbiased index below `limit`, drawn from the browser's cryptographic generator.
function randomIndex(limit) {
  const buffer = new Uint32Array(1)
  const ceiling = Math.floor(0x100000000 / limit) * limit
  let value
  do {
    crypto.getRandomValues(buffer)
    value = buffer[0]
  } while (value >= ceiling)
  return value % limit
}

function generatePassword() {
  const sets = ['ABCDEFGHJKLMNPQRSTUVWXYZ', 'abcdefghijkmnopqrstuvwxyz', '23456789']
  const all = sets.join('')
  // One character from each set is guaranteed; the rest are drawn from all sets.
  const chars = sets.map((set) => set[randomIndex(set.length)])
  while (chars.length < 16) chars.push(all[randomIndex(all.length)])
  for (let i = chars.length - 1; i > 0; i--) {
    const j = randomIndex(i + 1)
    const swap = chars[i]
    chars[i] = chars[j]
    chars[j] = swap
  }
  return chars.join('')
}

function validateImage(file) {
  return file.size > 2 * 1024 * 1024 ? 'حجم عکس باید کمتر از ۲ مگابایت باشد.' : null
}

const review = reactive({ open: false, items: [], specialists: [], managers: [], transferTo: '', transferAdminTo: ROOT_USER })

function reviewItems() {
  if (isCreate.value) {
    return [
      { label: 'ایمیل / نام کاربری', old: '—', new: form.email.trim() },
      { label: 'نقش', old: '—', new: selectedRole.value?.label || form.team_role },
      { label: 'تیم سازمانی', old: '—', new: teamText(form.vertical) },
      // The server files a manager or an «ادمین کل» directly under the root account.
      { label: 'مدیر مستقیم', old: '—', new: managerText(isSpecialist.value ? form.manager : ROOT_USER) },
      { label: 'وضعیت حساب', old: '—', new: form.enabled ? 'فعال' : 'غیرفعال' },
    ]
  }
  const user = props.user || {}
  const items = []
  const pairs = [
    ['نقش', roleOf(user.team_role)?.label || user.team_role || '—', selectedRole.value?.label || '—', user.team_role !== form.team_role],
    ['تیم سازمانی', teamText(user.custom_owning_vertical), teamText(form.team_role === ADMIN_ROLE ? '' : form.vertical), (user.custom_owning_vertical || '') !== (form.team_role === ADMIN_ROLE ? '' : form.vertical)],
    ['مدیر مستقیم', managerText(user.custom_team_manager), managerText(form.manager), isSpecialist.value && user.custom_team_manager !== form.manager],
    // A leader without a stored manager is filed under the root account when its position changes.
    ['مدیر مستقیم', managerText(user.custom_team_manager), managerText(ROOT_USER), !isSpecialist.value && structureDirty.value && !user.custom_team_manager],
    ['وضعیت حساب', user.enabled ? 'فعال' : 'غیرفعال', form.enabled ? 'فعال' : 'غیرفعال', Boolean(user.enabled) !== form.enabled],
  ]
  for (const [label, old, value, changed] of pairs) if (changed) items.push({ label, old, new: value })
  return items
}

const teamText = (code) => (props.data?.teams || []).find((team) => team.value === code)?.label || code || '—'
const managerText = (email) => (email ? (usersByName.value.get(email)?.full_name ? `${usersByName.value.get(email).full_name} — ${email}` : email) : '—')

// Mirrors the server rule: reports stay only under an enabled leader of their team.
function transferNeeded() {
  if (isCreate.value || !reports.value.length) return { specialists: [], managers: [] }
  const disabling = !form.enabled && props.user?.enabled
  if (!structureDirty.value && !disabling) return { specialists: [], managers: [] }
  const stays = (report) => form.enabled && (form.team_role === ADMIN_ROLE || (selectedRole.value?.kind === 'manager' && (report.custom_owning_vertical || '') === form.vertical))
  const leaving = reports.value.filter((report) => !stays(report))
  return {
    specialists: leaving.filter((report) => roleOf(report.team_role)?.kind === 'specialist'),
    managers: leaving.filter((report) => roleOf(report.team_role)?.kind !== 'specialist'),
  }
}

const specialistTargets = computed(() => (props.data?.managers || [])
  .filter((item) => item.enabled && item.name !== props.user?.name)
  .filter((item) => review.specialists.every((report) => item.team_role === managerRoleFor(report.team_role) && (item.custom_owning_vertical || '') === (report.custom_owning_vertical || '')))
  .map((item) => ({ label: `${item.full_name} — ${item.name}`, value: item.name })))
const managerTargets = computed(() => [
  { label: 'Administrator (ریشه ساختار تیم)', value: ROOT_USER },
  ...(props.data?.admins || []).filter((item) => item.name !== props.user?.name).map((item) => ({ label: `${item.full_name} — ${item.name}`, value: item.name })),
])

const save = createResource({
  url: 'crm.api.user_admin.save_user',
  method: 'POST',
  makeParams: (params) => ({
    ...form,
    email: (isCreate.value ? form.email : props.user?.name || '').trim(),
    enabled: form.enabled ? 1 : 0,
    transfer_reports_to: params?.transfer_reports_to || '',
    transfer_managers_to: params?.transfer_managers_to || '',
  }),
  onSuccess(result) {
    form.password = ''
    baseline.value = serialize(form)
    emit('saved', { result, password: result?.is_new ? result.password || '' : '' })
    // A new account has no history to reload; the page closes this panel right after saving.
    if (!isCreate.value) history.reload()
  },
  onError(error) { toast.error(errorText(error, 'ذخیره کاربر ناموفق بود.')) },
})

function requestSave() {
  if (!valid.value || save.loading) return
  const items = reviewItems()
  const transfer = transferNeeded()
  const sensitive = isCreate.value || items.some((item) => ['نقش', 'وضعیت حساب'].includes(item.label)) || Boolean(form.password)
  if (!sensitive && !transfer.specialists.length && !transfer.managers.length) {
    save.submit()
    return
  }
  if (form.password) items.push({ label: 'رمز عبور', old: '—', new: 'تغییر می‌کند' })
  Object.assign(review, {
    open: true,
    items,
    specialists: transfer.specialists,
    managers: transfer.managers,
    transferTo: transfer.specialists.length && specialistTargets.value.length === 1 ? specialistTargets.value[0].value : '',
    transferAdminTo: ROOT_USER,
  })
}

function submitSave() {
  save.submit({
    transfer_reports_to: review.specialists.length ? review.transferTo : '',
    transfer_managers_to: review.managers.length ? review.transferAdminTo : '',
  })
  review.open = false
}

const confirm = reactive({ open: false, title: '', message: '', label: 'تأیید', action: () => {} })

function requestClose() {
  if (!dirty.value || save.loading) { emit('close'); return }
  Object.assign(confirm, {
    open: true,
    title: 'تغییرات ذخیره نشده',
    message: 'تغییرات این فرم ذخیره نشده‌اند. بدون ذخیره بسته شود؟',
    label: 'بستن بدون ذخیره',
    action: () => { confirm.open = false; emit('close') },
  })
}

const revoke = createResource({
  url: 'crm.api.user_admin.revoke_user_sessions',
  method: 'POST',
  makeParams: () => ({ email: props.user?.name }),
  onSuccess(result) { toast.success(result?.message || 'کاربر از همه دستگاه‌ها خارج شد.'); history.reload() },
  onError(error) { toast.error(errorText(error, 'خروج کاربر ناموفق بود.')) },
})

function confirmRevoke() {
  Object.assign(confirm, {
    open: true,
    title: 'خروج از همه دستگاه‌ها',
    message: `${props.user?.full_name || props.user?.name} از همه دستگاه‌ها خارج می‌شود و باید دوباره وارد شود.`,
    label: 'خروج از همه دستگاه‌ها',
    action: () => { confirm.open = false; revoke.submit() },
  })
}

const history = createResource({
  url: 'crm.api.user_admin.get_user_access_log',
  manual: true,
  makeParams: (params) => ({ user: params?.user || props.user?.name }),
})
watch(() => props.user?.name, (name) => { if (name && !isCreate.value) history.fetch({ user: name }) }, { immediate: true })
</script>

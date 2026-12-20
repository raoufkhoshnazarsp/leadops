<template>
  <div ref="root" class="flex min-h-0 min-w-0 flex-1 flex-col bg-surface-white text-ink-gray-8" dir="rtl">
    <div v-if="data.loading && !data.data" class="flex flex-1 items-center justify-center gap-2 text-p-base text-ink-gray-6">
      <Spinner /> در حال بارگذاری…
    </div>
    <div v-else-if="loadError && !data.data" class="flex flex-1 flex-col items-center justify-center gap-2 text-ink-gray-6">
      <p>اطلاعات کاربران بارگذاری نشد. این صفحه فقط برای مدیر سامانه در دسترس است.</p>
      <Button label="تلاش دوباره" variant="subtle" @click="data.reload()" />
    </div>

    <template v-else>
      <div class="flex flex-col gap-3 border-b border-outline-gray-1 bg-surface-white px-4 py-3 lg:px-6">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 class="text-2xl-semibold">مدیریت کاربران و دسترسی</h2>
            <p class="text-p-base text-ink-gray-6">نقش، تیم، مدیر مستقیم و اطلاعات ورود کاربران CRM را از این‌جا مدیریت کنید.</p>
          </div>
          <div class="flex shrink-0 gap-2">
            <Button :disabled="!selectedCount" label="اقدام گروهی" variant="subtle" @click="openBulk" />
            <Button label="افزودن کاربر" icon-left="lucide-plus" variant="solid" @click="openCreate" />
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <Button :variant="treeVisible ? 'subtle' : 'ghost'" icon-left="lucide-users" label="ساختار تیم" :disabled="panel.open" @click="treeShown = !treeVisible" />
          <TextInput v-model="filters.search" placeholder="جست‌وجوی نام، ایمیل یا موبایل" class="w-full md:w-72" :debounce="250" />
          <Select v-model="filters.role" class="w-44" :options="roleFilterOptions" />
          <Select v-model="filters.team" class="w-44" :options="teamFilterOptions" />
          <Select v-model="filters.manager" class="w-56" :options="managerFilterOptions" />
          <Select v-model="filters.status" class="w-36" :options="statusFilterOptions" />
          <button
            v-if="activeNodeLabel"
            class="inline-flex h-7 items-center gap-1 rounded-4 bg-surface-gray-2 px-2 text-p-sm text-ink-gray-7 hover:bg-surface-gray-3"
            type="button"
            title="نمایش همه کاربران"
            @click="clearNode"
          >
            <span class="truncate">ساختار: {{ activeNodeLabel }}</span>
            <Icon icon="x" class="size-3" />
          </button>
          <Button v-if="activeFilterCount" label="پاک کردن فیلترها" size="sm" variant="ghost" @click="clearFilters" />
          <span class="ms-auto text-p-sm text-ink-gray-5">{{ visibleUsers.length }} از {{ users.length }} کاربر</span>
        </div>
      </div>

      <div class="relative flex min-h-0 flex-1">
        <!-- Wide page: a column beside the list. Narrow page: an overlay that opens from the toolbar. -->
        <aside
          v-show="treeVisible"
          class="overflow-y-auto border-l border-outline-gray-1 bg-surface-gray-1 p-2"
          :class="wide ? 'w-64 shrink-0' : 'absolute inset-y-0 start-0 z-20 w-72 max-w-[85%] shadow-xl'"
        >
          <div class="mb-1 flex items-center justify-between gap-2 px-2">
            <div class="text-p-sm font-medium text-ink-gray-5">ساختار تیم</div>
            <Button v-if="!wide" label="بستن ساختار تیم" variant="ghost" icon="lucide-x" @click="treeShown = false" />
          </div>
          <button
            class="mb-1 flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-p-sm hover:bg-surface-gray-2"
            :class="!filters.node && 'bg-surface-gray-3 font-medium'"
            type="button"
            @click="clearNode"
          >
            <Icon icon="users" class="size-4 text-ink-gray-6" />
            <span>همه کاربران</span>
            <span class="ms-auto text-ink-gray-5">{{ users.length }}</span>
          </button>
          <div
            v-for="row in treeRows"
            :key="row.node"
            class="flex w-full items-center rounded-md py-0.5 hover:bg-surface-gray-2"
            :class="filters.node === row.node && 'bg-surface-gray-3'"
            :style="{ paddingRight: `${row.depth * 12 + 4}px` }"
          >
            <button
              v-if="row.hasChildren"
              class="flex size-5 shrink-0 items-center justify-center rounded hover:bg-surface-gray-3"
              type="button"
              :title="collapsed.has(row.node) ? 'باز کردن' : 'بستن'"
              @click="toggleCollapse(row.node)"
            >
              <Icon :icon="collapsed.has(row.node) ? 'chevron-left' : 'chevron-down'" class="size-3.5 text-ink-gray-5" />
            </button>
            <span v-else class="w-5 shrink-0" />
            <button
              class="flex min-w-0 flex-1 items-center gap-1.5 py-1 text-start text-p-sm"
              :class="filters.node === row.node && 'font-medium'"
              :title="`${roleText(row.team_role)} — ${teamText(row.vertical)}`"
              type="button"
              @click="selectNode(row.node)"
            >
              <span class="truncate" :class="!row.enabled && 'text-ink-gray-5'">{{ row.label }}</span>
              <span v-if="!row.enabled" class="rounded bg-surface-red-1 px-1 text-p-xs text-ink-red-6">غیرفعال</span>
              <span class="ms-auto text-p-xs text-ink-gray-5">{{ row.count }}</span>
            </button>
          </div>
          <template v-if="unassigned.length">
            <div class="mb-1 mt-3 px-2 text-p-sm font-medium text-ink-gray-5">بدون جایگاه در ساختار</div>
            <button
              class="flex w-full items-center rounded-md px-2 py-1 text-p-sm hover:bg-surface-gray-2"
              :class="filters.node === UNASSIGNED && 'bg-surface-gray-3 font-medium'"
              type="button"
              @click="selectNode(UNASSIGNED)"
            >
              <span class="truncate">کاربران بدون گره تیمی</span>
              <span class="ms-auto text-p-xs text-ink-gray-5">{{ unassigned.length }}</span>
            </button>
          </template>
        </aside>

        <!-- Columns follow the measured width of the table itself, not of the window. -->
        <section v-show="showList" ref="table" class="flex min-w-0 flex-1 flex-col overflow-auto bg-surface-white">
          <table class="w-full min-w-[30rem] border-collapse text-p-sm">
            <thead class="sticky top-0 z-[1] bg-surface-gray-1 text-start text-ink-gray-5">
              <tr>
                <th class="w-10 px-3 py-2">
                  <Checkbox :model-value="allVisibleSelected" :indeterminate="someVisibleSelected && !allVisibleSelected" :disabled="!selectableVisible.length" @update:model-value="toggleAll" />
                </th>
                <th class="px-3 py-2 font-medium">کاربر</th>
                <th class="px-3 py-2 font-medium">نقش</th>
                <th v-if="!panel.open && showTeam" class="px-3 py-2 font-medium">تیم</th>
                <th v-if="!panel.open && showManager" class="px-3 py-2 font-medium">مدیر مستقیم</th>
                <th class="px-3 py-2 font-medium">وضعیت</th>
                <th v-if="!panel.open && showLastLogin" class="whitespace-nowrap px-3 py-2 font-medium">آخرین ورود</th>
                <th v-show="showCounts" class="whitespace-nowrap px-3 py-2 text-center font-medium">زیرمجموعه</th>
                <th v-show="showCounts" class="whitespace-nowrap px-3 py-2 text-center font-medium">لیدهای باز</th>
                <!-- The actions stay in view when the table scrolls sideways. -->
                <th v-if="!panel.open" class="sticky end-0 bg-surface-gray-1 px-2 py-2"></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="user in visibleUsers" :key="user.name" class="group border-t border-outline-gray-1 hover:bg-surface-gray-1" :class="panel.open && panel.user === user.name && 'bg-surface-gray-2'">
                <td class="px-3 py-1.5"><Checkbox v-if="user.editable" v-model="selected[user.name]" /></td>
                <td class="w-full max-w-[18rem] px-3 py-1.5">
                  <!-- The button gives up its minimum width, so a long email ends in an ellipsis instead of widening the table. -->
                  <button class="flex w-0 min-w-full items-center gap-2 text-start" type="button" @click="openEdit(user)">
                    <Avatar :image="user.user_image" :label="user.full_name || user.name" size="md" />
                    <span class="min-w-0">
                      <span class="block truncate text-p-base text-ink-gray-8">{{ user.full_name || user.name }}</span>
                      <span class="block truncate text-p-xs text-ink-gray-5" dir="ltr" :title="user.name">{{ user.name }}</span>
                    </span>
                  </button>
                </td>
                <td class="px-3 py-1.5">
                  <div class="flex flex-col items-start gap-1">
                    <Badge size="sm" variant="subtle" :theme="roleTheme(user.team_role)" :label="roleText(user.team_role)" />
                    <span v-if="user.structure_issue" class="text-p-xs text-ink-amber-6" :title="user.structure_issue">نیازمند بازبینی</span>
                  </div>
                </td>
                <td v-if="!panel.open && showTeam" class="px-3 py-1.5">{{ teamText(user.custom_owning_vertical) }}</td>
                <td v-if="!panel.open && showManager" class="max-w-[10rem] truncate px-3 py-1.5" :title="managerText(user)">{{ managerText(user) }}</td>
                <td class="px-3 py-1.5"><Badge size="sm" variant="subtle" :theme="user.enabled ? 'green' : 'red'" :label="user.enabled ? 'فعال' : 'غیرفعال'" /></td>
                <td v-if="!panel.open && showLastLogin" class="whitespace-nowrap px-3 py-1.5 text-ink-gray-6">{{ fmtDate(user.last_login) }}</td>
                <td v-show="showCounts" class="px-3 py-1.5 text-center text-ink-gray-6">{{ user.reports_count }}</td>
                <td v-show="showCounts" class="px-3 py-1.5 text-center text-ink-gray-6">{{ user.open_leads }}</td>
                <td v-if="!panel.open" class="sticky end-0 bg-surface-white px-2 py-1.5 group-hover:bg-surface-gray-1">
                  <div v-if="user.editable" class="flex justify-end gap-1">
                    <Button size="sm" variant="subtle" icon="lucide-edit" label="ویرایش کاربر" tooltip="ویرایش کاربر" @click="openEdit(user)" />
                    <Button size="sm" variant="subtle" icon="lucide-key" label="بازنشانی رمز عبور" tooltip="بازنشانی رمز عبور" @click="openReset(user)" />
                    <Button size="sm" variant="subtle" icon="lucide-log-out" label="خروج از همه دستگاه‌ها" tooltip="خروج از همه دستگاه‌ها" @click="openRevoke(user)" />
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
          <div v-if="!visibleUsers.length" class="flex flex-col items-center gap-2 px-4 py-16 text-center text-ink-gray-5">
            <p>کاربری با این فیلترها پیدا نشد.</p>
            <Button v-if="activeFilterCount" label="پاک کردن فیلترها" variant="subtle" @click="clearFilters" />
          </div>
        </section>

        <UserEditPanel
          v-if="panel.open"
          :key="panel.key"
          :class="wide ? 'w-[27rem] shrink-0' : 'w-full shrink-0'"
          :mode="panel.mode"
          :user="panel.mode === 'edit' ? panelUser : null"
          :data="data.data || {}"
          :actor="data.data?.actor"
          @close="closePanel"
          @saved="onSaved"
          @open-user="openEditByName"
          @dirty="panel.dirty = $event"
        />
      </div>
    </template>

    <Dialog v-model:open="bulk.open" title="اقدام گروهی" :dismissible="!bulk.loading">
      <template #body-content>
        <div class="space-y-3">
          <template v-if="!bulk.preview">
            <p class="text-p-base text-ink-gray-6">{{ selectedList.length }} کاربر انتخاب شده است. ابتدا اثر اقدام روی هر کاربر را ببینید؛ سپس یا روی همه اعمال می‌شود یا روی هیچ‌کدام.</p>
            <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormControl v-model="bulk.action" type="select" label="اقدام" :options="bulkActions" />
              <FormControl v-if="bulk.action === 'set_manager'" v-model="bulk.manager" type="select" label="مدیر مستقیم جدید" placeholder="انتخاب مدیر" :options="bulkManagerOptions" description="فقط مدیرانی نمایش داده می‌شوند که مدیر مستقیم همه کارشناسان انتخاب‌شده می‌شوند." />
            </div>
          </template>
          <template v-else>
            <p class="text-p-base text-ink-gray-6">پیش‌نمایش اثر: <span class="font-medium text-ink-green-6">{{ bulk.preview.count }}</span> از {{ selectedList.length }} کاربر قابل تغییر است.</p>
            <ul class="max-h-72 divide-y divide-outline-gray-1 overflow-y-auto rounded-lg border border-outline-gray-2">
              <li v-for="item in bulk.preview.results" :key="item.user" class="flex items-start justify-between gap-3 px-3 py-2 text-p-sm">
                <span class="min-w-0 truncate">{{ item.full_name }} <span class="text-ink-gray-5" dir="ltr">{{ item.user }}</span></span>
                <span class="shrink-0 text-end" :class="item.ok ? 'text-ink-green-6' : 'text-ink-red-6'">{{ item.ok ? item.change : item.reason }}</span>
              </li>
            </ul>
            <p v-if="bulk.preview.count !== selectedList.length" class="text-p-sm text-ink-red-6">کاربران غیرقابل تغییر را از انتخاب خارج کنید؛ در غیر این صورت هیچ تغییری اعمال نمی‌شود.</p>
          </template>
        </div>
      </template>
      <template #actions>
        <div class="flex w-full justify-end gap-2">
          <Button label="انصراف" variant="subtle" :disabled="bulk.loading" @click="closeBulk" />
          <Button v-if="!bulk.preview" label="پیش‌نمایش اثر" variant="solid" :disabled="!bulkReady" :loading="bulk.loading" @click="previewBulk" />
          <template v-else>
            <Button label="بازگشت" variant="subtle" :disabled="bulk.loading" @click="bulk.preview = null" />
            <Button label="اعمال روی همه" variant="solid" :disabled="!bulk.preview.count || bulk.preview.count !== selectedList.length" :loading="bulk.loading" @click="applyBulk" />
          </template>
        </div>
      </template>
    </Dialog>

    <Dialog v-model:open="reset.open" title="بازنشانی رمز عبور">
      <template #body-content>
        <div class="space-y-3">
          <p class="text-p-base text-ink-gray-6">رمز فعلی {{ reset.user?.full_name || reset.user?.name }} باطل می‌شود و کاربر از همه دستگاه‌ها خارج می‌شود.</p>
          <FormControl v-model="reset.mode" type="select" label="نوع رمز" :options="resetModes" />
          <FormControl v-if="reset.mode === 'custom'" v-model="reset.password" type="password" label="رمز جدید" :description="`حداقل ${minPasswordLength} کاراکتر`" />
        </div>
      </template>
      <template #actions>
        <div class="flex w-full justify-end gap-2">
          <Button label="انصراف" variant="subtle" @click="reset.open = false" />
          <Button label="بازنشانی رمز" variant="solid" :disabled="reset.mode === 'custom' && reset.password.length < minPasswordLength" :loading="resetResource.loading" @click="submitReset" />
        </div>
      </template>
    </Dialog>

    <Dialog v-model:open="revoke.open" title="خروج از همه دستگاه‌ها">
      <template #body-content>
        <p class="text-p-base text-ink-gray-6">{{ revoke.user?.full_name || revoke.user?.name }} از همه دستگاه‌ها خارج می‌شود و باید دوباره وارد شود.</p>
      </template>
      <template #actions>
        <div class="flex w-full justify-end gap-2">
          <Button label="انصراف" variant="subtle" @click="revoke.open = false" />
          <Button label="خروج از همه دستگاه‌ها" variant="solid" :loading="revokeResource.loading" @click="submitRevoke" />
        </div>
      </template>
    </Dialog>

    <Dialog v-model:open="reveal.open" title="رمز کاربر">
      <template #body-content>
        <div class="space-y-2">
          <p class="text-p-base text-ink-gray-6">این رمز دیگر نمایش داده نمی‌شود؛ آن را کپی کرده و به کاربر برسانید.</p>
          <div class="flex items-center gap-2 rounded-lg bg-surface-gray-1 p-3" dir="ltr">
            <code class="flex-1 break-all text-p-base">{{ reveal.value }}</code>
            <Button label="کپی" size="sm" variant="subtle" @click="copyText(reveal.value)" />
          </div>
        </div>
      </template>
      <template #actions>
        <Button class="w-full" label="متوجه شدم" variant="solid" @click="reveal.open = false" />
      </template>
    </Dialog>

    <Dialog v-model:open="switcher.open" title="تغییرات ذخیره نشده">
      <template #body-content>
        <p class="text-p-base text-ink-gray-6">تغییرات فرم {{ switcher.name || 'کاربر' }} ذخیره نشده‌اند. با باز کردن کاربر دیگری این تغییرات از بین می‌رود.</p>
      </template>
      <template #actions>
        <div class="flex w-full justify-end gap-2">
          <Button label="ماندن در این فرم" variant="subtle" @click="switcher.open = false" />
          <Button label="از تغییرات صرف‌نظر کن" variant="solid" @click="confirmSwitch" />
        </div>
      </template>
    </Dialog>
  </div>
</template>

<script setup>
import Icon from '@/components/Icon.vue'
import UserEditPanel from './UserEditPanel.vue'
import { usersStore } from '@/stores/users'
import { Avatar, Badge, Button, Checkbox, Dialog, FormControl, Select, Spinner, TextInput, toast, createResource } from 'frappe-ui'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

const ALL = 'All'
const UNASSIGNED = '__unassigned__'
const fmtDate = (value) => (value ? String(value).slice(0, 16).replace('T', ' ') : '—')
const errorText = (error, fallback) => (error?.messages || []).filter(Boolean).join(' ') || error?.message || fallback

const { users: crmUsers } = usersStore()
const loadError = ref(false)
const data = createResource({
  url: 'crm.api.user_admin.get_user_admin_data',
  auto: true,
  onSuccess() { loadError.value = false },
  onError(error) {
    loadError.value = true
    toast.error(errorText(error, 'اطلاعات کاربران بارگذاری نشد.'))
  },
})
const users = computed(() => data.data?.users || [])
const byName = computed(() => new Map(users.value.map((user) => [user.name, user])))
const roleCatalog = computed(() => data.data?.roles || [])
const minPasswordLength = computed(() => data.data?.meta?.min_password_length || 12)

const filters = reactive({ search: '', role: ALL, team: ALL, manager: ALL, status: ALL, node: '' })
const collapsed = reactive(new Set())
const selected = reactive({})
const selectedNames = computed(() => Object.keys(selected).filter((name) => selected[name]))
const selectedCount = computed(() => selectedNames.value.length)

const roleText = (role) => role || 'تعیین‌نشده'
const roleTheme = (role) => ({ admin: 'violet', manager: 'blue', specialist: 'green' }[roleCatalog.value.find((item) => item.value === role)?.kind] || 'gray')
// The manager role that leads specialists of the same team scope.
const managerRoleFor = (role) => roleCatalog.value.find((item) => item.kind === 'manager' && item.teams === roleCatalog.value.find((entry) => entry.value === role)?.teams)?.value
const teamText = (code) => (data.data?.teams || []).find((team) => team.value === code)?.label || code || '—'
const managerText = (user) => (user.custom_team_manager ? byName.value.get(user.custom_team_manager)?.full_name || user.custom_team_manager : '—')

const roleFilterOptions = computed(() => [{ label: 'همه نقش‌ها', value: ALL }, ...roleCatalog.value.map((role) => ({ label: role.label, value: role.value }))])
const teamFilterOptions = computed(() => [{ label: 'همه تیم‌ها', value: ALL }, ...(data.data?.teams || []).map((team) => ({ label: team.label, value: team.value }))])
const managerFilterOptions = computed(() => [{ label: 'همه مدیران', value: ALL }, ...(data.data?.managers || []).map((item) => ({ label: item.full_name || item.name, value: item.name }))])
const statusFilterOptions = [{ label: 'همه وضعیت‌ها', value: ALL }, { label: 'فعال', value: 'active' }, { label: 'غیرفعال', value: 'disabled' }]
const activeFilterCount = computed(() => [filters.search, filters.role !== ALL, filters.team !== ALL, filters.manager !== ALL, filters.status !== ALL, filters.node].filter(Boolean).length)

// The team tree narrows the list to one subtree.
function countMembers(node) {
  return 1 + (node.children || []).reduce((total, child) => total + countMembers(child), 0)
}

function collectMembers(node, into) {
  if (node.user) into.add(node.user)
  for (const child of node.children || []) collectMembers(child, into)
}

const nodeMembers = computed(() => {
  if (filters.node === UNASSIGNED) return new Set(data.data?.unassigned || [])
  if (!filters.node) return null
  const names = new Set()
  const walk = (nodes) => {
    for (const node of nodes || []) {
      if (node.node === filters.node) collectMembers(node, names)
      walk(node.children)
    }
  }
  walk(data.data?.tree || [])
  return names
})

const treeRows = computed(() => {
  const rows = []
  const walk = (nodes, depth) => {
    for (const node of nodes || []) {
      rows.push({ ...node, depth, hasChildren: Boolean(node.children?.length), count: countMembers(node) - 1 })
      if (!collapsed.has(node.node)) walk(node.children, depth + 1)
    }
  }
  walk(data.data?.tree || [], 0)
  return rows
})
const unassigned = computed(() => data.data?.unassigned || [])

const levelOf = (role) => roleCatalog.value.find((item) => item.value === role)?.level ?? 9

const visibleUsers = computed(() => {
  const query = filters.search.trim().toLowerCase()
  return users.value
    .filter((user) => !query || `${user.full_name} ${user.name} ${user.mobile_no || ''}`.toLowerCase().includes(query))
    .filter((user) => filters.role === ALL || (user.team_role || '') === filters.role)
    .filter((user) => filters.team === ALL || (user.custom_owning_vertical || '') === filters.team)
    .filter((user) => filters.manager === ALL || user.custom_team_manager === filters.manager)
    .filter((user) => filters.status === ALL || (filters.status === 'active') === Boolean(user.enabled))
    .filter((user) => !nodeMembers.value || nodeMembers.value.has(user.name))
    .sort((a, b) => levelOf(a.team_role) - levelOf(b.team_role) || (a.custom_owning_vertical || '').localeCompare(b.custom_owning_vertical || '') || (a.full_name || '').localeCompare(b.full_name || ''))
})

function clearFilters() {
  Object.assign(filters, { search: '', role: ALL, team: ALL, manager: ALL, status: ALL, node: '' })
}
function toggleCollapse(node) {
  if (collapsed.has(node)) collapsed.delete(node)
  else collapsed.add(node)
}
function selectNode(node) {
  filters.node = filters.node === node ? '' : node
  // On a narrow page the tree overlays the list, so step aside to show the filtered result.
  if (!wide.value && filters.node) treeShown.value = false
}
function clearNode() {
  filters.node = ''
  if (!wide.value) treeShown.value = false
}
const activeNodeLabel = computed(() => {
  if (!filters.node) return ''
  if (filters.node === UNASSIGNED) return 'کاربران بدون گره تیمی'
  const walk = (nodes) => {
    for (const node of nodes || []) {
      if (node.node === filters.node) return node.label
      const found = walk(node.children)
      if (found) return found
    }
    return ''
  }
  return walk(data.data?.tree || [])
})

const selectableVisible = computed(() => visibleUsers.value.filter((user) => user.editable))
const allVisibleSelected = computed(() => selectableVisible.value.length > 0 && selectableVisible.value.every((user) => selected[user.name]))
const someVisibleSelected = computed(() => selectableVisible.value.some((user) => selected[user.name]))
function toggleAll(value) {
  selectableVisible.value.forEach((user) => { selected[user.name] = Boolean(value) })
}
function clearSelection() {
  selectedNames.value.forEach((name) => { delete selected[name] })
}
const selectedList = computed(() => selectedNames.value.map((name) => byName.value.get(name)).filter(Boolean))

// Drop selections that no longer exist after a reload.
watch(users, () => { selectedNames.value.forEach((name) => { if (!byName.value.has(name)) delete selected[name] }) })

function afterChange() {
  data.reload()
  crmUsers.reload()
}

// The layout follows the width of the page itself, not of the window.
const root = ref(null)
const pageWidth = ref(0)
// Below this width the page has no room for a side panel or a tree column.
const WIDE_PAGE = 896
const wide = computed(() => pageWidth.value >= WIDE_PAGE)

// Table columns appear as the table itself gets wider (measured, so the dialog and
// the tree column beside it are taken into account).
const table = ref(null)
const tableWidth = ref(0)
const showCounts = computed(() => tableWidth.value >= 576)
const showTeam = computed(() => tableWidth.value >= 768)
const showManager = computed(() => tableWidth.value >= 896)
const showLastLogin = computed(() => tableWidth.value >= 1024)

let sizeObserver
onMounted(() => {
  sizeObserver = new ResizeObserver((entries) => {
    for (const entry of entries) {
      if (entry.target === root.value) pageWidth.value = Math.floor(entry.contentRect.width)
      else tableWidth.value = Math.floor(entry.contentRect.width)
    }
  })
  sizeObserver.observe(root.value)
})
// The table is created once the data has arrived.
watch(table, (element, previous) => {
  if (!sizeObserver) return
  if (previous) sizeObserver.unobserve(previous)
  if (element) sizeObserver.observe(element)
})
onBeforeUnmount(() => sizeObserver?.disconnect())

// Side panel. It covers the list on narrow pages and sits beside it on wide ones.
const panel = ref({ open: false, mode: 'edit', user: null, key: 0, dirty: false })
const showList = computed(() => !panel.value.open || wide.value)
// The team tree is a column on wide pages and an overlay, opened from the toolbar, on narrow ones.
// It follows the page width until the admin shows or hides it.
const treeShown = ref(null)
const treeVisible = computed(() => (treeShown.value === null ? wide.value : treeShown.value) && !panel.value.open)
const panelUser = computed(() => (panel.value.user ? byName.value.get(panel.value.user) || null : null))
const switcher = reactive({ open: false, mode: 'edit', user: null, name: '' })

function showPanel(mode, name) {
  Object.assign(panel.value, { open: true, mode, user: name, key: panel.value.key + 1, dirty: false })
}
function requestPanel(mode, user) {
  if (panel.value.open && mode === 'edit' && panel.value.user === user.name) return
  if (panel.value.open && panel.value.dirty) {
    Object.assign(switcher, { open: true, mode, user: mode === 'edit' ? user.name : null, name: panelUser.value?.full_name || '' })
    return
  }
  showPanel(mode, mode === 'edit' ? user.name : null)
}
function confirmSwitch() {
  switcher.open = false
  showPanel(switcher.mode, switcher.user)
}
function openCreate() {
  requestPanel('create', null)
}
function openEdit(user) {
  requestPanel('edit', user)
}
function openEditByName(name) {
  const user = byName.value.get(name)
  if (user?.editable) openEdit(user)
}
function closePanel() {
  panel.value.open = false
}
function onSaved({ result, password }) {
  afterChange()
  if (result?.transferred_reports) toast.success(`${result.transferred_reports} زیرمجموعه به مدیر جدید منتقل شد.`)
  if (panel.value.mode === 'create') {
    panel.value.open = false
    toast.success(result?.message || 'کاربر ساخته شد.')
  }
  // The generated password is shown exactly once, in a dialog of its own.
  if (password) Object.assign(reveal, { open: true, value: password })
  else if (panel.value.mode !== 'create') toast.success(result?.message || 'اطلاعات کاربر ذخیره شد.')
}

// Bulk actions: a preview precedes every apply, and an apply is all or nothing.
const bulk = reactive({ open: false, action: 'set_manager', manager: '', preview: null, loading: false })
const bulkActions = [
  { label: 'تغییر مدیر مستقیم', value: 'set_manager' },
  { label: 'فعال کردن', value: 'enable' },
  { label: 'غیرفعال کردن', value: 'disable' },
]
const selectedSpecialists = computed(() => selectedList.value.filter((user) => roleCatalog.value.find((item) => item.value === user.team_role)?.kind === 'specialist'))
// Only a manager who can take every selected specialist is offered; the server checks the same rule.
const bulkManagerOptions = computed(() => (data.data?.managers || [])
  .filter((item) => item.enabled && selectedSpecialists.value.every((user) => item.team_role === managerRoleFor(user.team_role) && (item.custom_owning_vertical || '') === (user.custom_owning_vertical || '')))
  .map((item) => ({ label: `${item.full_name} — ${item.name}`, value: item.name })))
const bulkReady = computed(() => selectedList.value.length > 0 && (bulk.action !== 'set_manager' || Boolean(bulk.manager)))
const bulkResource = createResource({
  url: 'crm.api.user_admin.bulk_update_users',
  method: 'POST',
  makeParams: (params) => ({ users: selectedList.value.map((user) => user.name), action: bulk.action, manager: bulk.manager, dry_run: params?.dry_run ?? 1 }),
})

function openBulk() {
  Object.assign(bulk, { open: true, action: 'set_manager', manager: '', preview: null })
}
function closeBulk() {
  Object.assign(bulk, { open: false, preview: null })
}
// createResource resolves with stale data on failure, so outcomes are read from callbacks.
function runBulk(dryRun, onSuccess) {
  bulk.loading = true
  bulkResource.submit({ dry_run: dryRun }, {
    onSuccess: (result) => { bulk.loading = false; onSuccess(result) },
    onError: (error) => { bulk.loading = false; toast.error(errorText(error, 'اقدام گروهی ناموفق بود.')) },
  })
}
function previewBulk() {
  runBulk(1, (result) => { bulk.preview = result })
}
function applyBulk() {
  runBulk(0, (result) => {
    toast.success(`اقدام گروهی روی ${result?.count ?? 0} کاربر اعمال شد.`)
    clearSelection()
    closeBulk()
    afterChange()
  })
}

const reset = reactive({ open: false, user: null, mode: 'generate', password: '' })
const resetModes = [{ label: 'ساخت رمز خودکار', value: 'generate' }, { label: 'رمز دلخواه', value: 'custom' }]
const resetResource = createResource({
  url: 'crm.api.user_admin.reset_user_password',
  method: 'POST',
  makeParams: () => ({ email: reset.user?.name, generate: reset.mode === 'generate' ? 1 : 0, password: reset.mode === 'custom' ? reset.password : '' }),
  onSuccess(result) {
    reset.open = false
    Object.assign(reveal, { open: true, value: result?.password || reset.password })
    afterChange()
  },
  onError(error) { toast.error(errorText(error, 'بازنشانی رمز ناموفق بود.')) },
})
function openReset(user) {
  Object.assign(reset, { open: true, user, mode: 'generate', password: '' })
}
function submitReset() {
  resetResource.submit()
}

const revoke = reactive({ open: false, user: null })
const revokeResource = createResource({
  url: 'crm.api.user_admin.revoke_user_sessions',
  method: 'POST',
  makeParams: () => ({ email: revoke.user?.name }),
  onSuccess(result) { revoke.open = false; toast.success(result?.message || 'کاربر از همه دستگاه‌ها خارج شد.'); afterChange() },
  onError(error) { toast.error(errorText(error, 'خروج کاربر ناموفق بود.')) },
})
function openRevoke(user) {
  Object.assign(revoke, { open: true, user })
}
function submitRevoke() {
  revokeResource.submit()
}

const reveal = reactive({ open: false, value: '' })
function copyText(text) {
  navigator.clipboard?.writeText(text).then(() => toast.success('رمز کپی شد.')).catch(() => toast.error('کپی انجام نشد؛ رمز را دستی انتخاب و کپی کنید.'))
}
</script>

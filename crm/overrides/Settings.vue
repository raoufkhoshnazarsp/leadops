<template>
  <Dialog
    v-model:open="showSettings"
    size="4xl"
    :disableOutsideClickToClose="disableSettingModalOutsideClick"
    @close="activeSettingsPage = ''"
  >
    <template #body>
      <div class="flex h-[calc(100vh_-_3rem)] flex-col bg-surface-gray-1 md:h-[calc(100vh_-_8rem)] md:flex-row" dir="rtl">
        <aside class="m-1 flex max-h-48 w-[calc(100%_-_0.5rem)] shrink-0 flex-col overflow-y-auto rounded-lg bg-surface-gray-1 md:max-h-none md:w-56 md:rounded-r-lg">
          <template v-for="(tab, i) in tabs" :key="tab.label">
            <div v-if="i" class="mx-3 my-2 border-t border-outline-gray-1" />
            <div class="sticky top-0 z-10 px-3 py-2 text-xs-medium text-ink-gray-5 bg-surface-gray-1">
              {{ tab.label }}
            </div>
            <nav class="space-y-1 px-1">
              <SidebarItem
                v-for="item in tab.items"
                v-show="!item.hidden"
                :key="item.label"
                :label="item.label"
                :data-page="item.label"
                :active="activeTab?.label === item.label"
                class="w-full"
                :class="activeTab?.label !== item.label && 'hover:!bg-surface-gray-3'"
                @click="activeSettingsPage = item.label"
              >
                <template #prefix>
                  <Icon :icon="item.icon" class="size-4 text-ink-gray-7" />
                </template>
              </SidebarItem>
            </nav>
          </template>
        </aside>
        <main class="flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto bg-surface-elevation-2">
          <component :is="activeTab.component" v-if="activeTab" />
        </main>
      </div>
    </template>
  </Dialog>
</template>

<script setup>
import SlidersIcon from '@/components/Icons/SlidersIcon.vue'
import ProfilePage from '@/components/Settings/Profile/ProfilePage.vue'
import PreferencesSettings from '@/components/Settings/PreferencesSettings.vue'
import Users from '@/components/Settings/Users.vue'
import OperationalUserPage from '@/components/Settings/OperationalUserPage.vue'
import EditOperationalUserPage from '@/components/Settings/EditOperationalUserPage.vue'
import Hierarchy from '@/components/Settings/Hierarchy/Hierarchy.vue'
import Icon from '@/components/Icon.vue'
import { sessionStore } from '@/stores/session'
import {
  showSettings,
  activeSettingsPage,
  disableSettingModalOutsideClick,
} from '@/composables/settings'
import { Dialog, Avatar, SidebarItem } from 'frappe-ui'
import { ref, markRaw, computed, watch, h } from 'vue'
import LucideNetwork from '~icons/lucide/network'

const session = sessionStore()
const isSystemAdmin = computed(() =>
  ['Administrator', 'ali.fadaei@snapppay.ir'].includes(session.user),
)

const tabs = computed(() => {
  const result = [
    {
      label: 'حساب کاربری',
      items: [
        {
          label: 'پروفایل من',
          icon: () => h(Avatar, { size: 'xs', label: session.user }),
          component: markRaw(ProfilePage),
        },
        {
          label: 'تنظیمات شخصی',
          icon: SlidersIcon,
          component: markRaw(PreferencesSettings),
        },
      ],
    },
  ]
  if (isSystemAdmin.value) {
    result.push({
      label: 'مدیریت تیم',
      items: [
        { label: 'کاربران', icon: 'users', component: markRaw(Users) },
        { label: 'افزودن کاربر', icon: 'user-plus', component: markRaw(OperationalUserPage) },
        { label: 'ویرایش کاربر', icon: 'user-cog', component: markRaw(EditOperationalUserPage), hidden: true },
        { label: 'ساختار تیم‌ها', icon: LucideNetwork, component: markRaw(Hierarchy) },
      ],
    })
  }
  return result
})

const activeTab = ref(tabs.value[0].items[0])
function setActiveTab(name) {
  activeTab.value =
    tabs.value.flatMap((tab) => tab.items).find((item) => item.label === name) ||
    tabs.value[0].items[0]
}
watch(activeSettingsPage, setActiveTab)
</script>

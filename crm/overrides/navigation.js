import LeadsIcon from '@/components/Icons/LeadsIcon.vue'
import TaskIcon from '@/components/Icons/TaskIcon.vue'
import LucideLayoutDashboard from '~icons/lucide/layout-dashboard'
import LucideTrophy from '~icons/lucide/trophy'
import router from '@/router'

export const navigationItems = [
  {
    label: 'داشبورد',
    icon: LucideLayoutDashboard,
    route: 'Dashboard',
    desktopOnly: true,
  },
  { label: 'لیدها', icon: LeadsIcon, route: 'Leads' },
  { label: 'پیگیری‌ها', icon: TaskIcon, route: 'Tasks' },
  { label: 'جدول امتیازات', icon: LucideTrophy, route: 'Scoreboard' },
]

export function getNavigationItems({ mobile = false } = {}) {
  return navigationItems.filter(
    (item) =>
      router.hasRoute(item.route) &&
      (!mobile || !item.desktopOnly),
  )
}

<template>
  <div class="my-3 flex items-center justify-between text-lg-medium sm:mb-4 sm:mt-8">
    <div class="flex h-8 items-center text-2xl-semibold text-ink-gray-8">
      {{ __('Data') }}
      <Badge v-if="document.isDirty" class="ml-3" :label="__('Not Saved')" theme="orange" />
    </div>
    <div class="flex gap-1">
      <Button
        v-if="isManager() && !isMobileView"
        :tooltip="__('Edit Fields Layout')"
        :icon="EditIcon"
        @click="showDataFieldsModal = true"
      />
      <Button
        label="Save"
        :disabled="!document.isDirty"
        variant="solid"
        :loading="document.save.loading"
        @click="saveChanges"
      />
    </div>
  </div>
  <div
    v-if="document.get.loading"
    class="flex flex-1 flex-col items-center justify-center gap-3 text-2xl-medium text-ink-gray-6"
  >
    <LoadingIndicator class="h-6 w-6" />
    <span>{{ __('Loading...') }}</span>
  </div>
  <div v-else class="pb-8">
    <FieldLayout
      v-if="displayTabs"
      v-model:tabIndex="fieldLayoutTabIndex"
      v-model:tabName="fieldLayoutTabName"
      :tabs="displayTabs"
      :data="document.doc"
      :doctype="doctype"
    />
  </div>
  <DataFieldsModal
    v-if="showDataFieldsModal"
    v-model="showDataFieldsModal"
    :doctype="doctype"
    @reload="() => { tabs.reload(); document.reload() }"
  />
</template>

<script setup>
import EditIcon from '@/components/Icons/EditIcon.vue'
import DataFieldsModal from '@/components/Modals/DataFieldsModal.vue'
import FieldLayout from '@/components/FieldLayout/FieldLayout.vue'
import { Badge, createResource } from 'frappe-ui'
import LoadingIndicator from '@/components/Icons/LoadingIndicator.vue'
import { usersStore } from '@/stores/users'
import { useDocument } from '@/data/document'
import { isMobileView } from '@/composables/settings'
import { ref, watch, getCurrentInstance, computed } from 'vue'

const props = defineProps({
  doctype: { type: String, required: true },
  docname: { type: String, required: true },
})
const emit = defineEmits(['beforeSave', 'afterSave'])
const fieldLayoutTabIndex = defineModel('fieldLayoutTabIndex', { type: Number, default: 0 })
const fieldLayoutTabName = defineModel('fieldLayoutTabName', { type: String, default: '' })
const { isManager } = usersStore()
const instance = getCurrentInstance()
const attrs = instance?.vnode?.props ?? {}
const showDataFieldsModal = ref(false)
const { document } = useDocument(props.doctype, props.docname)
const fieldLayoutTabStorageKey = computed(() => `fieldLayoutTab:${props.doctype}:${props.docname}`)

watch(fieldLayoutTabStorageKey, (key) => {
  const tabName = sessionStorage.getItem(key)
  if (tabName && fieldLayoutTabName.value !== tabName) fieldLayoutTabName.value = tabName
}, { immediate: true })
watch(fieldLayoutTabName, (tabName) => {
  if (tabName) sessionStorage.setItem(fieldLayoutTabStorageKey.value, tabName)
  else sessionStorage.removeItem(fieldLayoutTabStorageKey.value)
})

const tabs = createResource({
  url: 'crm.fcrm.doctype.crm_fields_layout.crm_fields_layout.get_fields_layout',
  cache: ['DataFields', props.doctype],
  params: { doctype: props.doctype, type: 'Data Fields' },
  auto: true,
})

const hiddenTechnicalFields = new Set(['custom_owning_vertical', 'custom_super_category_fa'])
const systemReadOnlyFields = new Set([
  'custom_taxonomy_review_status', 'custom_taxonomy_confidence',
  'custom_priority_score', 'custom_data_quality_score',
  'custom_seo_score', 'custom_traffic_score', 'custom_sales_score',
  'custom_purchase_flow_score', 'custom_verification_evidence',
  'custom_internal_link_count', 'custom_product_link_count',
  'custom_sitemap_url_count', 'custom_price_signal_count', 'custom_response_ms',
])

function normalizeLayout(value) {
  if (Array.isArray(value)) {
    return value
      .filter((item) => !hiddenTechnicalFields.has(item?.fieldname || item?.name))
      .map(normalizeLayout)
  }
  if (value && typeof value === 'object') {
    const result = Object.fromEntries(
      Object.entries(value).map(([key, item]) => [key, normalizeLayout(item)]),
    )
    const fieldname = result.fieldname || result.name
    if (systemReadOnlyFields.has(fieldname)) result.read_only = 1
    return result
  }
  return value
}
const displayTabs = computed(() => normalizeLayout(tabs.data || []))

function saveChanges() {
  if (!document.isDirty) return
  const updatedDoc = { ...document.doc }
  const oldDoc = { ...document.originalDoc }
  const changes = Object.keys(updatedDoc).reduce((acc, key) => {
    if (JSON.stringify(updatedDoc[key]) !== JSON.stringify(oldDoc[key])) acc[key] = updatedDoc[key]
    return acc
  }, {})
  if (attrs['onBeforeSave'] !== undefined) emit('beforeSave', changes)
  else document.save.submit(null, { onSuccess: () => emit('afterSave', changes) })
}

watch(() => document.doc, (newValue, oldValue) => {
  if (!oldValue) return
  if (newValue && oldValue) {
    document.isDirty = JSON.stringify(newValue) !== JSON.stringify(document.originalDoc)
    if (document.isDirty) document.save.loading = false
  }
}, { deep: true })
</script>

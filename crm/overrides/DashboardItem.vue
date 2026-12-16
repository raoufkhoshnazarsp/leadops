<template>
  <div class="h-full w-full">
    <div v-if="item.type == 'number_chart'" class="operational-card h-full w-full" :class="{ actionable: item.data?.queue }" @click="openQueue">
      <div class="operational-card-head"><span>{{ __(item.data?.title || '') }}</span><b>{{ numberFa(item.data?.value) }}</b></div>
      <p>{{ __(item.data?.definition || item.data?.tooltip || '') }}</p>
      <button v-if="item.data?.queue" type="button">{{ __(item.data?.action_label || 'مشاهده لیدها') }} <span>←</span></button>
    </div>
    <div
      v-else-if="item.type == 'spacer'"
      class="rounded bg-surface-base h-full overflow-hidden text-ink-gray-5 flex items-center justify-center"
      :class="editing ? 'border border-dashed border-outline-gray-2' : ''"
    >
      {{ editing ? __('Spacer') : '' }}
    </div>
    <div
      v-else-if="item.type == 'axis_chart'"
      class="h-full w-full rounded-md bg-surface-base shadow"
    >
      <AxisChart v-if="item.data" :config="item.data" />
    </div>
    <div
      v-else-if="item.type == 'funnel_chart'"
      class="funnel-card h-full w-full rounded-md bg-surface-base shadow"
    >
      <div class="funnel-heading">
        <div class="funnel-title">{{ __(item.data?.title || 'فانل جذب') }}</div>
        <div class="funnel-subtitle">{{ __(item.data?.subtitle || '') }}</div>
      </div>
      <div class="funnel-body">
        <div v-for="(step, stepIndex) in item.data?.data || []" :key="step.stage" class="funnel-row">
          <div
            class="funnel-step"
            :style="{ width: funnelWidth(step) + '%', background: funnelColors[stepIndex % funnelColors.length] }"
          >
            <span>{{ __(step.stage) }}</span>
            <b>{{ numberFa(step.count) }}</b>
            <small>کل {{ numberFa(step.rate) }}٪ · مرحله {{ numberFa(step.step_rate) }}٪<template v-if="step.dropoff"> · ریزش {{ numberFa(step.dropoff) }}</template></small>
          </div>
        </div>
      </div>
    </div>
    <div
      v-else-if="item.type == 'donut_chart'"
      class="h-full w-full rounded-md bg-surface-base shadow overflow-hidden"
    >
      <DonutChart v-if="item.data" :config="item.data" />
    </div>
    <div v-else-if="item.type == 'scoreboard'" class="scoreboard-card h-full w-full rounded-md bg-surface-base shadow">
      <div class="scoreboard-head">
        <div><div class="scoreboard-title">{{ item.data?.title }}</div><div class="scoreboard-subtitle">{{ item.data?.subtitle }}</div></div>
        <div class="scoreboard-help" :title="item.data?.score_help">نحوه محاسبه امتیاز ⓘ</div>
      </div>
      <div class="scoreboard-table-wrap">
        <table class="scoreboard-table">
          <thead><tr><th>رتبه</th><th>کارشناس</th><th>ورتیکال</th><th>امتیاز</th><th>لید</th><th>تماس</th><th>مذاکره</th><th>امضا</th><th>فعال</th><th>نمایش در اپ</th><th>نرخ تبدیل</th><th>میانگین اولین تماس</th></tr></thead>
          <tbody>
            <tr v-for="row in item.data?.data || []" :key="row.salesperson" :class="{ podium: row.rank <= 3 }">
              <td><span class="rank" :class="'rank-' + row.rank">{{ numberFa(row.rank) }}</span></td>
              <td class="person">{{ row.salesperson }}</td><td>{{ verticalLabel(row.vertical) }}</td><td class="score">{{ numberFa(row.score) }}</td>
              <td>{{ numberFa(row.assigned) }}</td><td>{{ numberFa(row.touched) }}</td><td>{{ numberFa(row.negotiating) }}</td><td>{{ numberFa(row.signed) }}</td><td>{{ numberFa(row.activated) }}</td><td>{{ numberFa(row.live) }}</td>
              <td>{{ numberFa(row.conversion_rate) }}٪</td><td>{{ row.first_touch_days == null ? '—' : numberFa(row.first_touch_days) + ' روز' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>
<script setup>
import { AxisChart, DonutChart } from 'frappe-ui'
import { useRouter } from 'vue-router'

const props = defineProps({
  index: { type: Number, required: true },
  item: { type: Object, required: true },
  editing: { type: Boolean, default: false },
})
const router = useRouter()

const funnelColors = ['#ec168c', '#d2299a', '#b53ca8', '#984fb5', '#7b62c3', '#5e75d0', '#4188de', '#249bea']
const numberFa = (value) => new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 1 }).format(Number(value || 0))
const verticalNames = { Digital: 'دیجیتال', Fashion: 'مد و پوشاک', FMCG: 'کالاهای تندمصرف', Gold: 'طلا', 'H&B': 'سلامت و زیبایی', Home: 'خانه و آشپزخانه', Services: 'خدمات' }
const verticalLabel = (value) => verticalNames[value] || value || 'بدون ورتیکال'
const openQueue = () => {
  const queue = props.item.data?.queue
  if (!queue) return
  router.push({ name: 'Leads', params: { viewType: 'list' }, query: { actionQueue: queue } })
}
const funnelWidth = (step) => {
  const values = props.item.data?.data || []
  const maximum = Math.max(1, ...values.map((row) => Number(row.count || 0)))
  const value = Number(step.count || 0)
  // Counts can fall by several orders of magnitude after CRM entry. A linear
  // width makes every downstream stage look like a hairline. Log scaling keeps
  // the shape readable while the labels continue to show the exact counts and
  // real conversion rates.
  // Reserve enough room for the stage, count and conversion labels. The
  // 38–100% visual range is deliberately not a quantitative axis; exact values
  // remain visible in the labels. Zero-count stages still need a readable row.
  if (value <= 0) return 38
  const visualRatio = Math.log1p(value) / Math.log1p(maximum)
  return Math.round(38 + visualRatio * 62)
}
</script>

<style scoped>
.operational-card{direction:rtl;border:1px solid #e8ebf2;border-radius:.75rem;background:#fff;padding:.75rem .85rem;box-shadow:0 2px 8px #151c3b0d;display:flex;flex-direction:column;gap:.4rem;overflow:hidden}.operational-card.actionable{cursor:pointer;transition:transform .15s ease,border-color .15s ease,box-shadow .15s ease}.operational-card.actionable:hover{transform:translateY(-1px);border-color:#f4a4cf;box-shadow:0 6px 16px #ec168c1a}.operational-card-head{display:flex;align-items:center;justify-content:space-between;gap:.65rem}.operational-card-head span{font-size:.76rem;font-weight:700;color:#344054}.operational-card-head b{font-size:1.35rem;line-height:1;color:#151c3b}.operational-card p{font-size:.64rem;line-height:1.55;color:#667085;margin:0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.operational-card button{margin-top:auto;border:0;background:transparent;color:#d90f7d;font:inherit;font-size:.65rem;font-weight:700;text-align:right;padding:0;cursor:pointer}.operational-card button span{font-size:.85rem;margin-right:.2rem}@media(max-width:720px){.operational-card{min-height:7.5rem}.operational-card p{-webkit-line-clamp:3}}
.funnel-card{padding:1rem;overflow:auto;direction:rtl}.funnel-heading{margin-bottom:.75rem}.funnel-title{font-size:1rem;font-weight:700;color:#151c3b}.funnel-subtitle{font-size:.75rem;color:#667085;margin-top:.2rem}.funnel-body{display:flex;flex-direction:column;gap:.35rem;align-items:center;min-height:calc(100% - 3rem);justify-content:center}.funnel-row{width:100%;display:flex;justify-content:center}.funnel-step{box-sizing:border-box;min-height:2.2rem;color:#fff;border-radius:.45rem;display:grid;grid-template-columns:minmax(7rem,1fr) auto minmax(11rem,auto);align-items:center;gap:.75rem;padding:.35rem .8rem;transition:width .25s ease;box-shadow:0 3px 10px #151c3b1a;overflow:hidden}.funnel-step span{font-size:.78rem;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.funnel-step b{font-size:.9rem}.funnel-step small{font-size:.67rem;opacity:.92;min-width:9rem;text-align:left;white-space:nowrap}@media(max-width:720px){.funnel-card{padding:.75rem}.funnel-body{align-items:stretch}.funnel-step{width:100%!important;min-width:0;grid-template-columns:minmax(0,1fr) auto;padding:.35rem .55rem}.funnel-step small{display:none}}
.scoreboard-card{padding:1rem;direction:rtl;overflow:hidden}.scoreboard-head{display:flex;align-items:flex-start;justify-content:space-between;gap:1rem;margin-bottom:.75rem}.scoreboard-title{font-weight:800;color:#151c3b;font-size:1rem}.scoreboard-subtitle{color:#667085;font-size:.72rem;margin-top:.2rem;max-width:55rem}.scoreboard-help{font-size:.7rem;color:#0089ff;background:#eef7ff;border:1px solid #cfe9ff;border-radius:999px;padding:.3rem .55rem;white-space:nowrap;cursor:help}.scoreboard-table-wrap{overflow:auto;height:calc(100% - 3.4rem);border:1px solid #edf0f7;border-radius:.65rem}.scoreboard-table{width:100%;border-collapse:collapse;font-size:.72rem;white-space:nowrap}.scoreboard-table th{position:sticky;top:0;background:#f7f9fc;color:#667085;font-weight:700;padding:.55rem;text-align:right;z-index:1}.scoreboard-table td{padding:.5rem .55rem;border-top:1px solid #edf0f7;color:#344054}.scoreboard-table tr:hover td{background:#f9fbff}.scoreboard-table .person{font-weight:700;color:#151c3b}.scoreboard-table .score{font-weight:800;color:#ec168c}.rank{display:inline-flex;align-items:center;justify-content:center;width:1.65rem;height:1.65rem;border-radius:50%;background:#eef1f6;font-weight:800}.rank-1{background:#ffe7a3;color:#825d00}.rank-2{background:#e7edf5;color:#475467}.rank-3{background:#f7dfcf;color:#8a4b23}@media(max-width:720px){.scoreboard-head{display:block}.scoreboard-help{display:inline-block;margin-top:.5rem}.scoreboard-table{font-size:.68rem}}
</style>

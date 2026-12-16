<template>
  <div class="scoreboard-page">
    <div class="page-head">
      <div><h1>جدول امتیازات تیم جذب</h1><p>مقایسه شفاف خروجی، کیفیت و سرعت کارشناسان</p></div>
      <button class="refresh" @click="board.reload()">↻ به‌روزرسانی</button>
    </div>

    <div class="filters">
      <label>ماه میلادی <select v-model="selectedMonth" @change="setMonth(selectedMonth)"><option v-for="item in monthOptions" :key="item.value" :value="item.value">{{ item.label }}</option></select></label>
      <label>ورتیکال <select v-model="vertical"><option value="">همه ورتیکال‌ها</option><option v-for="item in verticals" :key="item" :value="item">{{ verticalLabel(item) }}</option></select></label>
      <div class="filter-result">نمایش {{ fa(ranked.length) }} کارشناس · {{ rangeLabel }}</div>
    </div>

    <div v-if="board.loading" class="state">در حال محاسبه امتیازها…</div>
    <div v-else-if="board.error" class="state error">دریافت جدول امتیازات ناموفق بود. دوباره تلاش کنید.</div>
    <template v-else>
      <div class="summary-cards">
        <div><span>امتیاز کل</span><b>{{ fa(totals.score) }}</b></div><div><span>لیدهای دوره</span><b>{{ fa(totals.assigned) }}</b></div>
        <div><span>تماس انجام‌شده</span><b>{{ fa(totals.touched) }}</b></div><div><span>قرارداد امضاشده</span><b>{{ fa(totals.signed) }}</b></div>
        <div><span>فعال‌سازی</span><b>{{ fa(totals.activated) }}</b></div><div><span>نمایش در اپ</span><b>{{ fa(totals.live) }}</b></div>
        <div><span>نرخ تبدیل تجمیعی</span><b>{{ fa(totals.conversion) }}٪</b></div>
      </div>
      <div class="podium" v-if="podiumRows.length">
        <div v-for="row in podiumRows" :key="row.salesperson" class="podium-card" :class="'place-'+row.rank">
          <div class="medal">{{ medal(row.rank) }}</div><div class="name">{{ row.salesperson }}</div><div class="vertical">{{ verticalLabel(row.vertical) }}</div>
          <div class="big-score">{{ fa(row.score) }} <small>امتیاز</small></div>
          <div class="quick"><span>نمایش در اپ <b>{{ fa(row.live) }}</b></span><span>تبدیل <b>{{ fa(row.conversion_rate) }}٪</b></span></div>
        </div>
      </div>

      <div class="badges">
        <div><span>🏆 بیشترین امتیاز</span><b>{{ best('score')?.salesperson || '—' }}</b></div>
        <div><span>🚀 بیشترین فعال‌سازی</span><b>{{ best('activated')?.salesperson || '—' }}</b></div>
        <div><span>⚡ سریع‌ترین تماس</span><b>{{ fastest?.salesperson || '—' }}</b></div>
        <div><span>🎯 بهترین نرخ تبدیل</span><b>{{ bestConversion?.salesperson || '—' }}</b></div>
      </div>

      <div class="table-card">
        <div class="table-title"><div><b>رتبه‌بندی کامل</b><small>{{ rangeLabel }}</small></div><span>{{ fa(ranked.length) }} کارشناس</span></div>
          <div class="table-wrap"><table><thead><tr><th>رتبه</th><th>کارشناس</th><th>ورتیکال</th><th>امتیاز</th><th>لید قابل پیگیری</th><th>توقف فنی</th><th>تماس</th><th>مذاکره</th><th>امضا</th><th>فعال</th><th>نمایش در اپ</th><th>نرخ تماس</th><th>نرخ تبدیل</th><th>ثبت نتیجه</th><th>عقب‌افتاده</th><th>اولین تماس</th></tr></thead>
          <tbody><tr v-for="row in ranked" :key="row.salesperson"><td><span class="rank">{{ row.score>0?fa(row.rank):'—' }}</span></td><td class="person">{{ row.salesperson }}</td><td><span class="pill">{{ verticalLabel(row.vertical) }}</span></td><td class="score"><b>{{ fa(row.score) }}</b><i><em :style="{width:scoreWidth(row.score)+'%'}"></em></i></td><td>{{ fa(row.assigned) }}</td><td>{{ fa(row.technical_hold) }}</td><td>{{ fa(row.touched) }}</td><td>{{ fa(row.negotiating) }}</td><td>{{ fa(row.signed) }}</td><td>{{ fa(row.activated) }}</td><td>{{ fa(row.live) }}</td><td>{{ fa(row.touch_rate) }}٪</td><td>{{ fa(row.conversion_rate) }}٪</td><td>{{ fa(row.documentation_rate) }}٪</td><td :class="{danger:row.overdue}">{{ fa(row.overdue) }}</td><td>{{ row.first_touch_days==null?'—':fa(row.first_touch_days)+' روز' }}</td></tr></tbody>
        </table></div>
      </div>
      <div class="formula">
        <button class="formula-toggle" @click="showFormula=!showFormula">امتیاز چگونه محاسبه می‌شود؟ <b>{{ showFormula?'−':'+' }}</b></button>
        <div v-if="showFormula" class="formula-body"><p>{{ board.data?.score_help }}</p><p>هر لید فقط امتیاز بالاترین مرحله‌ای را می‌گیرد که در بازه انتخاب‌شده طی کرده است؛ بنابراین ثبت چند وضعیت برای یک لید امتیاز را چندبار زیاد نمی‌کند.</p><p>لیدِ در توقف فنی از لیدهای قابل پیگیری، عقب‌افتادگی و SLA کنار گذاشته می‌شود؛ مالکیت آن نزد کارشناس می‌ماند و بابت توقف امتیازی کم یا زیاد نمی‌شود.</p><p>هیچ حداقل امتیاز یا حداقل تعداد لیدی برای حضور در رتبه‌بندی وجود ندارد.</p></div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { createResource, usePageMeta } from 'frappe-ui'
import { computed, ref } from 'vue'

const ymd=(date)=>`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`
const now=new Date(), selectedMonth=ref(`${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}`), vertical=ref(''), showFormula=ref(false)
const monthBounds=(value)=>{if(!value)return ['2020-01-01',ymd(new Date())];const [y,m]=value.split('-').map(Number);return [`${y}-${String(m).padStart(2,'0')}-01`,ymd(new Date(y,m,0))]}
const initial=monthBounds(selectedMonth.value), fromDate=ref(initial[0]), toDate=ref(initial[1])
const monthOptions=computed(()=>{const out=[];for(let i=0;i<18;i++){const d=new Date(now.getFullYear(),now.getMonth()-i,1);const value=`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`;out.push({value,label:new Intl.DateTimeFormat('fa-IR-u-ca-gregory',{month:'long',year:'numeric'}).format(d)})}return [...out,{value:'',label:'همه زمان‌ها'}]})
const board=createResource({url:'crm.api.dashboard.get_sales_scoreboard',makeParams:()=>({from_date:fromDate.value,to_date:toDate.value}),auto:true})
function setMonth(value){[fromDate.value,toDate.value]=monthBounds(value);board.reload()}
const verticals=computed(()=>[...new Set((board.data?.data||[]).map(x=>x.vertical))].sort())
const ranked=computed(()=>{const rows=(board.data?.data||[]).filter(x=>!vertical.value||x.vertical===vertical.value);return rows.map((x,i)=>({...x,rank:i+1}))})
const podiumRows=computed(()=>ranked.value.filter(x=>Number(x.score||0)>0).slice(0,3))
const sum=(key)=>ranked.value.reduce((total,row)=>total+Number(row[key]||0),0)
const totals=computed(()=>{const assigned=sum('assigned'),live=sum('live');return {score:sum('score'),assigned,touched:sum('touched'),signed:sum('signed'),activated:sum('activated'),live,conversion:assigned?live*100/assigned:0}})
const best=(key)=>{const row=[...ranked.value].sort((a,b)=>Number(b[key]||0)-Number(a[key]||0))[0];return row&&Number(row[key]||0)>0?row:null}
const fastest=computed(()=>[...ranked.value].filter(x=>x.first_touch_days!=null&&x.touched>=1).sort((a,b)=>a.first_touch_days-b.first_touch_days)[0])
const bestConversion=computed(()=>[...ranked.value].filter(x=>x.assigned>0&&x.conversion_rate>0).sort((a,b)=>b.conversion_rate-a.conversion_rate)[0])
const rangeLabel=computed(()=>selectedMonth.value?(monthOptions.value.find(x=>x.value===selectedMonth.value)?.label||selectedMonth.value):'همه زمان‌ها')
const maxScore=computed(()=>Math.max(1,...ranked.value.map(x=>Number(x.score||0))))
const scoreWidth=(score)=>Math.round(Number(score||0)*100/maxScore.value)
const fa=(v)=>new Intl.NumberFormat('fa-IR',{maximumFractionDigits:1}).format(Number(v||0))
const medal=(rank)=>['','🥇','🥈','🥉'][rank]||rank
const verticalNames={Digital:'دیجیتال',Fashion:'مد و پوشاک',FMCG:'کالاهای تندمصرف',Gold:'طلا','H&B':'سلامت و زیبایی',Home:'خانه و آشپزخانه',Services:'خدمات'}
const verticalLabel=(value)=>verticalNames[value]||value||'بدون ورتیکال'
usePageMeta(()=>({title:'جدول امتیازات تیم جذب'}))
</script>

<style scoped>
.scoreboard-page{height:100%;overflow:auto;background:linear-gradient(180deg,#f3f8ff 0,#f7f8fc 18rem);padding:1.25rem;direction:rtl;color:#17203d}.page-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:1rem}.page-head h1{font-size:1.35rem;font-weight:900;margin:0}.page-head p{font-size:.78rem;color:#667085;margin:.25rem 0 0}.refresh,.filters select{border:1px solid #dce3ef;background:#fff;border-radius:.65rem;padding:.52rem .8rem;font-size:.75rem}.refresh:hover{background:#0089ff;color:#fff;border-color:#0089ff}.filters{display:flex;align-items:end;gap:.65rem;flex-wrap:wrap;margin-bottom:1rem;background:#fff;border:1px solid #e4eaf3;border-radius:.9rem;padding:.75rem;box-shadow:0 5px 18px #17203d08}.filters label{display:grid;gap:.3rem;font-size:.65rem;font-weight:800;color:#667085}.filters select{min-width:11rem;color:#17203d}.filter-result{margin-right:auto;font-size:.7rem;color:#475467;background:#f5f8fc;border-radius:2rem;padding:.4rem .7rem}.state{background:#fff;border-radius:.8rem;padding:3rem;text-align:center}.error{color:#c43232}.summary-cards{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:.6rem;margin-bottom:.75rem}.summary-cards>div{background:#fff;border:1px solid #e4eaf3;border-radius:.85rem;padding:.75rem;box-shadow:0 4px 15px #17203d08}.summary-cards span{display:block;font-size:.62rem;color:#667085;margin-bottom:.35rem}.summary-cards b{font-size:1.15rem;font-weight:950;color:#17203d}.summary-cards>div:first-child b,.summary-cards>div:last-child b{color:#ec168c}.podium{display:grid;grid-template-columns:repeat(3,1fr);gap:.75rem;margin-bottom:.75rem}.podium-card{background:#fff;border:1px solid #e6ebf3;border-radius:1rem;padding:1rem;text-align:center;box-shadow:0 4px 18px #17203d0b}.place-1{border-top:4px solid #f4b400}.place-2{border-top:4px solid #98a2b3}.place-3{border-top:4px solid #c87533}.medal{font-size:1.6rem}.name{font-weight:900;margin-top:.25rem}.vertical{font-size:.68rem;color:#667085}.big-score{font-size:1.5rem;font-weight:900;color:#ec168c;margin:.55rem}.big-score small{font-size:.65rem}.quick{display:flex;justify-content:center;gap:1rem;font-size:.67rem;color:#667085}.quick b{color:#17203d}.badges{display:grid;grid-template-columns:repeat(4,1fr);gap:.65rem;margin-bottom:.75rem}.badges>div{background:#fff;border:1px solid #e6ebf3;border-radius:.8rem;padding:.75rem}.badges span{display:block;font-size:.65rem;color:#667085}.badges b{font-size:.78rem}.table-card{background:#fff;border:1px solid #e6ebf3;border-radius:1rem;overflow:hidden}.table-title{display:flex;justify-content:space-between;align-items:center;padding:1rem}.table-title small{display:block;color:#667085;font-size:.65rem}.table-title>span{font-size:.7rem;background:#eef7ff;color:#0089ff;padding:.3rem .55rem;border-radius:2rem}.table-wrap{overflow:auto;max-height:55vh}table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:.72rem}th{position:sticky;top:0;background:#f7f9fc;color:#667085;padding:.65rem;text-align:right;z-index:1}td{border-top:1px solid #edf0f5;padding:.6rem}tr:hover td{background:#fafcff}.rank{display:inline-grid;place-items:center;width:1.65rem;height:1.65rem;border-radius:50%;background:#eef2f7;font-weight:900}.person{font-weight:800}.score{color:#ec168c;font-weight:900;min-width:6rem}.score i{display:block;width:5rem;height:.22rem;background:#edf1f6;border-radius:2rem;margin-top:.25rem;overflow:hidden}.score em{display:block;height:100%;background:linear-gradient(90deg,#0089ff,#ec168c);border-radius:inherit}.danger{color:#d92d20;font-weight:800}.pill{background:#f1f5f9;border-radius:2rem;padding:.2rem .45rem;font-size:.65rem}.formula{background:#fff;border:1px solid #e6ebf3;border-radius:.8rem;margin-top:.75rem;font-size:.72rem;overflow:hidden}.formula-toggle{width:100%;display:flex;justify-content:space-between;align-items:center;padding:.8rem 1rem;background:#fff;border:0;font-weight:900;cursor:pointer;text-align:right}.formula-toggle:hover{background:#f8fbff}.formula-toggle b{font-size:1.1rem;color:#0089ff}.formula-body{padding:0 1rem .9rem;border-top:1px solid #edf0f5}.formula p{color:#667085;margin:.6rem 0 0;line-height:1.8}@media(max-width:1100px){.summary-cards{grid-template-columns:repeat(4,1fr)}}@media(max-width:900px){.podium,.badges,.summary-cards{grid-template-columns:1fr}.filter-result{width:100%;margin:0}}
</style>

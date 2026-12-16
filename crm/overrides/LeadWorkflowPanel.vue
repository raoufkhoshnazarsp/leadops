<template>
  <section class="workflow" dir="rtl">
    <div class="summary">
      <span>مسیر جذب این لید</span>
      <div><b>{{ statusLabel }}</b><i>←</i><strong>{{ nextAction }}</strong></div>
      <div class="route-line"><span>{{ verticalLabel(props.doc.custom_owning_vertical) }}</span><i>·</i><span>{{ props.doc.custom_category_fa || 'کتگوری نیازمند بررسی' }}</span></div>
      <small>{{ helpText }}</small>
    </div>
    <div class="actions">
      <Button v-if="canManage" variant="solid" label="بررسی و تعیین مسیر" iconLeft="check-circle-2" @click="openManager" />
      <Button v-else-if="canFollowUp" variant="solid" label="ثبت نتیجه پیگیری" iconLeft="clipboard-check" @click="openSales" />
      <Button v-if="isManager && canRequestRecheck" label="اعلام مشکل لید" iconLeft="circle-alert" @click="openRecheck" />
      <Button v-if="canReassign" label="تغییر مسئول پیگیری" iconLeft="user-round-cog" @click="openAssign" />
      <Button label="اصلاح شواهد بررسی‌شده" iconLeft="list-checks" @click="openEvidence" />
    </div>
    <div v-if="lastDecision || lastSalesAction" class="latest">
      <div v-if="lastDecision"><span>آخرین تصمیم مدیر</span><b>{{ lastDecision }}</b></div>
      <div v-if="lastSalesAction"><span>آخرین اقدام کارشناس</span><b>{{ lastSalesAction }}</b></div>
    </div>
  </section>

  <div v-if="modal === 'manager'" class="overlay" @click.self="modal = ''">
    <div class="card" dir="rtl">
      <header><div><b>بررسی مدیر ورتیکال</b><small>مسیر بعدی لید را مشخص کنید. نتیجه در تاریخچه ثبت می‌شود.</small></div><button @click="modal = ''">×</button></header>
      <label>تصمیم</label>
      <select v-model="manager.action"><option value="" disabled>انتخاب تصمیم</option><option v-for="x in managerActions" :key="x">{{ x }}</option></select>
      <template v-if="managerReasons.length"><label>دلیل تصمیم</label><select v-model="manager.reason"><option value="" disabled>انتخاب دلیل</option><option v-for="x in managerReasons" :key="x">{{ x }}</option></select></template>
      <template v-if="manager.action === 'تأیید و اساین'"><label>کارشناس مسئول <em>الزامی</em></label><select v-model="manager.owner"><option value="" disabled>انتخاب کارشناس</option><option v-for="x in operationalUsers" :key="x.name" :value="x.name">{{ x.full_name || x.name }} — {{ verticalLabel(x.custom_owning_vertical) }}</option></select><template v-if="managerNeedsCategory"><label>کتگوری درست برای ورتیکال کارشناس <em>الزامی</em></label><select v-model="manager.category"><option value="" disabled>انتخاب کتگوری</option><option v-for="x in managerCategories" :key="x.category" :value="x.category">{{ x.category }} — {{ x.super_category }}</option></select></template><p class="hint">اگر کارشناس از ورتیکال دیگری باشد، دسته‌بندی و ورتیکال نیز در همین ثبت اصلاح می‌شوند.</p></template>
      <template v-if="manager.action === 'انتقال به ورتیکال درست'">
        <label>کتگوری درست <em>الزامی</em></label><select v-model="manager.category"><option value="" disabled>انتخاب کتگوری</option><option v-for="x in taxonomyCategories" :key="x.category" :value="x.category">{{ x.category }} — {{ x.super_category }} — {{ verticalLabel(x.vertical) }}</option></select>
        <p v-if="selectedTransfer" class="notice">با ثبت این تغییر، ورتیکال به «{{ verticalLabel(selectedTransfer.vertical) }}» و مسئول پیگیری به مدیر همان ورتیکال تغییر می‌کند. اعتبارسنجی و وریفیکیشن دوباره اجرا نمی‌شوند.</p>
      </template>
      <p v-if="manager.action === 'اضافه شدن به جذب انبوه'" class="notice">این لید خودکار به مرتضی رخشنده، مسئول جذب انبوه، تخصیص داده می‌شود.</p>
      <label>توضیح تکمیلی <em>اختیاری</em></label><textarea v-model="manager.note" rows="3" placeholder="فقط نکته‌ای را بنویسید که برای ادامه کار لازم است"></textarea>
      <footer><Button label="انصراف" @click="modal = ''"/><Button variant="solid" label="ثبت تصمیم" :loading="submitting" @click="submitManager"/></footer>
    </div>
  </div>

  <div v-if="modal === 'recheck'" class="overlay" @click.self="modal = ''">
    <div class="card" dir="rtl">
      <header><div><b>اعلام مشکل و توقف فنی</b><small>مشکل را انتخاب کنید. مسئول فروش حفظ می‌شود، پیگیری و SLA موقتاً متوقف و بررسی فنی آغاز می‌شود.</small></div><button @click="modal = ''">×</button></header>
      <label>مشکل مشاهده‌شده <em>الزامی</em></label>
      <select v-model="recheck.reason"><option value="" disabled>انتخاب مشکل</option><option v-for="x in recheckReasons" :key="x">{{ x }}</option></select>
      <p v-if="recheck.reason" class="notice">{{ validationReasons.includes(recheck.reason) ? 'اعتبارسنجی دسترسی و پاسخ سایت دوباره اجرا می‌شود.' : 'وریفیکیشن اطلاعات و تجربه خرید دوباره اجرا می‌شود.' }} این توقف در امتیاز کارشناس جریمه ایجاد نمی‌کند؛ پس از پایان بررسی، مدیر درباره ادامه با همین مسئول یا اساین مجدد تصمیم می‌گیرد.</p>
      <label>توضیح تکمیلی <em>اختیاری</em></label><textarea v-model="recheck.note" rows="3" placeholder="مشاهده‌ای که به بررسی دقیق‌تر کمک می‌کند"></textarea>
      <footer><Button label="انصراف" @click="modal = ''"/><Button variant="solid" label="ارسال برای بررسی مجدد" :loading="submitting" @click="submitRecheck"/></footer>
    </div>
  </div>

  <div v-if="modal === 'assign'" class="overlay" @click.self="modal = ''">
    <div class="card" dir="rtl"><header><div><b>تغییر مسئول پیگیری</b><small>هر کاربر CRM می‌تواند این اقدام را انجام دهد؛ مسئول مقصد باید عضو ورتیکال فعلی لید باشد.</small></div><button @click="modal=''">×</button></header>
      <label>مسئول جدید</label><select v-model="assignment.owner"><option value="" disabled>انتخاب کاربر</option><option v-for="x in operationalUsers" :key="x.name" :value="x.name">{{ x.full_name || x.name }} — {{ verticalLabel(x.custom_owning_vertical) }} — {{ x.custom_team_role_fa || 'کاربر CRM' }}</option></select>
      <template v-if="assignmentNeedsCategory"><label>کتگوری درست برای ورتیکال مقصد <em>الزامی</em></label><select v-model="assignment.category"><option value="" disabled>انتخاب کتگوری</option><option v-for="x in assignmentCategories" :key="x.category" :value="x.category">{{ x.category }} — {{ x.super_category }}</option></select></template>
      <p class="notice">اگر کارشناس از ورتیکال دیگری باشد، کتگوری، گروه اصلی و ورتیکال نیز هم‌زمان اصلاح می‌شوند. بررسی خودکار دوباره اجرا نمی‌شود.</p>
      <footer><Button label="انصراف" @click="modal=''"/><Button variant="solid" label="ثبت مسئول جدید" :loading="submitting" @click="submitAssign"/></footer>
    </div>
  </div>

  <div v-if="modal === 'sales'" class="overlay" @click.self="modal = ''">
    <div class="card" dir="rtl">
      <header><div><b>ثبت نتیجه پیگیری</b><small>کاری را که واقعاً انجام شده ثبت کنید؛ مرحله لید خودکار تغییر می‌کند.</small></div><button @click="modal = ''">×</button></header>
      <label>اقدام انجام‌شده</label><select v-model="sales.action"><option value="" disabled>انتخاب اقدام</option><option v-for="x in salesActions" :key="x">{{ x }}</option></select>
      <p v-if="!sales.action" class="hint">ابتدا کاری را که انجام داده‌اید انتخاب کنید؛ فقط اطلاعات مرتبط با همان اقدام نمایش داده می‌شود.</p>
      <template v-else>
        <template v-if="needsResult"><label>{{ sales.action === 'ارسال پیشنهاد رد به مدیر' ? 'دلیل پیشنهاد رد' : 'نتیجه ارتباط' }}</label><select v-model="sales.result"><option value="" disabled>انتخاب کنید</option><option v-for="x in salesResultOptions" :key="x">{{ x }}</option></select></template>
        <p v-else-if="historicalLeadActions.includes(sales.action)" class="notice"><b>{{ sales.result }}</b> ثبت می‌شود و لید برای بررسی و تصمیم نهایی به مدیر ارسال خواهد شد.</p>
        <p v-if="sales.action === 'ارسال پیشنهاد رد به مدیر'" class="notice">لید از صف پیگیری شما خارج و برای تصمیم نهایی به مدیر ارسال می‌شود؛ مسئول فعلی و تاریخچه حفظ می‌شوند.</p>
        <label>شرح کوتاه <em>اختیاری</em></label><textarea v-model="sales.note" rows="3" placeholder="نکته مهم مذاکره یا توافق بعدی"></textarea>
        <label>زمان پیگیری بعدی <em>{{ needsNextAction ? 'الزامی' : 'در صورت نیاز' }}</em></label><input v-model="sales.next_action_at" type="datetime-local" />
      </template>
      <footer><Button label="انصراف" @click="modal = ''"/><Button variant="solid" label="ثبت نتیجه" :disabled="!sales.action" :loading="submitting" @click="submitSales"/></footer>
    </div>
  </div>

  <div v-if="modal === 'evidence'" class="overlay" @click.self="modal = ''">
    <div class="card wide" dir="rtl">
      <header><div><b>اصلاح شواهد بررسی‌شده</b><small>پاسخ سایت، فروش آنلاین، اینماد، مرحله خرید، درگاه‌ها و مشکلات تجربه خرید را با گزینه‌های استاندارد اصلاح کنید. امتیازها و داده‌های سیستمی قابل ویرایش نیستند.</small></div><button @click="modal = ''">×</button></header>
      <div class="grid">
        <label>آیا سایت باز می‌شود؟<select v-model="evidence.website_state"><option v-for="x in websiteStates" :key="x">{{ x }}</option></select></label>
        <label>محدودیت دسترسی سایت<select v-model="evidence.network_access_status"><option v-for="x in networkStates" :key="x">{{ x }}</option></select></label>
        <template v-if="siteAvailable">
          <label>وضعیت خرید آنلاین<select v-model="evidence.checkout_status"><option v-for="x in checkoutStates" :key="x">{{ x }}</option></select></label>
          <label>وضعیت اینماد<select v-model="evidence.enamad_status"><option v-for="x in enamadStates" :key="x">{{ x }}</option></select></label>
          <label>آخرین مرحله قابل دسترسی خرید<select v-model="evidence.purchase_flow_stage"><option v-for="x in purchaseStages" :key="x">{{ x }}</option></select></label>
        </template>
      </div>
      <template v-if="siteAvailable">
        <label>درگاه‌ها و روش‌های پرداخت مشاهده‌شده <em>امکان انتخاب چند مورد</em></label><div class="checks"><label v-for="x in gatewayOptions" :key="x"><input type="checkbox" :checked="evidence.payment_gateways.includes(x)" @change="toggle('payment_gateways',x)"/>{{ x }}</label></div>
        <label>مشکلات تجربه خرید <em>امکان انتخاب چند مورد</em></label><div class="checks"><label v-for="x in issueOptions" :key="x"><input type="checkbox" :checked="evidence.purchase_flow_issues.includes(x)" @change="toggle('purchase_flow_issues',x)"/>{{ x }}</label></div>
      </template>
      <p v-else class="notice">تا زمانی که سایت باز نشود، وضعیت فروش آنلاین، اینماد، درگاه‌ها و مسیر خرید قابل ارزیابی نیست.{{ isManager ? ' اگر «غیرفعال» را ذخیره کنید، لید برای اعتبارسنجی مجدد ارسال می‌شود.' : ' برای رد لید به دلیل سایت غیرفعال، از گزینه «ارسال پیشنهاد رد به مدیر» در فرم نتیجه پیگیری استفاده کنید.' }}</p>
      <label>توضیح بررسی <em>اختیاری</em></label><textarea v-model="evidence.note" rows="2" placeholder="مشاهده‌ای که در گزینه‌ها پوشش داده نشده است"></textarea>
      <footer><Button label="انصراف" @click="modal = ''"/><Button variant="solid" :label="isManager && evidence.website_state === 'غیرفعال' ? 'ذخیره و ارسال برای بررسی مجدد' : 'ذخیره اطلاعات'" :loading="submitting" @click="submitEvidence"/></footer>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { call, createResource, toast } from 'frappe-ui'
import { usersStore } from '@/stores/users'
import { sessionStore } from '@/stores/session'

const props = defineProps({ leadId: { type: String, required: true }, doc: { type: Object, required: true } })
const emit = defineEmits(['updated'])
const { getUser } = usersStore()
const { user } = sessionStore()
const roles = computed(() => getUser(user)?.roles || [])
const isManager = computed(() => user === 'Administrator' || roles.value.includes('System Manager') || roles.value.includes('Sales Manager'))
const canManage = computed(() => isManager.value && ['در انتظار بررسی مدیر','آماده تخصیص'].includes(props.doc.status))
const canReassign = computed(() => !['در انتظار بررسی مدیر','آماده تخصیص','نیازمند بررسی مجدد سایت','نیازمند تکمیل مجدد اطلاعات','مختومه بدون جذب','اضافه شدن به جذب انبوه','قبلاً فعال شده — عدم پیگیری','نمایش در اپلیکیشن'].includes(props.doc.status))
const fallbackActionsByStatus = {
  'تخصیص داده شده':['ارسال پیشنهاد رد به مدیر','تماس برقرار شد','تماس ناموفق یا نیازمند پیگیری مجدد','قبلاً فعال است','قبلاً تأیید شده است','قبلاً کنسل شده است'],'تلاش برای تماس':['قبلاً فعال است','ارسال پیشنهاد رد به مدیر','تماس ناموفق یا نیازمند پیگیری مجدد','تماس برقرار شد'],'تماس اولیه انجام شد':['قبلاً فعال است','ارسال پیشنهاد رد به مدیر','مذاکره انجام شد'],'در حال مذاکره':['قبلاً فعال است','ارسال پیشنهاد رد به مدیر','مذاکره انجام شد','تأیید پیش‌نویس قرارداد'],'در انتظار پیگیری':['قبلاً فعال است','ارسال پیشنهاد رد به مدیر','تماس ناموفق یا نیازمند پیگیری مجدد','تماس برقرار شد','مذاکره انجام شد','تأیید پیش‌نویس قرارداد'],'پیش‌نویس قرارداد تأیید شد':['ارسال قرارداد'],'قرارداد ارسال شد':['دریافت قرارداد امضا‌شده'],'قرارداد امضا و دریافت شد':['شروع فعال‌سازی'],'فعال‌سازی در حال انجام':['تکمیل فعال‌سازی'],'فعال‌سازی تکمیل شد':['نمایش در اپلیکیشن'],
}
const salesActions = computed(() => formOptions.data?.sales_actions_by_status?.[props.doc.status] || fallbackActionsByStatus[props.doc.status] || [])
const canFollowUp = computed(() => salesActions.value.length > 0 && (isManager.value || !props.doc.lead_owner || props.doc.lead_owner === user))
const canRequestRecheck = computed(() => !['نیازمند بررسی مجدد سایت','نیازمند تکمیل مجدد اطلاعات','مختومه بدون جذب','اضافه شدن به جذب انبوه','قبلاً فعال شده — عدم پیگیری','نمایش در اپلیکیشن'].includes(props.doc.status) && (isManager.value || props.doc.lead_owner === user))
const nextAction = computed(() => ({'در انتظار بررسی مدیر':'بررسی و تعیین مسیر','نیازمند بررسی مجدد سایت':'اعتبارسنجی مجدد خودکار','نیازمند تکمیل مجدد اطلاعات':'وریفیکیشن مجدد خودکار','اضافه شدن به جذب انبوه':'پیگیری تیم جذب انبوه','مختومه بدون جذب':'فرایند بسته شده','قبلاً فعال شده — عدم پیگیری':'بدون پیگیری فروش'}[props.doc.status] || salesActions.value.join(' یا ') || 'مشاهده تاریخچه'))
const helpText = computed(() => canManage.value ? 'شواهد را مرور کنید، سپس مسیر و مسئول پیگیری را مشخص کنید.' : canFollowUp.value ? 'نتیجه آخرین ارتباط را ثبت کنید تا مرحله و پیگیری بعدی به‌روز شود.' : ['نیازمند بررسی مجدد سایت','نیازمند تکمیل مجدد اطلاعات'].includes(props.doc.status) ? 'این لید در صف بررسی خودکار است و پس از اتمام به‌روز می‌شود.' : 'اطلاعات و تاریخچه را مرور کنید؛ اقدام مجاز متناسب با مرحله نمایش داده می‌شود.')
const statusLabel = computed(() => props.doc.status || 'بدون مرحله')
const lastDecision = computed(() => props.doc.custom_manager_decision ? [props.doc.custom_manager_decision, props.doc.custom_manager_reason].filter(Boolean).join(' — ') : '')
const lastSalesAction = computed(() => props.doc.custom_negotiation_result || (props.doc.custom_touched ? 'تماس اولیه انجام شده' : ''))
const modal = ref(''); const submitting = ref(false)
const managerActions = ['تأیید و اساین','انتقال به ورتیکال درست','بازگشت برای بررسی خودکار','رد از فروش مستقیم','اضافه شدن به جذب انبوه']
const fallbackReasonMap = {'تأیید و اساین':[],'انتقال به ورتیکال درست':[],'بازگشت برای بررسی خودکار':['آدرس سایت اشتباه یا ناقص','سایت باز نمی‌شود یا پاسخ نمی‌دهد','دسترسی سایت به شبکه یا موقعیت جغرافیایی محدود است','وضعیت فروش آنلاین اشتباه است','مسیر خرید پیدا نشد','مسیر خرید یا پرداخت خراب است','درگاه‌های پرداخت اشتباه یا ناقص است','وضعیت اینماد اشتباه یا ناقص است','UI/UX خرید ضعیف است','اطلاعات تماس یا آدرس ناقص است','دسته‌بندی کسب‌وکار اشتباه است','نیازمند ارزیابی مجدد امتیازها'],'رد از فروش مستقیم':['قبلاً برای قرارداد اقدام شده و احتمال موفقیت پایین است','قبلاً قرارداد فعال دارد','کسب‌وکار غیرفعال است','رکورد تکراری است','خارج از دامنه کسب‌وکارهای هدف است','ریسک حقوقی یا اعتباری دارد','سایر'],'اضافه شدن به جذب انبوه':['ارزش فروش مستقیم پایین است','مناسب جذب انبوه است','سایر']}
const manager = ref({action:'',reason:'',note:'',owner:'',category:''}); const managerReasons = computed(() => formOptions.data?.manager_action_reasons?.[manager.value.action] || fallbackReasonMap[manager.value.action] || [])
const formOptions=createResource({url:'crm.api.session.get_lead_form_options',auto:true});const taxonomyCategories=computed(()=>formOptions.data?.categories||[]);const operationalUsers=computed(()=>(formOptions.data?.users||[]));const selectedTransfer=computed(()=>taxonomyCategories.value.find(x=>x.category===manager.value.category));const selectedManagerOwner=computed(()=>operationalUsers.value.find(x=>x.name===manager.value.owner));const managerNeedsCategory=computed(()=>manager.value.action==='تأیید و اساین'&&selectedManagerOwner.value?.custom_owning_vertical&&selectedManagerOwner.value.custom_owning_vertical!=='Platform'&&selectedManagerOwner.value.custom_owning_vertical!==props.doc.custom_owning_vertical);const managerCategories=computed(()=>taxonomyCategories.value.filter(x=>x.vertical===selectedManagerOwner.value?.custom_owning_vertical))
const assignment=ref({owner:'',category:''});const selectedAssignee=computed(()=>operationalUsers.value.find(x=>x.name===assignment.value.owner));const assignmentNeedsCategory=computed(()=>selectedAssignee.value?.custom_owning_vertical&&selectedAssignee.value.custom_owning_vertical!=='Platform'&&selectedAssignee.value.custom_owning_vertical!==props.doc.custom_owning_vertical);const assignmentCategories=computed(()=>taxonomyCategories.value.filter(x=>x.vertical===selectedAssignee.value?.custom_owning_vertical))
const sales = ref({action:'',result:'',note:'',next_action_at:''})
const historicalNegotiationResults = ['بدون نتیجه','پاسخ نداد','نیازمند پیگیری','علاقه مند','نیازمند تصمیم گیری','رد پیشنهاد','قرارداد با رقیب','شرایط تجاری نامناسب','موفق','قبلاً فعال است']
const failedContactAction = 'تماس ناموفق یا نیازمند پیگیری مجدد'
const historicalLeadActions = ['قبلاً فعال است','قبلاً تأیید شده است','قبلاً کنسل شده است']
const fallbackSalesResultOptions = {
  'ارسال پیشنهاد رد به مدیر':['آدرس سایت اشتباه یا غیرفعال است','وضعیت اینماد اشتباه یا غیرفعال است','تعداد محصولات ناکافی می‌باشد','سبد خرید در سایت یافت نشد'],
  'تماس برقرار شد':['موفق','علاقه‌مند به شرط قرارداد بهتر','به دلیل همکاری با رقبا پیشنهاد همکاری رد شد','با شرایط قرارداد فعلی مایل به همکاری نیستند','امکان فروش اقساطی ندارند'],
  [failedContactAction]:['بی‌پاسخ بار اول','بی‌پاسخ بار دوم','بی‌پاسخ بار سوم','نیازمند پیگیری مجدد'],
  'مذاکره انجام شد': historicalNegotiationResults,
}
const needsResult = computed(() => ['ارسال پیشنهاد رد به مدیر','تماس برقرار شد',failedContactAction,'مذاکره انجام شد'].includes(sales.value.action))
const salesResultOptions = computed(() => formOptions.data?.sales_results_by_action?.[sales.value.action] || fallbackSalesResultOptions[sales.value.action] || [])
const needsNextAction = computed(() => sales.value.action === failedContactAction || sales.value.result === 'نیازمند پیگیری')
watch(() => sales.value.action, () => {
  sales.value.result = historicalLeadActions.includes(sales.value.action) ? sales.value.action : ''
  sales.value.next_action_at = ''
})
const validationReasons=['آدرس سایت اشتباه یا ناقص','سایت باز نمی‌شود یا پاسخ نمی‌دهد','دسترسی سایت به شبکه یا موقعیت جغرافیایی محدود است']
const recheckReasons=[...validationReasons,'وضعیت فروش آنلاین اشتباه است','مسیر خرید پیدا نشد','مسیر خرید یا پرداخت خراب است','درگاه‌های پرداخت اشتباه یا ناقص است','وضعیت اینماد اشتباه یا ناقص است','اطلاعات تماس یا آدرس ناقص است','دسته‌بندی کسب‌وکار اشتباه است','UI/UX خرید ضعیف است','نیازمند ارزیابی مجدد امتیازها']
const recheck=ref({reason:'',note:''})
const websiteStates=['فعال','غیرفعال','نامشخص'], checkoutStates=['فعال و قابل تکمیل','فعال اما ناقص','فقط استعلام یا تماس','غیرفعال','پیدا نشد','نامشخص'], enamadStates=['معتبر','منقضی','تعلیق یا ابطال','یافت نشد','نیازمند بررسی','نامشخص'], purchaseStages=['صفحه محصول','افزودن به سبد','مشاهده سبد','ثبت اطلاعات خریدار','انتخاب ارسال','انتخاب درگاه','ورود به پرداخت','تکمیل سفارش','مسیر خرید پیدا نشد','نامشخص'], networkStates=['قابل دسترسی','فقط از ایران','فقط از خارج ایران','عدم دسترسی','نامشخص']
const gatewayOptions=['زرین‌پال','آیدی‌پی','زیبال','نکست‌پی','پی‌پینگ','دیجی‌پی','ترب‌پی','به‌پرداخت ملت','سداد','پرداخت الکترونیک سامان','ایران‌کیش','پرداخت الکترونیک پاسارگاد','تجارت الکترونیک پارسیان','آسان پرداخت','پرداخت نوین','سپهر','فن‌آوا','تاپ','پرداخت در محل','سایر','نامشخص']
const issueOptions=['مسیر خرید پیدا نشد','افزودن به سبد کار نمی‌کند','سبد خرید خطا دارد','ثبت اطلاعات خریدار خطا دارد','انتخاب ارسال مشکل دارد','درگاه پرداخت باز نمی‌شود','پرداخت ناموفق است','قیمت یا موجودی مشخص نیست','اجبار به ثبت‌نام','سرعت پایین','نمایش موبایل نامناسب','پیام خطای نامفهوم','اعتماد یا اطلاعات تماس ناکافی','مشکل خاصی مشاهده نشد','سایر']
const evidence=ref({website_state:'نامشخص',checkout_status:'نامشخص',enamad_status:'نامشخص',purchase_flow_stage:'نامشخص',network_access_status:'نامشخص',payment_gateways:[],purchase_flow_issues:[],note:''})
const siteAvailable=computed(()=>evidence.value.website_state==='فعال')
const list=v=>String(v||'').split(/\s*[|,،\n]\s*/).map(x=>x.trim()).filter(Boolean); const std=(v,o)=>o.includes(v)?v:'نامشخص'
const verticalNames={Digital:'دیجیتال',Fashion:'مد و پوشاک',FMCG:'کالاهای تندمصرف',Gold:'طلا','H&B':'سلامت و زیبایی',Home:'خانه و آشپزخانه',Services:'خدمات',Platform:'پلتفرم'};const verticalLabel=v=>verticalNames[v]||v||'بدون ورتیکال'
function openManager(){manager.value={action:'',reason:'',note:'',owner:'',category:''};modal.value='manager'} function openSales(){sales.value={action:'',result:'',note:'',next_action_at:''};modal.value='sales'} function openAssign(){assignment.value={owner:props.doc.lead_owner||'',category:''};modal.value='assign'} function openRecheck(){recheck.value={reason:'',note:''};modal.value='recheck'}
function openEvidence(){evidence.value={website_state:std(props.doc.custom_website_state,websiteStates),checkout_status:std(props.doc.custom_checkout_status,checkoutStates),enamad_status:std(props.doc.custom_enamad_status,enamadStates),purchase_flow_stage:std(props.doc.custom_purchase_flow_stage,purchaseStages),network_access_status:std(props.doc.custom_network_access_status,networkStates),payment_gateways:list(props.doc.custom_payment_gateways).filter(x=>gatewayOptions.includes(x)),purchase_flow_issues:list(props.doc.custom_purchase_flow_issues).filter(x=>issueOptions.includes(x)),note:''};modal.value='evidence'}
function toggle(field,value){let v=evidence.value[field];evidence.value[field]=v.includes(value)?v.filter(x=>x!==value):[...v,value];if(field==='purchase_flow_issues'){if(value==='مشکل خاصی مشاهده نشد'&&evidence.value[field].includes(value))evidence.value[field]=[value];else if(value!=='مشکل خاصی مشاهده نشد')evidence.value[field]=evidence.value[field].filter(x=>x!=='مشکل خاصی مشاهده نشد')}}
async function submitManager(){if(!manager.value.action)return toast.error('تصمیم را انتخاب کنید.');if(manager.value.action==='انتقال به ورتیکال درست'){if(!manager.value.category)return toast.error('کتگوری درست را انتخاب کنید.');return submit('crm.api.session.transfer_lead_taxonomy',{lead:props.leadId,category:manager.value.category,note:manager.value.note},'مسیر لید اصلاح شد.')}if(managerReasons.value.length&&!manager.value.reason)return toast.error('دلیل مرتبط را انتخاب کنید.');if(manager.value.action==='تأیید و اساین'&&!manager.value.owner)return toast.error('کارشناس مسئول را انتخاب کنید.');if(managerNeedsCategory.value&&!manager.value.category)return toast.error('برای ورتیکال کارشناس، کتگوری درست را انتخاب کنید.');await submit('crm.api.session.register_manager_decision',{lead:props.leadId,action:manager.value.action,reason:manager.value.reason,note:manager.value.note,owner:manager.value.owner,category:manager.value.category},'تصمیم مدیر ثبت شد.')}
async function submitAssign(){if(!assignment.value.owner)return toast.error('مسئول جدید را انتخاب کنید.');if(assignmentNeedsCategory.value&&!assignment.value.category)return toast.error('برای ورتیکال مقصد، کتگوری درست را انتخاب کنید.');await submit('crm.api.session.assign_within_team',{doctype:'CRM Lead',name:props.leadId,assign_to:[assignment.value.owner],category:assignment.value.category},'مسئول پیگیری تغییر کرد.')}
async function submitSales(){if(!sales.value.action||(needsResult.value&&!sales.value.result))return toast.error('اقدام و نتیجه آن را کامل کنید.');if(needsNextAction.value&&!sales.value.next_action_at)return toast.error('زمان پیگیری بعدی را مشخص کنید.');await submit('crm.api.session.register_sales_action',{lead:props.leadId,...sales.value},'نتیجه پیگیری ثبت شد.')}
async function submitRecheck(){if(!recheck.value.reason)return toast.error('مشکل مشاهده‌شده را انتخاب کنید.');await submit('crm.api.session.request_lead_recheck',{lead:props.leadId,...recheck.value},'فروش متوقف شد؛ مسئول لید حفظ و بررسی فنی آغاز شد.')}
async function submitEvidence(){if(siteAvailable.value&&!evidence.value.purchase_flow_issues.length)return toast.error('حداقل یک وضعیت برای تجربه خرید انتخاب کنید.');submitting.value=true;try{await call('crm.api.session.update_manual_evidence',{lead:props.leadId,...evidence.value});if(isManager.value&&evidence.value.website_state==='غیرفعال'){await call('crm.api.session.request_lead_recheck',{lead:props.leadId,reason:'سایت باز نمی‌شود یا پاسخ نمی‌دهد',note:evidence.value.note})}modal.value='';toast.success(isManager.value&&evidence.value.website_state==='غیرفعال'?'اطلاعات ذخیره و لید برای اعتبارسنجی مجدد ارسال شد.':'اطلاعات بررسی‌شده ذخیره شد.');emit('updated')}catch(e){toast.error(e?.messages?.[0]||'ثبت اطلاعات ناموفق بود.')}finally{submitting.value=false}}
async function submit(method,args,message){submitting.value=true;try{const r=await call(method,args);modal.value='';toast.success(r?.message||message);emit('updated')}catch(e){toast.error(e?.messages?.[0]||'ثبت اطلاعات ناموفق بود.')}finally{submitting.value=false}}
</script>

<style scoped>
.workflow{display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap;margin:.75rem 1.25rem 0;padding:.8rem 1rem;border:1px solid #cfe5fb;border-radius:.85rem;background:linear-gradient(135deg,#f7fbff,#eef7ff);box-shadow:0 4px 14px #0788f50f}.summary>span,.latest span{display:block;color:#667085;font-size:.68rem;font-weight:700;margin-bottom:.25rem}.summary>div{display:flex;align-items:center;gap:.45rem}.summary b,.latest b{color:#10233b;font-size:.8rem}.summary strong{color:#087bd5;font-size:.86rem}.summary i{font-style:normal;color:#98a2b3}.summary .route-line{margin-top:.3rem;font-size:.68rem;color:#475467}.summary .route-line span{background:#fff;border:1px solid #dbeafe;border-radius:1rem;padding:.12rem .45rem}.summary small{display:block;color:#667085;font-size:.7rem;line-height:1.7;margin-top:.25rem}.latest{display:flex;gap:1rem;padding:.45rem .7rem;border-radius:.65rem;background:#fff;border:1px solid #dbeafe}.actions{display:flex;gap:.5rem;flex-shrink:0}.overlay{position:fixed;inset:0;z-index:1000;display:grid;place-items:center;background:#0f1f35a8;padding:1rem}.card{width:min(92vw,32rem);display:grid;gap:.55rem;background:#fff;border-radius:1rem;padding:1.1rem;box-shadow:0 24px 70px #07182b55;max-height:90vh;overflow:auto}.wide{width:min(760px,calc(100vw - 2rem))}.card header{display:flex;justify-content:space-between;align-items:flex-start}.card header b{display:block;color:#10233b}.card header small,.hint{display:block;color:#667085;font-size:.72rem;margin-top:.25rem}.card header button{border:0;background:#f1f5f9;border-radius:50%;width:1.8rem;height:1.8rem;font-size:1.25rem}.card>label,.grid label{font-size:.75rem;font-weight:700;color:#344054}.card em{font-style:normal;font-weight:400;color:#98a2b3}.card select,.card textarea,.card input[type=datetime-local]{width:100%;border:1px solid #d8e0eb;border-radius:.65rem;padding:.62rem .7rem;background:#fff;font-size:.8rem}.card footer{display:flex;gap:.5rem;margin-top:.55rem}.notice{padding:.65rem .75rem;border-radius:.6rem;background:#eef8ff;color:#075985;font-size:.8rem}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.65rem}.grid label{display:flex;flex-direction:column;gap:.35rem}.checks{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.35rem .65rem;padding:.55rem;border:1px solid #e5e7eb;border-radius:.65rem;background:#fafafa}.checks label{display:flex;align-items:center;gap:.4rem;font-size:.75rem}.checks input{accent-color:#0788f5}@media(max-width:900px){.workflow{margin:.6rem .75rem 0;align-items:stretch;flex-direction:column}.actions{flex-wrap:wrap}.grid,.checks{grid-template-columns:1fr}}
</style>

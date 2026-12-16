<template>
  <Dialog v-model:open="show" size="2xl"><template #body>
    <form class="lead-form" dir="rtl" @submit.prevent="createLead">
      <header><div><h3>افزودن لید</h3><p>اطلاعات اولیه را ثبت کنید؛ مرحله و مدیر مربوط خودکار تعیین می‌شوند.</p></div><Button variant="ghost" icon="lucide-x" @click="show=false" /></header>
      <div class="required-grid">
        <label>نام کسب‌وکار <em>الزامی</em><input v-model.trim="form.organization" maxlength="180" autocomplete="organization" placeholder="مثلاً فروشگاه نمونه" /></label>
        <label>وب‌سایت <em>الزامی</em><input v-model.trim="form.website" dir="ltr" placeholder="example.com" autocomplete="url" /></label>
        <label class="span-2">کتگوری محصول یا خدمت <em>الزامی</em><select v-model="form.category"><option value="" disabled>کتگوری درست را انتخاب کنید</option><option v-for="x in categories" :key="x.category" :value="x.category">{{ x.category }} — {{ x.super_category }}</option></select></label>
      </div>
      <div v-if="selectedCategory" class="route"><span><small>گروه اصلی</small><b>{{ selectedCategory.super_category }}</b></span><span><small>ورتیکال</small><b>{{ verticalLabel(selectedCategory.vertical) }}</b></span><span><small>مدیر مقصد</small><b>{{ managerName }}</b></span></div>
      <details><summary>اطلاعات تکمیلی <small>اختیاری، اما برای اولویت‌بندی مفید است</small></summary><div class="optional-grid">
        <label>شماره تماس<input v-model.trim="form.mobile_no" dir="ltr" autocomplete="tel" placeholder="09xxxxxxxxx" /></label><label>ایمیل<input v-model.trim="form.email" dir="ltr" type="email" autocomplete="email" placeholder="name@example.com" /></label>
        <label>استان<input v-model.trim="form.province" maxlength="80" /></label><label>شهر<input v-model.trim="form.city" maxlength="80" /></label>
        <label class="span-2">آدرس<textarea v-model.trim="form.address" maxlength="500" rows="2" /></label><label class="span-2">توضیح ثبت‌کننده<textarea v-model.trim="form.note" rows="2" placeholder="اطلاعاتی که برای بررسی مدیر لازم است" /></label>
      </div></details>
      <ErrorMessage v-if="error" :message="error" />
      <footer><Button label="انصراف" @click="show=false"/><Button variant="solid" label="ثبت و ارسال برای بررسی مدیر" :loading="submitting" type="submit" /></footer>
    </form>
  </template></Dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { call, createResource, toast } from 'frappe-ui'
import { useRouter } from 'vue-router'
const props=defineProps({defaults:{type:Object,default:()=>({})}});const show=defineModel({type:Boolean});const router=useRouter();const submitting=ref(false);const error=ref('')
const form=reactive({organization:'',website:'',category:'',mobile_no:'',email:'',province:'',city:'',address:'',note:''})
const options=createResource({url:'crm.api.session.get_lead_form_options',auto:true});const categories=computed(()=>options.data?.categories||[]);const users=computed(()=>options.data?.users||[])
const selectedCategory=computed(()=>categories.value.find(x=>x.category===form.category));const managerName=computed(()=>{const id=selectedCategory.value?.manager;const u=users.value.find(x=>x.name===id);return u?.full_name||id||'تعیین نشده'})
const verticalNames={Digital:'دیجیتال',Fashion:'مد و پوشاک',FMCG:'کالاهای تندمصرف',Gold:'طلا','H&B':'سلامت و زیبایی',Home:'خانه و آشپزخانه',Services:'خدمات'};const verticalLabel=v=>verticalNames[v]||v||'بدون ورتیکال'
watch(()=>props.defaults,v=>{if(!v)return;form.organization=v.organization||v.first_name||'';form.website=v.website||'';form.mobile_no=v.mobile_no||'';form.email=v.email||''},{immediate:true})
async function createLead(){error.value='';if(!form.organization||!form.website||!form.category){error.value='نام کسب‌وکار، وب‌سایت و کتگوری الزامی هستند.';return}submitting.value=true;try{const data=await call('crm.api.session.create_manual_lead',{...form});toast.success(data?.message||'لید ثبت شد.');show.value=false;router.push({name:'Lead',params:{leadId:data.name}})}catch(e){error.value=e?.messages?.[0]||e?.message||'ثبت لید ناموفق بود.'}finally{submitting.value=false}}
</script>

<style scoped>
.lead-form{padding:1.25rem;display:grid;gap:1rem;background:#fff}.lead-form header{display:flex;justify-content:space-between;align-items:flex-start}.lead-form h3{font-size:1.1rem;font-weight:800;color:#10233b}.lead-form p{font-size:.76rem;color:#667085;margin-top:.25rem}.required-grid,.optional-grid{display:grid;grid-template-columns:1fr 1fr;gap:.75rem}.lead-form label{display:flex;flex-direction:column;gap:.35rem;font-size:.76rem;font-weight:700;color:#344054}.lead-form em{font-style:normal;color:#0788f5;font-size:.67rem}.lead-form input,.lead-form select,.lead-form textarea{width:100%;border:1px solid #d8e0eb;border-radius:.65rem;padding:.68rem .75rem;background:#fff;font:inherit;font-weight:400}.lead-form input:focus,.lead-form select:focus,.lead-form textarea:focus{outline:2px solid #0788f522;border-color:#0788f5}.span-2{grid-column:1/-1}.route{display:grid;grid-template-columns:repeat(3,1fr);gap:.5rem;padding:.75rem;border:1px solid #bae0ff;border-radius:.75rem;background:#f4faff}.route span{display:flex;flex-direction:column;gap:.2rem}.route small{font-size:.66rem;color:#667085}.route b{font-size:.78rem;color:#075985}details{border:1px solid #e5e7eb;border-radius:.75rem;padding:.75rem}summary{cursor:pointer;font-size:.8rem;font-weight:800;color:#344054}summary small{font-weight:400;color:#98a2b3;margin-right:.35rem}.optional-grid{margin-top:.85rem}.lead-form footer{display:flex;gap:.5rem;justify-content:flex-start;border-top:1px solid #eef2f6;padding-top:1rem}@media(max-width:640px){.required-grid,.optional-grid,.route{grid-template-columns:1fr}.span-2{grid-column:auto}}
</style>

import { useEffect, useState, useCallback } from "react";
import { Link } from "react-router-dom";
import { Wallet, TrendingUp, Users, AlertCircle, RefreshCw, ExternalLink } from "lucide-react";
import { Button, Input, Textarea } from "@/components/ui/primitives";
import { PageHeader } from "@/components/ShellBits";
import { finance, adminPlans, savePlan, reconcile, adminCancel, adminRelease, account, operations, exportUrl, money, dateLabel, cycleLabel, statusLabel, type Finance, type Plan } from "@/services/billing";
const panel = "rounded-2xl border border-stone-200 bg-white p-5 text-stone-900";
const empty: Omit<Plan,"id"> = {name:"",description:"",price:"",cycle:"MONTHLY",enabled:false};

export function AdminFinancePage(){
 const [data,setData]=useState<Finance>(); const [plans,setPlans]=useState<Plan[]>([]);
 const [q,setQ]=useState(""); const [filter,setFilter]=useState(""); const [page,setPage]=useState(1);
 const [form,setForm]=useState<Omit<Plan,"id">>(empty); const [edit,setEdit]=useState<number>(); const [editing,setEditing]=useState(false);
 const [error,setError]=useState(""); const [notice,setNotice]=useState(""); const [busy,setBusy]=useState(false);
 const [ops,setOps]=useState<{database:boolean;cache:boolean;maintenance_heartbeat:string|null;http_5xx_24h:number|null;last_error:string|null}>();
 const [bank,setBank]=useState<{agency:string;account_last4:string}>();
 const load=useCallback(async(query:string,p:number,state:string)=>{const [f,ps,o]=await Promise.all([finance(query,p,state),adminPlans(),operations()]);setData(f);setPlans(ps);setOps(o);},[]);
 useEffect(()=>{load("",1,"").catch(e=>setError(e.message));},[load]);
 const reload=async(p=page)=>{setPage(p);await load(q,p,filter);};
 const perform=async(fn:()=>Promise<unknown>,message:string)=>{setBusy(true);setError("");setNotice("");try{await fn();setNotice(message);await reload();}catch(e){setError(e instanceof Error?e.message:"Falha na operação.");}finally{setBusy(false);}};
 const m=data?.metrics;
 const tiles=m?[{label:"Cobranças integralmente confirmadas no mês (bruto)",value:money(m.confirmed_month),icon:Wallet},{label:"Assinaturas com período pago",value:m.active,icon:TrendingUp},{label:"Cobranças vencidas (bruto)",value:money(m.overdue_amount),icon:AlertCircle},{label:"Alunos ativos no sistema",value:m.students,icon:Users},{label:"Professores ativos",value:m.teachers,icon:Users},{label:"Aguardando conciliação",value:m.review,icon:AlertCircle}]:[];
 return <div className="space-y-5">
  <PageHeader title="Financeiro e assinaturas" subtitle="Receita, cobranças, alunos, planos e integração com Asaas."/>
  {error&&<p role="alert" className="rounded-xl bg-rose-50 p-4 text-rose-800">{error}</p>}{notice&&<p role="status" className="rounded-xl bg-emerald-50 p-4 text-emerald-800">{notice}</p>}
  <div className="flex flex-wrap gap-2"><Button asChild variant="secondary"><Link to="/admin/utilizadores">Gerenciar alunos e professores</Link></Button><Button asChild variant="secondary"><Link to="/admin/atribuicoes">Atribuições de professores</Link></Button><Button variant="ghost" disabled={busy} onClick={()=>void perform(async()=>{},"Relatório atualizado.")}><RefreshCw size={16}/> Atualizar</Button></div>
  {data&&<>
   <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{tiles.map(t=><div key={t.label} className={panel}><t.icon size={20} className="text-teal-700"/><p className="mt-2 text-sm text-stone-500">{t.label}</p><p className="mt-1 text-2xl font-bold">{t.value}</p></div>)}</div>
   <section className={panel+" space-y-3"}>
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-xl font-semibold">Conta recebedora</h2><span className="rounded-full bg-stone-100 px-3 py-1 text-xs">{data.integration.configured?"Credenciais configuradas":"Não configurado"} · {data.integration.environment}</span></div>
    <p className="text-sm text-stone-600">O responsável financeiro cadastra e valida a conta bancária no Asaas. Todos os pagamentos são recebidos pela conta Asaas conectada. Não armazenamos agência, conta completa, cartão ou chave de API no navegador.</p>
    <p className="text-sm">Último webhook processado: <b>{data.integration.last_webhook?new Date(data.integration.last_webhook).toLocaleString("pt-BR"):"Nenhum"}</b> · Acesso pago obrigatório: <b>{data.integration.required?"Sim":"Não"}</b></p>
    {bank&&<p className="rounded-xl bg-emerald-50 p-3 text-sm">Conta Asaas autenticada · Agência {bank.agency||"—"} · Final {bank.account_last4||"—"}</p>}
    <div className="flex flex-wrap gap-2"><Button asChild><a href={data.integration.environment==="production"?"https://www.asaas.com/":"https://sandbox.asaas.com/"} target="_blank" rel="noopener noreferrer">Abrir Asaas e configurar recebimento <ExternalLink size={15}/></a></Button><Button variant="secondary" disabled={busy||!data.integration.configured} onClick={()=>void perform(async()=>setBank(await account()),"Conexão Asaas verificada.")}>Verificar conta</Button></div>
   </section>
   {ops&&<section className={panel+" space-y-2"}><h2 className="text-xl font-semibold">Disponibilidade</h2><p className="text-sm">Banco: <b>{ops.database?"Operacional":"Indisponível"}</b> · Cache: <b>{ops.cache?"Operacional":"Indisponível"}</b></p><p className="text-sm text-stone-600">Erros HTTP 5xx nas últimas 24 faixas horárias: <b>{ops.http_5xx_24h??"—"}</b> · Último: {ops.last_error?new Date(ops.last_error).toLocaleString("pt-BR"):"—"}</p><p className="text-sm text-stone-600">Última execução de notificações: {ops.maintenance_heartbeat?new Date(ops.maintenance_heartbeat).toLocaleString("pt-BR"):"Ainda não registrada"}</p></section>}
   <section className={panel+" space-y-4"}>
    <div className="flex flex-wrap justify-between gap-2"><h2 className="text-xl font-semibold">Planos mensais e anuais</h2><Button onClick={()=>{setForm(empty);setEdit(undefined);setEditing(true);}}>Novo plano</Button></div>
    {plans.length===0&&<p className="text-sm text-stone-500">Cadastre preços reais antes de publicar os planos.</p>}
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{plans.map(p=><div key={p.id} className="rounded-xl border p-4"><span className="text-xs text-stone-500">{cycleLabel(p.cycle)} · {p.enabled?"Publicado":"Rascunho"}</span><h3 className="font-semibold">{p.name}</h3><p className="text-xl font-semibold">{money(p.price)}</p><p className="text-sm text-stone-600">{p.description}</p><Button className="mt-3" variant="secondary" size="sm" onClick={()=>{setForm({name:p.name,description:p.description,price:p.price,cycle:p.cycle,enabled:p.enabled});setEdit(p.id);setEditing(true);}}>Editar</Button></div>)}</div>
    {editing&&<form className="grid gap-3 rounded-xl border bg-stone-50 p-4 sm:grid-cols-2" onSubmit={e=>{e.preventDefault();void perform(async()=>{await savePlan(form,edit);setEditing(false);},"Plano salvo.");}}>
    <label className="text-sm">Nome<Input value={form.name} required maxLength={100} onChange={e=>setForm({...form,name:e.target.value})}/></label>
    <label className="text-sm">Preço (R$)<Input type="number" min="5" step="0.01" required value={form.price} onChange={e=>setForm({...form,price:e.target.value})}/></label>
    <label className="text-sm">Periodicidade<select className="mt-1 block w-full rounded-xl border bg-white p-2" value={form.cycle} onChange={e=>setForm({...form,cycle:e.target.value as Plan["cycle"]})}><option value="MONTHLY">Mensal</option><option value="YEARLY">Anual</option></select></label>
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.enabled} onChange={e=>setForm({...form,enabled:e.target.checked})}/> Disponível para contratação</label>
    <label className="text-sm sm:col-span-2">Descrição<Textarea maxLength={500} value={form.description} onChange={e=>setForm({...form,description:e.target.value})}/></label>
    <p className="text-xs text-stone-500 sm:col-span-2">Alterações valem para novas contratações. Assinaturas existentes preservam preço e ciclo contratados.</p>
    <div className="flex gap-2"><Button disabled={busy} type="submit">Salvar</Button><Button type="button" variant="ghost" onClick={()=>setEditing(false)}>Cancelar</Button></div>
    </form>}
   </section>
   <section className={panel+" space-y-4"}>
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-xl font-semibold">Relatório de assinaturas</h2><Button asChild variant="secondary"><a href={exportUrl} download>Exportar CSV completo</a></Button></div>
    <p className="text-sm text-stone-500">Em atraso: {data.metrics.overdue} · Aguardando pagamento: {data.metrics.pending}</p>
    <form className="flex flex-wrap gap-2" onSubmit={e=>{e.preventDefault();void reload(1).catch(e=>setError(e.message));}}>
    <Input className="max-w-md" placeholder="Buscar aluno ou e-mail" value={q} onChange={e=>setQ(e.target.value)}/><select className="rounded-xl border p-2" value={filter} onChange={e=>setFilter(e.target.value)}><option value="">Todos os estados</option>{["active","pending","overdue","review","creating","canceled","failed"].map(s=><option key={s} value={s}>{statusLabel(s)}</option>)}</select><Button type="submit">Filtrar</Button>
    </form>
    <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="border-b text-stone-500"><tr>{["Aluno","Plano","Valor","Situação","Pago até","Ações"].map(h=><th className="p-3" key={h}>{h}</th>)}</tr></thead><tbody>{data.results.map(s=><tr className="border-b" key={s.id}><td className="p-3"><b>{s.student}</b><span className="block text-xs text-stone-500">{s.email}</span></td><td className="p-3">{s.plan}<span className="block text-xs">{cycleLabel(s.cycle)} · {s.method}</span></td><td className="p-3 whitespace-nowrap">{money(s.price)}</td><td className="p-3">{statusLabel(s.status)}{s.payments.some(p=>p.status==="OVERDUE")&&<span className="block text-xs text-rose-700">Cobrança vencida</span>}</td><td className="p-3 whitespace-nowrap">{dateLabel(s.paid_until)}</td><td className="p-3">{s.can_refresh&&<Button size="sm" variant="secondary" disabled={busy} onClick={()=>void perform(()=>reconcile(s.id),"Assinatura conciliada.")}>Conciliar</Button>}{s.can_cancel&&<Button className="ml-1" size="sm" variant="danger" disabled={busy} onClick={()=>{if(window.confirm("Cancelar a renovação desta assinatura? O período já pago será preservado."))void perform(()=>adminCancel(s.id),"Renovação cancelada.");}}>Cancelar</Button>}{s.can_release&&<Button className="ml-1" size="sm" variant="secondary" disabled={busy} onClick={()=>{if(window.confirm("Verificou manualmente no Asaas que a tentativa não gerou assinatura nem cobrança? A API também pesquisará a referência antes de liberar."))void perform(()=>adminRelease(s.id),"Tentativa liberada para nova contratação.");}}>Liberar tentativa</Button>}</td></tr>)}</tbody></table></div>
    {!data.results.length&&<p className="text-sm text-stone-500">Nenhuma assinatura encontrada.</p>}
    <div className="flex items-center justify-between gap-2 text-sm"><Button size="sm" variant="secondary" disabled={page<=1} onClick={()=>void reload(page-1).catch(e=>setError(e.message))}>Anterior</Button><span>Página {page} · {data.total} registros</span><Button size="sm" variant="secondary" disabled={page*25>=data.total} onClick={()=>void reload(page+1).catch(e=>setError(e.message))}>Próxima</Button></div>
   </section>
  </>}{!data&&!error&&<p>Carregando financeiro…</p>}
 </div>
}

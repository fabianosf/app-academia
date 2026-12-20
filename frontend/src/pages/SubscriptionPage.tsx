import { useEffect, useState, useCallback } from "react";
import { CreditCard, CalendarDays, ShieldCheck, RefreshCw, ExternalLink } from "lucide-react";
import { Button, Input } from "@/components/ui/primitives";
import { PageHeader } from "@/components/ShellBits";
import { plans, myBilling, subscribe, subscriptionAction, money, cycleLabel, dateLabel, statusLabel, type Plans, type MyBilling } from "@/services/billing";

const panel = "rounded-2xl border border-stone-200 bg-white p-5 text-stone-900";

export function SubscriptionPage() {
  const [catalog, setCatalog] = useState<Plans>();
  const [billing, setBilling] = useState<MyBilling>();
  const [selected, setSelected] = useState<number>();
  const [method, setMethod] = useState("PIX");
  const [cpf, setCpf] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    const [p, b] = await Promise.all([plans(), myBilling()]);
    setCatalog(p); setBilling(b);
  }, []);
  useEffect(() => { load().catch(e => setError(e.message)); }, [load]);
  const open = billing?.subscriptions.find(s => !["failed", "canceled"].includes(s.status));
  const paid = billing?.subscriptions.find(s => s.paid_until && s.paid_until > new Date().toLocaleDateString("sv-SE", {timeZone: "America/Sao_Paulo"}));
  const plan = catalog?.plans.find(p => p.id === selected);
  const action = async (id: number, kind: "refresh" | "cancel") => {
    if (kind === "cancel" && !window.confirm("Encerrar a renovação? As cobranças pendentes serão canceladas, mas o período já pago continuará disponível.")) return;
    setBusy(true); setError("");
    try { await subscriptionAction(id, kind); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : "Não foi possível atualizar."); }
    finally { setBusy(false); }
  };
  const submit = async () => {
    if (!plan || !consent) return;
    setBusy(true); setError("");
    try { await subscribe(plan.id, method, cpf); setCpf(""); setSelected(undefined); setConsent(false); }
    catch (e) { setError(e instanceof Error ? e.message : "Não foi possível contratar."); }
    finally { setCpf(""); setBusy(false); await load().catch(() => {}); }
  };
  return <div className="space-y-5">
    <PageHeader title="Minha assinatura" subtitle="Escolha um plano, acompanhe vencimentos e pague com segurança." />
    {error && <div role="alert" className="rounded-xl bg-rose-50 p-4 text-rose-800">{error} <button className="underline" onClick={() => load().catch(e => setError(e.message))}>Atualizar</button></div>}
    {!billing || !catalog ? <p>Carregando assinatura…</p> : <>
      {billing.required && !billing.access && <div className="rounded-xl bg-amber-50 p-4 text-amber-900">A assinatura paga é necessária para acessar os treinos, aulas e recursos premium.</div>}
      {billing.required && billing.access && <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-emerald-50 p-4 text-emerald-900">Acesso ativo. <Button size="sm" onClick={() => window.location.assign("/dashboard")}>Acessar aplicativo</Button></div>}
      {catalog.environment==="sandbox" && catalog.configured && <div className="rounded-xl bg-amber-50 p-4 text-sm text-amber-900">Ambiente de homologação Asaas. Não utilize pagamentos reais.</div>}
      {!catalog.configured && <div className={panel}>O pagamento ainda não está habilitado. Aguarde a configuração pelo responsável financeiro.</div>}
      {!open && !paid && <section className="space-y-4">
        <h2 className="font-display text-xl font-semibold">Planos disponíveis</h2>
        {catalog.plans.length === 0 && <div className={panel}>Nenhum plano disponível no momento.</div>}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{catalog.plans.map(p => <button key={p.id} type="button" onClick={() => {setSelected(p.id); setConsent(false);}} aria-pressed={selected===p.id} className={`${panel} text-left transition hover:shadow-md ${selected===p.id ? "ring-2 ring-teal-600" : ""}`}>
          <CalendarDays className="mb-3 text-teal-700" size={22}/><span className="text-sm text-stone-500">{cycleLabel(p.cycle)}</span><h3 className="text-xl font-semibold">{p.name}</h3>
          <p className="my-3 text-3xl font-bold">{money(p.price)} <span className="text-sm font-normal text-stone-500">/ {p.cycle === "YEARLY" ? "ano" : "mês"}</span></p><p className="text-sm text-stone-600">{p.description}</p>
        </button>)}</div>
        {plan && <form className={panel + " space-y-4"} onSubmit={e => {e.preventDefault(); void submit();}}>
          <h3 className="text-lg font-semibold">Contratar {plan.name}</h3>
          <div className="grid gap-3 sm:grid-cols-2">{[{value:"PIX",label:"Pix",hint:"Pague cada cobrança no vencimento"},{value:"CREDIT_CARD",label:"Cartão de crédito",hint:"Renovação automática após cadastrar o cartão no Asaas"}].map(m => <label key={m.value} className="flex cursor-pointer gap-3 rounded-xl border p-3"><input type="radio" name="method" value={m.value} checked={method===m.value} onChange={() => setMethod(m.value)}/><span><b>{m.label}</b><span className="block text-xs text-stone-500">{m.hint}</span></span></label>)}</div>
          {!billing.customer_registered && <label className="block text-sm font-medium">CPF ou CNPJ do pagador<Input required value={cpf} onChange={e => setCpf(e.target.value)} inputMode="numeric" autoComplete="off" maxLength={18} placeholder="Somente números"/><span className="text-xs text-stone-500">Enviado ao Asaas para cadastro do pagador; não armazenamos o documento neste módulo.</span></label>}
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)} required className="mt-1"/><span>Autorizo a contratação recorrente de {money(plan.price)} por {plan.cycle==="YEARLY"?"ano":"mês"}. Posso cancelar as próximas renovações nesta área.</span></label>
          <Button type="submit" disabled={busy || !consent || !catalog.configured}> <CreditCard size={16}/> {busy ? "Preparando cobrança…" : "Gerar primeira cobrança"}</Button>
          <p className="flex items-center gap-2 text-xs text-stone-500"><ShieldCheck size={16}/> Os dados do cartão são informados somente no Asaas.</p>
        </form>}
      </section>}
      {billing.subscriptions.map(s => <section key={s.id} className={panel + " space-y-4"}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><span className="text-sm text-stone-500">{cycleLabel(s.cycle)} · {s.method==="PIX"?"Pix":"Cartão"}</span><h2 className="text-xl font-semibold">{s.plan}</h2><p>{money(s.price)} · Acesso pago até {dateLabel(s.paid_until)}</p></div><span className="rounded-full bg-stone-100 px-3 py-1 text-sm font-medium">{statusLabel(s.status)}</span>
        </div>
        {s.status==="review" && <p className="text-sm text-amber-800">A contratação está em conciliação. Não faça outra contratação. Atualize ou contate o suporte.</p>}
        {s.payments.length ? <div className="divide-y rounded-xl border">{s.payments.map(p => <div key={p.id} className="flex flex-wrap items-center justify-between gap-3 p-3">
          <div><p className="font-semibold">{money(p.amount)} <span className="text-xs font-normal text-stone-600">· {statusLabel(p.status)}</span></p><p className="text-sm text-stone-500">Vencimento: {dateLabel(p.due_date)}</p></div>
          {p.invoice_url && <Button asChild size="sm"><a href={p.invoice_url} target="_blank" rel="noopener noreferrer">Pagar no Asaas <ExternalLink size={14}/></a></Button>}
        </div>)}</div> : <p className="text-sm text-stone-500">Nenhuma cobrança sincronizada. Atualize após alguns instantes.</p>}
        <div className="flex flex-wrap gap-2">
          {s.can_refresh && <Button variant="secondary" disabled={busy} onClick={() => void action(s.id,"refresh")}><RefreshCw size={15}/> Atualizar cobranças</Button>}
          {s.can_cancel && <Button variant="danger" disabled={busy} onClick={() => void action(s.id,"cancel")}>Cancelar renovação</Button>}
        </div>
      </section>)}
    </>}
  </div>;
}

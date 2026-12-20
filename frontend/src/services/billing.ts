import { apiFetch } from "./http";
export type Plan = {id: number; name: string; description: string; cycle: "MONTHLY" | "YEARLY"; price: string; enabled: boolean};
export type Payment = {id: number; amount: string; due_date: string; status: string; invoice_url: string; confirmed_at: string | null};
export type Subscription = {id: number; plan: string; price: string; cycle: Plan["cycle"]; method: string; status: string; paid_until: string | null; created_at: string; can_cancel: boolean; can_refresh: boolean; can_release: boolean; payments: Payment[]; student?: string; email?: string};
export type MyBilling = {subscriptions: Subscription[]; access: boolean; required: boolean; customer_registered: boolean};
export type Plans = {plans: Plan[]; configured: boolean; required: boolean; environment: string};
export type Finance = {metrics: {students: number; teachers: number; active: number; overdue: number; pending: number; review: number; confirmed_month: string; overdue_amount: string}; results: Subscription[]; total: number; page: number; integration: {configured: boolean; environment: string; required: boolean; last_webhook: string | null}};
export const money = (value: string | number) => new Intl.NumberFormat("pt-BR", {style: "currency", currency: "BRL"}).format(Number(value));
export const dateLabel = (value: string | null) => value ? new Date(value.length === 10 ? value + "T12:00:00" : value).toLocaleDateString("pt-BR") : "—";
export const cycleLabel = (c: string) => c === "YEARLY" ? "Anual" : "Mensal";
export const statusLabel = (s: string) => ({creating: "Provisionando", review: "Em conciliação", pending: "Aguardando pagamento", active: "Ativa", overdue: "Em atraso", canceled: "Cancelada", failed: "Não criada", PENDING: "Aguardando pagamento", OVERDUE: "Vencida", CONFIRMED: "Confirmada", RECEIVED: "Recebida", RECEIVED_IN_CASH: "Recebida", REFUNDED: "Estornada", PARTIALLY_REFUNDED: "Estorno parcial", DELETED: "Cancelada", AWAITING_RISK_ANALYSIS: "Em análise", CHARGEBACK_REQUESTED: "Contestada"}[s] ?? s);
export const plans = () => apiFetch<Plans>("/billing/plans/");
export const myBilling = () => apiFetch<MyBilling>("/billing/me/");
export const subscribe = (id: number, method: string, cpf: string) => apiFetch<Subscription>("/billing/subscribe/", {method: "POST", body: JSON.stringify({plan_id: id, method, cpf})});
export const subscriptionAction = (id: number, action: "refresh" | "cancel") => apiFetch<Subscription>(`/billing/subscriptions/${id}/${action}/`, {method: "POST"});
export const adminPlans = () => apiFetch<Plan[]>("/billing/admin/plans/");
export const savePlan = (value: Omit<Plan, "id">, id?: number) => apiFetch<Plan>(`/billing/admin/plans/${id ? id + "/" : ""}`, {method: id ? "PATCH" : "POST", body: JSON.stringify(value)});
export const finance = (query = "", page = 1, status = "") => apiFetch<Finance>("/billing/admin/finance/?" + new URLSearchParams({q: query, page: String(page), status}));
export const reconcile = (id: number) => apiFetch<Subscription>(`/billing/admin/subscriptions/${id}/reconcile/`, {method: "POST"});
export const account = () => apiFetch<{connected: boolean; agency: string; account_last4: string}>("/billing/admin/account/");

export const operations = () => apiFetch<{database: boolean; cache: boolean; maintenance_heartbeat: string | null; http_5xx_24h: number | null; last_error: string | null}>("/billing/admin/operations/");
export const exportUrl = (import.meta.env.VITE_API_URL ?? "/api") + "/billing/admin/export/";

export const adminCancel = (id: number) => apiFetch<Subscription>(`/billing/admin/subscriptions/${id}/cancel/`, {method: "POST"});

export const adminRelease = (id: number) => apiFetch<Subscription>(`/billing/admin/subscriptions/${id}/release/`, {method:"POST",body:JSON.stringify({confirm:true})});

import { useCallback, useEffect, useState } from "react";
import { Button, Input, Textarea } from "@/components/ui/primitives";
import { PageHeader } from "@/components/ShellBits";
import { useApp } from "@/hooks/AppContext";
import {
  createExerciseApi,
  createLiveClassApi,
  createWorkoutApi,
  fetchDemos,
  patchSiteSettings,
  publishContentApi,
  reviewDemoApi,
  type ExerciseDemoDto,
} from "@/services/api";
import { ApiError } from "@/services/http";

export function AdminPage() {
  const {
    brand,
    setBrand,
    ninaNote,
    setNinaNote,
    toast,
    workouts,
    exercises,
    liveClasses, instructors,
    refreshTraining,
    user,
  } = useApp();
  const [open, setOpen] = useState<"treino" | "exercicio" | "aula" | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [location, setLocation] = useState("Casa");
  const [level, setLevel] = useState("Iniciante");
  const [duration, setDuration] = useState(30);
  const [equipment, setEquipment] = useState("");
  const [streamUrl, setStreamUrl] = useState("");
  const [instructorId, setInstructorId] = useState("");
  const [classDate, setClassDate] = useState("");
  const [classTime, setClassTime] = useState("19:00");
  const [spots, setSpots] = useState(40);
  const [sets, setSets] = useState(3);
  const [reps, setReps] = useState("");
  const [rest, setRest] = useState(45);
  const [focus, setFocus] = useState("Geral");
  const publish = async (type: string, id: string, action: "publish" | "unpublish" | "archive") => {
    try { await publishContentApi(type, id, action); await refreshTraining(); toast("Conteúdo atualizado."); }
    catch (err) { toast(err instanceof Error ? err.message : "Não foi possível atualizar conteúdo."); }
  };
  const [reviewQueue, setReviewQueue] = useState<ExerciseDemoDto[]>([]);
  const [reviewLoading, setReviewLoading] = useState(false);

  const isAdmin = user.role === "admin" || !!user.isPlatformAdmin;

  const loadReviewQueue = useCallback(async () => {
    if (!isAdmin) {
      setReviewQueue([]);
      return;
    }
    setReviewLoading(true);
    try {
      const rows = await fetchDemos("review");
      setReviewQueue(rows);
    } catch {
      setReviewQueue([]);
    } finally {
      setReviewLoading(false);
    }
  }, [isAdmin]);

  useEffect(() => {
    void refreshTraining();
  }, [refreshTraining]);

  useEffect(() => {
    void loadReviewQueue();
  }, [loadReviewQueue]);

  const save = async () => {
    if (!title.trim() || !open) return;
    setSaving(true);
    try {
      if (open === "treino") {
        await createWorkoutApi({ name: title.trim(), description: description.trim(), place: location, level, durationMin: duration, focus, equipment: equipment.split(",").map(v=>v.trim()).filter(Boolean), exerciseIds: selected });
      } else if (open === "exercicio") {
        await createExerciseApi({
          name: title.trim(),
          tip: description.trim(), sets, reps, restSeconds: rest, place: location, focus,
        });
      } else {
        await createLiveClassApi({
          title: title.trim(),
          category: description.trim() || "Geral", streamUrl, instructorId, date: classDate, time: classTime, spots,
        });
      }
      await refreshTraining();
      setTitle("");
      setDescription("");
      setSelected([]); setEquipment(""); setStreamUrl(""); setReps("");
      setOpen(null);
      toast("Registro salvo na API.");
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        toast("Sem permissão de staff/admin para criar conteúdo.");
      } else {
        toast("Não foi possível salvar. Verifique a API e permissões.");
      }
    } finally {
      setSaving(false);
    }
  };

  const saveBrand = async () => {
    try {
      const s = await patchSiteSettings({ brandName: brand, ninaAvatarNote: ninaNote });
      setBrand(s.brandName);
      setNinaNote(s.ninaAvatarNote);
      toast("Marca atualizada.");
    } catch {
      toast("Sem permissão de admin ou API indisponível.");
    }
  };

  const review = async (demoId: string, action: "approve" | "reject") => {
    try {
      await reviewDemoApi(demoId, action);
      toast(action === "approve" ? "Demo aprovada." : "Demo rejeitada.");
      await loadReviewQueue();
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        toast("Apenas staff pode aprovar demos.");
      } else {
        toast("Falha ao rever a demo.");
      }
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Administração"
        subtitle="Conteúdo, marca e revisão de demonstrações (requer role=admin)."
      />
      <p className="rounded-xl border border-stone-200 bg-stone-50 px-3 py-2 text-xs text-stone-600">
        Sessão: {user.name}
        {user.role === "admin" || user.isPlatformAdmin
          ? " · administrador"
          : " · sem papel admin"}{" "}
        · gestão global e publicação exigem <strong>role=admin</strong>.
      </p>

      <section className="rounded-2xl border border-stone-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-display font-semibold">Demos em revisão</h2>
          <Button type="button" variant="ghost" onClick={() => void loadReviewQueue()}>
            Atualizar
          </Button>
        </div>
        {!isAdmin && (
          <p className="mt-2 text-sm text-stone-500">
            A tua conta não é administradora — a fila de aprovação não está disponível.
          </p>
        )}
        {isAdmin && reviewLoading && (
          <p className="mt-2 text-sm text-stone-500">A carregar fila…</p>
        )}
        {isAdmin && !reviewLoading && reviewQueue.length === 0 && (
          <p className="mt-2 text-sm text-stone-500">
            Nenhuma demo em revisão. Quando a geração de vídeo estiver configurada, os vídeos
            novos aparecem aqui até aprovares.
          </p>
        )}
        {isAdmin && (
          <ul className="mt-3 space-y-3">
            {reviewQueue.map((demo) => (
              <li
                key={demo.id}
                className="rounded-xl border border-stone-100 bg-stone-50 p-3 text-sm"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="font-medium">
                      {demo.exercise_name}
                      {demo.variation ? ` · ${demo.variation}` : ""}
                    </p>
                    <p className="text-xs text-stone-500">
                      {demo.duration_sec}s ·{" "}
                      {(demo as { persona?: string }).persona || "—"} ·{" "}
                      {demo.ai_generated ? "IA" : "manual"} · {demo.id}
                    </p>
                    {demo.structured_script?.length > 0 && (
                      <ol className="mt-2 list-decimal pl-4 text-xs text-stone-600">
                        {demo.structured_script.slice(0, 5).map((s, i) => (
                          <li key={`${demo.id}-${i}`}>{s}</li>
                        ))}
                      </ol>
                    )}
                  </div>
                  <div className="flex gap-2">
                    <Button type="button" onClick={() => void review(demo.id, "approve")}>
                      Aprovar
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => void review(demo.id, "reject")}
                    >
                      Rejeitar
                    </Button>
                  </div>
                </div>
                {demo.media_url ? (
                  <video
                    className="mt-3 max-h-48 w-full max-w-md rounded-lg bg-black"
                    controls
                    src={demo.media_url}
                  />
                ) : (
                  <p className="mt-2 text-xs text-amber-800">
                    Sem URL de vídeo ainda — podes rejeitar ou esperar o job concluir.
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="grid gap-3 md:grid-cols-4">
        <SummaryCard label="Treinos" value={String(workouts.length)} tone="amber" />
        <SummaryCard label="Exercícios" value={String(exercises.length)} tone="slate" />
        <SummaryCard label="Aulas live" value={String(liveClasses.length)} tone="green" />
        <SummaryCard label="Brand" value={brand} tone="rose" />
      </section>

      <section className="grid gap-3 rounded-2xl border border-stone-200 bg-white p-4 md:grid-cols-2">
        <label className="text-sm">
          Nome da marca
          <Input className="mt-1" value={brand} onChange={(e) => setBrand(e.target.value)} />
        </label>
        <label className="text-sm md:col-span-2">
          Avatar da Aster
          <Input className="mt-1" value={ninaNote} onChange={(e) => setNinaNote(e.target.value)} />
        </label>
        <div className="md:col-span-2">
          <Button onClick={saveBrand}>Salvar marca na API</Button>
        </div>
      </section>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => setOpen("treino")}>Criar treino</Button>
        <Button variant="secondary" onClick={() => setOpen("exercicio")}>
          Criar exercício
        </Button>
        <Button variant="secondary" onClick={() => setOpen("aula")}>
          Criar aula
        </Button>
      </div>
      {open && (
        <div className="rounded-2xl border border-stone-200 bg-white p-4">
          <p className="font-medium">Novo {open}</p>
          <Input
            className="mt-2"
            placeholder="Nome"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <Textarea
            className="mt-2"
            rows={3}
            placeholder={open === "aula" ? "Categoria (opcional)" : "Descrição breve"}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          {open !== "aula" && <div className="mt-3 grid gap-2 sm:grid-cols-2">
            <label className="text-sm">Local<select className="block w-full rounded-lg border p-2" value={location} onChange={e=>setLocation(e.target.value)}><option>Casa</option><option>Academia</option></select></label>
            <label className="text-sm">Foco<Input value={focus} onChange={e=>setFocus(e.target.value)} /></label>
            {open === "treino" ? <>
              <label className="text-sm">Nível<select className="block w-full rounded-lg border p-2" value={level} onChange={e=>setLevel(e.target.value)}><option>Iniciante</option><option>Intermediário</option><option>Avançado</option></select></label>
              <label className="text-sm">Duração (min)<Input type="number" min={5} max={180} value={duration} onChange={e=>setDuration(Number(e.target.value))}/></label>
              <label className="text-sm sm:col-span-2">Equipamentos separados por vírgula<Input value={equipment} onChange={e=>setEquipment(e.target.value)} /></label>
              <fieldset className="sm:col-span-2 max-h-48 overflow-y-auto border rounded-xl p-2"><legend className="text-sm">Exercícios (ordem de seleção)</legend>{exercises.map(e=><label key={e.id} className="flex gap-2 text-sm p-1"><input type="checkbox" checked={selected.includes(e.id)} onChange={x=>setSelected(old=>x.target.checked?[...old,e.id]:old.filter(id=>id!==e.id))} />{e.name}</label>)}</fieldset>
            </> : <>
              <label className="text-sm">Séries<Input type="number" min={1} value={sets} onChange={e=>setSets(Number(e.target.value))}/></label>
              <label className="text-sm">Repetições<Input value={reps} onChange={e=>setReps(e.target.value)} /></label>
              <label className="text-sm">Descanso (seg)<Input type="number" min={0} value={rest} onChange={e=>setRest(Number(e.target.value))}/></label>
            </>}
          </div>}
          {open === "aula" && <div className="grid gap-2 mt-3 sm:grid-cols-2">
            <label className="text-sm">Instrutor<select value={instructorId} onChange={e=>setInstructorId(e.target.value)} className="block w-full rounded-lg border p-2"><option value="">Selecione</option>{instructors.map(i=><option key={i.id} value={i.id}>{i.name}</option>)}</select></label>
            <label className="text-sm">Data<Input type="date" value={classDate} onChange={e=>setClassDate(e.target.value)}/></label>
            <label className="text-sm">Horário<Input type="time" value={classTime} onChange={e=>setClassTime(e.target.value)}/></label>
            <label className="text-sm">Vagas<Input type="number" min={1} max={500} value={spots} onChange={e=>setSpots(Number(e.target.value))}/></label>
            <label className="sm:col-span-2 text-sm">URL HTTPS da transmissão<Input type="url" value={streamUrl} onChange={e=>setStreamUrl(e.target.value)} /></label>
          </div>}
          <div className="mt-2 flex gap-2">
            <Button onClick={() => void save()} disabled={saving || !title.trim() || (open === "treino" && !selected.length) || (open === "exercicio" && !reps.trim()) || (open === "aula" && (!instructorId || !classDate))}>
              {saving ? "Salvando…" : "Salvar na API"}
            </Button>
            <Button variant="ghost" onClick={() => setOpen(null)}>
              Cancelar
            </Button>
          </div>
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        {([{type:"workout",title:"Treinos", items:workouts.map(x=>({id:x.id,name:x.name,status:x.publishStatus}))},{type:"exercise",title:"Exercícios",items:exercises.map(x=>({id:x.id,name:x.name,status:x.publishStatus}))},{type:"live_class",title:"Aulas",items:liveClasses.map(x=>({id:x.id,name:x.title,status:x.publishStatus}))}]).map(group=><section key={group.type} className="rounded-2xl border border-stone-200 bg-white p-4"><h2 className="font-semibold">{group.title}</h2>{group.items.length===0?<p className="text-sm text-stone-500">Sem registros</p>:group.items.map(item=><div key={item.id} className="border-t mt-2 pt-2 text-sm"><p>{item.name} · {item.status || "Publicado"}</p><div className="flex gap-1 flex-wrap"><button className="underline text-xs" onClick={()=>void publish(group.type,item.id,item.status==="published"?"unpublish":"publish")}>{item.status==="published"?"Despublicar":"Publicar"}</button><button className="underline text-xs" onClick={()=>void publish(group.type,item.id,"archive")}>Arquivar</button></div></div>)}</section>)}
      </div>
      <section className="rounded-2xl border border-dashed border-stone-300 p-4">
        <h2 className="font-display font-semibold">Integrações</h2>
        <ul className="mt-2 grid gap-2 text-sm sm:grid-cols-2">
          <li className="rounded-xl bg-white p-3">Pagamentos · pendente</li>
          <li className="rounded-xl bg-white p-3">
            Streaming depende da URL do provedor por aula; chat compartilhado disponível.
          </li>
          <li className="rounded-xl bg-emerald-50 p-3 text-emerald-900">
            Análise de movimento (MediaPipe no browser) · ativo em /analise-movimento
          </li>
          <li className="rounded-xl bg-emerald-50 p-3 text-emerald-900">
            Auth JWT (cookies) · ativo
          </li>
          <li className="rounded-xl bg-emerald-50 p-3 text-emerald-900">Aster / demos · dependem de provedor configurado</li>
          <li className="rounded-xl bg-amber-50 p-3 text-amber-950">
            Pesquisa web / vídeo avatar · ver docs/INTEGRACOES_ASSISTENTE.md
          </li>
        </ul>
      </section>
    </div>
  );
}

function SummaryCard({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone: "amber" | "slate" | "green" | "rose";
}) {
  const tones = {
    amber: "bg-amber-50 text-amber-900 border-amber-200",
    slate: "bg-slate-100 text-slate-800 border-slate-200",
    green: "bg-emerald-50 text-emerald-900 border-emerald-200",
    rose: "bg-rose-50 text-rose-900 border-rose-200",
  };

  return (
    <div className={`rounded-2xl border p-4 ${tones[tone]}`}>
      <p className="text-[11px] uppercase tracking-[0.18em]">{label}</p>
      <p className="mt-3 font-display text-3xl font-semibold leading-none">{value}</p>
    </div>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="rounded-2xl border border-stone-200 bg-white p-4">
      <h2 className="font-display font-semibold">{title}</h2>
      <ul className="mt-2 max-h-48 space-y-1 overflow-auto text-sm text-stone-600">
        {items.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
    </div>
  );
}

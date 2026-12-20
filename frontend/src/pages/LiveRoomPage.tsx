import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, Button } from "@/components/ui/primitives";
import { SafetyNotice } from "@/components/ShellBits";
import { useApp } from "@/hooks/AppContext";
import { fetchLiveChat, sendLiveChat, type LiveChatMessage } from "@/services/api";

export function LiveRoomPage() {
  const { id } = useParams();
  const { liveClasses, instructors } = useApp();
  const item = liveClasses.find((c) => c.id === id);
  const teacher = instructors.find((i) => i.id === item?.instructorId);
  const [chat, setChat] = useState<LiveChatMessage[]>([]);
  const [text, setText] = useState("");
  const [chatError, setChatError] = useState("");
  const [sending, setSending] = useState(false);
  const [full, setFull] = useState(false);

  useEffect(() => {
    if (!id || !item) return;
    let active = true;
    const refresh = async () => {
      try { const rows = await fetchLiveChat(id); if (active) { setChat(rows); setChatError(""); } }
      catch { if (active) setChatError("Chat indisponível. Tentaremos novamente."); }
    };
    void refresh();
    const timer = window.setInterval(refresh, 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, [id, item?.id]);

  const send = async (message: string) => {
    if (!id || !message.trim() || sending) return;
    setSending(true);
    try { const row = await sendLiveChat(id, message.trim()); setChat(c => [...c.filter(m => m.id !== row.id), row]); setText(""); setChatError(""); }
    catch { setChatError("Não foi possível enviar a mensagem."); }
    finally { setSending(false); }
  };

  if (!item) return <p className="text-sm text-stone-500">Aula não encontrada.</p>;

  const streamUrl = (item.streamUrl || "").trim();
  const hasStream = Boolean(item.streamConfigured && streamUrl);
  const isHlsOrFile = /\.(m3u8|mp4)(\?|$)/i.test(streamUrl);

  return (
    <div className={full ? "fixed inset-0 z-50 bg-[#f7f4ef] p-4" : ""}>
      <div className="mb-3 flex items-center justify-between">
        <div>
          <Badge tone="live">{item.status === "live" ? "AO VIVO" : item.status.toUpperCase()}</Badge>
          <h1 className="mt-2 font-display text-2xl font-semibold">{item.title}</h1>
          <p className="text-sm text-stone-500">
            {teacher?.name}
            {hasStream ? " · stream configurado" : " · stream não configurado"}
          </p>
        </div>
        <Link to="/ao-vivo">
          <Button variant="danger">Sair</Button>
        </Link>
      </div>
      <div className="grid gap-4 lg:grid-cols-[1.4fr_0.6fr]">
        <div className="min-h-72 overflow-hidden rounded-3xl bg-stone-900 text-stone-300">
          {hasStream ? (
            isHlsOrFile ? (
              <video
                className="h-full min-h-72 w-full object-contain"
                controls
                autoPlay
                playsInline
                src={streamUrl}
              />
            ) : (
              <iframe
                title={`Stream ${item.title}`}
                src={streamUrl}
                className="h-[min(70vh,28rem)] w-full border-0"
                allow="camera; microphone; fullscreen; display-capture; autoplay"
                allowFullScreen
              />
            )
          ) : (
            <div className="grid min-h-72 place-items-center gap-2 p-6 text-center text-sm">
              <p className="font-medium text-white">Transmissão não configurada</p>
              <p className="max-w-md text-stone-400">
                Define <code className="text-stone-200">streamUrl</code> nesta aula (Django admin
                ou API staff) com o embed do LiveKit, Daily, YouTube Live, etc. Até lá a sala
                não apresenta vídeo.
              </p>
            </div>
          )}
        </div>
        <div className="rounded-2xl border border-stone-200 bg-white p-3">
          <p className="text-sm font-semibold">Chat da aula</p>
          <p className="mt-1 text-xs text-stone-500">
            Mensagens compartilhadas entre participantes.
          </p>
          {chatError && <p role="alert" className="text-xs text-red-700">{chatError}</p>}
          <ul className="mt-2 max-h-48 space-y-2 overflow-auto text-sm">
            {chat.map((m) => (
              <li key={m.id}>
                <span className="font-medium">{m.from}: </span>
                {m.text}
              </li>
            ))}
          </ul>
          <form
            className="mt-2 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (!text.trim()) return;
              void send(text);
            }}
          >
            <input
              aria-label="Mensagem"
              maxLength={500}
              disabled={item.status !== "live" || sending}
              value={text}
              onChange={(e) => setText(e.target.value)}
              className="flex-1 rounded-xl border border-stone-200 px-3 py-2 text-sm"
            />
            <Button type="submit" disabled={sending || item.status !== "live"}>Enviar</Button>
          </form>
          <div className="mt-3 flex flex-wrap gap-2">
            {["👏", "🔥", "💪"].map((r) => (
              <button
                key={r}
                className="rounded-full bg-stone-100 px-3 py-1"
                disabled={sending || item.status !== "live"}
                onClick={() => void send(r)}
              >
                {r}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => setFull((v) => !v)}>
          {full ? "Sair da tela cheia" : "Tela cheia"}
        </Button>
      </div>
      <div className="mt-4">
        <SafetyNotice>
          O chat está disponível durante a transmissão. O vídeo aparece quando a aula tem{" "}
          <strong>streamUrl</strong> configurada — sem URL não inventamos transmissão.
        </SafetyNotice>
      </div>
    </div>
  );
}

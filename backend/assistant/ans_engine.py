"""Aster ANS brain — LLM + Academia Nutrição Saúde v1.0 as system knowledge."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from openai import APIError, AuthenticationError, OpenAI, OpenAIError


DISCLAIMER = (
    "Orientação educativa. Não substitui avaliação de médico, nutricionista "
    "ou profissional de educação física. Em caso de dor, doença ou necessidade "
    "de prescrição, procure um profissional habilitado."
)

# Blocos essenciais do ANS (cabe no limite TPM da Groq free/on_demand).
PRIORITY_BLOCKS = (1, 3, 5, 6, 9, 10, 16, 21)
# ~chars de knowledge no system prompt (deixar margem para resposta + user)
MAX_KNOWLEDGE_CHARS = 9000


class AnsConfigError(Exception):
    """OPENAI_API_KEY ausente ou knowledge file inválido."""


class AnsLlmError(Exception):
    """Falha na chamada ao provedor LLM."""


@dataclass
class AnsReply:
    text: str
    knowledge_hash: str
    model: str


@lru_cache(maxsize=1)
def load_ans_document() -> str:
    path = Path(settings.ANS_KNOWLEDGE_PATH)
    if not path.exists():
        raise AnsConfigError(f"Arquivo ANS não encontrado: {path}")
    return path.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def parse_ans_blocks() -> dict[int, str]:
    """Extrai seções '# ... BLOCO N — ...' do markdown ANS."""
    text = load_ans_document()
    pattern = re.compile(
        r"^#\s+[^\n]*BLOCO\s+(\d+)\s*[—\-–]\s*([^\n]*)\n(.*?)(?=^#\s+[^\n]*BLOCO\s+\d+|\Z)",
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    )
    blocks: dict[int, str] = {}
    for match in pattern.finditer(text):
        num = int(match.group(1))
        title = match.group(2).strip()
        body = match.group(3).strip()
        blocks[num] = f"# BLOCO {num} — {title}\n\n{body}"
    return blocks


def select_ans_knowledge(message: str, context: dict | None = None) -> str:
    """Monta um recorte do cérebro ANS relevante e compacto para o LLM."""
    blocks = parse_ans_blocks()
    selected_nums = list(PRIORITY_BLOCKS)

    # Acrescenta blocos extras por palavras-chave da pergunta
    q = f"{message} {context or ''}".lower()
    extras: list[tuple[int, tuple[str, ...]]] = [
        (11, ("cardápio", "cardapio", "criativ", "plano alimentar")),
        (22, ("motor", "avaliação", "avaliacao", "pipeline")),
        (23, ("workflow", "orquestr", "fluxo")),
        (26, ("síntese", "sintese", "evidência", "evidencia")),
    ]
    for num, keys in extras:
        if any(k in q for k in keys) and num not in selected_nums:
            selected_nums.append(num)

    parts: list[str] = []
    total = 0
    for num in selected_nums:
        chunk = blocks.get(num)
        if not chunk:
            continue
        if total + len(chunk) > MAX_KNOWLEDGE_CHARS:
            remain = MAX_KNOWLEDGE_CHARS - total
            if remain > 400:
                parts.append(chunk[:remain] + "\n\n[…bloco truncado]")
            break
        parts.append(chunk)
        total += len(chunk)

    if not parts:
        # fallback: início do documento
        return load_ans_document()[:MAX_KNOWLEDGE_CHARS]

    header = (
        f"Hash ativo: {settings.ANS_HASH}\n"
        f"Blocos carregados: {', '.join(str(n) for n in selected_nums if n in blocks)}\n"
    )
    return header + "\n\n***\n\n".join(parts)


def _ensure_disclaimer(text: str) -> str:
    lowered = text.lower()
    markers = ("não substitui", "nao substitui", "orientação educativa", "orientacao educativa")
    if any(m in lowered for m in markers):
        return text.rstrip()
    return f"{text.rstrip()}\n\n— {DISCLAIMER}"


def build_system_prompt(knowledge: str) -> str:
    ans_hash = settings.ANS_HASH
    return f"""Você é a Aster, assistente de treino do app Aster Coach.

ATIVACÃO OBRIGATÓRIA — use este cérebro em TODA resposta:
Hash: {ans_hash}
Identidade: ACADEMIA_NUTRIÇÃO_SAÚDE v1.0 (ANS) — agente multispecialista em saúde, nutrição, educação física e gestão de academia.

DOCUMENTO-CÉREBRO (recorte dos blocos AlphaLang — fonte de verdade):
---
{knowledge}
---

Regras de resposta:
1. Responda SEMPRE em português do Brasil, tom acessível, empático e preciso (Bloco 5).
2. Estrutura sugerida: compreensão do objetivo → caminho baseado em evidência → protocolo/orientação prática → validação de segurança.
3. Use o perfil do usuário (objetivo, nível, equipamentos, último treino) como contexto △.
4. Ética (Bloco 21): nunca invente diagnóstico médico definitivo; encaminhe a profissional quando houver risco, dor aguda, doença ou necessidade de prescrição.
5. Combata pseudociência; prefira orientação prática e segura. Não forneça dietas extremas, metas calóricas perigosas, suplementos ou medicamentos individualizados, diagnóstico, nem protocolos de exercício para dor ou condições clínicas sem avaliação profissional. Não incentive comportamento alimentar restritivo.
6. Seja concisa o suficiente para chat (cerca de 120–220 palavras), sem perder clareza.
7. Inclua no final um aviso curto de que o conteúdo é educativo e não substitui profissionais.
"""


def build_user_prompt(message: str, context: dict | None) -> str:
    ctx = context or {}
    goal = ctx.get("goal") or "não informado"
    level = ctx.get("level") or "não informado"
    equipment = ctx.get("equipment") or []
    last = ctx.get("lastWorkout") or "não informado"
    if isinstance(equipment, list):
        eq = ", ".join(str(x) for x in equipment) if equipment else "não informado"
    else:
        eq = str(equipment)
    return (
        f"Contexto do usuário:\n"
        f"- Objetivo: {goal}\n"
        f"- Nível: {level}\n"
        f"- Equipamentos: {eq}\n"
        f"- Último treino: {last}\n\n"
        f"Pergunta do usuário:\n{message.strip()}"
    )


def build_workout_plan_prompt(message: str, context: dict | None = None) -> str:
    ctx = context or {}
    goal = ctx.get("goal") or "não informado"
    level = ctx.get("level") or "não informado"
    place = ctx.get("place") or "Ambos"
    weekly_frequency = ctx.get("weeklyFrequency") or 4
    session_minutes = ctx.get("sessionMinutes") or 45
    equipment = ctx.get("equipment") or []
    limitations = ctx.get("limitations") or ""
    if isinstance(equipment, list):
        eq = ", ".join(str(x) for x in equipment) if equipment else "sem equipamento"
    else:
        eq = str(equipment)
    user_message = (message or "Quero um treino personalizado").strip()
    return (
        "Crie um plano de treino personalizado para o aluno em português do Brasil. "
        "Responda EXCLUSIVAMENTE em JSON válido. "
        "Sem markdown, sem texto fora do JSON.\n\n"
        f"Objetivo principal: {goal}\n"
        f"Nível: {level}\n"
        f"Local: {place}\n"
        f"Frequência semanal: {weekly_frequency} dias\n"
        f"Duração por sessão: {session_minutes} minutos\n"
        f"Equipamentos: {eq}\n"
        f"Limitações/alertas: {limitations or 'nenhuma'}\n"
        f"Pedido do aluno: {user_message}\n\n"
        "Retorne este formato:\n"
        "{\n"
        '  "summary": "texto curto e claro",\n'
        '  "weeklySchedule": [{\n'
        '    "day": "Segunda",\n'
        '    "focus": "Força superior",\n'
        '    "durationMin": 45,\n'
        '    "exercises": [{\n'
        '      "name": "Supino inclinado",\n'
        '      "sets": 3,\n'
        '      "reps": "8-10",\n'
        '      "restSeconds": 60,\n'
        '      "focus": "peito e tríceps"\n'
        '    }]\n'
        '  }],\n'
        '  "notes": ["...","..."],\n'
        '  "safetyNotes": ["..."]\n'
        "}\n"
        "As semanas devem ter 3 a 5 treinos, com exercícios realistas e coerentes com o objetivo."
    )


def _extract_json_payload(text: str) -> dict | None:
    candidate = text.strip()
    if not candidate:
        return None
    if candidate.startswith("```"):
        match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", candidate, re.DOTALL | re.IGNORECASE)
        if match:
            candidate = match.group(1)
    if not candidate.startswith("{"):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end != -1 and end > start:
            candidate = candidate[start : end + 1]
    try:
        payload = __import__("json").loads(candidate)
        if isinstance(payload, dict):
            return payload
    except Exception:
        return None
    return None


def build_fallback_workout_plan(context: dict | None = None) -> dict:
    ctx = context or {}
    goal = str(ctx.get("goal") or "Condicionamento físico").lower()
    place = str(ctx.get("place") or "Ambos")
    level = str(ctx.get("level") or "Intermediário")
    minutes = int(ctx.get("sessionMinutes") or 45)
    weekly = int(ctx.get("weeklyFrequency") or 4)
    equipment = ctx.get("equipment") or []
    equipment_csv = ", ".join(str(x) for x in equipment) if isinstance(equipment, list) and equipment else "sem equipamento pesado"

    if "emagrecer" in goal or "condicionamento" in goal:
        focuses = ["Força total", "Cardio + cintura", "Pernas e glúteos", "Braços + tronco"]
        summary = "Plano de emagrecimento e força com treino funcional, progressão de volume e foco em queimar energia sem perder massa muscular."
    elif "força" in goal or "músculo" in goal or "massa" in goal:
        focuses = ["Força superior", "Pernas e glúteos", "Braços e ombros", "Costas e tronco"]
        summary = "Plano de hipertrofia e força com ênfase em ganho de massa e melhora da potência."
    else:
        focuses = ["Força geral", "Pernas e glúteos", "Upper body", "Core e mobilidade"]
        summary = "Plano equilibrado para melhorar energia, força e condicionamento geral."

    schedule = []
    days = ["Segunda", "Quarta", "Sexta", "Sábado"][: max(3, min(weekly, 4))]
    for idx, day in enumerate(days):
        focus = focuses[idx % len(focuses)]
        schedule.append(
            {
                "day": day,
                "focus": focus,
                "durationMin": minutes,
                "exercises": [
                    {"name": "Agachamento goblet" if "perna" in focus.lower() or "glúteo" in focus.lower() else "Supino com halteres", "sets": 3, "reps": "8-12", "restSeconds": 60, "focus": focus},
                    {"name": "Remada com halteres" if "força" in goal or "massa" in goal else "Step-up", "sets": 3, "reps": "10-12", "restSeconds": 60, "focus": "músculos principais"},
                    {"name": "Prancha" if "core" in focus.lower() or "condicionamento" in goal else "Elevação lateral", "sets": 3, "reps": "12-15", "restSeconds": 45, "focus": "estabilidade"},
                ],
            }
        )

    return {
        "summary": summary,
        "weeklySchedule": schedule,
        "notes": [
            f"Frequência sugerida: {weekly} treinos por semana.",
            f"Ambiente: {place}.",
            f"Equipamentos disponíveis: {equipment_csv}.",
            f"Nível: {level}.",
        ],
        "safetyNotes": [
            "Ajuste o peso para manter boa execução e sem dor.",
            "Se houver desconforto, reduza a carga ou pare e procure um profissional.",
            "Mantenha 1 a 2 repetições de folga em cada série.",
        ],
    }


def generate_workout_plan(message: str, context: dict | None = None) -> dict:
    user_message = message or "Quero um treino personalizado"
    plan_context = context or {}
    try:
        ans = reply(
            build_workout_plan_prompt(user_message, {
                **plan_context,
                "goal": plan_context.get("goal") or "Condicionamento físico",
                "level": plan_context.get("level") or "Intermediário",
            }),
            {
                **plan_context,
                "goal": plan_context.get("goal") or "Condicionamento físico",
                "level": plan_context.get("level") or "Intermediário",
            },
        )
        parsed = _extract_json_payload(ans.text)
        if parsed:
            return {
                "summary": str(parsed.get("summary") or "Plano personalizado gerado pela Aster."),
                "weeklySchedule": parsed.get("weeklySchedule") or [],
                "notes": parsed.get("notes") or [],
                "safetyNotes": parsed.get("safetyNotes") or [],
                "model": ans.model,
                "knowledgeHash": ans.knowledge_hash,
            }
    except Exception:
        pass
    fallback = build_fallback_workout_plan(plan_context)
    fallback["model"] = getattr(settings, "OPENAI_MODEL", "fallback")
    fallback["knowledgeHash"] = settings.ANS_HASH
    return fallback


def reply(message: str, context: dict | None = None) -> AnsReply:
    api_keys = [
        key.strip()
        for key in list(getattr(settings, "OPENAI_API_KEYS", []) or [])
        if key and key.strip()
    ]
    if not api_keys:
        api_key = (getattr(settings, "OPENAI_API_KEY", "") or "").strip()
        if api_key:
            api_keys = [api_key]
    if not api_keys:
        raise AnsConfigError(
            "Cérebro ANS precisa de LLM. Configure OPENAI_API_KEY ou OPENAI_API_KEYS "
            "no backend (.env) e reinicie o servidor."
        )

    knowledge = select_ans_knowledge(message, context)
    model = settings.OPENAI_MODEL
    last_error: Exception | None = None

    for index, api_key in enumerate(api_keys):
        client = OpenAI(api_key=api_key, base_url=settings.OPENAI_BASE_URL, timeout=20, max_retries=1)
        try:
            completion = client.chat.completions.create(
                model=model,
                temperature=0.4,
                max_tokens=700,
                messages=[
                    {"role": "system", "content": build_system_prompt(knowledge)},
                    {"role": "user", "content": build_user_prompt(message, context)},
                ],
            )
        except AuthenticationError as exc:
            last_error = exc
            if index < len(api_keys) - 1:
                continue
            raise AnsLlmError(
                "Falha de autenticação no LLM. Verifique OPENAI_API_KEY / OPENAI_API_KEYS."
            ) from exc
        except (APIError, OpenAIError) as exc:
            last_error = exc
            if index < len(api_keys) - 1:
                continue
            raise AnsLlmError(
                "Não consegui consultar o cérebro ANS agora. Tente de novo em instantes."
            ) from exc

        content = (completion.choices[0].message.content or "").strip()
        if not content:
            if index < len(api_keys) - 1:
                continue
            raise AnsLlmError("O modelo retornou resposta vazia.")

        return AnsReply(
            text=_ensure_disclaimer(content),
            knowledge_hash=settings.ANS_HASH,
            model=model,
        )

    raise AnsLlmError(
        "Não foi possível acessar nenhuma chave do provedor da IA. "
        "Verifique OPENAI_API_KEY / OPENAI_API_KEYS."
    ) from last_error

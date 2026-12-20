"""Build executable schedules solely from published, accessible catalog content."""
from datetime import timedelta
from django.utils import timezone
from django.conf import settings
import json
import logging

from accounts.services_org import workouts_accessible_qs
from catalog.models import PublishStatus


def build_catalog_plan(user, profile):
    # Free-text limitations require individual review; never turn them into
    # automatic prescriptions or ignore them in a fallback.
    base = {
        "summary": "", "weeklySchedule": [], "notes": [],
        "safetyNotes": ["Conteúdo educativo. Consulte um profissional para avaliação individual."],
        "source": "catalog", "status": "needs_review",
    }
    if profile.limitations.strip():
        base["summary"] = "Seu perfil contém limitações. Solicite avaliação de um profissional antes de adotar um plano."
        return base

    equipment = {str(x).strip().casefold() for x in profile.equipment}
    places = ["Casa", "Academia"] if profile.place == "Ambos" else [profile.place]
    candidates = workouts_accessible_qs(user).filter(
        publish_status=PublishStatus.PUBLISHED, level=profile.level,
        place__in=places, duration_min__lte=profile.session_minutes,
    ).prefetch_related("workout_exercises__exercise")
    suitable = []
    for workout in candidates:
        raw_equipment = workout.equipment or []
        if not isinstance(raw_equipment, list):
            raw_equipment = [raw_equipment]
        required = {str(x).strip().casefold() for x in raw_equipment}
        required -= {"nenhum", "sem equipamento", "peso corporal", "corpo"}
        if not required.issubset(equipment):
            continue
        links = list(workout.workout_exercises.all())
        if not links or any(link.exercise.publish_status != PublishStatus.PUBLISHED for link in links):
            continue
        # Do not include exercises separately restricted to other students.
        from accounts.services_org import content_visible_to_student_q
        from catalog.models import Exercise
        if user.role == "student":
            count = Exercise.objects.filter(
                content_visible_to_student_q(user, content_type="exercise"),
                pk__in=[link.exercise_id for link in links],
            ).count()
            if count != len(links):
                continue
        suitable.append((workout, links))

    if not suitable:
        base["summary"] = "Ainda não há treinos publicados compatíveis com seu perfil. Solicite orientação de um professor."
        return base

    # Rank against the declared goal, then use stable order. The catalog, not
    # free-form LLM text, supplies all exercises and execution parameters.
    goal_terms = {
        "Ganhar massa muscular": ("força", "hipertrofia"),
        "Condicionamento físico": ("condicionamento", "cardio", "funcional"),
        "Mobilidade": ("mobilidade", "alongamento"),
        "Saúde e bem-estar": ("mobilidade", "funcional"),
        "Emagrecer": ("condicionamento", "funcional"),
    }.get(profile.goal, ())
    def focus_of(w):
        return w.focus if isinstance(w.focus, list) else [str(w.focus or "Geral")]

    def rank(entry):
        workout = entry[0]
        text = (" ".join(str(x) for x in focus_of(workout)) + " " + workout.name).casefold()
        return (-sum(term in text for term in goal_terms), workout.name)
    suitable.sort(key=rank)
    frequency = max(1, min(7, profile.weekly_frequency))
    # AI may rank already-validated IDs, never invent movements or loads.
    # No free-text health data or identifying fields are sent for scheduling.
    if settings.OPENAI_API_KEY:
        try:
            from openai import OpenAI
            shortlist = suitable[:20]
            options = [{"id": w.public_id, "focus": w.focus, "durationMin": w.duration_min} for w, _ in shortlist]
            client = OpenAI(api_key=settings.OPENAI_API_KEY, base_url=settings.OPENAI_BASE_URL, timeout=15, max_retries=0)
            result = client.chat.completions.create(
                model=settings.OPENAI_MODEL, temperature=0, max_tokens=200,
                messages=[{"role": "system", "content": "Ordene os IDs do catálogo para o objetivo informado. Retorne somente JSON com workoutIds (lista de IDs distintos do catálogo). Não invente exercícios nem prescreva."},
                          {"role": "user", "content": json.dumps({"goal": profile.goal, "frequency": frequency, "catalog": options}, ensure_ascii=False)}],
            )
            ranked_ids = json.loads(result.choices[0].message.content)["workoutIds"]
            by_id = {w.public_id: (w, links) for w, links in shortlist}
            if not isinstance(ranked_ids, list) or not ranked_ids or len(ranked_ids) != len(set(ranked_ids)) or not all(isinstance(x, str) and x in by_id for x in ranked_ids):
                raise ValueError("Invalid ranking")
            suitable = [by_id[x] for x in ranked_ids] + [entry for entry in suitable if entry[0].public_id not in ranked_ids]
            base["source"] = "ai_catalog"
        except Exception:
            logging.getLogger(__name__).warning("Plan ranking unavailable; using catalog ranking")

    today = timezone.localdate()
    weekdays = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
    schedule = []
    for i in range(min(frequency, len(suitable))):
        workout, links = suitable[i]
        date = today + timedelta(days=(i * 7) // frequency)
        schedule.append({
            "date": date.isoformat(),
            "day": weekdays[date.weekday()],
            "workoutId": workout.public_id,
            "focus": ", ".join(focus_of(workout)) or workout.name,
            "durationMin": workout.duration_min,
            "exercises": [{
                "name": link.exercise.name, "sets": link.exercise.sets,
                "reps": link.exercise.reps, "restSeconds": link.exercise.rest_seconds,
                "focus": link.exercise.focus,
            } for link in links],
        })
    base.update(summary="Sugestão de agenda com treinos publicados e compatíveis com seu perfil.",
                weeklySchedule=schedule, status="ready",
                notes=["Origem: IA ordenou treinos do catálogo publicado." if base["source"] == "ai_catalog" else "Origem: catálogo publicado (seleção por regras).",
                       "A agenda contém apenas treinos disponíveis; dias restantes ficam livres para orientação profissional."])
    return base

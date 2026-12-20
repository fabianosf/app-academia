from billing.permissions import HasCommercialAccess
import uuid

from rest_framework import permissions, status, serializers
from rest_framework.throttling import ScopedRateThrottle
from accounts.models import UserProfile
from .plan_service import build_catalog_plan
from rest_framework.response import Response
from rest_framework.views import APIView

from .ans_engine import (
    AnsConfigError,
    AnsLlmError,
    reply as ans_reply,
)
from .models import ChatMessage, ChatThread, PersonalWorkoutPlan


class WorkoutPlanView(APIView):
    permission_classes = [HasCommercialAccess, permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "assistant"

    def get(self, request):
        plan = PersonalWorkoutPlan.objects.filter(user=request.user).first()
        if not plan:
            return Response(None)
        # Never surface schedules whose referenced content is no longer accessible.
        from accounts.services_org import workouts_accessible_qs
        ids = set(workouts_accessible_qs(request.user).values_list("public_id", flat=True))
        payload = dict(plan.payload)
        payload["weeklySchedule"] = [d for d in payload.get("weeklySchedule", []) if d.get("workoutId") in ids]
        return Response({**payload, "updatedAt": plan.updated_at.isoformat()})

    def post(self, request):
        if request.user.role != "student":
            return Response({"detail": "A agenda é destinada ao aluno."}, status=403)
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        plan = build_catalog_plan(request.user, profile)
        record, _ = PersonalWorkoutPlan.objects.update_or_create(user=request.user, defaults={"payload": plan})
        return Response({**plan, "updatedAt": record.updated_at.isoformat()}, status=status.HTTP_201_CREATED)


class NinaChatView(APIView):
    permission_classes = [HasCommercialAccess]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "assistant"
    def get(self, request):
        thread, _ = ChatThread.objects.get_or_create(user=request.user)
        messages = list(thread.messages.order_by("-id")[:100])[::-1]
        return Response(
            [
                {
                    "id": m.public_id,
                    "role": m.role,
                    "content": m.content,
                    "createdAt": m.created_at.isoformat(),
                }
                for m in messages
            ]
        )

    def post(self, request):
        message = serializers.CharField(max_length=4000).run_validation(request.data.get("message"))
        if not message:
            return Response({"detail": "message é obrigatório."}, status=400)
        context = request.data.get("context") or {}
        if not isinstance(context, dict) or len(str(context)) > 6000:
            return Response({"detail": "Contexto inválido."}, status=400)
        thread, _ = ChatThread.objects.get_or_create(user=request.user)

        user_msg = ChatMessage.objects.create(
            public_id=f"m{uuid.uuid4().hex[:10]}",
            thread=thread,
            role=ChatMessage.Role.USER,
            content=message,
        )

        try:
            ans = ans_reply(message, context)
        except AnsConfigError as exc:
            user_msg.delete()
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except AnsLlmError as exc:
            user_msg.delete()
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        assistant_msg = ChatMessage.objects.create(
            public_id=f"m{uuid.uuid4().hex[:10]}",
            thread=thread,
            role=ChatMessage.Role.ASSISTANT,
            content=ans.text,
        )
        return Response(
            {
                "message": {
                    "id": assistant_msg.public_id,
                    "role": assistant_msg.role,
                    "content": assistant_msg.content,
                    "createdAt": assistant_msg.created_at.isoformat(),
                },
                "userMessage": {
                    "id": user_msg.public_id,
                    "role": user_msg.role,
                    "content": user_msg.content,
                    "createdAt": user_msg.created_at.isoformat(),
                },
                "knowledgeHash": ans.knowledge_hash,
                "model": ans.model,
            },
            status=status.HTTP_201_CREATED,
        )

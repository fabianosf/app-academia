from billing.permissions import HasCommercialAccess
import uuid

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.permissions import IsPlatformAdmin

from .models import (
    AssistFeedback,
    DemoGenerationJob,
    ExerciseAssistRequest,
    ExerciseDemo,
)
from .serializers_assist import (
    AssistFeedbackSerializer,
    DemoGenerationJobSerializer,
    ExerciseAssistRequestSerializer,
    ExerciseDemoSerializer,
)
from .services.orchestrate import (
    MAX_TEXT_LEN,
    clarify_assist_request,
    create_assist_request,
    enqueue_demo_for_request,
    refresh_generation_job,
    review_demo,
)


class AssistantThrottle(ScopedRateThrottle):
    scope = "assistant"


class ExerciseAssistCreateView(APIView):
    permission_classes = [HasCommercialAccess]
    throttle_classes = [AssistantThrottle]

    def post(self, request):
        text = (request.data.get("message") or request.data.get("text") or "").strip()
        if not text:
            return Response({"detail": "message é obrigatório."}, status=400)
        if len(text) > MAX_TEXT_LEN:
            return Response(
                {"detail": f"message excede {MAX_TEXT_LEN} caracteres."},
                status=400,
            )
        persona = (request.data.get("persona") or "neutral").strip()
        request_video = bool(request.data.get("requestVideo", True))
        try:
            req, _job = create_assist_request(
                request.user,
                text,
                persona=persona,
                request_video=request_video,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(
            ExerciseAssistRequestSerializer(req).data,
            status=status.HTTP_201_CREATED,
        )


class ExerciseAssistDetailView(APIView):
    permission_classes = [HasCommercialAccess]
    def get(self, request, public_id):
        req = ExerciseAssistRequest.objects.filter(
            public_id=public_id, user=request.user
        ).prefetch_related("sources", "generation_jobs__demo").first()
        if not req:
            return Response({"detail": "Não encontrado."}, status=404)
        return Response(ExerciseAssistRequestSerializer(req).data)


class ExerciseAssistClarifyView(APIView):
    permission_classes = [HasCommercialAccess]
    throttle_classes = [AssistantThrottle]

    def post(self, request, public_id):
        req = ExerciseAssistRequest.objects.filter(
            public_id=public_id, user=request.user
        ).first()
        if not req:
            return Response({"detail": "Não encontrado."}, status=404)
        answer = (request.data.get("answer") or request.data.get("message") or "").strip()
        persona = (request.data.get("persona") or "neutral").strip()
        request_video = bool(request.data.get("requestVideo", True))
        try:
            req, _job = clarify_assist_request(
                req, answer, persona=persona, request_video=request_video
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(ExerciseAssistRequestSerializer(req).data)


class ApprovedDemoListView(APIView):
    permission_classes = [HasCommercialAccess]
    def get(self, request):
        status_filter = (request.query_params.get("status") or "approved").strip().lower()
        # Utilizadores normais só veem aprovadas; admin da plataforma pode pedir review/draft/rejected.
        is_admin = IsPlatformAdmin().has_permission(request, self)
        if status_filter != "approved" and not is_admin:
            return Response(
                {"detail": "Apenas administradores podem listar demos não aprovadas."},
                status=403,
            )
        allowed = {c.value for c in ExerciseDemo.Status}
        if status_filter not in allowed:
            return Response({"detail": "status inválido."}, status=400)
        qs = ExerciseDemo.objects.filter(status=status_filter)
        exercise = request.query_params.get("exercise")
        if exercise:
            qs = qs.filter(exercise_name__icontains=exercise)
        return Response(ExerciseDemoSerializer(qs[:50], many=True).data)


class DemoGenerateView(APIView):
    permission_classes = [HasCommercialAccess]
    throttle_classes = [AssistantThrottle]

    def post(self, request):
        assist_id = (request.data.get("assistRequestId") or "").strip()
        req = ExerciseAssistRequest.objects.filter(
            public_id=assist_id, user=request.user
        ).first()
        if not req:
            return Response({"detail": "Pedido não encontrado."}, status=404)
        persona = (request.data.get("persona") or "neutral").strip()
        job = enqueue_demo_for_request(req, persona=persona)
        req.save()
        if job is None and req.matched_demo_id:
            return Response(
                {
                    "matchedDemo": ExerciseDemoSerializer(req.matched_demo).data,
                    "job": None,
                }
            )
        if job is None:
            return Response(
                {"detail": "Não há exercício identificado para gerar demo."},
                status=400,
            )
        return Response(
            DemoGenerationJobSerializer(job).data,
            status=status.HTTP_201_CREATED,
        )


class DemoJobDetailView(APIView):
    permission_classes = [HasCommercialAccess]
    def get(self, request, public_id):
        job = (
            DemoGenerationJob.objects.filter(public_id=public_id, request__user=request.user)
            .select_related("demo")
            .first()
        )
        if not job:
            return Response({"detail": "Não encontrado."}, status=404)
        job = refresh_generation_job(job)
        return Response(DemoGenerationJobSerializer(job).data)


class AssistFeedbackCreateView(APIView):
    permission_classes = [HasCommercialAccess]
    throttle_classes = [AssistantThrottle]

    def post(self, request):
        assist_id = (request.data.get("assistRequestId") or "").strip()
        req = ExerciseAssistRequest.objects.filter(
            public_id=assist_id, user=request.user
        ).first()
        if not req:
            return Response({"detail": "Pedido não encontrado."}, status=404)
        demo = None
        demo_id = (request.data.get("demoId") or "").strip()
        if demo_id:
            demo = ExerciseDemo.objects.filter(public_id=demo_id).first()
        comment = (request.data.get("comment") or "")[:1000]
        fb = AssistFeedback.objects.create(
            public_id=f"f{uuid.uuid4().hex[:12]}",
            user=request.user,
            request=req,
            demo=demo,
            useful=request.data.get("useful"),
            equipment_ok=request.data.get("equipmentOk"),
            prefer_shorter=request.data.get("preferShorter"),
            comment=comment,
        )
        return Response(
            AssistFeedbackSerializer(fb).data, status=status.HTTP_201_CREATED
        )


class DemoReviewView(APIView):
    permission_classes = [IsAuthenticated, IsPlatformAdmin]

    def post(self, request, public_id):
        demo = ExerciseDemo.objects.filter(public_id=public_id).first()
        if not demo:
            return Response({"detail": "Não encontrado."}, status=404)
        action = (request.data.get("action") or "").strip().lower()
        if action not in ("approve", "reject"):
            return Response(
                {"detail": "action deve ser approve ou reject."}, status=400
            )
        demo = review_demo(demo, approve=(action == "approve"), reviewer=request.user)
        return Response(ExerciseDemoSerializer(demo).data)


class DemoLocalMediaView(APIView):
    """Serve MP4 gerado pelo provider local (via /api → proxy HTTPS do Vite)."""
    permission_classes = [HasCommercialAccess]

    def get(self, request, filename: str):
        from pathlib import Path

        from django.conf import settings
        from django.http import FileResponse

        name = (filename or "").strip()
        if not name.endswith(".mp4") or "/" in name or "\\" in name or ".." in name:
            return Response({"detail": "Ficheiro inválido."}, status=404)
        if name.startswith("local_"):
            path = Path(settings.BASE_DIR) / "media" / "demo_jobs" / name
        elif name == "sample.mp4":
            path = Path(settings.BASE_DIR) / "media" / "demo_samples" / "sample.mp4"
        else:
            return Response({"detail": "Ficheiro inválido."}, status=404)
        if not IsPlatformAdmin().has_permission(request, self):
            demos = ExerciseDemo.objects.filter(media_url__endswith="/" + name)
            if not demos.filter(status=ExerciseDemo.Status.APPROVED).exists() and not DemoGenerationJob.objects.filter(demo__in=demos, request__user=request.user).exists():
                return Response({"detail": "Ficheiro não encontrado."}, status=404)
        if not path.is_file():
            return Response({"detail": "Não encontrado."}, status=404)
        return FileResponse(path.open("rb"), content_type="video/mp4", filename=name)

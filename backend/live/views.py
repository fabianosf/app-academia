from billing.permissions import HasCommercialAccess
from django.db.models import Q
from django.db import transaction
from rest_framework import serializers
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPlatformAdmin, IsTeacherOrAdmin
from accounts.services_org import content_visible_to_student_q
from catalog.models import PublishStatus

from .models import ClassReservation, Instructor, LiveClass, LiveMessage
from .serializers import (
    ClassReservationSerializer,
    InstructorSerializer,
    LiveClassSerializer,
    LiveClassWriteSerializer,
)


def visible_classes(user):
    qs = LiveClass.objects.select_related("instructor")
    if user.is_superuser or user.role == "admin":
        return qs
    if user.role == "teacher":
        return qs.filter(Q(publish_status=PublishStatus.PUBLISHED) | Q(created_by=user, publish_status=PublishStatus.DRAFT))
    return qs.filter(content_visible_to_student_q(user, content_type="live_class"))


class InstructorListView(APIView):
    def get(self, request):
        qs = Instructor.objects.all()
        return Response(InstructorSerializer(qs, many=True).data)


class LiveClassListView(APIView):
    permission_classes = [HasCommercialAccess]
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsTeacherOrAdmin()]
        return [IsAuthenticated(), HasCommercialAccess()]

    def get(self, request):
        qs = visible_classes(request.user)
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response(LiveClassSerializer(qs, many=True).data)

    def post(self, request):
        serializer = LiveClassWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        publish = PublishStatus.DRAFT
        if getattr(request.user, "role", None) == "admin" or request.user.is_superuser:
            raw = request.data.get("publishStatus") or PublishStatus.DRAFT
            if raw in PublishStatus.values:
                publish = raw
        obj = serializer.save()
        obj.created_by = request.user
        obj.publish_status = publish
        obj.save(update_fields=["created_by", "publish_status"])
        return Response(
            LiveClassSerializer(obj).data, status=status.HTTP_201_CREATED
        )


class LiveClassDetailView(APIView):
    permission_classes = [HasCommercialAccess]
    def get(self, request, public_id):
        obj = visible_classes(request.user).filter(public_id=public_id).first()
        if not obj:
            return Response({"detail": "Não encontrado."}, status=404)
        return Response(LiveClassSerializer(obj).data)


class ReservationListView(APIView):
    permission_classes = [HasCommercialAccess]
    def get(self, request):
        qs = ClassReservation.objects.filter(user=request.user, live_class__in=visible_classes(request.user)).select_related(
            "live_class"
        )
        return Response(ClassReservationSerializer(qs, many=True).data)

    @transaction.atomic
    def post(self, request):
        class_id = request.data.get("classId")
        live_class = LiveClass.objects.select_for_update().filter(public_id=class_id).first()
        if not live_class or not visible_classes(request.user).filter(pk=live_class.pk).exists():
            return Response({"detail": "Aula não encontrada."}, status=404)
        existing = ClassReservation.objects.filter(user=request.user, live_class=live_class).first()
        requested = request.data.get("reserved")
        if requested is not None and not isinstance(requested, bool):
            return Response({"detail": "reserved deve ser booleano."}, status=400)
        reserve = requested if requested is not None else not bool(existing)
        if not reserve:
            if existing:
                existing.delete()
            return Response({"reserved": False, "classId": class_id})
        if existing:
            return Response({"reserved": True, **ClassReservationSerializer(existing).data})
        if live_class.publish_status != PublishStatus.PUBLISHED or live_class.status not in (LiveClass.Status.UPCOMING, LiveClass.Status.LIVE):
            return Response({"detail": "Aula indisponível para reserva."}, status=409)
        reserved_count = ClassReservation.objects.filter(live_class=live_class).count()
        if reserved_count >= live_class.spots:
            return Response({"detail": "Não há vagas disponíveis."}, status=409)
        reminder = request.data.get("reminder", True)
        if not isinstance(reminder, bool):
            return Response({"detail": "reminder deve ser booleano."}, status=400)
        row = ClassReservation.objects.create(user=request.user, live_class=live_class, reminder=reminder)
        return Response({"reserved": True, **ClassReservationSerializer(row).data}, status=201)


class ReservationReminderView(APIView):
    permission_classes = [HasCommercialAccess]
    def patch(self, request, class_id):
        reservation = ClassReservation.objects.filter(
            user=request.user, live_class__public_id=class_id
        ).first()
        if not reservation:
            return Response({"detail": "Reserva não encontrada."}, status=404)
        if "reminder" in request.data:
            reservation.reminder = bool(request.data["reminder"])
        else:
            reservation.reminder = not reservation.reminder
        reservation.save(update_fields=["reminder"])
        return Response(ClassReservationSerializer(reservation).data)


class LiveChatView(APIView):
    permission_classes = [HasCommercialAccess]
    def _class(self, request, public_id):
        return visible_classes(request.user).filter(public_id=public_id, publish_status=PublishStatus.PUBLISHED).first()

    def get(self, request, public_id):
        obj = self._class(request, public_id)
        if not obj:
            return Response({"detail": "Aula não encontrada."}, status=404)
        rows = obj.messages.select_related("user").order_by("-id")[:100]
        return Response([self._serialize(m) for m in reversed(rows)])

    def post(self, request, public_id):
        obj = self._class(request, public_id)
        if not obj or obj.status != LiveClass.Status.LIVE:
            return Response({"detail": "Chat indisponível."}, status=409)
        text = serializers.CharField(max_length=500).run_validation(request.data.get("text"))
        row = LiveMessage.objects.create(live_class=obj, user=request.user, text=text)
        return Response(self._serialize(row), status=201)

    @staticmethod
    def _serialize(row):
        return {"id": row.pk, "from": row.user.name or row.user.username, "text": row.text, "createdAt": row.created_at.isoformat()}

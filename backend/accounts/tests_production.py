from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from accounts.models import User, UserProfile
from catalog.models import Exercise, Workout, WorkoutExercise
from live.models import Instructor, LiveClass
from django.utils import timezone


@override_settings(OPENAI_API_KEY="", OPENAI_API_KEYS=[], JWT_COOKIE_SECURE=False)
class ProductionRegressionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(username="student", email="student@example.test", password="Secure-test-123!")
        cls.other = User.objects.create_user(username="other", email="other@example.test", password="Secure-test-123!")
        cls.teacher = User.objects.create_user(username="teacher", role="teacher")
        cls.admin = User.objects.create_user(username="admin", role="admin")
        cls.profile = UserProfile.objects.create(user=cls.student, level="Iniciante", place="Casa", equipment=[], weekly_frequency=2)
        cls.exercise = Exercise.objects.create(public_id="published-test", name="Exercício revisado", reps="10", focus="Geral", created_by=cls.admin)
        cls.workout = Workout.objects.create(public_id="reviewed-test", name="Treino revisado", level="Iniciante", place="Casa", duration_min=20, focus=["Funcional"], equipment=[])
        WorkoutExercise.objects.create(workout=cls.workout, exercise=cls.exercise)
        instructor = Instructor.objects.create(public_id="instr-test", name="Instrutor", specialty="Geral")
        cls.live = LiveClass.objects.create(public_id="live-test", title="Aula", category="Geral", date_label="Hoje", time_label="18:00", duration_min=25, instructor=instructor, level="Iniciante", spots=1, status="live")

    @override_settings(CSRF_TRUSTED_ORIGINS=["https://localhost:5173"])
    def test_cookie_csrf_and_refresh_revocation(self):
        client = APIClient(enforce_csrf_checks=True)
        login_url = "/api/auth/token/"
        credentials = {"username": "student", "password": "Secure-test-123!"}
        self.assertEqual(client.post(login_url, credentials, format="json").status_code, 403)
        csrf = client.get("/api/auth/csrf/").data["csrfToken"]
        res = client.post(
            login_url,
            credentials,
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_ORIGIN="https://localhost:5173",
        )
        self.assertEqual(res.status_code, 200)
        refresh = res.cookies["aster_refresh"].value
        self.assertEqual(client.patch("/api/me/", {"name": "changed"}, format="json").status_code, 403)
        self.assertEqual(client.patch("/api/me/", {"name": "changed"}, format="json", HTTP_X_CSRFTOKEN=csrf).status_code, 200)
        self.assertEqual(client.post("/api/auth/logout/", {}, format="json", HTTP_X_CSRFTOKEN=csrf).status_code, 200)
        client = APIClient()
        self.assertEqual(client.post("/api/auth/token/refresh/", {"refresh": refresh}, format="json").status_code, 401)

    def test_register_unique_email_and_real_password(self):
        client = APIClient()
        response = client.post("/api/auth/register/", {"email": "new@example.test", "name": "New", "password": "Secure-test-123!"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertTrue(User.objects.get(email="new@example.test").check_password("Secure-test-123!"))
        response = client.post("/api/auth/register/", {"email": "NEW@example.test", "name": "Other", "password": "Secure-test-123!"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_teacher_cannot_edit_or_delete_published(self):
        client = APIClient()
        client.force_authenticate(self.teacher)
        self.assertEqual(client.patch("/api/exercises/published-test/", {"name": "Changed"}, format="json").status_code, 403)
        self.assertEqual(client.delete("/api/exercises/published-test/").status_code, 403)
        self.assertEqual(client.delete("/api/workouts/reviewed-test/").status_code, 403)

    def test_reservation_visibility_capacity_and_chat(self):
        client = APIClient()
        client.force_authenticate(self.student)
        reserve = {"classId": "live-test", "reserved": True}
        self.assertEqual(client.post("/api/live/reservations/", reserve, format="json").status_code, 201)
        self.assertEqual(client.post("/api/live/reservations/", reserve, format="json").status_code, 200)
        self.assertEqual(client.post("/api/live/classes/live-test/chat/", {"text": "Olá"}, format="json").status_code, 201)
        client.force_authenticate(self.other)
        self.assertEqual(client.post("/api/live/reservations/", reserve, format="json").status_code, 409)
        self.assertEqual(client.get("/api/live/classes/live-test/chat/").data[0]["text"], "Olá")
        LiveClass.objects.filter(pk=self.live.pk).update(publish_status="draft")
        self.assertEqual(client.post("/api/live/reservations/", reserve, format="json").status_code, 404)
        self.assertEqual(client.get("/api/live/classes/live-test/chat/").status_code, 404)

    def test_schedule_persisted_and_isolated(self):
        client = APIClient()
        client.force_authenticate(self.student)
        response = client.post("/api/assistant/workout-plan/", {}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["source"], "catalog")
        self.assertEqual(response.data["weeklySchedule"][0]["workoutId"], "reviewed-test")
        self.assertEqual(client.get("/api/assistant/workout-plan/").data["weeklySchedule"], response.data["weeklySchedule"])
        client.force_authenticate(self.other)
        self.assertIsNone(client.get("/api/assistant/workout-plan/").data)

    def test_limitation_requires_review_and_revokes_old_schedule(self):
        client = APIClient()
        client.force_authenticate(self.student)
        client.post("/api/assistant/workout-plan/", {}, format="json")
        self.assertEqual(client.patch("/api/me/profile/", {"limitations": "Limitação informada"}, format="json").status_code, 200)
        self.assertIsNone(client.get("/api/assistant/workout-plan/").data)
        res = client.post("/api/assistant/workout-plan/", {}, format="json")
        self.assertEqual(res.data["status"], "needs_review")
        self.assertEqual(res.data["weeklySchedule"], [])

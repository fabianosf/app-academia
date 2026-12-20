from django.core.management.base import BaseCommand
from billing.services import maintenance
from django.core.cache import cache
from django.utils import timezone

class Command(BaseCommand):
    help = "Atualiza inadimplência e gera lembretes de vencimento sem duplicatas."
    def handle(self, *args, **options):
        maintenance()
        cache.set("billing:maintenance_heartbeat", timezone.now().isoformat(), 4200)
        self.stdout.write("Manutenção de assinaturas concluída.")

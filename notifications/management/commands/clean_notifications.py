from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from notifications.models import Notification

class Command(BaseCommand):
    help = "Menghapus notifikasi yang sudah dibaca lebih dari 1 hari yang lalu."

    def handle(self, *args, **options):
        # tentuin batas waktu (waktu saat ini dikurangi 3 hari)
        batas_waktu = timezone.now() - timedelta(days=3)
        # cari notifikasi yang is_read=True dan read_at lebih lama dari batas waktu, lalu hapus
        deleted_count, _ = Notification.objects.filter(
            is_read=True,
            read_at__lte=batas_waktu
        ).delete()
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from notifications import telegram
from notifications.models import Notification
from reports.models import Report

THRESHOLDS = {
    7: Notification.NotifType.D7,
    5: Notification.NotifType.D5,
    3: Notification.NotifType.D3,
    2: Notification.NotifType.D2,
    1: Notification.NotifType.D1,
}


class Command(BaseCommand):

    help = "Check report deadlines and send web + email notifications for H-7/5/3/2/1."

    def handle(self, *args, **options):
        from accounts.models import User
        today = timezone.localdate()
        active_reports = Report.objects.exclude(status=Report.Status.DONE).select_related("entity", "pic")

        reports_to_notify = []
        for report in active_reports:
            days_left = (report.deadline_next - today).days
            if days_left in THRESHOLDS or days_left < 0:
                reports_to_notify.append((report, days_left))

        if not reports_to_notify:
            self.stdout.write(self.style.SUCCESS("Selesai. Tidak ada laporan yang mendekati deadline."))
            return

        # recap message
        email_body = "Berikut adalah daftar laporan yang mendekati deadline atau sudah lewat deadline:\n\n"
        for report, days_left in reports_to_notify:
            if days_left < 0:
                status_str = f"LEWAT DEADLINE {abs(days_left)} HARI"
            else:
                status_str = f"H-{days_left}"
            email_body += f"- {report.nama_laporan} ({report.entity.code if report.entity else '-'}) | Deadline: {report.deadline_next.strftime('%d/%m/%Y')} | Status: {status_str}\n"

        email_body += "\nSilakan login ke Dompet Kilat untuk menindaklanjuti."
        users = User.objects.filter(is_active=True)
        created_count = 0

        for user in users:
            # in-app web notifications
            for report, days_left in reports_to_notify:
                notif_type = Notification.NotifType.OVERDUE if days_left < 0 else THRESHOLDS[days_left]
                if days_left < 0:
                    msg = f"Laporan '{report.nama_laporan}' sudah melewati deadline {abs(days_left)} hari."
                else:
                    msg = f"Laporan '{report.nama_laporan}' jatuh tempo dalam {days_left} hari."
                
                notif, created = Notification.objects.get_or_create(
                    report=report, user=user, notif_type=notif_type, channel=Notification.Channel.WEB,
                    defaults={"message": msg},
                )
                if created:
                    created_count += 1

            # send email blast
            send_mail(
                subject=f"[Dompet Kilat] Rekap Deadline Laporan",
                message=(f"Halo {user.get_full_name() or user.username},\n\n{email_body}"),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=True,
            )
            created_count += 1

        telegram_sent = self._notify_telegram(reports_to_notify)

        self.stdout.write(self.style.SUCCESS(
            f"Selesai. Notifikasi web dan email blast berhasil dikirim ke {users.count()} pengguna. "
            f"Telegram: {telegram_sent} topic."
        ))

    def _notify_telegram(self, reports_to_notify):
        """Kirim rekap ke grup Telegram, satu pesan per topic divisi.

        Email dikirim per pengguna; Telegram justru dikelompokkan per divisi
        supaya tiap tim hanya membaca laporannya sendiri di topic-nya, bukan
        menerima blast berisi laporan divisi lain.
        """
        if not telegram.is_configured():
            return 0

        # Kelompokkan berdasarkan topic tujuan, bukan per entity, supaya divisi
        # yang berbagi topic (Collection & Credit -> Operational) tetap
        # tergabung dalam satu pesan.
        by_topic = {}
        for report, days_left in reports_to_notify:
            code = report.entity.code if report.entity else None
            by_topic.setdefault(telegram.topic_for_entity(code), []).append((report, days_left))

        sent = 0
        for thread_id, items in by_topic.items():
            # Yang paling mendesak di atas: overdue dulu, lalu deadline terdekat.
            items.sort(key=lambda it: it[1])

            baris = []
            for report, days_left in items:
                if days_left < 0:
                    status = f"⚠️ LEWAT {abs(days_left)} HARI"
                elif days_left == 0:
                    status = "🔴 HARI INI"
                else:
                    status = f"H-{days_left}"
                pic = getattr(report.pic, "get_full_name", lambda: None)() or getattr(report.pic, "username", None)
                divisi = report.entity.code if report.entity else "-"
                baris.append(
                    f"• <b>{report.nama_laporan}</b> ({divisi})\n"
                    f"  Deadline: {report.deadline_next.strftime('%d/%m/%Y')} — {status}"
                    + (f"\n  PIC: {pic}" if pic else "")
                )

            teks = (
                "🔔 <b>Pengingat Deadline Laporan</b>\n\n"
                + "\n".join(baris)
                + "\n\nhttps://reminder.dompetkilat.id/"
            )

            if telegram.send_message(teks, thread_id=thread_id):
                sent += 1

        return sent

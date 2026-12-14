from django.core.management.base import BaseCommand

from core.models import SandboxNote


class Command(BaseCommand):
    help = "清理沙盒（谷口黑板）中超过 24 小时的内容，建议通过 cron 每小时运行一次。"

    def handle(self, *args, **options):
        deleted = SandboxNote.purge_expired()
        self.stdout.write(self.style.SUCCESS(f"沙盒清理完成：共擦除 {deleted} 条超时留言。"))

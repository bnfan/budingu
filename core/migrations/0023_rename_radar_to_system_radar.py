from django.db import migrations


def rename_radar_user(apps, schema_editor):
    User = apps.get_model("core", "User")
    if User.objects.filter(username="radar").exists() and not User.objects.filter(username="system_radar").exists():
        User.objects.filter(username="radar").update(username="system_radar")


def revert_radar_user(apps, schema_editor):
    User = apps.get_model("core", "User")
    if User.objects.filter(username="system_radar").exists() and not User.objects.filter(username="radar").exists():
        User.objects.filter(username="system_radar").update(username="radar")


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0022_post_and_comment_edited_at"),
    ]

    operations = [
        migrations.RunPython(rename_radar_user, revert_radar_user),
    ]

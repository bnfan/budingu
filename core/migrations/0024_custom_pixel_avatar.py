from django.db import migrations, models

from core.avatar import default_avatar_for_seed


def populate_default_avatars(apps, schema_editor):
    User = apps.get_model("core", "User")
    for user in User.objects.all():
        if not user.avatar_config:
            if user.username == "system_radar":
                user.avatar_config = {
                    "bg": "night",
                    "skin": "robot",
                    "hair": "bald",
                    "hair_color": "silver",
                    "eyes": "sparkle",
                    "mouth": "calm",
                    "shirt": "navy",
                    "accessory": "none",
                }
            else:
                user.avatar_config = default_avatar_for_seed(user.username)
            user.save(update_fields=["avatar_config"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0023_rename_radar_to_system_radar"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="avatar_config",
            field=models.JSONField(blank=True, default=dict, verbose_name="16×16 像素头像配置"),
        ),
        migrations.RunPython(populate_default_avatars, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="user",
            name="pixel_icon",
        ),
    ]

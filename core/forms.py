import json
import re

from django import forms
from django.conf import settings
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone

from .avatar import normalize_avatar_config
from .models import (
    Comment,
    InviteCode,
    KnockRequest,
    Post,
    ProjectTree,
    SandboxNote,
    TreeNote,
    User,
    email_is_registered,
)
from .trees import LIVE_TREE_STAGE_CHOICES, TREE_SPECIES_CHOICES, is_mystic_species


class _TreeChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj: ProjectTree) -> str:
        return f"{obj.name}（{obj.get_stage_display()}）"


class PostForm(forms.ModelForm):
    kind = forms.ChoiceField(
        choices=Post.KIND_CHOICES,
        required=False,
        initial=Post.KIND_DISCUSS,
        label="帖子类型",
    )
    human_confirm = forms.BooleanField(
        required=True,
        label="我确认这篇帖子不是直接粘贴的 AI 生成文",
        error_messages={"required": "发帖前请确认这篇帖子不是直接粘贴的 AI 生成文。"},
    )
    tree = _TreeChoiceField(
        queryset=ProjectTree.objects.none(),
        required=False,
        empty_label="不关联项目树",
        label="关联到我的树（选填）",
    )

    class Meta:
        model = Post
        fields = ["kind", "title", "body_md", "url", "tree"]
        widgets = {
            "kind": forms.Select(),
            "title": forms.TextInput(
                attrs={
                    "maxlength": 30,
                    "placeholder": "用一句清晰的话概括你要分享的益智游戏、关卡设计或卡关问题（最多 30 字）",
                }
            ),
            "body_md": forms.Textarea(
                attrs={
                    "rows": 9,
                    "placeholder": (
                        "支持 Markdown 与 ||防剧透遮罩||（至少 30 字）。欢迎分享：\n"
                        "· 你正在开发的 Web 益智游戏 Demo 求试玩与拍砖；\n"
                        "· 关卡设计拆解、谜题灵感、AI 验关或开发踩坑复盘；\n"
                        "· 冷门益智神作评测安利，或用 ||遮罩|| 写出的无剧透渐进提示。"
                    ),
                }
            ),
            "url": forms.URLInput(attrs={"placeholder": "https://...（选填，例如 Web 试玩地址、itch.io 或参考文章）"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None and getattr(user, "is_authenticated", False) and (
            user.is_creator or user.is_staff or user.is_superuser
        ):
            qs = ProjectTree.objects.filter(owner=user).order_by("-stage_updated_at", "-created_at")
            if qs.exists():
                self.fields["tree"].queryset = qs
            else:
                self.fields.pop("tree", None)
        else:
            self.fields.pop("tree", None)

    def clean_kind(self):
        return (self.cleaned_data.get("kind") or "").strip() or Post.KIND_DISCUSS

    def clean_title(self):
        title = (self.cleaned_data.get("title") or "").strip()
        if not title:
            raise forms.ValidationError("请填写帖子标题。")
        if len(title) > 30:
            raise forms.ValidationError(f"标题请精简到 30 字以内（当前 {len(title)} 字）。")
        return title

    def clean_body_md(self):
        body = (self.cleaned_data.get("body_md") or "").strip()
        min_chars = getattr(settings, "POST_MIN_BODY_CHARS", 30)
        if not body:
            raise forms.ValidationError("请填写正文内容，不支持纯裸链接发帖。")
        if len(body) < min_chars:
            raise forms.ValidationError(
                f"正文请至少写满 {min_chars} 个字，补充一下你的亲身实践、背景或思考吧（当前 {len(body)} 字）。"
            )
        return body


class PostEditForm(forms.ModelForm):
    kind = forms.ChoiceField(
        choices=Post.KIND_CHOICES,
        required=False,
        label="帖子类型",
    )
    tree = _TreeChoiceField(
        queryset=ProjectTree.objects.none(),
        required=False,
        empty_label="不关联项目树",
        label="关联到我的树（选填）",
    )

    class Meta:
        model = Post
        fields = ["kind", "title", "body_md", "url", "tree"]
        widgets = PostForm.Meta.widgets

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        owner = user or (self.instance.author if self.instance and self.instance.pk else None)
        if owner is not None:
            qs = ProjectTree.objects.filter(owner=owner).order_by("-stage_updated_at", "-created_at")
            if qs.exists():
                self.fields["tree"].queryset = qs
            else:
                self.fields.pop("tree", None)
        else:
            self.fields.pop("tree", None)

    def clean_kind(self):
        return (self.cleaned_data.get("kind") or "").strip() or (
            self.instance.kind if self.instance and self.instance.pk else Post.KIND_DISCUSS
        )

    def clean_title(self):
        return PostForm.clean_title(self)

    def clean_body_md(self):
        return PostForm.clean_body_md(self)


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["body_md"]
        widgets = {
            "body_md": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "写点有帮助的回复（支持 Markdown，涉及谜题答案请用 ||剧透内容|| 遮罩）……",
                }
            )
        }

    def clean_body_md(self):
        body = (self.cleaned_data.get("body_md") or "").strip()
        if not body:
            raise forms.ValidationError("评论内容不能为空。")
        return body


class KnockRequestForm(forms.ModelForm):
    class Meta:
        model = KnockRequest
        fields = ["email", "profile_url", "intro"]
        widgets = {
            "email": forms.EmailInput(attrs={"placeholder": "用于接收邀请码"}),
            "profile_url": forms.TextInput(attrs={"placeholder": "你的益智小游戏试玩链接、itch.io、GitHub 或社媒账号（选填）"}),
            "intro": forms.Textarea(
                attrs={
                    "rows": 4,
                    "maxlength": 200,
                    "placeholder": "不用贴简历，聊聊你最喜欢的一两款益智解谜游戏，或者你正在构思/开发的小游戏点子吧。",
                }
            ),
        }

    def clean_intro(self):
        value = (self.cleaned_data.get("intro") or "").strip()
        if len(value) < 15:
            raise forms.ValidationError(
                f"请至少写满 15 个字，简单介绍一下你最近在折腾什么吧（当前 {len(value)} 字）。"
            )
        if len(value) > 200:
            raise forms.ValidationError(f"请精简到 200 个字以内（当前 {len(value)} 字）。")
        return value


USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9]{3,15}$")


class InviteRegisterForm(UserCreationForm):
    role = forms.ChoiceField(
        choices=User.ROLE_CHOICES,
        required=False,
        initial=User.ROLE_CREATOR,
        label="选择你的社区身份（注册后不可切换）",
    )
    invite_code = forms.CharField(
        max_length=32,
        required=True,
        label="邀请码",
        widget=forms.TextInput(attrs={"placeholder": "例如 BDG-XXXX-XXXX"}),
    )
    username = forms.CharField(
        min_length=3,
        max_length=150,
        label="用户 ID（公开显示与登录用，请勿填邮箱）",
        widget=forms.TextInput(
            attrs={
                "placeholder": "例如：bud、puzzle99（3–15 位英文字母或数字）",
                "pattern": "[A-Za-z0-9]{3,15}",
                "minlength": 3,
                "maxlength": 15,
                "autocomplete": "off",
            }
        ),
        error_messages={
            "required": "请填写用户 ID。",
            "min_length": "用户 ID 至少需要 3 个字符。",
            "max_length": "用户 ID 最多 15 个字符。",
        },
    )
    email = forms.EmailField(
        required=True,
        label="邮箱（用于找回密码）",
        widget=forms.EmailInput(attrs={"placeholder": "用于找回密码"}),
        error_messages={"required": "请填写常用邮箱，用于找回密码。"},
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("role", "username", "email")

    def __init__(self, *args, open_registration: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.open_registration = open_registration
        self._invite_obj = None
        # Allow role-dependent validation in clean(): Creator always requires a code,
        # while Player only requires a code when open_registration is disabled.
        self.fields["invite_code"].required = False
        self.fields["invite_code"].label = "邀请码（种树人必填 · 试玩官选填）"
        self.fields["invite_code"].widget.attrs["placeholder"] = "种树人必填 BDG-XXXX-XXXX；试玩官选填"

    def clean_role(self):
        raw = (self.cleaned_data.get("role") or "").strip()
        if not raw:
            return User.ROLE_CREATOR
        if raw not in (User.ROLE_CREATOR, User.ROLE_PLAYER):
            raise forms.ValidationError("请选择有效的社区身份（种树人或试玩官）。")
        return raw

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()
        if "@" in username:
            raise forms.ValidationError(
                "用户 ID 会公开显示在主页与发帖中，请勿使用邮箱，请另起一个 3–15 位的英文/数字 ID。"
            )
        if len(username) > 15:
            raise forms.ValidationError("用户 ID 最多 15 个字符，仅支持 3–15 位英文字母和数字。")
        if not USERNAME_PATTERN.match(username):
            raise forms.ValidationError(
                "用户 ID 仅支持 3–15 位英文字母和数字，请勿包含符号或空格。"
            )
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("该用户 ID 已被使用，请换一个。")
        return username

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if email_is_registered(email):
            raise forms.ValidationError("该邮箱已被其他账号注册，请直接登录或更换常用邮箱。")
        return email

    def clean_invite_code(self):
        raw_code = (self.cleaned_data.get("invite_code") or "").strip().upper()
        if not raw_code:
            self._invite_obj = None
            return ""
        try:
            invite = InviteCode.objects.get(code=raw_code)
        except InviteCode.DoesNotExist as exc:
            raise forms.ValidationError("邀请码不存在，请核对后再试。") from exc
        if not invite.is_valid:
            raise forms.ValidationError("该邀请码已被使用或已过期。")
        self._invite_obj = invite
        return raw_code

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role") or User.ROLE_CREATOR
        invite_code = cleaned.get("invite_code") or ""
        if not invite_code and "invite_code" not in self.errors:
            if role == User.ROLE_CREATOR:
                self.add_error(
                    "invite_code",
                    "种树人实行审核邀请制，必须填写邀请码；如暂无邀请码，请先前往「敲门入谷」提交申请。",
                )
            elif not self.open_registration:
                self.add_error("invite_code", "当前暂未开放自由注册，请填写邀请码。")
        return cleaned


class ProfileEditForm(forms.ModelForm):
    avatar_config = forms.CharField(
        required=False,
        widget=forms.HiddenInput(),
    )
    working_on = forms.CharField(
        max_length=30,
        required=True,
        label="最近在折腾（必填，4–30 字）",
        widget=forms.TextInput(attrs={"maxlength": 30, "placeholder": "例如：用 AI 做一个极简记账工具"}),
        error_messages={
            "required": "请用一句话写下你最近在折腾什么（4–30 字）。",
            "max_length": "请精简到 30 个字以内。",
        },
    )

    class Meta:
        model = User
        fields = [
            "avatar_config",
            "working_on",
            "website_url",
            "showcase_name",
            "showcase_tagline",
            "showcase_url",
        ]
        widgets = {
            "website_url": forms.URLInput(attrs={"placeholder": "GitHub、个人博客、X 或作品主页，例如 https://..."}),
            "showcase_name": forms.TextInput(attrs={"placeholder": "例如：BudNotes"}),
            "showcase_tagline": forms.TextInput(attrs={"placeholder": "一句话介绍这个作品解决什么问题（可选）"}),
            "showcase_url": forms.URLInput(attrs={"placeholder": "https://yourproduct.com（可选）"}),
        }

    def __init__(self, *args, can_showcase: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.can_showcase = can_showcase
        if self.instance and self.instance.pk:
            self.initial["avatar_config"] = json.dumps(
                self.instance.normalized_avatar_config,
                ensure_ascii=False,
            )
            if self.instance.is_player:
                self.fields["working_on"].label = "最近在玩什么益智游戏（必填，4–30 字）"
                self.fields["working_on"].widget.attrs["placeholder"] = "例如：刚通关 Baba Is You，爱玩极简逻辑推箱"
            else:
                self.fields["working_on"].label = "最近在打磨什么益智游戏（必填，4–30 字）"
                self.fields["working_on"].widget.attrs["placeholder"] = "例如：用 Web 写一个只有 1 条规则的极简解谜"
        if not can_showcase:
            for field_name in ("showcase_name", "showcase_tagline", "showcase_url"):
                self.fields.pop(field_name, None)

    def clean_avatar_config(self):
        raw = self.cleaned_data.get("avatar_config")
        seed = self.instance.username if self.instance and self.instance.pk else ""
        return normalize_avatar_config(raw, seed=seed)

    def clean_working_on(self):
        value = (self.cleaned_data.get("working_on") or "").strip()
        if len(value) < 4:
            raise forms.ValidationError("请至少写满 4 个字，让大家知道你最近在折腾什么。")
        return value

    def clean(self):
        cleaned = super().clean()
        if self.can_showcase:
            name = (cleaned.get("showcase_name") or "").strip()
            tagline = (cleaned.get("showcase_tagline") or "").strip()
            url = (cleaned.get("showcase_url") or "").strip()
            cleaned["showcase_name"] = name
            cleaned["showcase_tagline"] = tagline
            cleaned["showcase_url"] = url
            if (tagline or url) and not name:
                self.add_error("showcase_name", "填写作品简介或链接时，请同时填写作品名称。")
        return cleaned


class SandboxNoteForm(forms.ModelForm):
    class Meta:
        model = SandboxNote
        fields = ["title", "body_md"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "可选标题，例如：新人报到 / Markdown 排版测试"}),
            "body_md": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "在谷口黑板上随便写点什么：自我介绍、测试代码块、或一个刚冒出来的点子（24 小时后自动擦除）……",
                }
            ),
        }


class ProjectTreePlantForm(forms.ModelForm):
    url_locked = forms.BooleanField(
        required=False,
        initial=False,
        label="对外隐藏试玩链接（加锁保密，仅自己可见真实地址）",
    )
    started_on = forms.DateField(
        required=True,
        initial=timezone.localdate,
        label="播种 · 启动日期",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": "请选择作品的播种 · 启动日期。"},
    )
    species = forms.ChoiceField(
        choices=TREE_SPECIES_CHOICES,
        initial="maple",
        label="选择树种",
    )
    stage = forms.ChoiceField(
        choices=LIVE_TREE_STAGE_CHOICES,
        initial=ProjectTree.STAGE_SEED,
        label="当前生命阶段",
    )
    genre = forms.ChoiceField(
        choices=ProjectTree.GENRE_CHOICES,
        required=False,
        initial=ProjectTree.GENRE_LOGIC,
        label="益智类型",
    )
    play_mode = forms.ChoiceField(
        choices=ProjectTree.PLAY_MODE_CHOICES,
        required=False,
        initial=ProjectTree.PLAY_WEB_EXTERNAL,
        label="游玩方式",
    )
    difficulty = forms.ChoiceField(
        choices=ProjectTree.DIFFICULTY_CHOICES,
        required=False,
        initial=ProjectTree.DIFFICULTY_MEDIUM,
        label="烧脑程度",
    )
    source_kind = forms.ChoiceField(
        choices=ProjectTree.SOURCE_CHOICES,
        required=False,
        initial=ProjectTree.SOURCE_ORIGINAL,
        label="来源类型",
    )
    play_slug = forms.SlugField(
        required=False,
        max_length=40,
        label="站内直玩标识（仅管理员/自托管 Web 游戏使用）",
        widget=forms.TextInput(attrs={"placeholder": "例如：flip-grid（对应 static/games/flip-grid/index.html）"}),
    )
    note = forms.CharField(
        required=False,
        max_length=140,
        label="种树寄语（选填）",
        widget=forms.TextInput(
            attrs={"placeholder": "例如：刚跑通前 5 关核心规则，欢迎试玩官来测难度曲线"}
        ),
    )

    class Meta:
        model = ProjectTree
        fields = [
            "name",
            "tagline",
            "genre",
            "play_mode",
            "difficulty",
            "source_kind",
            "url",
            "play_slug",
            "url_locked",
            "started_on",
            "species",
            "stage",
        ]
        widgets = {
            "name": forms.TextInput(
                attrs={"maxlength": 20, "placeholder": "例如：折叠回廊 / 极简推箱 v0.2"}
            ),
            "tagline": forms.TextInput(
                attrs={"maxlength": 60, "placeholder": "用一句话讲清楚核心规则与好玩之处"}
            ),
            "url": forms.URLInput(
                attrs={"placeholder": "https://...（选填，浏览器试玩地址、itch.io 或 Steam 页）"}
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        today_str = timezone.localdate().isoformat()
        self.fields["started_on"].widget.attrs["max"] = today_str
        if not self.is_bound and not self.initial.get("started_on"):
            self.initial["started_on"] = today_str
        is_staff = bool(user and (user.is_staff or user.is_superuser))
        can_curate = is_staff or bool(user and user.tier_level >= 2)
        if not is_staff:
            self.fields.pop("play_slug", None)
        if not can_curate:
            self.fields.pop("source_kind", None)

    def clean_name(self):
        value = (self.cleaned_data.get("name") or "").strip()
        if not value:
            raise forms.ValidationError("请填写作品名称。")
        return value

    def clean_tagline(self):
        value = (self.cleaned_data.get("tagline") or "").strip()
        if not value:
            raise forms.ValidationError("请用一句话介绍这个作品的玩法亮点。")
        return value

    def clean_genre(self):
        return (self.cleaned_data.get("genre") or "").strip() or ProjectTree.GENRE_LOGIC

    def clean_play_mode(self):
        return (self.cleaned_data.get("play_mode") or "").strip() or ProjectTree.PLAY_WEB_EXTERNAL

    def clean_difficulty(self):
        return (self.cleaned_data.get("difficulty") or "").strip() or ProjectTree.DIFFICULTY_MEDIUM

    def clean_source_kind(self):
        return (self.cleaned_data.get("source_kind") or "").strip() or ProjectTree.SOURCE_ORIGINAL

    def clean_started_on(self):
        value = self.cleaned_data.get("started_on")
        if value and value > timezone.localdate():
            raise forms.ValidationError("播种 · 启动日期不能晚于今天。")
        return value

    def clean_note(self):
        return (self.cleaned_data.get("note") or "").strip()

    def clean(self):
        cleaned = super().clean()
        if is_mystic_species(cleaned.get("species") or ""):
            cleaned["url_locked"] = True
        return cleaned


class ProjectTreeEditForm(forms.ModelForm):
    url_locked = forms.BooleanField(
        required=False,
        label="对外隐藏试玩链接（加锁保密，仅自己可见真实地址）",
    )
    started_on = forms.DateField(
        required=True,
        label="播种 · 启动日期",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": "请选择作品的播种 · 启动日期。"},
    )
    species = forms.ChoiceField(
        choices=TREE_SPECIES_CHOICES,
        label="选择树种",
    )
    genre = forms.ChoiceField(
        choices=ProjectTree.GENRE_CHOICES,
        required=False,
        label="益智类型",
    )
    play_mode = forms.ChoiceField(
        choices=ProjectTree.PLAY_MODE_CHOICES,
        required=False,
        label="游玩方式",
    )
    difficulty = forms.ChoiceField(
        choices=ProjectTree.DIFFICULTY_CHOICES,
        required=False,
        label="烧脑程度",
    )
    source_kind = forms.ChoiceField(
        choices=ProjectTree.SOURCE_CHOICES,
        required=False,
        label="来源类型",
    )
    play_slug = forms.SlugField(
        required=False,
        max_length=40,
        label="站内直玩标识（仅管理员/自托管 Web 游戏使用）",
        widget=forms.TextInput(attrs={"placeholder": "例如：flip-grid"}),
    )

    class Meta:
        model = ProjectTree
        fields = [
            "name",
            "tagline",
            "genre",
            "play_mode",
            "difficulty",
            "source_kind",
            "url",
            "play_slug",
            "url_locked",
            "started_on",
            "species",
        ]
        widgets = ProjectTreePlantForm.Meta.widgets

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["started_on"].widget.attrs["max"] = timezone.localdate().isoformat()
        if not self.is_bound and self.instance and self.instance.pk:
            if self.instance.started_on:
                self.initial["started_on"] = self.instance.started_on.isoformat()
            if self.instance.is_mystic:
                self.initial["url_locked"] = True
        is_staff = bool(user and (user.is_staff or user.is_superuser))
        can_curate = is_staff or bool(user and user.tier_level >= 2)
        if not is_staff:
            self.fields.pop("play_slug", None)
        if not can_curate:
            self.fields.pop("source_kind", None)

    def clean_name(self):
        return ProjectTreePlantForm.clean_name(self)

    def clean_tagline(self):
        return ProjectTreePlantForm.clean_tagline(self)

    def clean_genre(self):
        return (self.cleaned_data.get("genre") or "").strip() or (
            self.instance.genre if self.instance and self.instance.pk else ProjectTree.GENRE_LOGIC
        )

    def clean_play_mode(self):
        return (self.cleaned_data.get("play_mode") or "").strip() or (
            self.instance.play_mode if self.instance and self.instance.pk else ProjectTree.PLAY_WEB_EXTERNAL
        )

    def clean_difficulty(self):
        return (self.cleaned_data.get("difficulty") or "").strip() or (
            self.instance.difficulty if self.instance and self.instance.pk else ProjectTree.DIFFICULTY_MEDIUM
        )

    def clean_source_kind(self):
        return (self.cleaned_data.get("source_kind") or "").strip() or (
            self.instance.source_kind if self.instance and self.instance.pk else ProjectTree.SOURCE_ORIGINAL
        )

    def clean_started_on(self):
        return ProjectTreePlantForm.clean_started_on(self)

    def clean(self):
        cleaned = super().clean()
        if is_mystic_species(cleaned.get("species") or ""):
            cleaned["url_locked"] = True
        return cleaned


class ProjectTreeStageForm(forms.Form):
    stage = forms.ChoiceField(
        choices=LIVE_TREE_STAGE_CHOICES,
        label="当前生命阶段",
    )
    note = forms.CharField(
        required=False,
        max_length=140,
        label="生长笔记 / 里程碑（选填）",
        widget=forms.TextInput(
            attrs={"placeholder": "例如：正式上线第一版，收到第一位陌生用户反馈"}
        ),
    )

    def clean_note(self):
        return (self.cleaned_data.get("note") or "").strip()


class ProjectTreeArchiveForm(forms.Form):
    archived_on = forms.DateField(
        required=True,
        label="枯木 · 归档日期",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": "请选择枯木 · 归档日期。"},
    )
    epitaph = forms.CharField(
        required=False,
        max_length=200,
        label="枯木寄语 / 复盘（选填，最多 200 字）",
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "maxlength": 200,
                "placeholder": "留下一句真实的复盘吧：比如为什么停更、踩了什么坑、这次折腾最大的收获是什么……",
            }
        ),
    )
    confirm_archive = forms.BooleanField(
        required=True,
        label="我确认将这棵树永久归档为「枯木 · 归档」（不可撤销，归档后即可种下一棵新树）",
        error_messages={"required": "请先勾选确认归档。"},
    )

    def __init__(self, *args, tree: ProjectTree | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tree = tree
        today = timezone.localdate()
        self.fields["archived_on"].widget.attrs["max"] = today.isoformat()
        if tree is not None:
            self.fields["archived_on"].widget.attrs["min"] = tree.archive_unlock_date.isoformat()
        if not self.is_bound and not self.initial.get("archived_on"):
            self.initial["archived_on"] = today.isoformat()

    def clean_archived_on(self):
        value = self.cleaned_data.get("archived_on")
        if not value:
            return value
        today = timezone.localdate()
        if value > today:
            raise forms.ValidationError("枯木 · 归档日期不能晚于今天。")
        if self.tree is not None:
            min_days = self.tree.min_archive_days
            if (value - self.tree.started_on).days < min_days:
                raise forms.ValidationError(
                    f"枯木 · 归档日期必须大于等于播种 · 启动日期（{self.tree.started_on:%Y-%m-%d}）至少 {min_days} 天"
                    f"（最早可归档日期：{self.tree.archive_unlock_date:%Y-%m-%d}）。"
                )
        return value

    def clean_epitaph(self):
        return (self.cleaned_data.get("epitaph") or "").strip()


class TreeNoteForm(forms.ModelForm):
    class Meta:
        model = TreeNote
        fields = ["body_md"]
        widgets = {
            "body_md": forms.Textarea(
                attrs={
                    "rows": 3,
                    "maxlength": 300,
                    "placeholder": "玩到了哪一关？最让你眼前一亮的顿悟瞬间是什么？在哪里卡壳或差点弃坑？（支持 Markdown 与 ||防剧透||，最多 300 字）",
                }
            )
        }

    def clean_body_md(self):
        body = (self.cleaned_data.get("body_md") or "").strip()
        if not body:
            raise forms.ValidationError("树下留言不能为空。")
        if len(body) > 300:
            raise forms.ValidationError(f"树下留言请精简到 300 字以内（当前 {len(body)} 字）。")
        return body

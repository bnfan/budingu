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
        fields = ["title", "body_md", "url", "tree"]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "maxlength": 30,
                    "placeholder": "用一句清晰的人话概括你要分享或讨论的内容（最多 30 字）",
                }
            ),
            "body_md": forms.Textarea(
                attrs={
                    "rows": 9,
                    "placeholder": (
                        "支持 Markdown（至少 30 字）。欢迎分享：\n"
                        "· 你亲手做出来的小工具、小游戏、小网站（哪怕还在早期）；\n"
                        "· 亲身踩过的坑、设计细节、真实复盘或变现心得；\n"
                        "· AI 回答不好、需要真人实战经验帮你权衡的问题。"
                    ),
                }
            ),
            "url": forms.URLInput(attrs={"placeholder": "https://...（选填，例如项目主页、GitHub 仓库或参考资料）"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None and getattr(user, "is_authenticated", False):
            qs = ProjectTree.objects.filter(owner=user).order_by("-stage_updated_at", "-created_at")
            if qs.exists():
                self.fields["tree"].queryset = qs
            else:
                self.fields.pop("tree", None)
        else:
            self.fields.pop("tree", None)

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
    tree = _TreeChoiceField(
        queryset=ProjectTree.objects.none(),
        required=False,
        empty_label="不关联项目树",
        label="关联到我的树（选填）",
    )

    class Meta:
        model = Post
        fields = ["title", "body_md", "url", "tree"]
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
                    "placeholder": "写点有帮助的回复（支持 Markdown）……",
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
            "profile_url": forms.TextInput(attrs={"placeholder": "你的作品链接、GitHub、itch.io、个人博客或社媒账号（选填）"}),
            "intro": forms.Textarea(
                attrs={
                    "rows": 4,
                    "maxlength": 200,
                    "placeholder": "不用贴简历，聊聊你手头正在折腾的小项目、一个准备开工的怪念头，或者最近让你眼前一亮的小作品吧。",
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


USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,19}$")


class InviteRegisterForm(UserCreationForm):
    invite_code = forms.CharField(
        max_length=32,
        label="邀请码",
        widget=forms.TextInput(attrs={"placeholder": "例如 BDG-XXXX-XXXX"}),
    )
    username = forms.CharField(
        min_length=3,
        max_length=20,
        label="用户 ID（公开显示与登录用，请勿填邮箱）",
        widget=forms.TextInput(
            attrs={
                "placeholder": "例如：bud、dev_chen（3–20 位英文/数字/_/-）",
                "pattern": "[A-Za-z0-9][A-Za-z0-9_-]{2,19}",
                "minlength": 3,
                "maxlength": 20,
                "autocomplete": "off",
            }
        ),
        error_messages={
            "required": "请填写用户 ID。",
            "min_length": "用户 ID 至少需要 3 个字符。",
            "max_length": "用户 ID 最多 20 个字符。",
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
        fields = ("username", "email")

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()
        if "@" in username:
            raise forms.ValidationError(
                "用户 ID 会公开显示在主页与发帖中，请勿使用邮箱，请另起一个 3–20 位的英文/数字 ID。"
            )
        if not USERNAME_PATTERN.match(username):
            raise forms.ValidationError(
                "用户 ID 须为 3–20 位英文字母、数字、下划线（_）或短横线（-），且须以字母或数字开头。"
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
        raw_code = self.cleaned_data["invite_code"].strip().upper()
        try:
            invite = InviteCode.objects.get(code=raw_code)
        except InviteCode.DoesNotExist as exc:
            raise forms.ValidationError("邀请码不存在，请核对后再试。") from exc
        if not invite.is_valid:
            raise forms.ValidationError("该邀请码已被使用或已过期。")
        self._invite_obj = invite
        return raw_code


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
        label="对外隐藏项目链接（加锁保密，仅自己可见真实地址）",
    )
    started_on = forms.DateField(
        required=True,
        initial=timezone.localdate,
        label="播种 · 启动日期",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": "请选择项目的播种 · 启动日期。"},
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
    note = forms.CharField(
        required=False,
        max_length=140,
        label="种树寄语（选填）",
        widget=forms.TextInput(
            attrs={"placeholder": "例如：刚买好域名，准备用周末写出第一个可用原型"}
        ),
    )

    class Meta:
        model = ProjectTree
        fields = ["name", "tagline", "url", "url_locked", "started_on", "species", "stage"]
        widgets = {
            "name": forms.TextInput(
                attrs={"maxlength": 20, "placeholder": "例如：布丁谷 / BudCLI"}
            ),
            "tagline": forms.TextInput(
                attrs={"maxlength": 60, "placeholder": "用一句话讲清楚这个项目解决什么问题"}
            ),
            "url": forms.URLInput(
                attrs={"placeholder": "https://...（选填，官网、Demo 或 GitHub 仓库）"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today_str = timezone.localdate().isoformat()
        self.fields["started_on"].widget.attrs["max"] = today_str
        if not self.is_bound and not self.initial.get("started_on"):
            self.initial["started_on"] = today_str

    def clean_name(self):
        value = (self.cleaned_data.get("name") or "").strip()
        if not value:
            raise forms.ValidationError("请填写项目名称。")
        return value

    def clean_tagline(self):
        value = (self.cleaned_data.get("tagline") or "").strip()
        if not value:
            raise forms.ValidationError("请用一句话介绍这个项目。")
        return value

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
        label="对外隐藏项目链接（加锁保密，仅自己可见真实地址）",
    )
    started_on = forms.DateField(
        required=True,
        label="播种 · 启动日期",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": "请选择项目的播种 · 启动日期。"},
    )
    species = forms.ChoiceField(
        choices=TREE_SPECIES_CHOICES,
        label="选择树种",
    )

    class Meta:
        model = ProjectTree
        fields = ["name", "tagline", "url", "url_locked", "started_on", "species"]
        widgets = ProjectTreePlantForm.Meta.widgets

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["started_on"].widget.attrs["max"] = timezone.localdate().isoformat()
        if not self.is_bound and self.instance and self.instance.pk:
            if self.instance.started_on:
                self.initial["started_on"] = self.instance.started_on.isoformat()
            if self.instance.is_mystic:
                self.initial["url_locked"] = True

    def clean_name(self):
        return ProjectTreePlantForm.clean_name(self)

    def clean_tagline(self):
        return ProjectTreePlantForm.clean_tagline(self)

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
                    "placeholder": "在树下留一句试用体验、具体建议或鼓励吧（支持 Markdown，最多 300 字）……",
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

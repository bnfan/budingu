import json

from django import forms
from django.conf import settings
from django.contrib.auth.forms import UserCreationForm

from .avatar import normalize_avatar_config
from .models import Comment, InviteCode, KnockRequest, Post, SandboxNote, User


class PostForm(forms.ModelForm):
    human_confirm = forms.BooleanField(
        required=True,
        label="我确认这篇内容基于我的亲身实践或真实思考，不是直接粘贴的 AI 生成文",
        error_messages={"required": "发帖前请确认这是你亲身实践或真实思考写下的内容。"},
    )

    class Meta:
        model = Post
        fields = ["title", "body_md", "url"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "用一句清晰的人话概括你要分享或讨论的内容"}),
            "body_md": forms.Textarea(
                attrs={
                    "rows": 9,
                    "placeholder": (
                        "支持 Markdown（至少 30 字）。欢迎分享：\n"
                        "· 你亲手用 AI 或代码做出来的作品/项目（哪怕还在早期）；\n"
                        "· 亲身踩过的坑、真实复盘、工作流或变现心得；\n"
                        "· AI 回答不好、需要真人实战经验帮你权衡的问题。"
                    ),
                }
            ),
            "url": forms.URLInput(attrs={"placeholder": "https://...（选填，例如项目主页、GitHub 仓库或参考资料）"}),
        }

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
    class Meta:
        model = Post
        fields = ["title", "body_md", "url"]
        widgets = PostForm.Meta.widgets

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
        fields = ["email", "handle", "profile_url", "intro"]
        widgets = {
            "email": forms.EmailInput(attrs={"placeholder": "用于接收邀请码"}),
            "handle": forms.TextInput(attrs={"placeholder": "可选，例如 linus"}),
            "profile_url": forms.URLInput(attrs={"placeholder": "https://github.com/yourname 或博客"}),
            "intro": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "写一个你最近亲手折腾过的小东西、踩过的坑，或认真读过的一本书/文章。",
                }
            ),
        }


class InviteRegisterForm(UserCreationForm):
    invite_code = forms.CharField(
        max_length=32,
        label="邀请码",
        widget=forms.TextInput(attrs={"placeholder": "例如 BDG-XXXX-XXXX"}),
    )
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
    github_url = forms.URLField(
        required=False,
        label="GitHub 主页（选填）",
        widget=forms.URLInput(attrs={"placeholder": "https://github.com/yourname"}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "avatar_config", "working_on", "github_url")

    def clean_avatar_config(self):
        raw = self.cleaned_data.get("avatar_config")
        username = (self.cleaned_data.get("username") or "").strip()
        return normalize_avatar_config(raw, seed=username)

    def clean_working_on(self):
        value = (self.cleaned_data.get("working_on") or "").strip()
        if len(value) < 4:
            raise forms.ValidationError("请至少写满 4 个字，让大家知道你最近在折腾什么。")
        return value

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
            "github_url",
            "blog_url",
            "showcase_name",
            "showcase_tagline",
            "showcase_url",
        ]
        widgets = {
            "github_url": forms.URLInput(attrs={"placeholder": "https://github.com/yourname"}),
            "blog_url": forms.URLInput(attrs={"placeholder": "https://yourblog.dev"}),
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

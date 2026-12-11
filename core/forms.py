from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import Comment, InviteCode, KnockRequest, PIXEL_ICON_CHOICES, Post, User


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ["post_type", "title", "url", "body_md"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "简洁描述你要分享、讨论或求助的事"}),
            "url": forms.URLInput(attrs={"placeholder": "https://...（Link / Show 可填）"}),
            "body_md": forms.Textarea(
                attrs={
                    "rows": 8,
                    "placeholder": "支持 Markdown。写下你的实战发现、背景或踩坑过程……",
                }
            ),
        }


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
                    "placeholder": "用两句话介绍你最近在折腾什么项目或关注什么技术方向。",
                }
            ),
        }


class InviteRegisterForm(UserCreationForm):
    invite_code = forms.CharField(
        max_length=32,
        label="邀请码",
        widget=forms.TextInput(attrs={"placeholder": "例如 BDG-XXXX-XXXX"}),
    )
    pixel_icon = forms.ChoiceField(
        choices=PIXEL_ICON_CHOICES,
        label="选择一颗 16×16 像素信物",
        initial="sprout",
    )
    working_on = forms.CharField(
        max_length=140,
        required=False,
        label="最近在折腾（一句话）",
        widget=forms.TextInput(attrs={"placeholder": "例如：用 SQLite 写个人知识库"}),
    )
    github_url = forms.URLField(
        required=False,
        label="GitHub 主页（可选）",
        widget=forms.URLInput(attrs={"placeholder": "https://github.com/yourname"}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "pixel_icon", "working_on", "github_url")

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
    class Meta:
        model = User
        fields = ["pixel_icon", "working_on", "github_url", "blog_url"]
        widgets = {
            "working_on": forms.TextInput(attrs={"placeholder": "一句话写下你最近在折腾什么"}),
            "github_url": forms.URLInput(attrs={"placeholder": "https://github.com/yourname"}),
            "blog_url": forms.URLInput(attrs={"placeholder": "https://yourblog.dev"}),
        }

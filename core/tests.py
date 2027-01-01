from datetime import timedelta
import time
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .emotes import EMOTES, EMOTE_VERSION
from .markdown_utils import MAX_EMOTES_PER_RENDER, render_markdown
from .models import (
    Comment,
    CommentThank,
    InviteCode,
    KnockRequest,
    Post,
    ProjectTree,
    Reaction,
    SandboxNote,
    TreeLog,
    TreeNote,
    TreeWater,
    User,
)
from .trees import MYSTIC_TREE_SPECIES, PUBLIC_TREE_SPECIES, TREE_SPECIES, TREE_STAGES
from .views import _make_knock_ts_token


class SQLiteAndMarkdownTests(TestCase):
    def test_sqlite_pragmas_enabled(self):
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA foreign_keys;")
            fk = cursor.fetchone()[0]
            cursor.execute("PRAGMA busy_timeout;")
            timeout = cursor.fetchone()[0]
            cursor.execute("PRAGMA cache_size;")
            cache_size = cursor.fetchone()[0]
        self.assertEqual(fk, 1)
        self.assertEqual(timeout, 5000)
        self.assertEqual(cache_size, -20000)

    def test_markdown_sanitizes_xss(self):
        md = 'Hello **budingu** <script>alert(1)</script> [bad](javascript:alert(2)) [ok](https://budingu.com)'
        rendered = render_markdown(md)
        self.assertIn("<strong>budingu</strong>", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertNotIn('href="javascript:', rendered)
        self.assertIn('href="https://budingu.com"', rendered)
        self.assertIn('rel="noopener noreferrer nofollow"', rendered)


class CoreModelAndFlowTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="founder",
            email="founder@budingu.com",
            password="strong-password-123",
            is_staff=True,
            is_superuser=True,
            invite_quota=5,
        )
        veteran_joined = timezone.now() - timedelta(days=35)
        self.alice = User.objects.create_user(
            username="alice",
            email="alice@example.com",
            password="strong-password-123",
            invited_by=self.staff,
            working_on="写一个极简静态博客",
            date_joined=veteran_joined,
            invite_quota=1,
            invite_unlocked=True,
        )
        self.bob = User.objects.create_user(
            username="bob",
            email="bob@example.com",
            password="strong-password-123",
            invited_by=self.alice,
            date_joined=veteran_joined,
        )

    def test_invite_chain_lineage(self):
        chain = [u.username for u in self.bob.invite_chain()]
        self.assertEqual(chain, ["founder", "alice", "bob"])

    def test_feeds_category_and_gravity_ranking(self):
        now = timezone.now()
        # Draft post must stay invisible to normal users
        Post.objects.create(
            author=self.staff,
            title="Draft signal",
            url="https://example.com/draft",
            body_md="Draft body",
            is_draft=True,
        )
        # Normal post appears in unified home and latest feeds
        ask_post = Post.objects.create(
            author=self.alice,
            title="Ask post in home",
            body_md="Hello ask",
        )
        # Older low-score post
        older = Post.objects.create(
            author=self.alice,
            title="Older exp note",
            body_md="Body",
            thanks_count=1,
            bookmark_count=0,
        )
        Post.objects.filter(pk=older.pk).update(created_at=now - timedelta(hours=24))
        older.refresh_from_db()

        # Newer thanked post should outrank older one; bookmarks do NOT affect public ranking
        thanked_show = Post.objects.create(
            author=self.bob,
            title="High tea show",
            url="https://github.com/example/repo",
            body_md="Built with SQLite",
            thanks_count=2,
            bookmark_count=0,
        )
        score_before_bm = thanked_show.gravity_score(now)
        thanked_show.bookmark_count = 10
        self.assertAlmostEqual(thanked_show.gravity_score(now), score_before_bm, places=6)
        self.assertAlmostEqual(thanked_show.gravity_score(now), (2 + 1) / (0 + 2), places=2)
        self.assertGreater(thanked_show.gravity_score(now), older.gravity_score(now))

        # Home shows all published posts in one unified stream ranked by (thanks + 1) / (age_hours + 2),
        # and title ALWAYS links to internal post_detail even when url is set.
        home_resp = self.client.get(reverse("home"))
        self.assertEqual(home_resp.status_code, 200)
        home_posts = list(home_resp.context["page_obj"].object_list)
        self.assertEqual([p.pk for p in home_posts], [thanked_show.pk, ask_post.pk, older.pk])
        self.assertNotContains(home_resp, "Draft signal")
        self.assertContains(home_resp, f'href="/p/{thanked_show.pk}/"')

        # Latest shows all published posts ordered newest-first
        latest_resp = self.client.get(reverse("latest"))
        self.assertEqual(latest_resp.status_code, 200)
        self.assertContains(latest_resp, older.title)
        self.assertContains(latest_resp, ask_post.title)
        self.assertContains(latest_resp, thanked_show.title)

        # Bare link post without body_md is rejected
        self.client.force_login(self.staff)
        bad_submit = self.client.post(
            reverse("post_create"),
            {"title": "Bare link", "url": "https://example.com", "body_md": "   "},
        )
        self.assertEqual(bad_submit.status_code, 200)
        self.assertFalse(Post.objects.filter(title="Bare link").exists())

    def test_comment_max_two_levels_lock(self):
        post = Post.objects.create(author=self.alice, title="Ask test", body_md="Q?")
        level1 = Comment.objects.create(post=post, author=self.bob, body_md="Top reply")
        level2 = Comment.objects.create(post=post, author=self.alice, parent=level1, reply_to_user=self.bob, body_md="Sub reply")
        # Attempting to nest under level2 must flatten to level1 and preserve reply_to_user
        level3_attempt = Comment.objects.create(post=post, author=self.bob, parent=level2, body_md="Third attempt")
        self.assertEqual(level3_attempt.parent_id, level1.pk)
        self.assertEqual(level3_attempt.reply_to_user_id, self.alice.pk)

    def test_htmx_reactions_teacup_and_bookmark(self):
        post = Post.objects.create(author=self.alice, title="Great tool", url="https://example.com", body_md="Tool notes")
        # Toggle bookmark on own post is allowed, but thanking own post is forbidden (403)
        self.client.force_login(self.alice)
        self.assertEqual(
            self.client.post(
                reverse("toggle_reaction", args=[post.pk, Reaction.KIND_THANK]),
                HTTP_HX_REQUEST="true",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("toggle_reaction", args=[post.pk, Reaction.KIND_BOOKMARK]),
                HTTP_HX_REQUEST="true",
            ).status_code,
            200,
        )

        self.client.force_login(self.bob)

        resp = self.client.post(
            reverse("toggle_reaction", args=[post.pk, Reaction.KIND_THANK]),
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "teacup-lit.svg")
        post.refresh_from_db()
        self.assertEqual(post.thanks_count, 1)

        # Toggle again removes reaction
        resp2 = self.client.post(
            reverse("toggle_reaction", args=[post.pk, Reaction.KIND_THANK]),
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(resp2, "teacup.svg")
        post.refresh_from_db()
        self.assertEqual(post.thanks_count, 0)

        # Bookmark
        resp3 = self.client.post(
            reverse("toggle_reaction", args=[post.pk, Reaction.KIND_BOOKMARK]),
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(resp3, "bookmark-lit.svg")
        post.refresh_from_db()
        self.assertEqual(post.bookmark_count, 2)

    def test_htmx_inline_reply_helpful_stamp_and_staff_actions(self):
        post = Post.objects.create(author=self.alice, title="How to tune SQLite?", body_md="Help")
        c1 = Comment.objects.create(post=post, author=self.bob, body_md="Enable WAL mode.")

        # HTMX #2: inline reply form + reply creation
        self.client.force_login(self.alice)
        form_resp = self.client.get(reverse("reply_form", args=[c1.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(form_resp.status_code, 200)
        reply_resp = self.client.post(
            reverse("create_reply", args=[c1.pk]),
            {"body_md": "谢谢，试了立竿见影！"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(reply_resp.status_code, 200)
        self.assertContains(reply_resp, "谢谢，试了立竿见影！")
        self.assertEqual(c1.replies.count(), 1)

        # HTMX #3: OP marks helpful on Ask post; non-OP gets 403
        helpful_resp = self.client.post(reverse("toggle_helpful", args=[c1.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(helpful_resp.status_code, 200)
        self.assertContains(helpful_resp, "stamp.svg")
        c1.refresh_from_db()
        self.assertTrue(c1.is_helpful)

        self.client.force_login(self.bob)
        forbidden = self.client.post(reverse("toggle_helpful", args=[c1.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(forbidden.status_code, 403)

        # Non-staff cannot fold comments
        self.assertEqual(
            self.client.post(reverse("staff_toggle_fold", args=[c1.pk]), HTTP_HX_REQUEST="true").status_code,
            403,
        )

        # Staff silent comment fold
        self.client.force_login(self.staff)
        fold_resp = self.client.post(reverse("staff_toggle_fold", args=[c1.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(fold_resp.status_code, 200)
        self.assertContains(fold_resp, "静默折叠")
        c1.refresh_from_db()
        self.assertTrue(c1.is_folded)

    def test_knock_and_invite_registration_flow(self):
        aged_ts = _make_knock_ts_token(int(time.time()) - 10)
        fresh_ts = _make_knock_ts_token(int(time.time()))

        # Bot filling invisible honeypot field is silently discarded without saving
        bot_resp = self.client.post(
            reverse("knock"),
            {
                "email": "bot@spam.example",
                "profile_url": "https://spam.example",
                "intro": "Buy cheap links now, at least fifteen chars long.",
                "website_hp": "https://spam.example",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.99",
        )
        self.assertEqual(bot_resp.status_code, 200)
        self.assertEqual(KnockRequest.objects.count(), 0)

        # Missing/tampered timestamp token or same-second bot submission is rejected
        no_ts_resp = self.client.post(
            reverse("knock"),
            {
                "email": "fastbot@spam.example",
                "profile_url": "",
                "intro": "这是一条超过十五个字的机器人直发测试申请内容。",
            },
            REMOTE_ADDR="10.0.0.98",
        )
        self.assertContains(no_ts_resp, "表单已过期")
        self.assertEqual(KnockRequest.objects.count(), 0)

        too_fast_resp = self.client.post(
            reverse("knock"),
            {
                "email": "fastbot@spam.example",
                "profile_url": "",
                "intro": "这是一条超过十五个字的同秒提交测试申请内容。",
                "knock_ts": fresh_ts,
            },
            REMOTE_ADDR="10.0.0.98",
        )
        self.assertContains(too_fast_resp, "提交过快")
        self.assertEqual(KnockRequest.objects.count(), 0)

        # Intro length validation: < 15 chars or > 200 chars rejected
        short_knock = self.client.post(
            reverse("knock"),
            {
                "email": "short@example.com",
                "profile_url": "",
                "intro": "求一个邀请码",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.5",
        )
        self.assertContains(short_knock, "至少写满 15 个字")
        long_knock = self.client.post(
            reverse("knock"),
            {
                "email": "long@example.com",
                "profile_url": "",
                "intro": "折" * 201,
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.5",
        )
        self.assertEqual(long_knock.status_code, 200)
        self.assertEqual(KnockRequest.objects.count(), 0)

        # Already-registered email (including +alias) cannot knock again
        existing_knock = self.client.post(
            reverse("knock"),
            {
                "email": "alice+extra@example.com",
                "profile_url": "",
                "intro": "这是一条来自已注册邮箱别名的敲门入谷测试申请。",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.8",
        )
        self.assertContains(existing_knock, "已注册过布丁谷账号")
        self.assertEqual(KnockRequest.objects.count(), 0)

        # Knock submission + duplicate-pending block + 30-day email limit (after reject/expire) + IP limit
        knock_resp = self.client.post(
            reverse("knock"),
            {
                "email": "new.dev@gmail.com",
                "profile_url": "小红书：@charlie",
                "intro": "在做本地优先的 SQLite 笔记工具，希望能跟大家交流。",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.1",
        )
        self.assertEqual(knock_resp.status_code, 200)
        self.assertContains(knock_resp, "已收到你的敲门入谷申请")
        # After successful submission, the form & Turnstile widget are hidden (no duplicate verification!)
        self.assertNotContains(knock_resp, 'id="id_email"')
        self.assertEqual(KnockRequest.objects.count(), 1)

        # Duplicate submission while still pending (even via Gmail alias) is blocked!
        dup_pending = self.client.post(
            reverse("knock"),
            {
                "email": "newdev+retry@gmail.com",
                "profile_url": "",
                "intro": "补充一份更详细的个人项目介绍，希望再次申请敲门入谷。",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.2",
        )
        self.assertContains(dup_pending, "已有待审核的敲门申请")
        self.assertEqual(KnockRequest.objects.count(), 1)

        # After 1st knock is rejected, 2nd submission within 30 days (via Gmail alias) is allowed
        KnockRequest.objects.filter(email="new.dev@gmail.com").update(status=KnockRequest.STATUS_REJECTED)
        second_same_email = self.client.post(
            reverse("knock"),
            {
                "email": "newdev+retry@gmail.com",
                "profile_url": "",
                "intro": "补充一份更详细的个人项目介绍，希望再次申请敲门入谷。",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.2",
        )
        self.assertEqual(second_same_email.status_code, 200)
        self.assertEqual(KnockRequest.objects.count(), 2)

        # Even if 2nd knock is rejected, 3rd submission within 30 days (via normalized Gmail alias) is blocked
        KnockRequest.objects.filter(email="newdev+retry@gmail.com").update(status=KnockRequest.STATUS_REJECTED)
        third_same_email = self.client.post(
            reverse("knock"),
            {
                "email": "newdev+spam@gmail.com",
                "profile_url": "",
                "intro": "这是一条超过十五个字的邮箱别名绕过测试自我介绍。",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.3",
        )
        self.assertContains(third_same_email, "请勿重复提交")
        self.assertEqual(KnockRequest.objects.count(), 2)

        # Same IP 2nd distinct email succeeds, 3rd within 24h is blocked
        self.client.post(
            reverse("knock"),
            {
                "email": "second@example.com",
                "profile_url": "https://github.com/second",
                "intro": "这是来自同一网络的第二个认真敲门入谷自我介绍。",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.1",
        )
        self.assertEqual(KnockRequest.objects.count(), 3)
        third_ip = self.client.post(
            reverse("knock"),
            {
                "email": "third@example.com",
                "profile_url": "https://github.com/third",
                "intro": "这是来自同一网络的第三次测试敲门入谷自我介绍。",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.1",
        )
        self.assertContains(third_ip, "次数过多")
        self.assertEqual(KnockRequest.objects.count(), 3)

        with override_settings(KNOCK_OPEN=False):
            closed_resp = self.client.get(reverse("knock"))
            self.assertContains(closed_resp, "暂时关闭")

        # Member (L2) must provide a required note (>= 2 chars) to generate an invite code
        self.client.force_login(self.alice)
        self.client.post(reverse("invites"), {"note": "   "})
        self.assertEqual(InviteCode.objects.filter(created_by=self.alice).count(), 0)
        self.client.post(reverse("invites"), {"note": "a"})
        self.assertEqual(InviteCode.objects.filter(created_by=self.alice).count(), 0)

        # Valid note generates 24h invite code (48-bit); quota is NOT deducted until registration
        self.client.post(reverse("invites"), {"note": "给朋友"})
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.invite_quota, 1)
        invite = InviteCode.objects.get(created_by=self.alice)
        self.assertTrue(invite.is_valid)
        self.assertRegex(invite.code, r"^BDG-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}$")

        # Second immediate generation is blocked by active unused invite cap (1 for L2)
        self.client.post(reverse("invites"), {"note": "囤码测试"})
        self.assertEqual(InviteCode.objects.filter(created_by=self.alice).count(), 1)

        # Another member cannot revoke alice's invite code (404)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse("invite_revoke", args=[invite.pk])).status_code, 404)
        invite.refresh_from_db()
        self.assertTrue(invite.is_valid)

        # Alice can manually revoke her own unused code without losing quota, then immediately regenerate!
        self.client.force_login(self.alice)
        self.assertRedirects(
            self.client.post(reverse("invite_revoke", args=[invite.pk])),
            reverse("invites"),
        )
        invite.refresh_from_db()
        self.assertFalse(invite.is_valid)
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.invite_quota, 1)

        self.client.post(reverse("invites"), {"note": "作废后重发"})
        self.assertEqual(InviteCode.objects.filter(created_by=self.alice).count(), 2)
        fresh_invite = InviteCode.objects.filter(created_by=self.alice).order_by("-created_at").first()
        self.assertTrue(fresh_invite.is_valid)

        # Minimal registration requires email for password recovery
        self.client.logout()
        bad_reg = self.client.post(
            reverse("register"),
            {
                "invite_code": fresh_invite.code,
                "username": "charlie",
                "email": "",
                "password1": "VeryStrongPass!2026",
                "password2": "VeryStrongPass!2026",
            },
        )
        self.assertEqual(bad_reg.status_code, 200)
        self.assertContains(bad_reg, "找回密码")
        dup_email_reg = self.client.post(
            reverse("register"),
            {
                "invite_code": fresh_invite.code,
                "username": "charlie",
                "email": "alice+dup@example.com",
                "password1": "VeryStrongPass!2026",
                "password2": "VeryStrongPass!2026",
            },
        )
        self.assertEqual(dup_email_reg.status_code, 200)
        self.assertContains(dup_email_reg, "已被其他账号注册")
        self.assertFalse(User.objects.filter(username="charlie").exists())

        # Reject email-like, invalid, too-short, or case-insensitive duplicate usernames
        email_as_id_reg = self.client.post(
            reverse("register"),
            {
                "invite_code": fresh_invite.code,
                "username": "charlie@example.com",
                "email": "charlie@example.com",
                "password1": "VeryStrongPass!2026",
                "password2": "VeryStrongPass!2026",
            },
        )
        self.assertEqual(email_as_id_reg.status_code, 200)
        self.assertContains(email_as_id_reg, "请勿使用邮箱")
        self.assertFalse(User.objects.filter(username="charlie@example.com").exists())

        bad_chars_reg = self.client.post(
            reverse("register"),
            {
                "invite_code": fresh_invite.code,
                "username": "charlie.dev",
                "email": "charlie@example.com",
                "password1": "VeryStrongPass!2026",
                "password2": "VeryStrongPass!2026",
            },
        )
        self.assertEqual(bad_chars_reg.status_code, 200)
        self.assertContains(bad_chars_reg, "4–12 位英文字母")

        case_dup_reg = self.client.post(
            reverse("register"),
            {
                "invite_code": fresh_invite.code,
                "username": "ALICE",
                "email": "charlie@example.com",
                "password1": "VeryStrongPass!2026",
                "password2": "VeryStrongPass!2026",
            },
        )
        self.assertEqual(case_dup_reg.status_code, 200)
        self.assertContains(case_dup_reg, "该用户 ID 已被使用")

        # New user registers with fresh invite code -> inviter's quota drops to 0, auto pixel avatar created
        reg_resp = self.client.post(
            reverse("register"),
            {
                "invite_code": fresh_invite.code,
                "username": "charlie",
                "email": "charlie@example.com",
                "password1": "VeryStrongPass!2026",
                "password2": "VeryStrongPass!2026",
            },
        )
        self.assertRedirects(reg_resp, reverse("home"))
        charlie = User.objects.get(username="charlie")
        self.assertTrue(charlie.avatar_config)

        # Profile edit enforces working_on length (4..30 chars)
        short_prof = self.client.post(reverse("profile_edit"), {"working_on": "hi"})
        self.assertContains(short_prof, "至少写满 4 个字")
        long_prof = self.client.post(reverse("profile_edit"), {"working_on": "折" * 31})
        self.assertContains(long_prof, "30 个字以内")
        self.assertEqual(charlie.invited_by_id, self.alice.pk)
        self.assertEqual(charlie.member_type_label, "布丁小农")
        fresh_invite.refresh_from_db()
        self.assertFalse(fresh_invite.is_valid)
        self.assertEqual(fresh_invite.used_by_id, charlie.pk)
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.invite_quota, 0)

        # Invites dashboard shows accurate counts, filter tabs, and profile link for registered invitee
        self.client.force_login(self.alice)
        inv_dash = self.client.get(reverse("invites") + "?status=registered")
        self.assertEqual(inv_dash.status_code, 200)
        self.assertEqual(inv_dash.context["total_issued_count"], 2)
        self.assertEqual(inv_dash.context["registered_count"], 1)
        self.assertEqual(inv_dash.context["active_unused_count"], 0)
        self.assertEqual(inv_dash.context["expired_count"], 1)
        self.assertContains(inv_dash, reverse("profile", args=[charlie.username]))
        self.assertContains(inv_dash, "作废后重发")

        # Newly created superuser automatically gets default 100 invite quota
        new_founder = User.objects.create_superuser(
            username="bud_founder",
            email="bud_founder@budingu.com",
            password="strong-password-123",
        )
        self.assertEqual(new_founder.invite_quota, 100)

        # Admin approving a KnockRequest issues a 72h invite under staff (bud), and registration decrements staff quota
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from .admin import KnockRequestAdmin

        staff_quota_before = self.staff.invite_quota
        pending_knock = KnockRequest.objects.filter(status=KnockRequest.STATUS_PENDING).first()
        rf = RequestFactory()
        admin_req = rf.post("/admin/")
        admin_req.user = self.staff
        k_admin = KnockRequestAdmin(KnockRequest, AdminSite())
        k_admin.message_user = lambda *a, **kw: None
        k_admin.approve_and_issue_invite(admin_req, KnockRequest.objects.filter(pk=pending_knock.pk))
        pending_knock.refresh_from_db()
        knock_invite = pending_knock.invite_code
        self.assertIsNotNone(knock_invite)
        self.assertGreater((knock_invite.expires_at - knock_invite.created_at).total_seconds(), 70 * 3600)

        self.client.logout()
        # Same email with an approved & still-valid invite code cannot knock again
        dup_approved = self.client.post(
            reverse("knock"),
            {
                "email": pending_knock.email,
                "profile_url": "",
                "intro": "测试已通过且邀请码仍有效时拦截重复敲门申请。",
                "knock_ts": aged_ts,
            },
            REMOTE_ADDR="10.0.0.99",
        )
        self.assertContains(dup_approved, "邀请码已发往你的邮箱")

        # GET /register/?code=<knock_invite> auto-prefills both invite_code and the knock email!
        prefill_get = self.client.get(f"{reverse('register')}?code={knock_invite.code}")
        self.assertEqual(prefill_get.status_code, 200)
        self.assertContains(prefill_get, f'value="{knock_invite.code}"')
        self.assertContains(prefill_get, f'value="{pending_knock.email}"')

        knock_reg = self.client.post(
            reverse("register"),
            {
                "invite_code": knock_invite.code,
                "username": "knockerdev",
                "email": "knocker_dev@example.com",
                "password1": "VeryStrongPass!2026",
                "password2": "VeryStrongPass!2026",
            },
        )
        self.assertRedirects(knock_reg, reverse("home"))

        # Once used, GET /register/?code=<used_invite> does NOT leak the knock email
        self.client.logout()
        used_prefill = self.client.get(f"{reverse('register')}?code={knock_invite.code}")
        self.assertNotContains(used_prefill, pending_knock.email)
        self.client.force_login(User.objects.get(username="knockerdev"))
        knocker = User.objects.get(username="knockerdev")
        self.assertEqual(knocker.invited_by_id, self.staff.pk)
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.invite_quota, staff_quota_before - 1)
        knocker_prof = self.client.get(reverse("profile", args=[knocker.username]))
        self.assertContains(knocker_prof, "推荐人")
        self.assertContains(knocker_prof, self.staff.username)
        self.assertNotContains(knocker_prof, "入谷方式")
        tree_resp = self.client.get(reverse("invite_tree"))
        self.assertContains(tree_resp, "knockerdev")
        root_usernames = [node["user"].username for node in tree_resp.context["tree_roots"]]
        self.assertNotIn("knockerdev", root_usernames)

    def test_fetch_radar_seed_demo_is_idempotent(self):
        call_command("fetch_radar", seed_demo=True)
        self.assertEqual(Post.objects.filter(is_draft=True).count(), 3)
        self.assertTrue(User.objects.filter(username="system_radar").exists())
        # Running again does not duplicate
        call_command("fetch_radar", seed_demo=True)
        self.assertEqual(Post.objects.filter(is_draft=True).count(), 3)
        # system_radar is hidden from public invite tree
        tree_resp = self.client.get(reverse("invite_tree"))
        self.assertNotContains(tree_resp, "system_radar")

        # Publishing an aged draft refreshes created_at so it starts fresh in feed & ranking
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from .admin import PostAdmin

        drafts = list(Post.objects.filter(is_draft=True).order_by("id"))
        aged = timezone.now() - timedelta(hours=12)
        Post.objects.filter(pk__in=[drafts[0].pk, drafts[1].pk]).update(created_at=aged)

        rf = RequestFactory()
        req = rf.post("/admin/")
        req.user = self.staff
        p_admin = PostAdmin(Post, AdminSite())
        p_admin.message_user = lambda *a, **kw: None

        # 1) Batch action publish_drafts refreshes created_at
        p_admin.publish_drafts(req, Post.objects.filter(pk=drafts[0].pk))
        drafts[0].refresh_from_db()
        self.assertFalse(drafts[0].is_draft)
        self.assertGreater(drafts[0].created_at, timezone.now() - timedelta(minutes=1))

        # 2) Single edit save_model (is_draft True -> False) also refreshes created_at
        drafts[1].refresh_from_db()
        drafts[1].is_draft = False
        p_admin.save_model(req, drafts[1], form=None, change=True)
        drafts[1].refresh_from_db()
        self.assertFalse(drafts[1].is_draft)
        self.assertGreater(drafts[1].created_at, timezone.now() - timedelta(minutes=1))

        # 3) Re-saving an already published post does NOT alter its created_at
        old_published_time = timezone.now() - timedelta(hours=5)
        Post.objects.filter(pk=drafts[1].pk).update(created_at=old_published_time)
        drafts[1].refresh_from_db()
        p_admin.save_model(req, drafts[1], form=None, change=True)
        drafts[1].refresh_from_db()
        self.assertEqual(drafts[1].created_at, old_published_time)

    def test_about_page(self):
        resp = self.client.get(reverse("about"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "关于布丁谷")
        self.assertContains(resp, "首页排序算法")
        self.assertContains(resp, "(热茶数 + 1) ÷ (发布小时数 + 2)")
        self.assertContains(resp, "种一棵树最好的机会是十年前，其次是现在。")
        self.assertContains(resp, "谷民等级与成长路线")
        self.assertContains(resp, "布丁小农")
        self.assertContains(resp, "布丁耕者")
        self.assertContains(resp, "布丁老农")
        self.assertContains(resp, "布丁长者")
        self.assertContains(resp, "守谷人")
        self.assertNotContains(resp, "见习试玩官")
        self.assertContains(resp, "冷启动期暂不设静默期")
        self.assertNotContains(resp, "L0 见习新客")

        with override_settings(NEW_MEMBER_SILENT_HOURS=24):
            resp_silent = self.client.get(reverse("about"))
            self.assertContains(resp_silent, "L0 见习新客")

    def test_invite_tree_and_member_numbers(self):
        resp = self.client.get(reverse("invite_tree"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "布丁谷家族树")
        self.assertNotContains(resp, f"#{self.staff.pk}")
        self.assertContains(resp, "alice")
        self.assertContains(resp, "bob")
        self.assertContains(resp, "写一个极简静态博客")

        profile_resp = self.client.get(reverse("profile", args=[self.staff.username]))
        self.assertEqual(profile_resp.status_code, 200)
        self.assertContains(profile_resp, "当前等级")
        self.assertContains(profile_resp, "站长")
        self.assertContains(profile_resp, "布丁小农")
        self.assertEqual(self.staff.member_type_label, "站长 · 布丁小农")
        self.assertContains(profile_resp, "入谷时间")
        self.assertContains(profile_resp, "热茶往来")
        self.assertContains(profile_resp, "收到")
        self.assertContains(profile_resp, "送出")
        self.assertContains(profile_resp, reverse("profile_posts", args=[self.staff.username]))
        self.assertContains(profile_resp, reverse("profile_comments", args=[self.staff.username]))
        self.assertNotContains(profile_resp, "早期谷民")
        self.assertNotContains(profile_resp, "查看完整家族树")
        self.assertNotContains(profile_resp, "谷内概况")

        posts_resp = self.client.get(reverse("profile_posts", args=[self.alice.username]))
        self.assertEqual(posts_resp.status_code, 200)
        comments_resp = self.client.get(reverse("profile_comments", args=[self.alice.username]))
        self.assertEqual(comments_resp.status_code, 200)

    @override_settings(NEW_MEMBER_SILENT_HOURS=24)
    def test_new_member_silent_period_and_sandbox_lifecycle(self):
        newbie = User.objects.create_user(
            username="newbie",
            email="newbie@example.com",
            password="strong-password-123",
            invited_by=self.alice,
        )
        self.assertTrue(newbie.is_in_silent_period)
        self.assertFalse(self.staff.is_in_silent_period)
        self.assertFalse(self.alice.is_in_silent_period)

        post = Post.objects.create(author=self.alice, title="Main post", body_md="Hello")
        c1 = Comment.objects.create(post=post, author=self.bob, body_md="First comment")

        # Newbie (L0 新客) cannot thank posts or comments (403), but CAN bookmark (200)
        self.client.force_login(newbie)
        self.assertEqual(newbie.member_type_label, "见习新客")
        self.assertEqual(
            self.client.post(
                reverse("toggle_reaction", args=[post.pk, Reaction.KIND_THANK]),
                HTTP_HX_REQUEST="true",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("toggle_comment_thank", args=[c1.pk]),
                HTTP_HX_REQUEST="true",
            ).status_code,
            403,
        )
        bm_resp = self.client.post(
            reverse("toggle_reaction", args=[post.pk, Reaction.KIND_BOOKMARK]),
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(bm_resp.status_code, 200)
        self.assertContains(bm_resp, "bookmark-lit.svg")

        # Newbie is redirected to /sandbox/ when trying to submit a post or top-level comment
        self.assertRedirects(self.client.get(reverse("post_create")), reverse("sandbox"))
        self.assertRedirects(
            self.client.post(reverse("post_detail", args=[post.pk]), {"body_md": "Hi"}),
            reverse("sandbox"),
        )
        self.assertEqual(
            self.client.post(reverse("create_reply", args=[c1.pk]), {"body_md": "Reply"}, HTTP_HX_REQUEST="true").status_code,
            403,
        )

        # Newbie can post freely on the sandbox blackboard (but cannot thank sandbox notes)
        sb_resp = self.client.post(
            reverse("sandbox"),
            {"title": "新人报到", "body_md": "大家好，测试一下 `Markdown`！"},
        )
        self.assertRedirects(sb_resp, reverse("sandbox"))
        note = SandboxNote.objects.get(author=newbie)
        self.assertEqual(
            self.client.post(reverse("sandbox_thank", args=[note.pk]), HTTP_HX_REQUEST="true").status_code,
            403,
        )

        # Veteran member hands out a pixel teacup via HTMX
        self.client.force_login(self.alice)
        thank_resp = self.client.post(reverse("sandbox_thank", args=[note.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(thank_resp.status_code, 200)
        self.assertContains(thank_resp, "teacup-lit.svg")
        note.refresh_from_db()
        self.assertEqual(note.thanks_count, 1)

        # Notes older than 24h are hard-deleted by cleanup_sandbox command
        old_note = SandboxNote.objects.create(author=self.alice, body_md="Yesterday chalk")
        SandboxNote.objects.filter(pk=old_note.pk).update(created_at=timezone.now() - timedelta(hours=25))
        call_command("cleanup_sandbox")
        self.assertFalse(SandboxNote.objects.filter(pk=old_note.pk).exists())
        self.assertTrue(SandboxNote.objects.filter(pk=note.pk).exists())

    def test_seasonal_maple_tree_logo(self):
        for season in ("spring", "autumn", "winter"):
            resp = self.client.get(reverse("home") + f"?season={season}")
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, f"icons/maple-tree-{season}.svg")

    def test_recent_comments_stream(self):
        pub_post = Post.objects.create(author=self.alice, title="Public post", body_md="Body")
        draft_post = Post.objects.create(author=self.staff, title="Draft post", body_md="Draft", is_draft=True)
        visible_c = Comment.objects.create(post=pub_post, author=self.bob, body_md="Visible reply content")
        Comment.objects.create(post=pub_post, author=self.bob, body_md="Folded hidden reply", is_folded=True)
        Comment.objects.create(post=draft_post, author=self.staff, body_md="Draft hidden reply")

        resp = self.client.get(reverse("recent_comments"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Visible reply content")
        self.assertContains(resp, f"/p/{pub_post.pk}/#c-{visible_c.pk}")
        self.assertNotContains(resp, "Folded hidden reply")
        self.assertNotContains(resp, "Draft hidden reply")

    def test_post_friction_and_daily_limit(self):
        self.client.force_login(self.alice)
        long_body = "这是我亲手在本地折腾 SQLite WAL 和 HTMX 时踩到的真实坑与完整复盘记录，字数足够长。"

        # Missing human_confirm or body < 30 chars must be rejected
        too_short = self.client.post(
            reverse("post_create"),
            {"title": "Short post", "body_md": "太短了", "human_confirm": "on"},
        )
        self.assertEqual(too_short.status_code, 200)
        self.assertFalse(Post.objects.filter(title="Short post").exists())

        no_pledge = self.client.post(
            reverse("post_create"),
            {"title": "No pledge", "body_md": long_body},
        )
        self.assertEqual(no_pledge.status_code, 200)
        self.assertFalse(Post.objects.filter(title="No pledge").exists())

        # Title exceeding 30 chars must be rejected
        too_long_title = self.client.post(
            reverse("post_create"),
            {"title": "标" * 31, "body_md": long_body, "human_confirm": "on"},
        )
        self.assertEqual(too_long_title.status_code, 200)
        self.assertContains(too_long_title, "标题请精简到 30 字以内")
        self.assertFalse(Post.objects.filter(title="标" * 31).exists())

        # Valid post succeeds (daily limit = 1 for normal members)
        first = self.client.post(
            reverse("post_create"),
            {
                "title": "Valid first post",
                "body_md": long_body,
                "human_confirm": "on",
            },
        )
        self.assertEqual(first.status_code, 302)

        # 2nd post within 24h is blocked by daily limit (1/day)
        second = self.client.post(
            reverse("post_create"),
            {"title": "Second post", "body_md": long_body, "human_confirm": "on"},
        )
        self.assertRedirects(second, reverse("post_create"))
        self.assertFalse(Post.objects.filter(title="Second post").exists())

    def test_l0_to_l3_trust_ladder_inviter_reward_and_soft_ban(self):
        # bob (L1 布丁小农, settled 34 days, invited by alice who used her quota 5 days ago)
        self.alice.invite_quota = 0
        self.alice.save(update_fields=["invite_quota"])
        InviteCode.objects.create(
            created_by=self.alice,
            used_by=self.bob,
            used_at=timezone.now() - timedelta(days=5),
        )
        self.assertEqual(self.bob.member_type_label, "布丁小农")
        self.assertEqual(self.bob.invite_quota, 0)
        self.assertFalse(self.bob.invite_unlocked)

        p_bob = Post.objects.create(
            author=self.bob,
            title="Bob's tool",
            body_md="这是一个超过三十个字的真实作品分享，记录了我用 Python 写的命令行工具。",
        )
        other_post = Post.objects.create(
            author=self.alice,
            title="Ask SQLite",
            body_md="这是一个超过三十个字的真实求助问题，希望得到一线工程经验的解答。",
        )
        c_bob = Comment.objects.create(post=other_post, author=self.bob, body_md="Try busy_timeout=5000")

        # Self-thanking own comment is forbidden (403)
        self.client.force_login(self.bob)
        self.assertEqual(
            self.client.post(reverse("toggle_comment_thank", args=[c_bob.pk]), HTTP_HX_REQUEST="true").status_code,
            403,
        )

        # 4 distinct thankers (including 1 person thanking both post & comment) -> still NOT L2!
        thankers = [self.staff, self.alice] + [
            User.objects.create_user(
                username=f"fan{i}",
                password="strong-password-123",
                date_joined=timezone.now() - timedelta(days=10),
            )
            for i in range(5)
        ]
        for u in thankers[:4]:
            Reaction.toggle(u, p_bob, Reaction.KIND_THANK)
        # alice also thanks bob's comment -> 5 total thanks, but only 4 distinct thankers -> still L1!
        self.client.force_login(self.alice)
        c_resp = self.client.post(reverse("toggle_comment_thank", args=[c_bob.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(c_resp.status_code, 200)
        self.assertContains(c_resp, "teacup-lit.svg")
        self.bob.refresh_from_db()
        self.assertFalse(self.bob.invite_unlocked)
        self.assertEqual(self.bob.member_type_label, "布丁小农")

        # 5th distinct thanker -> unlocks L2 布丁耕者 (quota=1); inviter refill requires 活跃谷民
        Reaction.toggle(thankers[4], p_bob, Reaction.KIND_THANK)
        self.bob.refresh_from_db()
        self.alice.refresh_from_db()
        self.assertTrue(self.bob.invite_unlocked)
        self.assertEqual(self.bob.member_type_label, "布丁耕者")
        self.assertEqual(self.bob.invite_quota, 1)
        self.assertFalse(self.bob.invite_rewarded_inviter)
        self.assertEqual(self.alice.invite_quota, 0)

        # L2 布丁耕者 cannot edit/save the L3 1-project showcase
        self.client.force_login(self.bob)
        self.client.post(
            reverse("profile_edit"),
            {
                "working_on": "trying",
                "showcase_name": "ShouldBeIgnored",
                "showcase_url": "https://example.com",
            },
        )
        self.bob.refresh_from_db()
        self.assertEqual(self.bob.showcase_name, "")

        # Promote alice to L3 布丁老农: 90+ settled days, >= 30 thanks from >= 10 unique thankers, no violations
        User.objects.filter(pk=self.alice.pk).update(date_joined=timezone.now() - timedelta(days=95))
        self.alice.refresh_from_db()
        alice_posts = [
            Post.objects.create(
                author=self.alice,
                title=f"Alice deep post {k}",
                body_md="这是一篇超过三十个字的一线实战复盘文章，详细记录了产品开发与成本优化。",
            )
            for k in range(3)
        ]
        # Only 9 distinct fans giving 27 thanks -> NOT enough for L3 (anti-mutual-farming!)
        extra_voters = thankers + [
            User.objects.create_user(
                username=f"l3fan{i}",
                password="strong-password-123",
                date_joined=timezone.now() - timedelta(days=20),
            )
            for i in range(10)
        ]
        for ap in alice_posts:
            for u in extra_voters[:10]:
                if u.pk != self.alice.pk:
                    Reaction.toggle(u, ap, Reaction.KIND_THANK)
        self.alice.refresh_from_db()
        self.assertFalse(self.alice.is_l3_cultivator())

        # Reach >= 10 distinct thankers and >= 30 total thanks -> unlocks L3 布丁老农 (unified cap=1)!
        for u in extra_voters[10:]:
            if u.pk != self.alice.pk:
                Reaction.toggle(u, alice_posts[0], Reaction.KIND_THANK)
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.member_type_label, "布丁老农")
        self.assertTrue(self.alice.is_l3_cultivator())
        self.assertEqual(self.alice.invite_cap, 1)
        self.assertTrue(self.alice.can_flag_posts)
        self.assertTrue(self.alice.can_showcase_project)

        # L3 谷中耕者 unlocks 1-project showcase on profile_edit & renders on /u/alice/
        self.client.force_login(self.alice)
        self.client.post(
            reverse("profile_edit"),
            {
                "working_on": "Building AI CLI",
                "showcase_name": "BudCLI",
                "showcase_tagline": "极简本地 AI 命令行工具",
                "showcase_url": "https://budcli.dev",
            },
        )
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.showcase_name, "BudCLI")
        prof_resp = self.client.get(reverse("profile", args=[self.alice.username]))
        self.assertContains(prof_resp, "代表作品")
        self.assertContains(prof_resp, "BudCLI")
        self.assertContains(prof_resp, "极简本地 AI 命令行工具")

        # L3 布丁老农 shares unified cap of 1 simultaneous 24h code (2nd is blocked)
        self.alice.invite_quota = 1
        self.alice.save(update_fields=["invite_quota"])
        self.client.post(reverse("invites"), {"note": "耕者邀请 1"})
        self.assertEqual(InviteCode.objects.filter(created_by=self.alice, used_by__isnull=True).count(), 1)
        self.client.post(reverse("invites"), {"note": "第 2 枚应被拦截"})
        self.assertEqual(InviteCode.objects.filter(created_by=self.alice, used_by__isnull=True).count(), 1)

        # Inviter responsibility (30-day liability window):
        # 1) Old invitee (>30d since joining) banned -> does NOT penalize inviter
        old_bad = User.objects.create_user(
            username="old_compromised",
            password="strong-password-123",
            invited_by=self.alice,
            date_joined=timezone.now() - timedelta(days=45),
        )
        old_bad.ban_with_soft_accountability()
        self.alice.refresh_from_db()
        self.assertFalse(self.alice.is_invite_frozen)
        self.assertEqual(self.alice.invite_strikes, 0)
        self.assertTrue(self.alice.is_l3_cultivator())

        # 2) New invitee (within 30d) banned -> automatic 30-day cooldown
        bad1 = User.objects.create_user(username="spammer1", password="strong-password-123", invited_by=self.alice)
        bad1.ban_with_soft_accountability()
        self.alice.refresh_from_db()
        self.assertTrue(self.alice.is_active)
        self.assertEqual(self.alice.invite_strikes, 1)
        self.assertTrue(self.alice.is_invite_frozen)
        self.assertFalse(self.alice.invite_revoked)
        self.assertFalse(self.alice.is_l3_cultivator())

        # Banned node appears grayed out on public /tree/
        tree_resp = self.client.get(reverse("invite_tree"))
        self.assertContains(tree_resp, "spammer1")
        self.assertContains(tree_resp, "已封禁")

        # After 30-day cooldown expires, invite privilege AND L3 谷中耕者 automatically recover
        User.objects.filter(pk=self.alice.pk).update(invite_frozen_until=timezone.now() - timedelta(minutes=1))
        self.alice.refresh_from_db()
        self.alice.try_unlock_invites()
        self.alice.refresh_from_db()
        self.assertFalse(self.alice.is_invite_frozen)
        self.assertTrue(self.alice.is_l3_cultivator())

        # 15-day fallback refill: L2 member with 0 quota & inactive invitee gets 1 refill after 15d
        l2_solo = User.objects.create_user(
            username="l2_solo",
            password="strong-password-123",
            date_joined=timezone.now() - timedelta(days=50),
            invite_unlocked=True,
            invite_quota=0,
        )
        quiet_friend = User.objects.create_user(
            username="silent_friend",
            password="strong-password-123",
            invited_by=l2_solo,
            date_joined=timezone.now() - timedelta(days=35),
        )
        old_used_inv = InviteCode.objects.create(
            created_by=l2_solo,
            used_by=quiet_friend,
            used_at=timezone.now() - timedelta(days=10),
        )
        # Active recently, but only 10 days since last used invite -> no refill yet
        Post.objects.create(author=l2_solo, title="Recent activity", body_md="超过三十字的技术实战经验分享内容记录。")
        self.assertFalse(l2_solo.try_fallback_refill_invite())
        self.assertEqual(l2_solo.invite_quota, 0)

        # After 16 days since last used invite -> fallback refills 1 code (idempotent!)
        InviteCode.objects.filter(pk=old_used_inv.pk).update(used_at=timezone.now() - timedelta(days=16))
        self.assertTrue(l2_solo.try_fallback_refill_invite())
        l2_solo.refresh_from_db()
        self.assertEqual(l2_solo.invite_quota, 1)
        self.assertFalse(l2_solo.try_fallback_refill_invite())

    def test_hn_automatic_flag_penalty_and_hiding(self):
        # Helper to build L3 布丁老农 accounts (95d old, 30 thanks from >=10 unique thankers, no violations)
        old_date = timezone.now() - timedelta(days=95)
        voters = [self.staff, self.alice, self.bob] + [
            User.objects.get_or_create(username=f"gvoter{k}", defaults={"date_joined": old_date})[0]
            for k in range(12)
        ]
        def make_cultivator(name):
            g = User.objects.create_user(
                username=name,
                password="strong-password-123",
                date_joined=old_date,
                invite_unlocked=True,
            )
            # 2 posts x 15 distinct voters = 30 non-self thanks from 15 distinct thankers
            g_posts = [
                Post.objects.create(author=g, title=f"{name} p{i}", body_md="超过三十字的技术实战经验分享内容记录。")
                for i in range(2)
            ]
            for gp in g_posts:
                for v in voters:
                    Reaction.toggle(v, gp, Reaction.KIND_THANK)
            g.refresh_from_db()
            self.assertTrue(g.is_l3_cultivator())
            return g

        g1 = make_cultivator("guard1")
        g2 = make_cultivator("guard2")
        g3 = make_cultivator("guard3")
        spam_post = Post.objects.create(
            author=self.bob,
            title="Low quality AI spam",
            body_md="这是一条疑似批量生成的低质量灌水内容，测试社区自动降权与自动隐藏过滤机制。",
        )

        # L2 (alice) and L1 (bob) CANNOT flag posts (only L3 谷中耕者+ & staff can)
        self.client.force_login(self.alice)
        self.assertEqual(
            self.client.post(reverse("toggle_post_flag", args=[spam_post.pk]), HTTP_HX_REQUEST="true").status_code,
            403,
        )
        self.client.force_login(self.bob)
        self.assertEqual(
            self.client.post(reverse("toggle_post_flag", args=[spam_post.pk]), HTTP_HX_REQUEST="true").status_code,
            403,
        )

        base_score = spam_post.gravity_score()

        # 1st L3 flag: still normal score & visible
        self.client.force_login(g1)
        r1 = self.client.post(reverse("toggle_post_flag", args=[spam_post.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(r1.status_code, 200)
        self.assertContains(r1, "[已标记]")
        spam_post.refresh_from_db()
        self.assertEqual(spam_post.flags_count, 1)

        # 2nd L3 flag: automatically penalized (gravity score drops sharply)
        self.client.force_login(g2)
        self.client.post(reverse("toggle_post_flag", args=[spam_post.pk]), HTTP_HX_REQUEST="true")
        spam_post.refresh_from_db()
        self.assertEqual(spam_post.flags_count, 2)
        self.assertLess(spam_post.gravity_score(), base_score * 0.3)
        self.assertContains(self.client.get(reverse("home")), spam_post.title)

        # 3rd L3 flag: automatically hidden from homepage and latest feeds without admin action
        self.client.force_login(g3)
        self.client.post(reverse("toggle_post_flag", args=[spam_post.pk]), HTTP_HX_REQUEST="true")
        spam_post.refresh_from_db()
        self.assertTrue(spam_post.is_auto_hidden)
        self.assertNotContains(self.client.get(reverse("home")), spam_post.title)
        self.assertNotContains(self.client.get(reverse("latest")), spam_post.title)

        # Admin override (flag_exempt=True) restores visibility if false positive
        spam_post.flag_exempt = True
        spam_post.save(update_fields=["flag_exempt"])
        self.assertContains(self.client.get(reverse("home")), spam_post.title)

    def test_quiet_active_reader_triggers_inviter_reward_and_comment_flood_valve(self):
        # Quiet reader invited by alice (whose quota is currently 0): never posts, only reads & gives thanks!
        self.alice.invite_quota = 0
        self.alice.save(update_fields=["invite_quota"])
        now = timezone.now()
        quiet = User.objects.create_user(
            username="quiet_curator",
            password="strong-password-123",
            invited_by=self.alice,
            date_joined=now - timedelta(days=8),
        )
        posts = [
            Post.objects.create(
                author=self.staff,
                title=f"Curated post {i}",
                body_md="这是一篇超过三十个字的实用工程笔记，供安静的读者阅读和赞赏。",
            )
            for i in range(3)
        ]
        # Give 3 thanks all on the SAME day -> NOT active member yet (needs >= 3 distinct days)
        for p in posts:
            Reaction.toggle(quiet, p, Reaction.KIND_THANK)
        self.assertFalse(quiet.is_active_member())
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.invite_quota, 0)

        # Spread 2 of those thanks across 2 earlier calendar days -> 3 thanks across 3 distinct active days!
        reactions = list(Reaction.objects.filter(user=quiet, kind=Reaction.KIND_THANK).order_by("id"))
        Reaction.objects.filter(pk=reactions[0].pk).update(created_at=now - timedelta(days=4))
        Reaction.objects.filter(pk=reactions[1].pk).update(created_at=now - timedelta(days=2))
        self.assertTrue(quiet.is_active_member())
        self.assertTrue(quiet.reward_inviter_if_eligible())
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.invite_quota, 1)  # 伯乐返码 triggered by quiet reader!

        # Invisible comment flood valve: 2 comments/min allowed, 3rd within 1 min blocked (429 on HTMX)
        c_root = Comment.objects.create(post=posts[0], author=self.staff, body_md="Root comment")
        self.client.force_login(self.bob)
        self.assertEqual(
            self.client.post(reverse("create_reply", args=[c_root.pk]), {"body_md": "Reply 1"}, HTTP_HX_REQUEST="true").status_code,
            200,
        )
        self.assertEqual(
            self.client.post(reverse("create_reply", args=[c_root.pk]), {"body_md": "Reply 2"}, HTTP_HX_REQUEST="true").status_code,
            200,
        )
        self.assertEqual(
            self.client.post(reverse("create_reply", args=[c_root.pk]), {"body_md": "Spam flood 3"}, HTTP_HX_REQUEST="true").status_code,
            429,
        )

    def test_hn_style_comment_thanks_visibility_and_recent_comments(self):
        """Option A (HN-style): comment tea button is always visible on post detail & /comments/,
        public count is hidden from non-authors, and only the comment author sees their count."""
        post = Post.objects.create(
            author=self.staff,
            title="HN comment tea test",
            body_md="这是一篇超过三十个字的测试帖子，用来验证评论热茶的 HN 风格显示与交互。",
        )
        comment = Comment.objects.create(
            post=post,
            author=self.bob,
            body_md="这是一条写得很认真的实战回应。",
        )

        # 1. Anonymous visitor: sees login link teacup on /p/<pk>/ and /comments/, no count
        for url in (reverse("post_detail", args=[post.pk]), reverse("recent_comments")):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, f'id="comment-thank-{comment.pk}"')
            self.assertContains(resp, "登录后给这条回复送一杯热茶")
            self.assertNotContains(resp, "仅你自己可见")

        # 2. L0 user in silent period (when NEW_MEMBER_SILENT_HOURS=24): muted static teacup without count, POST forbidden
        newbie = User.objects.create_user(
            username="l0_reader",
            password="strong-password-123",
            date_joined=timezone.now(),
        )
        self.client.force_login(newbie)
        with override_settings(NEW_MEMBER_SILENT_HOURS=24):
            resp_l0 = self.client.get(reverse("recent_comments"))
            self.assertContains(resp_l0, "布丁新客 24 小时静默期内暂不能送热茶")
            self.assertNotContains(resp_l0, f'hx-post="{reverse("toggle_comment_thank", args=[comment.pk])}"')
            self.assertEqual(
                self.client.post(reverse("toggle_comment_thank", args=[comment.pk]), HTTP_HX_REQUEST="true").status_code,
                403,
            )

        # 3. Logged-in non-author (alice): sees HTMX teacup button on /comments/ and /p/<pk>/, NO numeric count
        self.client.force_login(self.alice)
        for url in (
            reverse("post_detail", args=[post.pk]),
            reverse("recent_comments"),
            reverse("profile_comments", args=[self.bob.username]),
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, f'hx-post="{reverse("toggle_comment_thank", args=[comment.pk])}"')
            self.assertContains(resp, "给这条回复送一杯热茶")
            self.assertNotContains(resp, "仅你自己可见")

        # Alice sends tea via HTMX: button lights up, DB thanks_count=1, still NO numeric count shown to alice
        toggle_resp = self.client.post(
            reverse("toggle_comment_thank", args=[comment.pk]),
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(toggle_resp.status_code, 200)
        self.assertContains(toggle_resp, "teacup-lit.svg")
        self.assertContains(toggle_resp, 'aria-pressed="true"')
        self.assertNotContains(toggle_resp, "<span>1</span>")
        comment.refresh_from_db()
        self.assertEqual(comment.thanks_count, 1)

        # Reloading /comments/ as alice shows lit teacup state
        recent_after = self.client.get(reverse("recent_comments"))
        self.assertContains(recent_after, 'aria-pressed="true"')
        self.assertContains(recent_after, "已送热茶（点击可取消）")

        # 4. Comment author (bob): sees private received count (1) on post detail, /comments/, and /u/bob/comments/
        self.client.force_login(self.bob)
        for url in (
            reverse("post_detail", args=[post.pk]),
            reverse("recent_comments"),
            reverse("profile_comments", args=[self.bob.username]),
        ):
            resp_author = self.client.get(url)
            self.assertEqual(resp_author.status_code, 200)
            self.assertContains(resp_author, "这条回复收获了 1 杯热茶（仅你自己可见）")
            self.assertContains(resp_author, "<span>1</span>")
            self.assertContains(resp_author, "teacup-lit.svg")

    def test_minimal_reply_notifications_flow(self):
        # Anonymous users must log in to view /notifications/
        anon_resp = self.client.get(reverse("notifications"))
        self.assertEqual(anon_resp.status_code, 302)
        self.assertIn("/login/", anon_resp["Location"])

        alice_post = Post.objects.create(
            author=self.alice,
            title="Alice asks about SQLite backups",
            body_md="这是一篇超过三十个字的真实运维分享，讨论 SQLite 在单机生产环境下的增量备份策略。",
        )
        staff_post = Post.objects.create(
            author=self.staff,
            title="Staff shares deployment tips",
            body_md="这是一篇超过三十个字的部署笔记，记录 systemd 与 Caddy 搭配 Gunicorn 的配置。",
        )

        # Self-comment on own post does NOT notify alice
        Comment.objects.create(post=alice_post, author=self.alice, body_md="Self follow-up note")
        self.assertEqual(self.alice.unread_notifications_count(), 0)

        # 1) Bob replies to Alice's post -> unread count = 1
        c_post_reply = Comment.objects.create(
            post=alice_post,
            author=self.bob,
            body_md="推荐使用 sqlite3 .backup 或 Litestream。",
        )
        # 2) Alice comments on Staff's post, and Bob directly replies to Alice -> unread count = 2
        c_alice = Comment.objects.create(post=staff_post, author=self.alice, body_md="Caddy 自动 HTTPS 真省心")
        c_direct_reply = Comment.objects.create(
            post=staff_post,
            author=self.bob,
            parent=c_alice,
            reply_to_user=self.alice,
            body_md="同意，而且内存占用极低。",
        )
        # 3) Folded comment should NOT notify Alice
        Comment.objects.create(
            post=alice_post,
            author=self.staff,
            body_md="Folded spam comment",
            is_folded=True,
        )

        self.assertEqual(self.alice.unread_notifications_count(), 2)

        # Home page navbar highlights unread count for Alice
        self.client.force_login(self.alice)
        home_resp = self.client.get(reverse("home"))
        self.assertContains(home_resp, "nav-notify has-unread")
        self.assertContains(home_resp, "我的提醒 (2)")

        # Visiting /notifications/ displays both unread items and immediately marks them read
        notif_resp = self.client.get(reverse("notifications"))
        self.assertEqual(notif_resp.status_code, 200)
        self.assertContains(notif_resp, "回应了你的帖子")
        self.assertContains(notif_resp, "回复了你的评论")
        self.assertContains(notif_resp, c_post_reply.body_md)
        self.assertContains(notif_resp, c_direct_reply.body_md)
        self.assertContains(notif_resp, "notify-unread")
        self.assertNotContains(notif_resp, "Self follow-up note")
        self.assertNotContains(notif_resp, "Folded spam comment")
        self.assertNotContains(notif_resp, "nav-notify has-unread")

        # Subsequent visits show 0 unread and no unread highlight
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.unread_notifications_count(), 0)
        notif_again = self.client.get(reverse("notifications"))
        self.assertNotContains(notif_again, "notify-unread")
        home_after = self.client.get(reverse("home"))
        self.assertNotContains(home_after, "nav-notify has-unread")

    def test_fifteen_minute_edit_window_for_posts_and_comments(self):
        post = Post.objects.create(
            author=self.alice,
            title="Initial title with typo",
            body_md="这是一篇超过三十个字的测试帖子，用来验证发帖后十五分钟内可以自由修正错别字。",
        )
        comment = Comment.objects.create(
            post=post,
            author=self.bob,
            body_md="最初的回复内容（有个错别字）",
        )

        # 1. Author (alice) sees edit link and can edit post within 15 minutes
        self.client.force_login(self.alice)
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, reverse("post_edit", args=[post.pk]))

        edit_get = self.client.get(reverse("post_edit", args=[post.pk]))
        self.assertEqual(edit_get.status_code, 200)
        self.assertContains(edit_get, "保存修改")

        edit_post = self.client.post(
            reverse("post_edit", args=[post.pk]),
            {
                "title": "Fixed post title",
                "body_md": "这是一篇超过三十个字的修正后正文，已经修好了刚才的 Markdown 排版与错别字。",
                "url": "https://example.com/fixed",
            },
        )
        self.assertEqual(edit_post.status_code, 302)
        post.refresh_from_db()
        self.assertEqual(post.title, "Fixed post title")
        self.assertEqual(post.url, "https://example.com/fixed")
        self.assertIsNotNone(post.edited_at)

        detail_after = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail_after, "（已编辑）")

        # 2. Non-author (bob) cannot edit alice's post
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("post_edit", args=[post.pk])).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse("post_edit", args=[post.pk]),
                {"title": "Hacked", "body_md": "x" * 40, "url": ""},
            ).status_code,
            403,
        )

        # 3. Comment author (bob) can inline-edit comment via HTMX within 15 minutes
        c_get = self.client.get(reverse("comment_edit", args=[comment.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(c_get.status_code, 200)
        self.assertContains(c_get, "保存修改")

        c_post = self.client.post(
            reverse("comment_edit", args=[comment.pk]),
            {"body_md": "修正后的回复内容，更加清晰准确。"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(c_post.status_code, 200)
        self.assertContains(c_post, "修正后的回复内容，更加清晰准确。")
        self.assertContains(c_post, "（已编辑）")
        comment.refresh_from_db()
        self.assertIsNotNone(comment.edited_at)

        # Non-author (alice) cannot edit bob's comment
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse("comment_edit", args=[comment.pk])).status_code, 403)

        # 4. After 15 minutes, regular authors are locked out of editing post & comment
        expired_time = timezone.now() - timedelta(minutes=16)
        Post.objects.filter(pk=post.pk).update(created_at=expired_time)
        Comment.objects.filter(pk=comment.pk).update(created_at=expired_time)

        detail_expired = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertNotContains(detail_expired, reverse("post_edit", args=[post.pk]))
        self.assertEqual(self.client.get(reverse("post_edit", args=[post.pk])).status_code, 302)
        self.assertEqual(
            self.client.post(
                reverse("post_edit", args=[post.pk]),
                {"title": "Too late", "body_md": "超过十五分钟后尝试修改正文内容，应该被拒绝并返回四零三状态码。", "url": ""},
            ).status_code,
            403,
        )

        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("comment_edit", args=[comment.pk])).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse("comment_edit", args=[comment.pk]),
                {"body_md": "Too late comment edit"},
                HTTP_HX_REQUEST="true",
            ).status_code,
            403,
        )

        # 5. Staff can still edit aged post if needed
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("post_edit", args=[post.pk])).status_code, 200)

    def test_custom_16x16_pixel_avatar_svg_and_editor(self):
        # 1. Every user gets a valid 16x16 SVG avatar endpoint with immutable versioned cache
        url = self.alice.avatar_url
        self.assertIn(f"/u/{self.alice.username}/avatar.svg?v=", url)
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("image/svg+xml", resp["Content-Type"])
        self.assertIn("immutable", resp["Cache-Control"])
        self.assertContains(resp, 'viewBox="0 0 16 16"')
        self.assertContains(resp, 'shape-rendering="crispEdges"')

        # 2. Profile edit page renders interactive pixel avatar studio
        self.client.force_login(self.alice)
        edit_page = self.client.get(reverse("profile_edit"))
        self.assertEqual(edit_page.status_code, 200)
        self.assertContains(edit_page, "avatar-studio")
        self.assertContains(edit_page, "随机捏一个")

        # 3. Updating avatar_config updates hash and strips/falls back any malicious/invalid values
        old_hash = self.alice.avatar_hash
        self.client.post(
            reverse("profile_edit"),
            {
                "avatar_config": '{"bg":"night","skin":"robot","hair":"hoodie","hair_color":"maple","eyes":"sunglasses","mouth":"grin","shirt":"amber","accessory":"straw_hat","xss":"<script>alert(1)</script>"}',
                "working_on": "捏一个像素小机器人",
            },
        )
        self.alice.refresh_from_db()
        self.assertNotEqual(self.alice.avatar_hash, old_hash)
        self.assertEqual(self.alice.avatar_config["skin"], "robot")
        self.assertEqual(self.alice.avatar_config["accessory"], "straw_hat")
        self.assertNotIn("xss", self.alice.avatar_config)

        svg_resp = self.client.get(self.alice.avatar_url)
        self.assertNotContains(svg_resp, "<script>")
        self.assertContains(svg_resp, "#283044")  # night background color

        # 4. Instant avatar save endpoint persists immediately and returns fresh versioned URL
        instant_resp = self.client.post(
            reverse("profile_avatar_update"),
            {
                "avatar_config": '{"bg":"sage","skin":"cat","hair":"bald","hair_color":"ink","eyes":"happy","mouth":"cat","shirt":"forest","accessory":"maple_clip"}',
            },
        )
        self.assertEqual(instant_resp.status_code, 200)
        payload = instant_resp.json()
        self.assertTrue(payload["ok"])
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.avatar_config["skin"], "cat")
        self.assertEqual(payload["avatar_url"], self.alice.avatar_url)

    def test_rss_feed_excludes_drafts_and_hidden_posts(self):
        pub = Post.objects.create(
            author=self.alice,
            title="Public RSS Post",
            url="https://example.com/rss-demo",
            body_md="这是一篇超过三十个字的公开发布帖子，用于验证全站 RSS 订阅源输出正常。",
        )
        Post.objects.create(
            author=self.staff,
            title="Secret Draft Post",
            is_draft=True,
            body_md="这是一篇超过三十个字的后台草稿，不应该出现在公开 RSS 订阅源里面。",
        )
        Post.objects.create(
            author=self.bob,
            title="Flag Hidden Post",
            flags_count=3,
            body_md="这是一篇超过三十个字且已被自动过滤隐藏的帖子，也不应该出现在 RSS 里。",
        )

        resp = self.client.get(reverse("rss_feed"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("application/rss+xml", resp["Content-Type"])
        self.assertContains(resp, "Public RSS Post")
        self.assertContains(resp, f"/p/{pub.pk}/")
        self.assertContains(resp, "https://example.com/rss-demo")
        self.assertNotContains(resp, "Secret Draft Post")
        self.assertNotContains(resp, "Flag Hidden Post")

        home_resp = self.client.get(reverse("home"))
        self.assertContains(home_resp, 'type="application/rss+xml"')
        self.assertContains(home_resp, reverse("rss_feed"))

    def test_own_vs_other_profile_posts_and_comments_layout(self):
        self.client.force_login(self.alice)
        # Viewing own posts/comments/bookmarks: unified layout WITH right sidebar and 回到首页
        for url, title in (
            (reverse("profile_posts", args=[self.alice.username]), "我的发帖"),
            (reverse("profile_comments", args=[self.alice.username]), "我的回应"),
            (reverse("bookmarks"), "我的收藏"),
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, title)
            self.assertContains(resp, 'class="side-col"')
            self.assertContains(resp, "回到首页")
            self.assertNotContains(resp, "返回资料卡")

        # Viewing another member's posts/comments: centered layout WITHOUT right sidebar, WITH 返回资料卡
        for url in (
            reverse("profile_posts", args=[self.bob.username]),
            reverse("profile_comments", args=[self.bob.username]),
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "返回资料卡")
            self.assertNotContains(resp, 'class="side-col"')

    @override_settings(
        TURNSTILE_SITE_KEY="test-site-key",
        TURNSTILE_SECRET_KEY="test-secret-key",
        TRUST_CLOUDFLARE_HEADERS=True,
    )
    def test_knock_turnstile_and_cloudflare_real_ip(self):
        # GET /knock/ renders Cloudflare Turnstile widget & script when keys are configured
        get_resp = self.client.get(reverse("knock"))
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'class="cf-turnstile"')
        self.assertContains(get_resp, 'data-sitekey="test-site-key"')
        self.assertContains(get_resp, "challenges.cloudflare.com/turnstile/v0/api.js")

        aged_ts = _make_knock_ts_token(int(time.time()) - 10)

        # Missing Turnstile response token is rejected without saving
        missing_token_resp = self.client.post(
            reverse("knock"),
            {
                "email": "turnstile_fail@example.com",
                "profile_url": "",
                "intro": "这是一条超过十五个字的真人申请内容，但未通过人机验证。",
                "knock_ts": aged_ts,
            },
            HTTP_CF_CONNECTING_IP="203.0.113.42",
            HTTP_X_FORWARDED_FOR="172.71.151.157",
        )
        self.assertContains(missing_token_resp, "人机验证未通过")
        self.assertEqual(KnockRequest.objects.count(), 0)

        # Mocked Cloudflare siteverify returning success=False is rejected
        with patch("core.views._verify_turnstile_token", return_value=False) as mock_verify:
            fail_resp = self.client.post(
                reverse("knock"),
                {
                    "email": "turnstile_fail@example.com",
                    "profile_url": "",
                    "intro": "这是一条超过十五个字的真人申请内容，测试校验失败分支。",
                    "knock_ts": aged_ts,
                    "cf-turnstile-response": "bad-token",
                },
                HTTP_CF_CONNECTING_IP="203.0.113.42",
                HTTP_X_FORWARDED_FOR="172.71.151.157",
            )
            self.assertContains(fail_resp, "人机验证未通过")
            mock_verify.assert_called_once_with("bad-token", "203.0.113.42")
        self.assertEqual(KnockRequest.objects.count(), 0)

        # Mocked Cloudflare siteverify returning success=True saves with real CF-Connecting-IP (not edge IP)
        with patch("core.views._verify_turnstile_token", return_value=True) as mock_verify:
            ok_resp = self.client.post(
                reverse("knock"),
                {
                    "email": "turnstile_ok@example.com",
                    "profile_url": "https://github.com/realhuman",
                    "intro": "这是一条超过十五个字的真人申请内容，已经顺利通过验证。",
                    "knock_ts": aged_ts,
                    "cf-turnstile-response": "valid-token",
                },
                HTTP_CF_CONNECTING_IP="203.0.113.42",
                HTTP_X_FORWARDED_FOR="172.71.151.157",
            )
            self.assertEqual(ok_resp.status_code, 200)
            self.assertContains(ok_resp, "已收到你的敲门入谷申请")
            self.assertNotContains(ok_resp, 'class="cf-turnstile"')
            mock_verify.assert_called_once_with("valid-token", "203.0.113.42")
        saved = KnockRequest.objects.get(email="turnstile_ok@example.com")
        self.assertEqual(saved.submit_ip, "203.0.113.42")

    def test_resend_email_backend_knock_invite_and_password_reset(self):
        import io
        import json as _json
        import re
        from django.contrib.admin.sites import AdminSite
        from django.core import mail
        from django.test import RequestFactory
        from .admin import KnockRequestAdmin
        from .email_backend import ResendEmailBackend

        # 1. ResendEmailBackend posts clean JSON with Bearer auth & reply_to via stdlib urllib
        captured = {}

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def _fake_urlopen(req, timeout=10):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["ua"] = req.get_header("User-agent")
            captured["payload"] = _json.loads(req.data.decode("utf-8"))
            return _FakeResp(b'{"id":"re_msg_123"}')

        with override_settings(
            RESEND_API_KEY="re_test_secret_123",
            DEFAULT_FROM_EMAIL="布丁谷 <bud@budingu.com>",
            EMAIL_REPLY_TO="owner@example.com",
        ):
            backend = ResendEmailBackend()
            msg = mail.EmailMessage(
                subject="测试主题",
                body="测试正文",
                to=["reader@example.com"],
            )
            with patch("core.email_backend.urllib.request.urlopen", side_effect=_fake_urlopen):
                sent = backend.send_messages([msg])

        self.assertEqual(sent, 1)
        self.assertEqual(captured["url"], "https://api.resend.com/emails")
        self.assertEqual(captured["auth"], "Bearer re_test_secret_123")
        self.assertIn("budingu-mail", captured["ua"])
        self.assertEqual(captured["payload"]["from"], "布丁谷 <bud@budingu.com>")
        self.assertEqual(captured["payload"]["to"], ["reader@example.com"])
        self.assertEqual(captured["payload"]["reply_to"], ["owner@example.com"])
        self.assertEqual(captured["payload"]["text"], "测试正文")

        # 2. Admin approving a KnockRequest automatically sends welcome email with 72h register link
        mail.outbox.clear()
        knock = KnockRequest.objects.create(
            email="welcome_friend@example.com",
            profile_url="https://github.com/welcomefriend",
            intro="业余折腾 AI 编程工具，想和真正在做产品的朋友交流体验。",
        )
        self.assertEqual(knock.welcome_message, "欢迎入住布丁谷")
        rf = RequestFactory()
        admin_req = rf.post("/admin/")
        admin_req.user = self.staff
        k_admin = KnockRequestAdmin(KnockRequest, AdminSite())
        k_admin.message_user = lambda *a, **kw: None

        with override_settings(SITE_BASE_URL="https://budingu.com"):
            k_admin.approve_and_issue_invite(admin_req, KnockRequest.objects.filter(pk=knock.pk))

        knock.refresh_from_db()
        self.assertEqual(knock.status, KnockRequest.STATUS_APPROVED)
        self.assertIsNotNone(knock.invite_code)
        self.assertEqual(len(mail.outbox), 1)
        invite_mail = mail.outbox[0]
        self.assertEqual(invite_mail.to, ["welcome_friend@example.com"])
        self.assertIn("欢迎来到布丁谷", invite_mail.subject)
        expected_default_body = (
            "你好，\n\n"
            "欢迎入住布丁谷\n\n"
            "点击下方链接即可直接注册入谷（已自动填入邀请码）：\n"
            f"https://budingu.com/register/?code={knock.invite_code.code}\n\n"
            f"邀请码：{knock.invite_code.code}\n"
            "有效期：72 小时内有效（若超时未注册可再次联系）。\n\n"
            "记得去定制一颗属于自己的 16×16 像素头像 :)\n\n"
            "—— bud · 布丁谷\n"
        )
        self.assertEqual(invite_mail.body, expected_default_body)

        # Resend admin action sends again for valid unused approved knocks
        k_admin.resend_invite_email(admin_req, KnockRequest.objects.filter(pk=knock.pk))
        self.assertEqual(len(mail.outbox), 2)

        # 2b. Admin change page: custom welcome_message is required and sent via one-click _approve_and_send
        mail.outbox.clear()
        custom_knock = KnockRequest.objects.create(
            email="custom_msg@example.com",
            profile_url="https://github.com/custommsg",
            intro="正在用 AI 做一款效率小工具，想和同行切磋实战心得。",
        )
        self.client.force_login(self.staff)
        change_url = reverse("admin:core_knockrequest_change", args=[custom_knock.pk])
        get_change = self.client.get(change_url)
        self.assertEqual(get_change.status_code, 200)
        self.assertContains(get_change, "欢迎入住布丁谷")
        self.assertContains(get_change, 'name="_approve_and_send"')

        # Whitespace-only welcome_message is rejected without approving or sending email
        empty_resp = self.client.post(
            change_url,
            {
                "email": custom_knock.email,
                "profile_url": custom_knock.profile_url,
                "intro": custom_knock.intro,
                "submit_ip": "",
                "welcome_message": "   \n  ",
                "status": KnockRequest.STATUS_PENDING,
                "_approve_and_send": "通过审核并发送邀请邮件（72 小时有效）",
            },
        )
        self.assertEqual(empty_resp.status_code, 200)
        self.assertContains(empty_resp, "自定义欢迎语不能为空。")
        custom_knock.refresh_from_db()
        self.assertEqual(custom_knock.status, KnockRequest.STATUS_PENDING)
        self.assertIsNone(custom_knock.invite_code)
        self.assertEqual(len(mail.outbox), 0)

        # Custom welcome_message + _approve_and_send approves, issues 72h code, and sends custom email
        custom_line = "看到你在折腾 AI 小工具，茶已经泡好了，欢迎来谷里聊聊实战坑。"
        with override_settings(SITE_BASE_URL="https://budingu.com"):
            ok_change = self.client.post(
                change_url,
                {
                    "email": custom_knock.email,
                    "profile_url": custom_knock.profile_url,
                    "intro": custom_knock.intro,
                    "submit_ip": "",
                    "welcome_message": custom_line,
                    "status": KnockRequest.STATUS_PENDING,
                    "_approve_and_send": "通过审核并发送邀请邮件（72 小时有效）",
                },
            )
        self.assertEqual(ok_change.status_code, 302)
        custom_knock.refresh_from_db()
        self.assertEqual(custom_knock.status, KnockRequest.STATUS_APPROVED)
        self.assertEqual(custom_knock.welcome_message, custom_line)
        self.assertIsNotNone(custom_knock.invite_code)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(f"你好，\n\n{custom_line}\n\n点击下方链接", mail.outbox[0].body)

        # After approval, change view shows _resend_invite and resends with updated message without minting a 2nd code
        first_invite_id = custom_knock.invite_code_id
        after_get = self.client.get(change_url)
        self.assertContains(after_get, 'name="_resend_invite"')
        self.assertNotContains(after_get, 'name="_approve_and_send"')
        updated_line = "补充一句：进谷后先逛逛首页，有想法直接发帖聊。"
        with override_settings(SITE_BASE_URL="https://budingu.com"):
            resend_resp = self.client.post(
                change_url,
                {
                    "email": custom_knock.email,
                    "profile_url": custom_knock.profile_url,
                    "intro": custom_knock.intro,
                    "submit_ip": "",
                    "welcome_message": updated_line,
                    "status": KnockRequest.STATUS_APPROVED,
                    "_resend_invite": "保存自定义欢迎语并重发邀请邮件",
                },
            )
        self.assertEqual(resend_resp.status_code, 302)
        custom_knock.refresh_from_db()
        self.assertEqual(custom_knock.invite_code_id, first_invite_id)
        self.assertEqual(custom_knock.welcome_message, updated_line)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(f"你好，\n\n{updated_line}\n\n点击下方链接", mail.outbox[1].body)

        # Defense-in-depth: list action skips rows whose welcome_message is empty in DB
        mail.outbox.clear()
        blank_knock = KnockRequest.objects.create(
            email="blank_db@example.com",
            intro="用于验证后台批量操作拦截空欢迎语的测试记录。",
        )
        KnockRequest.objects.filter(pk=blank_knock.pk).update(welcome_message="   ")
        k_admin.approve_and_issue_invite(admin_req, KnockRequest.objects.filter(pk=blank_knock.pk))
        blank_knock.refresh_from_db()
        self.assertEqual(blank_knock.status, KnockRequest.STATUS_PENDING)
        self.assertIsNone(blank_knock.invite_code)
        self.assertEqual(len(mail.outbox), 0)
        self.client.logout()

        # 3. Login page links to password reset, and end-to-end password reset flow works
        login_resp = self.client.get(reverse("login"))
        self.assertContains(login_resp, reverse("password_reset"))

        mail.outbox.clear()
        reset_resp = self.client.post(reverse("password_reset"), {"email": self.alice.email})
        self.assertRedirects(reset_resp, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        reset_mail = mail.outbox[0]
        self.assertEqual(reset_mail.to, [self.alice.email])
        self.assertIn("重置你的登录密码", reset_mail.subject)

        match = re.search(r"https?://[^/\s]+(/password-reset/[^\s]+)", reset_mail.body)
        self.assertIsNotNone(match)
        confirm_url = match.group(1)

        # Follow reset link (Django redirects to set-password token view) and submit new password
        confirm_get = self.client.get(confirm_url, follow=True)
        self.assertEqual(confirm_get.status_code, 200)
        self.assertContains(confirm_get, "设置新密码")
        final_confirm_url = confirm_get.request["PATH_INFO"]
        confirm_post = self.client.post(
            final_confirm_url,
            {
                "new_password1": "NewBudinguPass!2026",
                "new_password2": "NewBudinguPass!2026",
            },
        )
        self.assertRedirects(confirm_post, reverse("password_reset_complete"))

        # Verify alice can log in with her newly reset password
        self.assertTrue(
            self.client.login(username=self.alice.username, password="NewBudinguPass!2026")
        )

    def test_valley_forest_lifecycle_one_tree_and_post_linking(self):
        # 1. Exactly 8 species (5 public + 3 mystic, no sakura) x 6 stages render valid 24x24 SVGs; invalid returns 404
        self.assertEqual(len(PUBLIC_TREE_SPECIES), 5)
        self.assertEqual(len(MYSTIC_TREE_SPECIES), 3)
        self.assertEqual(len(TREE_SPECIES), 8)
        self.assertEqual(len(TREE_STAGES), 6)
        self.assertNotIn("sakura", [sp["id"] for sp in TREE_SPECIES])
        for sp in TREE_SPECIES:
            for st in TREE_STAGES:
                resp = self.client.get(reverse("tree_icon_svg", args=[sp["id"], st["id"]]))
                self.assertEqual(resp.status_code, 200)
                self.assertIn("image/svg+xml", resp["Content-Type"])
                self.assertIn(b'viewBox="0 0 24 24"', resp.content)
        self.assertEqual(
            self.client.get(reverse("tree_icon_svg", args=["sakura", "grown"])).status_code, 404
        )
        self.assertEqual(
            self.client.get(reverse("tree_icon_svg", args=["maple", "unknown"])).status_code, 404
        )

        # Nav places 谷林 right after 首页, before 沙盒
        nav_html = self.client.get(reverse("home")).content.decode("utf-8")
        self.assertLess(nav_html.index(">首页<"), nav_html.index(">谷林<"))
        self.assertLess(nav_html.index(">谷林<"), nav_html.index(">沙盒<"))

        today = timezone.localdate()

        # 2. Planting a tree: cannot plant directly as withered or with future started_on
        self.client.force_login(self.alice)
        bad_plant = self.client.post(
            reverse("tree_plant"),
            {
                "name": "DirectDead",
                "tagline": "测试不能直接种成枯木",
                "started_on": today.isoformat(),
                "species": "pine",
                "stage": ProjectTree.STAGE_WITHERED,
            },
        )
        self.assertEqual(bad_plant.status_code, 200)
        self.assertEqual(ProjectTree.objects.count(), 0)

        future_plant = self.client.post(
            reverse("tree_plant"),
            {
                "name": "FutureTree",
                "tagline": "测试启动日期不能晚于今天",
                "started_on": (today + timedelta(days=1)).isoformat(),
                "species": "pine",
                "stage": ProjectTree.STAGE_SEED,
            },
        )
        self.assertEqual(future_plant.status_code, 200)
        self.assertContains(future_plant, "播种 · 启动日期不能晚于今天")
        self.assertEqual(ProjectTree.objects.count(), 0)

        plant_resp = self.client.post(
            reverse("tree_plant"),
            {
                "name": "BudNote",
                "tagline": "给独立开发者用的极简本地 AI 复盘笔记",
                "url": "https://budnote.dev",
                "started_on": today.isoformat(),
                "species": "pine",
                "stage": ProjectTree.STAGE_SEED,
                "note": "周末刚买下域名，正式播种！",
            },
        )
        tree1 = ProjectTree.objects.get(owner=self.alice, name="BudNote")
        self.assertRedirects(plant_resp, reverse("tree_detail", args=[tree1.pk]))
        self.assertEqual(tree1.stage, ProjectTree.STAGE_SEED)
        self.assertEqual(tree1.started_on, today)
        self.assertEqual(tree1.logs.count(), 1)
        self.assertEqual(tree1.logs.first().note, "周末刚买下域名，正式播种！")

        # 3. Tiered active tree quota: L2 alice has 6 slots, L1 bob has 3 slots
        self.assertEqual(self.alice.max_active_trees, 6)
        self.assertEqual(self.bob.max_active_trees, 3)
        self.assertEqual(self.client.get(reverse("tree_plant")).status_code, 200)

        # 4. Stage progression (树苗 · 内测中 -> 成树 · 上线) and watering notes
        sapling_resp = self.client.post(
            reverse("tree_update_stage", args=[tree1.pk]),
            {
                "stage": ProjectTree.STAGE_SAPLING,
                "note": "邀请了 5 位朋友开始内测",
            },
        )
        self.assertRedirects(sapling_resp, reverse("tree_detail", args=[tree1.pk]))
        tree1.refresh_from_db()
        self.assertEqual(tree1.get_stage_display(), "树苗 · 内测中")

        stage_resp = self.client.post(
            reverse("tree_update_stage", args=[tree1.pk]),
            {
                "stage": ProjectTree.STAGE_GROWN,
                "note": "第一版公开上线，欢迎来试用",
            },
        )
        self.assertRedirects(stage_resp, reverse("tree_detail", args=[tree1.pk]))
        tree1.refresh_from_db()
        self.assertEqual(tree1.stage, ProjectTree.STAGE_GROWN)
        self.assertEqual(tree1.get_stage_display(), "成树 · 上线")
        self.assertEqual(tree1.logs.count(), 3)

        # Non-owner cannot update stage or archive
        self.client.force_login(self.bob)
        self.assertEqual(
            self.client.post(
                reverse("tree_update_stage", args=[tree1.pk]),
                {"stage": ProjectTree.STAGE_FRUIT, "note": "越权修改"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("tree_archive", args=[tree1.pk]),
                {"archived_on": today.isoformat(), "epitaph": "越权归档", "confirm_archive": "on"},
            ).status_code,
            403,
        )

        # 5. Linking a post to the tree via /submit/?tree=<pk> shows up on feed, detail, tree timeline, and profile
        self.client.force_login(self.alice)
        preselect_get = self.client.get(f"{reverse('post_create')}?tree={tree1.pk}")
        self.assertContains(preselect_get, "BudNote（成树 · 上线）")
        post_resp = self.client.post(
            reverse("post_create"),
            {
                "title": "BudNote 上线第一周踩坑复盘",
                "body_md": "这是一篇超过三十个字的真实开发复盘帖子，记录了上线第一周遇到的 SQLite 与邮件配置问题。",
                "url": "https://budnote.dev",
                "tree": str(tree1.pk),
                "human_confirm": "on",
            },
        )
        linked_post = Post.objects.get(title="BudNote 上线第一周踩坑复盘")
        self.assertRedirects(post_resp, reverse("post_detail", args=[linked_post.pk]))
        self.assertEqual(linked_post.tree_id, tree1.pk)

        home_resp = self.client.get(reverse("home"))
        self.assertContains(home_resp, "谷林")
        self.assertContains(home_resp, "BudNote")
        detail_resp = self.client.get(reverse("tree_detail", args=[tree1.pk]))
        self.assertContains(detail_resp, "BudNote 上线第一周踩坑复盘")
        self.assertContains(detail_resp, "成树 · 上线")
        self.assertContains(detail_resp, "解锁")
        profile_resp = self.client.get(reverse("profile", args=[self.alice.username]))
        self.assertContains(profile_resp, "个人森林")
        self.assertContains(profile_resp, "BudNote")

        # 6. Archive blocked when started_on is < 7 days ago
        self.assertFalse(tree1.can_archive)
        early_archive = self.client.post(
            reverse("tree_archive", args=[tree1.pk]),
            {
                "archived_on": today.isoformat(),
                "epitaph": "太早归档应该被拦",
                "confirm_archive": "on",
            },
        )
        self.assertRedirects(early_archive, reverse("tree_detail", args=[tree1.pk]))
        tree1.refresh_from_db()
        self.assertEqual(tree1.stage, ProjectTree.STAGE_GROWN)
        self.assertIsNone(tree1.archived_on)

        # 7. When started_on is 20 days ago, archived_on must STILL be >= started_on + 7 days and <= today
        start_20d = today - timedelta(days=20)
        ProjectTree.objects.filter(pk=tree1.pk).update(started_on=start_20d)
        tree1.refresh_from_db()
        self.assertTrue(tree1.can_archive)

        # archived_on only 5 days after started_on -> rejected!
        self.client.post(
            reverse("tree_archive", args=[tree1.pk]),
            {
                "archived_on": (start_20d + timedelta(days=5)).isoformat(),
                "epitaph": "间隔不足7天应被拦截",
                "confirm_archive": "on",
            },
        )
        tree1.refresh_from_db()
        self.assertEqual(tree1.stage, ProjectTree.STAGE_GROWN)
        self.assertIsNone(tree1.archived_on)

        # Missing confirm checkbox -> rejected!
        self.client.post(
            reverse("tree_archive", args=[tree1.pk]),
            {"archived_on": today.isoformat(), "epitaph": "未勾选确认"},
        )
        tree1.refresh_from_db()
        self.assertEqual(tree1.stage, ProjectTree.STAGE_GROWN)

        # Valid archived_on (10 days after started_on) + confirm -> succeeds!
        real_archive_date = start_20d + timedelta(days=10)
        archive_resp = self.client.post(
            reverse("tree_archive", args=[tree1.pk]),
            {
                "archived_on": real_archive_date.isoformat(),
                "epitaph": "做了两周发现大家更习惯直接写 Markdown，但学会了本地优先同步。",
                "confirm_archive": "on",
            },
        )
        self.assertRedirects(archive_resp, reverse("tree_detail", args=[tree1.pk]))
        tree1.refresh_from_db()
        self.assertEqual(tree1.stage, ProjectTree.STAGE_WITHERED)
        self.assertEqual(tree1.get_stage_display(), "枯木 · 归档")
        self.assertEqual(tree1.archived_on, real_archive_date)
        self.assertEqual(tree1.age_label, "存续 10 天")
        self.assertEqual(tree1.epitaph, "做了两周发现大家更习惯直接写 Markdown，但学会了本地优先同步。")

        # Forest filter shows archived tree in 枯木 · 归档
        withered_list = self.client.get(f"{reverse('forest')}?stage=withered")
        self.assertContains(withered_list, "BudNote")
        self.assertContains(withered_list, "枯木 · 归档")

        # Now alice can immediately plant her second tree with a real start date!
        plant2_resp = self.client.post(
            reverse("tree_plant"),
            {
                "name": "BudSync",
                "tagline": "轻量跨端 Markdown 同步工具",
                "started_on": (today - timedelta(days=3)).isoformat(),
                "species": "palm",
                "stage": ProjectTree.STAGE_SPROUT,
            },
        )
        tree2 = ProjectTree.objects.get(owner=self.alice, name="BudSync")
        self.assertRedirects(plant2_resp, reverse("tree_detail", args=[tree2.pk]))
        self.assertEqual(tree2.stage, ProjectTree.STAGE_SPROUT)
        self.assertEqual(tree2.started_on, today - timedelta(days=3))
        self.assertEqual(ProjectTree.objects.filter(owner=self.alice).count(), 2)

    def test_tree_watering_daily_cap_and_tree_note_notifications(self):
        today = timezone.localdate()
        alice_tree = ProjectTree.objects.create(
            owner=self.alice,
            name="BudWaterDemo",
            tagline="测试谷林浇水与树下留言反馈机制",
            species="cactus",
            stage=ProjectTree.STAGE_SPROUT,
            started_on=today - timedelta(days=10),
        )

        # 1. Owner cannot water their own tree (403)
        self.client.force_login(self.alice)
        self.assertEqual(
            self.client.post(reverse("tree_water", args=[alice_tree.pk]), HTTP_HX_REQUEST="true").status_code,
            403,
        )

        # 2. Bob waters Alice's active tree once via HTMX -> water_count=1, lit droplet, NO notification to Alice!
        self.client.force_login(self.bob)
        w1 = self.client.post(
            reverse("tree_water", args=[alice_tree.pk]),
            {"mode": "detail"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(w1.status_code, 200)
        self.assertContains(w1, "water-drop-lit.svg")
        self.assertContains(w1, "今日已浇水")
        alice_tree.refresh_from_db()
        self.assertEqual(alice_tree.water_count, 1)
        self.assertEqual(self.alice.unread_notifications_count(), 0)

        # Second water on same tree same day is idempotent (count stays 1)
        self.client.post(reverse("tree_water", args=[alice_tree.pk]), HTTP_HX_REQUEST="true")
        alice_tree.refresh_from_db()
        self.assertEqual(alice_tree.water_count, 1)

        # Tree detail shows bob in recent waterers bar
        detail_resp = self.client.get(reverse("tree_detail", args=[alice_tree.pk]))
        self.assertContains(detail_resp, self.bob.username)
        self.assertContains(detail_resp, "累计浇了")

        # Next calendar day (simulated by backdating previous water to yesterday) -> Bob can water again!
        TreeWater.objects.filter(tree=alice_tree, user=self.bob).update(
            watered_on=today - timedelta(days=1)
        )
        self.client.post(reverse("tree_water", args=[alice_tree.pk]), HTTP_HX_REQUEST="true")
        alice_tree.refresh_from_db()
        self.assertEqual(alice_tree.water_count, 2)

        # 3. Daily cap: max 10 distinct trees watered per user per day (11th tree blocked!)
        extra_trees = []
        for idx in range(10):
            owner = User.objects.create_user(
                username=f"planter_{idx}",
                password="strong-password-123",
                date_joined=timezone.now() - timedelta(days=5),
            )
            extra_trees.append(
                ProjectTree.objects.create(
                    owner=owner,
                    name=f"Tree{idx}",
                    tagline=f"测试第 {idx} 棵项目树",
                    species="pine",
                    stage=ProjectTree.STAGE_SEED,
                )
            )
        # Bob already watered alice_tree today (1/10); water 9 more -> reaches 10/10
        for t in extra_trees[:9]:
            r = self.client.post(reverse("tree_water", args=[t.pk]), HTTP_HX_REQUEST="true")
            self.assertEqual(r.status_code, 200)
            t.refresh_from_db()
            self.assertEqual(t.water_count, 1)

        # 11th tree today is rejected by the daily cap!
        eleventh = extra_trees[9]
        r_limit = self.client.post(reverse("tree_water", args=[eleventh.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(r_limit.status_code, 200)
        self.assertContains(r_limit, "今日已给 10 棵树浇过水")
        eleventh.refresh_from_db()
        self.assertEqual(eleventh.water_count, 0)

        # 4. Archived (枯木 · 归档) tree cannot be watered (403)
        dead_owner = User.objects.create_user(
            username="dead_tree_owner",
            password="strong-password-123",
            date_joined=timezone.now() - timedelta(days=20),
        )
        dead_tree = ProjectTree.objects.create(
            owner=dead_owner,
            name="OldArchivedTree",
            tagline="已经归档的枯木项目",
            species="maple",
            stage=ProjectTree.STAGE_WITHERED,
            started_on=today - timedelta(days=20),
            archived_on=today - timedelta(days=2),
        )
        self.assertEqual(
            self.client.post(reverse("tree_water", args=[dead_tree.pk]), HTTP_HX_REQUEST="true").status_code,
            403,
        )

        # 5. Tree notes: Bob leaves feedback under Alice's tree (and archived tree) -> Alice gets unread notification!
        note_resp = self.client.post(
            reverse("tree_note_create", args=[alice_tree.pk]),
            {"body_md": "刚试了你的小工具，**打开很快**！<script>alert(1)</script>"},
        )
        note = TreeNote.objects.get(tree=alice_tree, author=self.bob)
        self.assertRedirects(note_resp, f"{reverse('tree_detail', args=[alice_tree.pk])}#note-{note.pk}")
        self.assertEqual(self.alice.unread_notifications_count(), 1)

        # Archived tree also allows feedback notes
        dead_note_resp = self.client.post(
            reverse("tree_note_create", args=[dead_tree.pk]),
            {"body_md": "感谢真诚复盘，学到了很多。"},
        )
        self.assertEqual(dead_note_resp.status_code, 302)
        self.assertEqual(TreeNote.objects.filter(tree=dead_tree).count(), 1)

        # Alice visits /notifications/: sees Bob's tree note (XSS sanitized) and unread count clears to 0
        self.client.force_login(self.alice)
        notif_resp = self.client.get(reverse("notifications"))
        self.assertEqual(notif_resp.status_code, 200)
        self.assertContains(notif_resp, "在你的项目树下留了言")
        self.assertContains(notif_resp, "BudWaterDemo")
        self.assertContains(notif_resp, "<strong>打开很快</strong>")
        self.assertNotContains(notif_resp, "<script>alert(1)")
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.unread_notifications_count(), 0)

        # Alice cannot delete Bob's note (403); Bob can delete his own note
        self.assertEqual(
            self.client.post(reverse("tree_note_delete", args=[note.pk])).status_code,
            403,
        )
        self.client.force_login(self.bob)
        del_resp = self.client.post(reverse("tree_note_delete", args=[note.pk]))
        self.assertRedirects(del_resp, f"{reverse('tree_detail', args=[alice_tree.pk])}#notes")
        self.assertFalse(TreeNote.objects.filter(pk=note.pk).exists())

    def test_admin_index_lists_pending_knocks_oldest_first(self):
        now = timezone.now()
        older = KnockRequest.objects.create(
            email="older_knock@example.com",
            intro="我是较早敲门的开发者，正在做一个小工具。",
            profile_url="https://github.com/older",
        )
        newer = KnockRequest.objects.create(
            email="newer_knock@example.com",
            intro="我是较晚敲门的开发者，正在做一个小游戏。",
        )
        approved = KnockRequest.objects.create(
            email="already_approved@example.com",
            intro="我已经审核通过了，不应该出现在待审核列表。",
            status=KnockRequest.STATUS_APPROVED,
        )
        KnockRequest.objects.filter(pk=older.pk).update(created_at=now - timedelta(hours=5))
        KnockRequest.objects.filter(pk=newer.pk).update(created_at=now - timedelta(hours=1))

        self.client.force_login(self.staff)
        resp = self.client.get(reverse("admin:index"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "待审核敲门申请（2）")
        self.assertContains(resp, older.email)
        self.assertContains(resp, newer.email)
        self.assertNotContains(resp, approved.email)

        body = resp.content.decode("utf-8")
        self.assertLess(body.index(older.email), body.index(newer.email))

    def test_mystic_trees_url_lock_and_unveil(self):
        today = timezone.localdate()
        secret_url = "https://secret-game.example.com/playtest-alpha"
        secret_domain = "secret-game.example.com"

        # 1. Alice plants a mystic tree (星辉树) WITHOUT passing url_locked -> still forced to url_locked=True!
        self.client.force_login(self.alice)
        started_date = today - timedelta(days=5)
        plant_resp = self.client.post(
            reverse("tree_plant"),
            {
                "name": "代号 · 星尘",
                "tagline": "一款还在保密研发中的像素风探索小游戏",
                "url": secret_url,
                "started_on": started_date.isoformat(),
                "species": "starlight",
                "stage": ProjectTree.STAGE_SPROUT,
                "note": "悄悄种下一颗星辉树，做好再公开。",
            },
        )
        tree = ProjectTree.objects.get(owner=self.alice, name="代号 · 星尘")
        self.assertRedirects(plant_resp, reverse("tree_detail", args=[tree.pk]))
        self.assertTrue(tree.is_mystic)
        self.assertTrue(tree.url_locked)
        self.assertTrue(tree.has_locked_url)

        # Edit page auto-fills started_on as ISO YYYY-MM-DD for <input type="date">
        edit_get = self.client.get(reverse("tree_edit", args=[tree.pk]))
        self.assertEqual(edit_get.status_code, 200)
        self.assertContains(edit_get, f'value="{started_date.isoformat()}"')

        # Attempting to uncheck url_locked while staying mystic still forces url_locked=True
        stay_mystic_resp = self.client.post(
            reverse("tree_edit", args=[tree.pk]),
            {
                "name": "代号 · 星尘",
                "tagline": "一款还在保密研发中的像素风探索小游戏",
                "url": secret_url,
                "species": "crystal",
                "started_on": started_date.isoformat(),
            },
        )
        self.assertRedirects(stay_mystic_resp, reverse("tree_detail", args=[tree.pk]))
        tree.refresh_from_db()
        self.assertEqual(tree.species, "crystal")
        self.assertTrue(tree.url_locked)

        # Switch back to starlight for the remaining assertions
        ProjectTree.objects.filter(pk=tree.pk).update(species="starlight")
        tree.refresh_from_db()

        # 2. Owner (alice) sees her own real URL + lock hint
        owner_detail = self.client.get(reverse("tree_detail", args=[tree.pk]))
        self.assertEqual(owner_detail.status_code, 200)
        self.assertContains(owner_detail, secret_url)
        self.assertContains(owner_detail, "已加锁（仅自己可见）")
        self.assertContains(owner_detail, "神秘树 · 星辉树")

        # 3. Even staff/admin CANNOT see another user's locked/mystic tree URL on frontend!
        self.client.force_login(self.staff)
        staff_detail = self.client.get(reverse("tree_detail", args=[tree.pk]))
        self.assertContains(staff_detail, "链接已保密")
        self.assertNotContains(staff_detail, secret_url)
        self.assertNotContains(staff_detail, secret_domain)

        # 4. Anonymous visitor: visible on /forest/ and /forest/<pk>/, shows lock pill, ZERO URL/domain leak!
        self.client.logout()
        anon_forest = self.client.get(reverse("forest"))
        self.assertEqual(anon_forest.status_code, 200)
        self.assertContains(anon_forest, "代号 · 星尘")
        self.assertContains(anon_forest, "神秘树")
        self.assertContains(anon_forest, "lock.svg")
        self.assertNotContains(anon_forest, secret_domain)

        anon_detail = self.client.get(reverse("tree_detail", args=[tree.pk]))
        self.assertEqual(anon_detail.status_code, 200)
        self.assertContains(anon_detail, "链接已保密")
        self.assertNotContains(anon_detail, secret_url)
        self.assertNotContains(anon_detail, secret_domain)

        anon_profile = self.client.get(reverse("profile", args=[self.alice.username]))
        self.assertContains(anon_profile, "神秘树")
        self.assertNotContains(anon_profile, secret_domain)

        # 5. Logged-in peer (bob): still cannot see locked URL, but CAN water & leave notes normally
        self.client.force_login(self.bob)
        bob_detail = self.client.get(reverse("tree_detail", args=[tree.pk]))
        self.assertEqual(bob_detail.status_code, 200)
        self.assertContains(bob_detail, "链接已保密")
        self.assertNotContains(bob_detail, secret_url)
        self.assertNotContains(bob_detail, secret_domain)

        water_resp = self.client.post(
            reverse("tree_water", args=[tree.pk]),
            {"mode": "detail"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(water_resp.status_code, 200)
        tree.refresh_from_db()
        self.assertEqual(tree.water_count, 1)

        note_resp = self.client.post(
            reverse("tree_note_create", args=[tree.pk]),
            {"body_md": "期待揭幕的那一天！"},
        )
        self.assertEqual(note_resp.status_code, 302)
        self.assertEqual(TreeNote.objects.filter(tree=tree, author=self.bob).count(), 1)

        # 6. Public tree with url_locked=True also hides URL from non-owners
        pub_locked = ProjectTree.objects.create(
            owner=self.bob,
            name="保密公开树",
            tagline="常规树种也支持链接加锁",
            url="https://bob-private.example.com",
            url_locked=True,
            species="maple",
            stage=ProjectTree.STAGE_SEED,
        )
        self.client.logout()
        pub_locked_detail = self.client.get(reverse("tree_detail", args=[pub_locked.pk]))
        self.assertContains(pub_locked_detail, "链接已保密")
        self.assertNotContains(pub_locked_detail, "bob-private.example.com")

        # 7. Unveil: Alice switches from starlight (神秘树) -> maple (公开树) and unlocks URL
        self.client.force_login(self.alice)
        unveil_resp = self.client.post(
            reverse("tree_edit", args=[tree.pk]),
            {
                "name": "星尘探索",
                "tagline": "像素风探索小游戏，正式揭幕！",
                "url": secret_url,
                "species": "maple",
                "started_on": today.isoformat(),
            },
        )
        self.assertRedirects(unveil_resp, reverse("tree_detail", args=[tree.pk]))
        tree.refresh_from_db()
        self.assertFalse(tree.is_mystic)
        self.assertFalse(tree.url_locked)
        self.assertTrue(tree.logs.filter(note__contains="揭幕公开").exists())

        # After unveiling, anonymous & peers can see the real link and the unveil log
        self.client.logout()
        after_detail = self.client.get(reverse("tree_detail", args=[tree.pk]))
        self.assertContains(after_detail, secret_url)
        self.assertContains(after_detail, "揭幕公开")
        self.assertNotContains(after_detail, "链接已保密")

    def test_pixel_emotes_svg_markdown_safety_and_picker(self):
        # 1. All 24 emotes (6x4 grid including smile, lol, facepalm, grin, fight, hug, thumbsup, salute, beer) serve 16x16 SVGs
        self.assertEqual(len(EMOTES), 24)
        ids = {em["id"] for em in EMOTES}
        for required_id in ("smile", "lol", "facepalm", "grin", "fight", "hug", "thumbsup", "salute", "beer", "patch"):
            self.assertIn(required_id, ids)
        for em in EMOTES:
            resp = self.client.get(f"{reverse('emote_svg', args=[em['id']])}?v={EMOTE_VERSION}")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("image/svg+xml", resp["Content-Type"])
            self.assertIn(b'viewBox="0 0 16 16"', resp.content)
            self.assertIn("immutable", resp["Cache-Control"])
        self.assertEqual(
            self.client.get(reverse("emote_svg", args=["not_a_real_emote"])).status_code,
            404,
        )

        # 2. Markdown expands allowlisted shortcodes, skips code/pre, blocks raw/md <img> & XSS, and caps at 12
        rendered = render_markdown(
            '修完一个 :bug: 贴个 :patch: :facepalm: :grin: '
            '`:tea:`\n\n```\n:ship:\n```\n\n'
            ':unknown_emote: ![bad](https://evil.example/md.png) <img src="https://evil.example/x.png" onerror="alert(1)">'
        )
        self.assertIn(f'src="/emotes/bug.svg?v={EMOTE_VERSION}"', rendered)
        self.assertIn(f'src="/emotes/patch.svg?v={EMOTE_VERSION}"', rendered)
        self.assertIn(f'src="/emotes/facepalm.svg?v={EMOTE_VERSION}"', rendered)
        self.assertIn(f'src="/emotes/grin.svg?v={EMOTE_VERSION}"', rendered)
        self.assertNotIn("tea.svg", rendered)
        self.assertNotIn("ship.svg", rendered)
        self.assertIn("<code>:tea:</code>", rendered)
        self.assertIn(":unknown_emote:", rendered)
        self.assertNotIn("evil.example/md.png", rendered)
        self.assertNotIn('<img src="https://evil.example', rendered)

        spam_rendered = render_markdown(" ".join([":happy:"] * (MAX_EMOTES_PER_RENDER + 5)))
        self.assertEqual(spam_rendered.count('class="px-emote"'), MAX_EMOTES_PER_RENDER)
        self.assertIn(":happy:", spam_rendered)

        # 3. Compose views show the picker & comments render emotes live
        post = Post.objects.create(
            author=self.alice,
            title="像素表情测试帖",
            body_md="这是一篇超过三十个字的测试帖子正文，用来验证评论区和回复框的布丁谷像素表情 :tea:。",
        )
        self.client.force_login(self.bob)
        detail = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(detail, "data-emote-toggle")
        self.assertContains(detail, 'data-emote-code=":facepalm:"')
        self.assertContains(detail, 'data-emote-code=":grin:"')
        self.assertContains(detail, f'src="/emotes/tea.svg?v={EMOTE_VERSION}"')

        comment_resp = self.client.post(
            reverse("post_detail", args=[post.pk]),
            {"body_md": "刚上线就打补丁 :facepalm: 但挺开心 :grin:"},
        )
        self.assertEqual(comment_resp.status_code, 302)
        after_comment = self.client.get(reverse("post_detail", args=[post.pk]))
        self.assertContains(after_comment, f'src="/emotes/facepalm.svg?v={EMOTE_VERSION}"')
        self.assertContains(after_comment, f'src="/emotes/grin.svg?v={EMOTE_VERSION}"')

        # HTMX inline reply form also includes the emote picker
        comment = Comment.objects.get(post=post, author=self.bob)
        reply_form_resp = self.client.get(reverse("reply_form", args=[comment.pk]))
        self.assertEqual(reply_form_resp.status_code, 200)
        self.assertContains(reply_form_resp, "data-emote-toggle")

    def test_tiered_active_tree_limits_and_about_trust_ladder(self):
        from django.core.exceptions import ValidationError

        today = timezone.localdate()

        # 0. /about/ trust ladder documents L1=1, L2=2, L3=3 (归档一棵补一棵)
        about_resp = self.client.get(reverse("about"))
        self.assertEqual(about_resp.status_code, 200)
        self.assertContains(about_resp, "3 棵")
        self.assertContains(about_resp, "6 棵")
        self.assertContains(about_resp, "12 棵")
        self.assertContains(about_resp, "归档一棵补一棵")

        def plant_tree(name: str, species: str = "maple"):
            return self.client.post(
                reverse("tree_plant"),
                {
                    "name": name,
                    "tagline": f"{name} 一句话简介",
                    "started_on": (today - timedelta(days=10)).isoformat(),
                    "species": species,
                    "stage": ProjectTree.STAGE_SPROUT,
                },
            )

        # 1. L1 布丁小农 (bob): max 3 active trees
        self.assertEqual(self.bob.member_tier_label, "布丁小农")
        self.assertEqual(self.bob.max_active_trees, 3)
        self.client.force_login(self.bob)
        r1 = plant_tree("BobTree1")
        bob_t1 = ProjectTree.objects.get(owner=self.bob, name="BobTree1")
        self.assertRedirects(r1, reverse("tree_detail", args=[bob_t1.pk]))
        plant_tree("BobTree2", species="pine")
        plant_tree("BobTree3", species="apple")
        self.assertEqual(self.bob.active_trees_count(), 3)

        # 4th attempt blocked on GET & POST, and model.clean() raises ValidationError
        self.assertRedirects(self.client.get(reverse("tree_plant")), reverse("forest"))
        self.assertRedirects(plant_tree("BobTree4"), reverse("forest"))
        self.assertEqual(ProjectTree.objects.filter(owner=self.bob).count(), 3)
        extra_bob = ProjectTree(owner=self.bob, name="BobCleanFail", tagline="超额校验", species="pine")
        with self.assertRaises(ValidationError):
            extra_bob.clean()

        # Archiving 1 frees 1 slot -> bob can immediately plant a replacement (still 3 active)
        self.client.post(
            reverse("tree_archive", args=[bob_t1.pk]),
            {"archived_on": today.isoformat(), "epitaph": "归档复盘", "confirm_archive": "on"},
        )
        r4 = plant_tree("BobTree4", species="cactus")
        bob_t4 = ProjectTree.objects.get(owner=self.bob, name="BobTree4")
        self.assertRedirects(r4, reverse("tree_detail", args=[bob_t4.pk]))
        self.assertEqual(self.bob.active_trees_count(), 3)

        # 2. L2 布丁耕者 (alice): max 6 active trees
        self.assertEqual(self.alice.member_tier_label, "布丁耕者")
        self.assertEqual(self.alice.max_active_trees, 6)
        self.client.force_login(self.alice)
        for idx in range(1, 7):
            plant_tree(f"AliceTree{idx}", species="apple" if idx % 2 == 0 else "maple")
        self.assertEqual(self.alice.active_trees_count(), 6)

        # Profile shows active trees
        alice_prof = self.client.get(reverse("profile", args=[self.alice.username]))
        self.assertContains(alice_prof, "AliceTree1")
        self.assertContains(alice_prof, "AliceTree6")

        # 7th active tree blocked for L2
        self.assertRedirects(plant_tree("AliceTree7"), reverse("forest"))
        self.assertEqual(self.alice.active_trees_count(), 6)

        # Archiving 1 of the 6 frees 1 slot -> can plant a replacement (still 6 active)
        alice_t1 = ProjectTree.objects.get(owner=self.alice, name="AliceTree1")
        self.client.post(
            reverse("tree_archive", args=[alice_t1.pk]),
            {"archived_on": today.isoformat(), "epitaph": "归档一棵补一棵", "confirm_archive": "on"},
        )
        plant_tree("AliceTree7", species="starlight")
        self.assertEqual(self.alice.active_trees_count(), 6)
        self.assertTrue(ProjectTree.objects.filter(owner=self.alice, name="AliceTree7").exists())

        # 3. Staff follows the exact same tier quota (no special unlimited privilege)
        self.assertEqual(self.staff.member_tier_label, "布丁小农")
        self.assertEqual(self.staff.max_active_trees, 3)
        self.client.force_login(self.staff)
        for idx in range(1, 4):
            plant_tree(f"StaffTree{idx}", species="palm")
        self.assertEqual(self.staff.active_trees_count(), 3)
        self.assertRedirects(plant_tree("StaffTree4"), reverse("forest"))
        self.assertEqual(self.staff.active_trees_count(), 3)

        # 4. Real L3 布丁老农 (non-staff) gets max_active_trees == 12
        old_date = timezone.now() - timedelta(days=95)
        l3_user = User.objects.create_user(
            username="elder_farmer",
            password="strong-password-123",
            date_joined=old_date,
            invite_unlocked=True,
        )
        voters = [
            User.objects.create_user(
                username=f"tvoter_{i}",
                password="strong-password-123",
                date_joined=old_date,
            )
            for i in range(12)
        ]
        for k in range(3):
            p = Post.objects.create(
                author=l3_user,
                title=f"L3 post {k}",
                body_md="这是一篇超过三十个字的真实技术实战经验分享帖，用来测试晋升布丁老农。",
            )
            for v in voters[:10]:
                Reaction.toggle(v, p, Reaction.KIND_THANK)
        l3_user.refresh_from_db()
        self.assertEqual(l3_user.member_tier_label, "布丁老农")
        self.assertEqual(l3_user.max_active_trees, 12)


class PuzzleCommunityV1Tests(TestCase):
    def setUp(self):
        old = timezone.now() - timedelta(days=35)
        self.creator = User.objects.create_user(
            username="maker_one",
            email="maker@example.com",
            password="strong-password-123",
            role=User.ROLE_CREATOR,
            date_joined=old,
            invite_unlocked=True,
            invite_quota=1,
        )
        self.player = User.objects.create_user(
            username="tester_one",
            email="tester@example.com",
            password="strong-password-123",
            role=User.ROLE_PLAYER,
            date_joined=old,
        )

    def test_markdown_spoiler_syntax_and_xss_safety(self):
        md = (
            "第 3 关思路：||把箱子先推到右上角||，然后 ||**反转重力**||。\n\n"
            "代码里保留原文：`||not_spoiler||`\n\n"
            "防 XSS：||<script>alert(1)</script>安全提示||"
        )
        rendered = render_markdown(md)
        self.assertIn('class="spoiler"', rendered)
        self.assertIn(">把箱子先推到右上角</span>", rendered)
        self.assertIn("<strong>反转重力</strong></span>", rendered)
        self.assertIn("<code>||not_spoiler||</code>", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn("安全提示</span>", rendered)

    def test_unified_member_open_and_invite_only_registration(self):
        # Open registration override: any user can register directly without invite code as L1 布丁小农
        with override_settings(OPEN_REGISTRATION=True, TURNSTILE_SITE_KEY="", TURNSTILE_SECRET_KEY=""):
            # Underscore, hyphen, <4 chars, and >12 chars are rejected (4-12 letters and digits only)
            for bad_name in ("abc", "new_player", "new-player", "abcdefghijklm"):
                bad_resp = self.client.post(
                    reverse("register"),
                    {
                        "username": bad_name,
                        "email": "newplayer@example.com",
                        "password1": "StrongPass123!",
                        "password2": "StrongPass123!",
                    },
                )
                self.assertEqual(bad_resp.status_code, 200)
                if len(bad_name) < 4:
                    self.assertContains(bad_resp, "至少需要 4 个字符")
                else:
                    self.assertContains(bad_resp, "仅支持 4–12 位英文字母和数字")

            resp = self.client.post(
                reverse("register"),
                {
                    "username": "newplayer99",
                    "email": "newplayer@example.com",
                    "password1": "StrongPass123!",
                    "password2": "StrongPass123!",
                },
            )
            self.assertRedirects(resp, reverse("home"))
            new_member = User.objects.get(username="newplayer99")
            self.assertEqual(new_member.role_label, "谷民")
            self.assertEqual(new_member.member_tier_label, "布丁小农")
            self.assertEqual(new_member.max_active_trees, 3)

            # Unified entry points to 敲门入谷, showing Legend Pass shortcut & knock form
            self.client.logout()
            home_anon = self.client.get(reverse("home"))
            self.assertContains(home_anon, "敲门入谷")
            knock_page = self.client.get(reverse("knock"))
            self.assertContains(knock_page, "申请入谷邀请码")
            self.assertContains(knock_page, "传奇大牧场")
            self.assertContains(knock_page, "已有邀请码，直接注册")

            # Optional friend invite code links the new member into the unified invite tree
            friend_inv = InviteCode.objects.create(created_by=self.creator, note="邀请老友入谷")
            with_code = self.client.post(
                reverse("register"),
                {
                    "invite_code": friend_inv.code,
                    "username": "invitedplay",
                    "email": "invitedplayer@example.com",
                    "password1": "StrongPass123!",
                    "password2": "StrongPass123!",
                },
            )
            self.assertRedirects(with_code, reverse("home"))
            inv_member = User.objects.get(username="invitedplay")
            self.assertEqual(inv_member.invited_by_id, self.creator.pk)

            # Unified invite tree renders all members together without split families
            tree_all = self.client.get(reverse("invite_tree"))
            self.assertContains(tree_all, "布丁谷家族树")
            self.assertContains(tree_all, "maker_one")
            self.assertContains(tree_all, "invitedplay")
            self.assertContains(tree_all, "布丁小农")
            self.assertNotContains(tree_all, "玩官家族")
            self.assertNotContains(tree_all, "种树家族")

        # Invite-only mode (default): cannot register without an invite code
        self.client.logout()
        self.creator.invite_quota = 2
        self.creator.save(update_fields=["invite_quota"])
        with override_settings(OPEN_REGISTRATION=False):
            blocked = self.client.post(
                reverse("register"),
                {
                    "username": "nocodeuser",
                    "email": "nocode@example.com",
                    "password1": "StrongPass123!",
                    "password2": "StrongPass123!",
                },
            )
            self.assertEqual(blocked.status_code, 200)
            self.assertFalse(User.objects.filter(username="nocodeuser").exists())

            # With valid invite code, registers as L1 布丁小农 and links inviter
            inv = InviteCode.objects.create(created_by=self.creator, note="邀请新谷民")
            ok = self.client.post(
                reverse("register"),
                {
                    "invite_code": inv.code,
                    "username": "invitedmaker",
                    "email": "invitedmaker@example.com",
                    "password1": "StrongPass123!",
                    "password2": "StrongPass123!",
                },
            )
            self.assertRedirects(ok, reverse("home"))
            invited_maker = User.objects.get(username="invitedmaker")
            self.assertEqual(invited_maker.member_tier_label, "布丁小农")
            self.assertEqual(invited_maker.max_active_trees, 3)
            self.assertEqual(invited_maker.invited_by_id, self.creator.pk)

    def test_unified_member_can_plant_and_upgrades_via_adopted_feedback(self):
        # Every resident (even legacy ROLE_PLAYER DB value) is a unified 谷民 and can plant up to 3/6/12 trees
        self.assertEqual(self.player.role_label, "谷民")
        self.assertEqual(self.player.member_tier_label, "布丁小农")
        self.assertEqual(self.player.max_active_trees, 3)

        self.client.force_login(self.player)
        plant_get = self.client.get(reverse("tree_plant"))
        self.assertEqual(plant_get.status_code, 200)

        # Creator plants a puzzle game tree
        tree = ProjectTree.objects.create(
            owner=self.creator,
            name="折叠迷宫",
            tagline="每一步翻转相邻格子的极简空间解谜",
            genre=ProjectTree.GENRE_SPATIAL,
            play_mode=ProjectTree.PLAY_WEB_EXTERNAL,
            difficulty=ProjectTree.DIFFICULTY_HARD,
            url="https://example.com/fold-maze",
            stage=ProjectTree.STAGE_SAPLING,
        )

        # Resident leaves 15 feedback notes; non-owner cannot adopt
        notes = [
            TreeNote.objects.create(
                tree=tree,
                author=self.player,
                body_md=f"第 {i + 1} 关反馈：||出口开关藏在左下角||，提示太弱建议加一点视觉引导。",
            )
            for i in range(15)
        ]
        self.assertEqual(
            self.client.post(reverse("tree_note_adopt", args=[notes[0].pk])).status_code,
            403,
        )

        # Creator cannot adopt own note
        own_note = TreeNote.objects.create(tree=tree, author=self.creator, body_md="更新了第 3 关。")
        self.client.force_login(self.creator)
        self.assertEqual(
            self.client.post(reverse("tree_note_adopt", args=[own_note.pk])).status_code,
            403,
        )

        # Adopt 5 notes -> upgrades from L1 布丁小农 (3 trees) to L2 布丁耕者 (6 trees + invite unlock)
        self.assertEqual(self.player.member_tier_label, "布丁小农")
        for n in notes[:5]:
            resp = self.client.post(
                reverse("tree_note_adopt", args=[n.pk]),
                HTTP_HX_REQUEST="true",
            )
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "有效反馈")
        self.player.refresh_from_db()
        self.assertEqual(self.player.adopted_feedback_count(), 5)
        self.assertTrue(self.player.invite_unlocked)
        self.assertEqual(self.player.member_tier_label, "布丁耕者")
        self.assertEqual(self.player.max_active_trees, 6)

        # Resident receives unread adoption notification and sees unified profile with plant CTA & adopted feedback
        self.assertGreaterEqual(self.player.unread_notifications_count(), 5)
        self.client.force_login(self.player)
        notif_resp = self.client.get(reverse("notifications"))
        self.assertContains(notif_resp, "采纳了你的试玩反馈")
        prof_resp = self.client.get(reverse("profile", args=[self.player.username]))
        self.assertContains(prof_resp, "布丁耕者")
        self.assertContains(prof_resp, "有效反馈")
        self.assertContains(prof_resp, "去谷林种下你的第一棵游戏树")

        # Adopt up to 15 notes -> upgrades to L3 布丁老农 (12 trees + flag + showcase)
        self.client.force_login(self.creator)
        for n in notes[5:]:
            self.client.post(reverse("tree_note_adopt", args=[n.pk]))
        self.player.refresh_from_db()
        self.assertTrue(self.player.is_l3_cultivator())
        self.assertEqual(self.player.member_tier_label, "布丁老农")
        self.assertTrue(self.player.can_flag_posts)
        self.assertTrue(self.player.can_showcase_project)
        self.assertEqual(self.player.max_active_trees, 12)

    def test_puzzle_filters_home_strip_post_kind_and_play_shell(self):
        from pathlib import Path
        import shutil
        from django.conf import settings

        playable_ext = ProjectTree.objects.create(
            owner=self.creator,
            name="光束反射",
            tagline="3 分钟上手的光学逻辑推演",
            genre=ProjectTree.GENRE_LOGIC,
            play_mode=ProjectTree.PLAY_WEB_EXTERNAL,
            difficulty=ProjectTree.DIFFICULTY_EASY,
            url="https://example.com/beam",
            stage=ProjectTree.STAGE_GROWN,
        )
        curated_spatial = ProjectTree.objects.create(
            owner=self.creator,
            name="星辰推箱",
            tagline="海外精选免费空间推箱神作",
            genre=ProjectTree.GENRE_SPATIAL,
            play_mode=ProjectTree.PLAY_WEB_HOSTED,
            play_slug="test-puzzle-demo",
            difficulty=ProjectTree.DIFFICULTY_HARD,
            source_kind=ProjectTree.SOURCE_CURATED,
            stage=ProjectTree.STAGE_GROWN,
        )
        mystic_secret = ProjectTree.objects.create(
            owner=self.creator,
            name="代号零号",
            tagline="保密开发中的神秘机制",
            species="starlight",
            genre=ProjectTree.GENRE_RULE,
            play_mode=ProjectTree.PLAY_WEB_EXTERNAL,
            url="https://secret.example.com/hidden",
            stage=ProjectTree.STAGE_SPROUT,
        )

        # Home page renders playable strip and excludes mystic tree secret URL
        home_resp = self.client.get(reverse("home"))
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, "谷林精选")
        self.assertContains(home_resp, "星辰推箱")
        self.assertContains(home_resp, "光束反射")
        self.assertNotContains(home_resp, "https://secret.example.com/hidden")

        # Forest genre filter works cleanly and removed playable/curated filter pills stay absent
        f_all = self.client.get(reverse("forest"))
        self.assertNotContains(f_all, "仅看浏览器直玩")
        self.assertNotContains(f_all, "只看精选收录")

        f_spatial = self.client.get(f"{reverse('forest')}?genre=spatial")
        self.assertContains(f_spatial, "星辰推箱")
        self.assertNotContains(f_spatial, "光束反射")

        # Post kind badge & filtering
        hint_post = Post.objects.create(
            author=self.creator,
            tree=curated_spatial,
            kind=Post.KIND_HINT,
            title="星辰推箱第 7 关无剧透渐进提示",
            body_md="提示 1：观察右下角；提示 2：||先把蓝色箱子顶到墙边||，其余步骤就能自然解开。",
        )
        Post.objects.create(
            author=self.player,
            kind=Post.KIND_REVIEW,
            title="光束反射通关评测",
            body_md="这是一款非常克制且优雅的光学益智小游戏，前十关教学丝滑，后五关惊喜连连。",
        )
        hint_feed = self.client.get(f"{reverse('home')}?kind=hint")
        self.assertContains(hint_feed, "星辰推箱第 7 关无剧透渐进提示")
        self.assertNotContains(hint_feed, "光束反射通关评测")

        # /play/<slug>/ shell: 404 when missing, 200 with shell + hint link + next game when present
        self.assertEqual(self.client.get(reverse("play_game", args=["nonexistent-game"])).status_code, 404)

        game_dir = Path(settings.BASE_DIR) / "static" / "games" / "test-puzzle-demo"
        try:
            game_dir.mkdir(parents=True, exist_ok=True)
            (game_dir / "index.html").write_text("<!doctype html><html><body>demo</body></html>", encoding="utf-8")
            play_resp = self.client.get(reverse("play_game", args=["test-puzzle-demo"]))
            self.assertEqual(play_resp.status_code, 200)
            self.assertContains(play_resp, "星辰推箱")
            self.assertContains(play_resp, "/static/games/test-puzzle-demo/index.html?v=")
            self.assertContains(play_resp, "谷内概况")  # right sidebar stays visible!
            self.assertNotContains(play_resp, "今日解法")
            self.assertContains(play_resp, 'id="play-suggest-btn"')
            self.assertContains(play_resp, "提个建议")
            self.assertContains(play_resp, f'href="{reverse("tree_detail", args=[curated_spatial.pk])}"')
            self.assertContains(play_resp, 'id="play-share-btn"')
            self.assertContains(play_resp, 'id="share-modal"')
            self.assertContains(play_resp, 'id="play-fullscreen-btn"')
            self.assertContains(play_resp, 'class="px-icon icon-expand"')
            self.assertContains(play_resp, 'class="px-icon icon-shrink"')
            self.assertContains(play_resp, f'id="tree-water-{curated_spatial.pk}"')
            play_html = play_resp.content.decode("utf-8")
            self.assertLess(
                play_html.index('id="play-suggest-btn"'),
                play_html.index(f'id="tree-water-{curated_spatial.pk}"'),
            )
            self.assertNotContains(play_resp, "游戏树与成长年轮")
            self.assertContains(play_resp, reverse("post_detail", args=[hint_post.pk]))
            self.assertNotContains(play_resp, "下一款：")

            # Real built-in Trap Pony game loads cleanly on /play/trap-pony/ and supports ?fullscreen=1
            pony_resp = self.client.get(reverse("play_game", args=["trap-pony"]))
            self.assertEqual(pony_resp.status_code, 200)
            self.assertContains(pony_resp, "/static/games/trap-pony/index.html?v=")
            self.assertContains(pony_resp, "谷内概况")
            self.assertContains(pony_resp, "?fullscreen=1")

            pony_fs_resp = self.client.get(reverse("play_game", args=["trap-pony"]) + "?fullscreen=1")
            self.assertEqual(pony_fs_resp.status_code, 200)
            self.assertContains(pony_fs_resp, 'class="card play-inline-card is-fullscreen"')
            self.assertContains(pony_fs_resp, 'aria-pressed="true"')
            self.assertContains(pony_fs_resp, 'id="play-sound-toggle"')
            self.assertContains(pony_fs_resp, 'id="play-theme-toggle"')
            body_html = pony_fs_resp.content.decode("utf-8")
            self.assertLess(
                body_html.index('id="play-sound-toggle"'),
                body_html.index('id="play-theme-toggle"'),
            )
            self.assertLess(
                body_html.index('id="play-theme-toggle"'),
                body_html.index('id="play-fullscreen-btn"'),
            )
            # Guest / normal users MUST NOT see the staff-only tomorrow preview button
            self.assertNotContains(pony_fs_resp, 'id="play-preview-tomorrow-btn"')

            self.client.force_login(self.player)
            self.assertNotContains(
                self.client.get(reverse("play_game", args=["trap-pony"])),
                'id="play-preview-tomorrow-btn"',
            )
            staff_admin = User.objects.create_user(
                username="siteboss",
                email="boss@example.com",
                password="strong-password-123",
                is_staff=True,
            )
            self.client.force_login(staff_admin)
            self.assertContains(
                self.client.get(reverse("play_game", args=["trap-pony"])),
                'id="play-preview-tomorrow-btn"',
            )
            self.assertContains(
                self.client.get(reverse("play_game", args=["cat-territory"])),
                'id="play-preview-tomorrow-btn"',
            )
            self.client.logout()
        finally:
            if game_dir.exists():
                shutil.rmtree(game_dir)

    def test_game_daily_leaderboard_percentile_and_guest_claim(self):
        """Daily game leaderboard supports guest/user upserts, percentiles, and auto-claiming after player signup."""
        import json
        from core.models import GameDailyScore

        stats_url = reverse("game_daily_stats", args=["trap-pony"])
        submit_url = reverse("game_daily_score_submit", args=["trap-pony"])
        day_key = (timezone.now() + timedelta(hours=8)).date().strftime("%Y-%m-%d")

        # Initial empty leaderboard
        r0 = self.client.get(stats_url)
        self.assertEqual(r0.status_code, 200)
        d0 = r0.json()
        self.assertEqual(d0["total_players"], 0)
        self.assertEqual(d0["leaderboard"], [])
        self.assertEqual(d0["score_histogram"], [])
        from core.game_optimal import get_game_optimal_score
        today_opt = get_game_optimal_score("trap-pony", day_key)
        self.assertEqual(d0["optimal_score"], today_opt)
        self.assertIsNotNone(today_opt)
        creator_score = today_opt + 5
        guest1_score = max(1, today_opt - 1)
        guest2_score = today_opt

        # Invalid out-of-range score or exceeding 12-post cap rejected
        bad = self.client.post(
            submit_url,
            data=json.dumps({"day_key": day_key, "score": 999, "steps": 5, "guest_token": "tp_bad001"}),
            content_type="application/json",
        )
        self.assertEqual(bad.status_code, 400)
        too_many_posts = self.client.post(
            submit_url,
            data=json.dumps({"day_key": day_key, "score": 30, "steps": 13, "guest_token": "tp_bad002"}),
            content_type="application/json",
        )
        self.assertEqual(too_many_posts.status_code, 400)

        # Authenticated user submits above-optimal score (using 12 posts)
        self.client.force_login(self.creator)
        r_creator = self.client.post(
            submit_url,
            data=json.dumps({"day_key": day_key, "score": creator_score, "steps": 12, "used_undo": False}),
            content_type="application/json",
        )
        self.assertEqual(r_creator.status_code, 200)
        self.assertEqual(r_creator.json()["total_players"], 1)
        self.assertEqual(r_creator.json()["top_score"], creator_score)
        self.assertEqual(r_creator.json()["top_holder"], "maker_one")

        # Lower score does not overwrite user's daily best
        r_lower = self.client.post(
            submit_url,
            data=json.dumps({"day_key": day_key, "score": max(1, today_opt - 4), "steps": 10, "used_undo": False}),
            content_type="application/json",
        )
        self.assertEqual(r_lower.status_code, 200)
        self.assertEqual(r_lower.json()["my_best"]["score"], creator_score)

        # Guest 1 submits below today's optimal (-> NO legend pass), Guest 2 submits == optimal (-> gets Legend Pass!)
        self.client.logout()
        r_g1 = self.client.post(
            submit_url,
            data=json.dumps({"day_key": day_key, "score": guest1_score, "steps": 10, "used_undo": False, "guest_token": "tp_guest_aaa"}),
            content_type="application/json",
        )
        self.assertEqual(r_g1.status_code, 200)
        self.assertEqual(r_g1.json()["legend_pass_url"], "")
        r_g2 = self.client.post(
            submit_url,
            data=json.dumps({"day_key": day_key, "score": guest2_score, "steps": 12, "used_undo": False, "guest_token": "tp_guest_bbb"}),
            content_type="application/json",
        )
        self.assertEqual(r_g2.status_code, 200)
        d_g2 = r_g2.json()
        self.assertEqual(d_g2["total_players"], 3)
        self.assertEqual(d_g2["my_best"]["rank"], 2)
        self.assertEqual(d_g2["my_best"]["percentile"], 50)  # beats guest_aaa (1 of 2 others)
        self.assertEqual(d_g2["leaderboard"][0]["name"], "maker_one")
        self.assertEqual(d_g2["leaderboard"][1]["name"], "匿名旅人")
        self.assertTrue(d_g2["leaderboard"][1]["is_me"])
        self.assertEqual(
            d_g2["score_histogram"],
            [
                {"score": guest1_score, "count": 1},
                {"score": guest2_score, "count": 1},
                {"score": creator_score, "count": 1},
            ],
        )
        self.assertIn("legend=", d_g2["legend_pass_url"])

        # Under default invite-only mode, registering without invite code or legend pass is blocked
        next_path = "/play/trap-pony/?fullscreen=1"
        blocked_reg = self.client.post(
            reverse("register"),
            {
                "username": "noinviteuser",
                "email": "noinvite@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "next": next_path,
            },
        )
        self.assertEqual(blocked_reg.status_code, 200)
        self.assertFalse(User.objects.filter(username="noinviteuser").exists())

        # Guest 2 visits their Legend Pass URL, registers WITHOUT an invite code, and gets attributed to bud!
        bud_user = User.objects.create_user(
            username="bud",
            email="bud@budingu.com",
            password="strong-password-123",
            is_superuser=True,
            is_staff=True,
        )
        import urllib.parse
        parsed_lp = urllib.parse.urlparse(d_g2["legend_pass_url"])
        legend_token = urllib.parse.parse_qs(parsed_lp.query)["legend"][0]
        lp_page = self.client.get(d_g2["legend_pass_url"])
        self.assertEqual(lp_page.status_code, 200)
        self.assertContains(lp_page, "传奇大牧场破格入谷资格已激活")

        reg_resp = self.client.post(
            reverse("register"),
            {
                "username": "ponyhero",
                "email": "ponyhero@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "next": next_path,
                "legend": legend_token,
            },
        )
        self.assertRedirects(reg_resp, next_path, fetch_redirect_response=False)
        ponyhero = User.objects.get(username="ponyhero")
        self.assertEqual(ponyhero.invited_by_id, bud_user.pk)

        # On return, score is ALREADY claimed and single-use legend token cannot be reused!
        r_claim = self.client.get(stats_url + f"?day={day_key}&guest_token=tp_guest_bbb")
        self.assertEqual(r_claim.status_code, 200)
        d_claim = r_claim.json()
        self.assertTrue(d_claim["is_authenticated"])
        self.assertEqual(d_claim["total_players"], 3)  # no duplicate row created!
        self.assertEqual(d_claim["leaderboard"][1]["name"], "ponyhero")
        self.assertFalse(d_claim["leaderboard"][1]["is_guest"])
        self.assertTrue(d_claim["leaderboard"][1]["is_me"])
        self.assertEqual(GameDailyScore.objects.filter(slug="trap-pony", day_key=day_key).count(), 3)

        # Reusing the exact same legend token for a second account MUST fail!
        self.client.logout()
        reuse_resp = self.client.post(
            reverse("register"),
            {
                "username": "secondhero",
                "email": "secondhero@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "legend": legend_token,
            },
        )
        self.assertEqual(reuse_resp.status_code, 200)
        self.assertFalse(User.objects.filter(username="secondhero").exists())
        self.client.force_login(User.objects.get(username="ponyhero"))

        # Seed 9 more high-scoring guests -> total 12 players; verify Top 10 + 12th player pinned at bottom
        for i in range(9):
            GameDailyScore.objects.create(
                slug="trap-pony",
                day_key=day_key,
                guest_token=f"tp_extra_{i:02d}",
                score=today_opt + 1 + (i % 4),
                steps=11,
            )
        self.client.logout()
        r_12th = self.client.get(stats_url + f"?day={day_key}&guest_token=tp_guest_aaa")
        d_12th = r_12th.json()
        self.assertEqual(d_12th["total_players"], 12)
        self.assertEqual(d_12th["my_best"]["rank"], 12)
        self.assertEqual(len(d_12th["leaderboard"]), 11)  # Top 10 + divider row for #12
        self.assertEqual(d_12th["leaderboard"][-1]["rank"], 12)
        self.assertTrue(d_12th["leaderboard"][-1]["is_me"])
        self.assertTrue(d_12th["leaderboard"][-1]["is_divider"])

    def test_trap_pony_curated_boards_and_optimal_score_table(self):
        """Historical scores remain intact while curated #006/#008 and v2 generator are wired in index.html."""
        from pathlib import Path
        from django.conf import settings
        from core.game_optimal import TRAP_PONY_OPTIMAL_SCORES, get_game_optimal_score

        # Historical & live days (2026-12-26..2026-12-30) preserved exactly
        self.assertEqual(get_game_optimal_score("trap-pony", "2026-12-26"), 20)
        self.assertEqual(get_game_optimal_score("trap-pony", "2026-12-27"), 17)
        self.assertEqual(get_game_optimal_score("trap-pony", "2026-12-28"), 20)
        self.assertEqual(get_game_optimal_score("trap-pony", "2026-12-29"), 15)
        self.assertEqual(get_game_optimal_score("trap-pony", "2026-12-30"), 22)

        # Curated #006..#013 upcoming week boards
        self.assertEqual(get_game_optimal_score("trap-pony", "2026-12-31"), 21)
        self.assertEqual(get_game_optimal_score("trap-pony", "2027-01-01"), 19)
        self.assertEqual(get_game_optimal_score("trap-pony", "2027-01-02"), 19)
        self.assertEqual(get_game_optimal_score("trap-pony", "2027-01-04"), 20)
        self.assertEqual(get_game_optimal_score("trap-pony", "2027-01-05"), 19)
        self.assertEqual(get_game_optimal_score("trap-pony", "2027-01-07"), 20)

        # Full 365-day table with tightened floor/ceiling on v2 dates (>= 2026-12-31)
        self.assertEqual(len(TRAP_PONY_OPTIMAL_SCORES), 365)
        future_scores = [v for k, v in TRAP_PONY_OPTIMAL_SCORES.items() if k >= "2026-12-31"]
        self.assertGreaterEqual(min(future_scores), 14)
        self.assertLessEqual(max(future_scores), 25)

        html_text = Path(settings.BASE_DIR, "static/games/trap-pony/index.html").read_text(encoding="utf-8")
        self.assertIn("BOARD_GEN_V2_START = '2026-12-31'", html_text)
        self.assertIn("function generateBoardV2(", html_text)
        self.assertIn("'2026-12-31': [[1,7],[2,2],[2,3],[3,7],[5,4],[5,6],[6,2],[6,7],[7,5],[7,6]]", html_text)
        self.assertIn("'2027-01-01': [[1,2],[1,3],[2,3],[2,6],[5,2],[5,5],[6,5],[6,6],[7,3],[7,4]]", html_text)
        self.assertIn("'2027-01-02': [[1,1],[1,7],[2,2],[3,3],[3,6],[5,1],[5,5],[6,2],[6,5],[7,7]]", html_text)
        self.assertIn("'2027-01-04': [[2,2],[3,1],[3,7],[4,3],[4,6],[4,7],[6,2],[6,5],[7,4],[7,6]]", html_text)
        self.assertIn("'2027-01-05': [[2,1],[2,6],[3,2],[3,5],[3,7],[5,7],[6,2],[6,4],[6,5],[6,7]]", html_text)
        self.assertIn("'2027-01-07': [[1,5],[2,1],[2,4],[3,4],[3,7],[4,7],[5,2],[6,4],[6,5],[6,6]]", html_text)
        self.assertIn("function buildSmallPastureWinTip(", html_text)

    def test_trap_pony_moves_allow_center_after_first_turn_only(self):
        """P0: (4, 4) is forbidden on turn 1 (pony spawn) but allowed on turn 2+ once the pony moves away."""
        import json
        from core.models import GameDailyScore

        submit_url = reverse("game_daily_score_submit", args=["trap-pony"])
        day_key = (timezone.now() + timedelta(hours=8)).date().strftime("%Y-%m-%d")

        # Turn 2+ placing on (4, 4) MUST preserve moves_json
        valid_center_moves = [[3, 4], [4, 4], [5, 4], [4, 5], [3, 5], [5, 5], [4, 3]]
        r_ok = self.client.post(
            submit_url,
            data=json.dumps({
                "day_key": day_key,
                "score": 6,
                "steps": len(valid_center_moves),
                "used_undo": False,
                "moves": valid_center_moves,
                "guest_token": "tp_center_ok",
            }),
            content_type="application/json",
        )
        self.assertEqual(r_ok.status_code, 200)
        row_ok = GameDailyScore.objects.get(slug="trap-pony", day_key=day_key, guest_token="tp_center_ok")
        self.assertEqual(json.loads(row_ok.moves_json), valid_center_moves)

        # Turn 1 placing on (4, 4) MUST still be rejected (moves_json empty)
        invalid_first_center = [[4, 4], [3, 4], [5, 4], [4, 5], [3, 5], [5, 5]]
        r_bad = self.client.post(
            submit_url,
            data=json.dumps({
                "day_key": day_key,
                "score": 5,
                "steps": len(invalid_first_center),
                "used_undo": False,
                "moves": invalid_first_center,
                "guest_token": "tp_center_bad",
            }),
            content_type="application/json",
        )
        self.assertEqual(r_bad.status_code, 200)
        row_bad = GameDailyScore.objects.get(slug="trap-pony", day_key=day_key, guest_token="tp_center_bad")
        self.assertEqual(row_bad.moves_json, "")

    def test_yesterday_champion_replay_unlock_and_no_today_spoilers(self):
        """Today's moves are saved privately and never leaked; yesterday's #1 champion replay unlocks after midnight."""
        import json
        from core.models import GameDailyScore

        stats_url = reverse("game_daily_stats", args=["trap-pony"])
        submit_url = reverse("game_daily_score_submit", args=["trap-pony"])
        replay_url = reverse("game_yesterday_champion", args=["trap-pony"])

        now_bj = timezone.now() + timedelta(hours=8)
        today_key = now_bj.date().strftime("%Y-%m-%d")
        yesterday_key = (now_bj.date() - timedelta(days=1)).strftime("%Y-%m-%d")

        # Submit today's run WITH moves: saved in DB, never exposed in stats or yesterday endpoint
        today_moves = [[3, 4], [4, 5], [5, 4], [4, 3], [3, 5], [5, 5]]
        self.client.force_login(self.creator)
        resp_today = self.client.post(
            submit_url,
            data=json.dumps({
                "day_key": today_key,
                "score": 12,
                "steps": 6,
                "used_undo": False,
                "moves": today_moves,
            }),
            content_type="application/json",
        )
        self.assertEqual(resp_today.status_code, 200)
        d_today = resp_today.json()
        self.assertFalse(d_today["yesterday_replay_available"])
        self.assertNotIn("moves", json.dumps(d_today))

        row_today = GameDailyScore.objects.get(slug="trap-pony", day_key=today_key, user=self.creator)
        self.assertEqual(json.loads(row_today.moves_json), today_moves)

        # Yesterday has no replay yet
        r_empty = self.client.get(replay_url)
        self.assertEqual(r_empty.status_code, 200)
        self.assertFalse(r_empty.json()["has_replay"])

        # Seed two completed records for yesterday: tester (24) beats guest (15)
        yest_moves = [[2, 4], [2, 5], [3, 6], [4, 6], [5, 6], [6, 5], [6, 4], [5, 3], [4, 2], [3, 3]]
        GameDailyScore.objects.create(
            slug="trap-pony",
            day_key=yesterday_key,
            guest_token="tp_yest_guest",
            score=15,
            steps=9,
            moves_json=json.dumps([[3, 4]] * 9),
        )
        GameDailyScore.objects.create(
            slug="trap-pony",
            day_key=yesterday_key,
            user=self.player,
            score=24,
            steps=10,
            used_undo=False,
            moves_json=json.dumps(yest_moves),
        )

        # Stats now advertise yesterday_replay_available=True
        r_stats = self.client.get(stats_url)
        self.assertTrue(r_stats.json()["yesterday_replay_available"])

        # Yesterday champion endpoint returns tester's exact moves
        r_champ = self.client.get(replay_url)
        self.assertEqual(r_champ.status_code, 200)
        dc = r_champ.json()
        self.assertTrue(dc["has_replay"])
        self.assertEqual(dc["day_key"], yesterday_key)
        self.assertEqual(dc["total_players"], 2)
        self.assertEqual(dc["champion"]["name"], "tester_one")
        self.assertEqual(dc["champion"]["score"], 24)
        self.assertEqual(dc["champion"]["steps"], 10)
        self.assertEqual(dc["champion"]["moves"], yest_moves)

    def test_cat_territory_game_shell_and_lower_is_better_time_leaderboard(self):
        """Cat Territory loads cleanly, ranks faster times higher, and unlocks yesterday's fastest replay."""
        import json
        from core.models import GameDailyScore

        play_resp = self.client.get(reverse("play_game", args=["cat-territory"]) + "?fullscreen=1")
        self.assertEqual(play_resp.status_code, 200)
        self.assertContains(play_resp, "/static/games/cat-territory/index.html?v=")
        self.assertContains(play_resp, 'class="card play-inline-card is-fullscreen"')

        stats_url = reverse("game_daily_stats", args=["cat-territory"])
        submit_url = reverse("game_daily_score_submit", args=["cat-territory"])
        replay_url = reverse("game_yesterday_champion", args=["cat-territory"])

        now_bj = timezone.now() + timedelta(hours=8)
        today_key = now_bj.date().strftime("%Y-%m-%d")
        yesterday_key = (now_bj.date() - timedelta(days=1)).strftime("%Y-%m-%d")
        cats_7 = [[0, 0], [1, 3], [2, 5], [3, 1], [4, 6], [5, 2], [6, 4]]

        # Player 1 finishes in 95s, Player 2 finishes faster in 42s -> 42s ranks #1!
        self.client.force_login(self.creator)
        r1 = self.client.post(
            submit_url,
            data=json.dumps({"day_key": today_key, "score": 95, "steps": 20, "used_undo": False, "moves": cats_7}),
            content_type="application/json",
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["top_score"], 95)

        # Slower time (120s) does NOT overwrite 95s best
        r1_slow = self.client.post(
            submit_url,
            data=json.dumps({"day_key": today_key, "score": 120, "steps": 18, "used_undo": False, "moves": cats_7}),
            content_type="application/json",
        )
        self.assertEqual(r1_slow.json()["my_best"]["score"], 95)

        self.client.force_login(self.player)
        r2 = self.client.post(
            submit_url,
            data=json.dumps({"day_key": today_key, "score": 42, "steps": 14, "used_undo": False, "moves": cats_7}),
            content_type="application/json",
        )
        self.assertEqual(r2.status_code, 200)
        d2 = r2.json()
        self.assertEqual(d2["total_players"], 2)
        self.assertEqual(d2["top_score"], 42)
        self.assertEqual(d2["top_holder"], "tester_one")
        self.assertEqual(d2["my_best"]["rank"], 1)
        self.assertEqual(d2["my_best"]["percentile"], 100)

        # Yesterday's fastest champion unlocks properly (38s beats 70s)
        GameDailyScore.objects.create(
            slug="cat-territory",
            day_key=yesterday_key,
            user=self.creator,
            score=70,
            steps=22,
            moves_json=json.dumps(cats_7),
        )
        GameDailyScore.objects.create(
            slug="cat-territory",
            day_key=yesterday_key,
            user=self.player,
            score=38,
            steps=15,
            moves_json=json.dumps(cats_7),
        )
        r_champ = self.client.get(replay_url)
        self.assertEqual(r_champ.status_code, 200)
        dc = r_champ.json()
        self.assertTrue(dc["has_replay"])
        self.assertEqual(dc["champion"]["name"], "tester_one")
        self.assertEqual(dc["champion"]["score"], 38)
        self.assertEqual(dc["champion"]["moves"], cats_7)

    @override_settings(
        L3_SETTLED_DAYS=0,
        PLAYER_L3_ADOPTED_FEEDBACK=1,
        L4_MIN_INVITED_L3=1,
        L4_INVITE_CAP=3,
        L5_MIN_INVITED_L3=2,
        L5_INVITE_CAP=10,
    )
    def test_l4_elder_and_l5_keeper_tiers_and_independent_tree_branch(self):
        old = timezone.now() - timedelta(days=40)
        sponsor = User.objects.create_user(
            username="rootowner",
            email="rootowner@example.com",
            password="strong-password-123",
            date_joined=old,
        )
        elder = User.objects.create_user(
            username="eldercand",
            email="eldercand@example.com",
            password="strong-password-123",
            invited_by=sponsor,
            date_joined=old,
            invite_unlocked=True,
        )
        # Tree owned by sponsor so anyone with 1 adopted note becomes L3 布丁老农 under override_settings
        tree = ProjectTree.objects.create(
            owner=sponsor,
            name="测试树",
            tagline="用来验证 L4/L5 升级条件",
            stage=ProjectTree.STAGE_SAPLING,
        )
        TreeNote.objects.create(tree=tree, author=elder, body_md="有效反馈 1", is_adopted=True)
        self.assertEqual(elder.member_tier_label, "布丁老农")
        self.assertEqual(elder.tier_level, 3)
        self.assertEqual(elder.invite_cap, 1)

        # Invite 1 L3 member (not > 1 yet) -> still L3 布丁老农
        c1 = User.objects.create_user(
            username="childl3a", email="c1@example.com", password="strong-password-123", invited_by=elder, date_joined=old
        )
        TreeNote.objects.create(tree=tree, author=c1, body_md="有效反馈 c1", is_adopted=True)
        self.assertEqual(elder.invited_l3_count(), 1)
        self.assertEqual(elder.member_tier_label, "布丁老农")

        # Invite 2nd L3 member (> 1, not > 2) -> upgrades to L4 布丁长者 with expanded invite_cap=3
        c2 = User.objects.create_user(
            username="childl3b", email="c2@example.com", password="strong-password-123", invited_by=elder, date_joined=old
        )
        TreeNote.objects.create(tree=tree, author=c2, body_md="有效反馈 c2", is_adopted=True)
        self.assertEqual(elder.invited_l3_count(), 2)
        self.assertEqual(elder.tier_level, 4)
        self.assertEqual(elder.member_tier_label, "布丁长者")
        self.assertEqual(elder.invite_cap, 3)

        # Invite 3rd L3 member (> 2) -> upgrades to L5 守谷人 with invite_cap=10 + independent branch on /tree/
        c3 = User.objects.create_user(
            username="childl3c", email="c3@example.com", password="strong-password-123", invited_by=elder, date_joined=old
        )
        TreeNote.objects.create(tree=tree, author=c3, body_md="有效反馈 c3", is_adopted=True)
        self.assertEqual(elder.invited_l3_count(), 3)
        self.assertEqual(elder.tier_level, 5)
        self.assertEqual(elder.member_tier_label, "守谷人")
        self.assertEqual(elder.invite_cap, 10)

        tree_resp = self.client.get(reverse("invite_tree"))
        self.assertEqual(tree_resp.status_code, 200)
        root_usernames = [n["user"].username for n in tree_resp.context["tree_roots"]]
        self.assertIn("eldercand", root_usernames)
        self.assertContains(tree_resp, "独立开脉")
        self.assertContains(tree_resp, "守谷人")

    @override_settings(
        KNOCK_MIN_SUBMIT_SECONDS=0,
        TURNSTILE_SITE_KEY="",
        TURNSTILE_SECRET_KEY="",
        KNOCK_NOTIFY_EMAIL="ibnf@qq.com",
        SITE_BASE_URL="https://budingu.com",
    )
    def test_knock_submission_sends_admin_notify_email(self):
        """Each accepted /knock/ submission sends a reminder email to KNOCK_NOTIFY_EMAIL without blocking on errors."""
        from django.core import mail

        mail.outbox.clear()
        get_resp = self.client.get(reverse("knock"))
        self.assertEqual(get_resp.status_code, 200)
        knock_ts = get_resp.context["knock_ts"]

        post_resp = self.client.post(
            reverse("knock"),
            {
                "email": "new_applicant@example.com",
                "profile_url": "https://github.com/newapplicant",
                "intro": "最近在用 AI 写推箱子小游戏，很喜欢布丁谷的氛围，希望能进来切磋关卡设计。",
                "knock_ts": knock_ts,
            },
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertTrue(post_resp.context["submitted"])
        knock = KnockRequest.objects.get(email="new_applicant@example.com")

        self.assertEqual(len(mail.outbox), 1)
        notify = mail.outbox[0]
        self.assertEqual(notify.to, ["ibnf@qq.com"])
        self.assertEqual(notify.reply_to, ["new_applicant@example.com"])
        self.assertIn("new_applicant@example.com", notify.subject)
        self.assertIn("推箱子小游戏", notify.body)
        self.assertIn(f"https://budingu.com/admin/core/knockrequest/{knock.pk}/change/", notify.body)



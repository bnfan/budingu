from datetime import timedelta

from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .markdown_utils import render_markdown
from .models import Comment, InviteCode, KnockRequest, Post, Reaction, User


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
            pixel_icon="lantern",
            invite_quota=5,
        )
        self.alice = User.objects.create_user(
            username="alice",
            email="alice@example.com",
            password="strong-password-123",
            invited_by=self.staff,
            pixel_icon="coffee",
            working_on="写一个极简静态博客",
        )
        self.bob = User.objects.create_user(
            username="bob",
            email="bob@example.com",
            password="strong-password-123",
            invited_by=self.alice,
            pixel_icon="terminal",
        )

    def test_invite_chain_lineage(self):
        chain = [u.username for u in self.bob.invite_chain()]
        self.assertEqual(chain, ["founder", "alice", "bob"])

    def test_dual_stream_and_gravity_ranking(self):
        now = timezone.now()
        # Draft post must stay invisible to normal users
        Post.objects.create(
            author=self.staff,
            title="Draft signal",
            url="https://example.com/draft",
            is_draft=True,
            is_promoted=True,
        )
        # Unpromoted post appears in /latest/ but not /
        unpromoted = Post.objects.create(
            author=self.alice,
            title="Latest only post",
            body_md="Hello latest",
            is_promoted=False,
        )
        # Older low-score promoted post
        older = Post.objects.create(
            author=self.alice,
            title="Older promoted",
            body_md="Body",
            is_promoted=True,
            thanks_count=1,
            bookmark_count=0,
        )
        Post.objects.filter(pk=older.pk).update(created_at=now - timedelta(hours=24))
        older.refresh_from_db()

        # Newer bookmarked promoted post should outrank older one
        bookmarked = Post.objects.create(
            author=self.bob,
            title="High bookmark promoted",
            body_md="Body",
            is_promoted=True,
            thanks_count=1,
            bookmark_count=4,
        )
        self.assertGreater(bookmarked.gravity_score(now), older.gravity_score(now))

        home_resp = self.client.get(reverse("home"))
        self.assertEqual(home_resp.status_code, 200)
        home_posts = list(home_resp.context["page_obj"].object_list)
        self.assertEqual([p.pk for p in home_posts], [bookmarked.pk, older.pk])
        self.assertNotContains(home_resp, "Draft signal")
        self.assertNotContains(home_resp, unpromoted.title)

        latest_resp = self.client.get(reverse("latest"))
        self.assertContains(latest_resp, unpromoted.title)
        self.assertNotContains(latest_resp, "Draft signal")

    def test_comment_max_two_levels_lock(self):
        post = Post.objects.create(author=self.alice, title="Ask test", post_type=Post.TYPE_ASK, body_md="Q?")
        level1 = Comment.objects.create(post=post, author=self.bob, body_md="Top reply")
        level2 = Comment.objects.create(post=post, author=self.alice, parent=level1, reply_to_user=self.bob, body_md="Sub reply")
        # Attempting to nest under level2 must flatten to level1 and preserve reply_to_user
        level3_attempt = Comment.objects.create(post=post, author=self.bob, parent=level2, body_md="Third attempt")
        self.assertEqual(level3_attempt.parent_id, level1.pk)
        self.assertEqual(level3_attempt.reply_to_user_id, self.alice.pk)

    def test_htmx_reactions_teacup_and_bookmark(self):
        post = Post.objects.create(author=self.alice, title="Great tool", url="https://example.com", is_promoted=True)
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
        self.assertEqual(post.bookmark_count, 1)

    def test_htmx_inline_reply_helpful_stamp_and_staff_actions(self):
        post = Post.objects.create(author=self.alice, title="How to tune SQLite?", post_type=Post.TYPE_ASK, body_md="Help")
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

        # Non-staff cannot promote/fold
        self.assertEqual(
            self.client.post(reverse("staff_toggle_promote", args=[post.pk]), HTTP_HX_REQUEST="true").status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("staff_toggle_fold", args=[c1.pk]), HTTP_HX_REQUEST="true").status_code,
            403,
        )

        # HTMX #4: Staff quick promote & silent fold
        self.client.force_login(self.staff)
        promo_resp = self.client.post(reverse("staff_toggle_promote", args=[post.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(promo_resp.status_code, 200)
        self.assertContains(promo_resp, "[撤下首页]")
        post.refresh_from_db()
        self.assertTrue(post.is_promoted)

        fold_resp = self.client.post(reverse("staff_toggle_fold", args=[c1.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(fold_resp.status_code, 200)
        self.assertContains(fold_resp, "静默折叠")
        c1.refresh_from_db()
        self.assertTrue(c1.is_folded)

    def test_knock_and_invite_registration_flow(self):
        # Knock submission
        knock_resp = self.client.post(
            reverse("knock"),
            {
                "email": "newdev@example.com",
                "handle": "charlie",
                "profile_url": "https://github.com/charlie",
                "intro": "在做本地优先的 SQLite 笔记工具，希望能跟大家交流。",
            },
        )
        self.assertEqual(knock_resp.status_code, 200)
        self.assertEqual(KnockRequest.objects.count(), 1)

        # Member generates invite code and decrements quota
        self.client.force_login(self.alice)
        self.client.post(reverse("invites"), {"note": "给朋友"})
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.invite_quota, 1)
        invite = InviteCode.objects.get(created_by=self.alice)
        self.assertTrue(invite.is_valid)

        # New user registers with invite code
        self.client.logout()
        reg_resp = self.client.post(
            reverse("register"),
            {
                "invite_code": invite.code,
                "username": "charlie",
                "email": "charlie@example.com",
                "password1": "VeryStrongPass!2026",
                "password2": "VeryStrongPass!2026",
                "pixel_icon": "cat",
                "working_on": "折腾 HTMX",
            },
        )
        self.assertRedirects(reg_resp, reverse("home"))
        charlie = User.objects.get(username="charlie")
        self.assertEqual(charlie.invited_by_id, self.alice.pk)
        invite.refresh_from_db()
        self.assertFalse(invite.is_valid)
        self.assertEqual(invite.used_by_id, charlie.pk)

    def test_fetch_radar_seed_demo_is_idempotent(self):
        call_command("fetch_radar", seed_demo=True)
        self.assertEqual(Post.objects.filter(is_draft=True).count(), 3)
        # Running again does not duplicate
        call_command("fetch_radar", seed_demo=True)
        self.assertEqual(Post.objects.filter(is_draft=True).count(), 3)

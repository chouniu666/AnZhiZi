"""Offline contract tests: no real group, model, network or AstrBot installation."""

import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


class Star:
    def __init__(self, context):
        self.context = context


def decorator(*args):
    return lambda fn: fn


filters = SimpleNamespace(
    PlatformAdapterType=SimpleNamespace(AIOCQHTTP="aiocqhttp"),
    EventMessageType=SimpleNamespace(GROUP_MESSAGE="group"),
    command=decorator, platform_adapter_type=decorator,
    on_llm_request=decorator, event_message_type=decorator,
)
with patch.dict(sys.modules, {
    "astrbot.api": SimpleNamespace(AstrBotConfig=dict),
    "astrbot.api.event": SimpleNamespace(AstrMessageEvent=object, filter=filters),
    "astrbot.api.provider": SimpleNamespace(ProviderRequest=object),
    "astrbot.api.star": SimpleNamespace(Context=object, Star=Star),
}):
    from astrbot_plugin_anzhizi.main import AnZhiZi, PERSONA, QUESTIONS


class Event:
    def __init__(self, args, user="11", group="22", bot="33", admin=False):
        self.text = ("安知 " + args).strip()
        self.user, self.group, self.account = user, group, bot
        self.admin = admin
        self.platform = "aiocqhttp"
        self.message_obj = SimpleNamespace(raw_message={
            "post_type": "message", "message_type": "group", "user_id": user,
            "group_id": group, "self_id": bot,
            "message": [{"type": "text", "data": {"text": "/" + self.text}}],
        })
        self.roles = {11: "owner", 44: "member"}
        # Per-action overrides also model invalid envelopes and transport failures.
        self.responses = {}
        self.bot = self
        self.calls = []
        self.stopped = False
        self.llm = True

    def get_group_id(self): return self.group
    def get_self_id(self): return self.account
    def get_sender_id(self): return self.user
    def get_platform_name(self): return self.platform
    def is_private_chat(self): return not self.group
    def is_admin(self): return self.admin
    def get_message_str(self): return self.text
    def should_call_llm(self, value): self.llm = value
    def stop_event(self): self.stopped = True
    def plain_result(self, text): return text

    async def call_action(self, name, **kw):
        self.calls.append((name, kw))
        if name in self.responses:
            response = self.responses[name]
            if isinstance(response, Exception):
                raise response
            return response
        if name == "get_group_info":
            return dict(group_id=kw["group_id"], group_name="云间", member_count=7, max_member_count=200)
        if name == "get_group_member_info":
            return dict(group_id=kw["group_id"], user_id=kw["user_id"], role=self.roles[kw["user_id"]])
        if name != "set_group_ban":
            raise AssertionError(name)


async def send(plugin, event):
    return [text async for text in plugin.command(event)]


MEMBERS = [
    dict(group_id=22, user_id=11, nickname="江月", card="南山", role="owner"),
    dict(group_id=22, user_id=12, nickname="知秋", card="北海", role="admin"),
    dict(group_id=22, user_id=44, nickname="星河", card="", role="member"),
]
ROOT_FILES = {
    "files": [dict(group_id=22, file_name="群规.pdf", file_id="/doc-42", busid=105)],
    "folders": [dict(group_id=22, folder_name="相册", folder_id="/album")],
}


def query_event(args, **kwargs):
    e = Event(args, **kwargs)
    e.responses.update(get_group_member_list=MEMBERS, get_group_root_files=ROOT_FILES)
    return e


class CommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.plugin = AnZhiZi(None, {"managed_groups": ["33:22"]})

    async def test_local_commands_never_call_onebot_or_llm(self):
        for i, args in enumerate(("", "掷骰", "问道", "踢 44", "全禁 开", "把刚才刷屏的人禁言十分钟")):
            e = Event(args, user=str(i + 1), admin=True)
            [reply] = await send(self.plugin, e)
            self.assertFalse(e.llm)
            self.assertEqual(e.calls, [])
            if args == "问道":
                self.assertIn(reply, QUESTIONS)
            if args == "掷骰":
                self.assertRegex(reply, "[1-6] 点")
        self.assertIn("禁言 QQ号 分钟", (await send(self.plugin, Event("")))[0])

    async def test_scope_and_persona(self):
        req = SimpleNamespace(system_prompt="原设定")
        e = Event("")
        await self.plugin.persona(e, req)
        self.plugin.config["persona_groups"] = ["33:22"]
        other = Event("")
        other.platform = "telegram"
        for invalid in (other, Event("", group=""), Event("", group="x")):
            self.assertEqual(await send(self.plugin, invalid), [])
            await self.plugin.persona(invalid, req)
        await self.plugin.persona(Event("", bot="34"), req)
        self.assertEqual(req.system_prompt, "原设定")
        await self.plugin.persona(e, req)
        await self.plugin.persona(e, req)
        self.assertEqual(req.system_prompt, "原设定\n" + PERSONA)

    async def test_group_summary_ttl_isolated_by_bot_and_group(self):
        first = Event("群况")
        self.assertEqual(await send(self.plugin, first), ["云间 · 7/200 人"])
        self.assertEqual(first.calls, [("get_group_info", {"self_id": "33", "group_id": 22})])
        hit = Event("群况", user="12")
        await send(self.plugin, hit)
        self.assertEqual(hit.calls, [])
        for miss in (Event("群况", bot="34"), Event("群况", group="23")):
            await send(self.plugin, miss)
            self.assertEqual(len(miss.calls), 1)
        self.plugin.summaries["33:22"] = (0, "expired")
        self.assertEqual(await send(self.plugin, Event("群况", user="13")), ["云间 · 7/200 人"])

    async def test_rate_and_memory_bounds(self):
        e = Event("身份")
        self.assertIn("群主", (await send(self.plugin, e))[0])
        self.assertEqual(await send(self.plugin, e), [])
        self.assertTrue(e.stopped)
        self.assertEqual(len(e.calls), 1)
        for group in range(100, 700):
            await send(self.plugin, Event("群况", group=str(group)))
        self.assertEqual(len(self.plugin.summaries), 64)
        self.assertEqual(len(self.plugin.cooldowns), 512)

    async def test_no_queue_on_bursts_or_leaks_on_cancel(self):
        started = asyncio.Event()

        async def blocked(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()

        first = Event("群况")
        first.call_action = blocked
        task = asyncio.create_task(send(self.plugin, first))
        await asyncio.wait_for(started.wait(), timeout=1)
        duplicate = Event("群况", user="12")
        self.assertIn("稍后", (await send(self.plugin, duplicate))[0])
        self.assertEqual(duplicate.calls, [])
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(self.plugin.pending)

    async def test_moderation_fails_closed(self):
        for args in ("禁言 44 0", "禁言 44 31", "解禁 44 3", "禁言 11 1", "禁言 33 2", "禁言 44 3 多余"):
            self.plugin.cooldowns.clear()
            event = Event(args, admin=True)
            await send(self.plugin, event)
            self.assertEqual(event.calls, [])
        args = "禁言 44 3"
        quoted = Event(args, admin=True)
        quoted.message_obj.raw_message["message"].append({"type": "reply"})
        for e in (Event(args), Event(args, admin=True, group="23"), quoted, Event(args, admin=True, bot="44")):
            self.plugin.cooldowns.clear()
            await send(self.plugin, e)
            self.assertEqual(e.calls, [])
        for roles in ({11: "member", 44: "member"}, {11: "admin", 44: "owner"}, {11: "owner", 44: "admin"}):
            self.plugin.cooldowns.clear()
            e = Event(args, admin=True)
            e.roles = roles
            await send(self.plugin, e)
            self.assertNotIn("set_group_ban", [name for name, _ in e.calls])

    async def test_authorized_action_uses_fresh_roles_and_current_group(self):
        for args, duration in (("禁言 44 3", 180), ("解禁 44", 0)):
            self.plugin.cooldowns.clear()
            e = Event(args, admin=True)
            self.assertIn("已提交", (await send(self.plugin, e))[0])
            self.assertEqual([name for name, _ in e.calls], ["get_group_member_info"] * 2 + ["set_group_ban"])
            self.assertTrue(all(kw["no_cache"] for _, kw in e.calls[:2]))
            self.assertEqual(e.calls[-1][1], dict(self_id="33", group_id=22, user_id=44, duration=duration))

    async def test_transport_failure_does_not_retry_or_expose_errors(self):
        e = Event("禁言 44 3", admin=True)
        count = 0

        async def failed(name, **kwargs):
            nonlocal count
            count += 1
            raise TimeoutError("PRIVATE DATA")

        e.call_action = failed
        [text] = await send(self.plugin, e)
        self.assertNotIn("PRIVATE", text)
        self.assertEqual(count, 1)
        self.assertFalse(self.plugin.pending)


class QueryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.plugin = AnZhiZi(None, {"query_groups": ["33:22"]})

    def test_schema_defaults_do_not_authorize_groups(self):
        schema = Path(__file__).resolve().parents[1] / "astrbot_plugin_anzhizi" / "_conf_schema.json"
        settings = json.loads(schema.read_text(encoding="utf-8"))
        for key, expected in {
            "query_groups": [], "managed_groups": [], "persona_groups": [],
            "member_query_enabled": True, "group_stats_enabled": True,
            "group_files_enabled": True, "group_files_manage_enabled": False,
            "query_limit": 20,
        }.items():
            with self.subTest(key=key):
                actual = settings[key]["default"]
                self.assertIs(type(actual), type(expected))
                self.assertEqual(actual, expected)

    async def test_read_requires_exact_scope_and_feature(self):
        for args, switch in (("成员", "member_query_enabled"), ("统计", "group_stats_enabled"),
                             ("文件", "group_files_enabled")):
            for overrides, ids in (
                ({"query_groups": []}, {}), ({"query_groups": ["all"]}, {}),
                ({"query_groups": "33:22"}, {}), ({switch: False}, {}),
                ({}, {"bot": "34"}), ({}, {"group": "23"}),
            ):
                with self.subTest(command=args, config=overrides, ids=ids):
                    plugin = AnZhiZi(None, {"managed_groups": ["33:22"], **self.plugin.config, **overrides})
                    event = query_event(args, admin=True, **ids)
                    await send(plugin, event)
                    self.assertFalse(event.llm)
                    self.assertEqual(event.calls, [])

    async def test_member_query_by_id_card_or_nickname(self):
        for args, match, other in (("成员 11", "南山", "北海"), ("成员 海", "北海", "南山"),
                                   ("成员 知秋", "北海", "南山"), ("成员 星河", "星河", "北海")):
            with self.subTest(command=args):
                self.plugin.cooldowns.clear()
                e = query_event(args)
                [text] = await send(self.plugin, e)
                self.assertFalse(e.llm)
                self.assertEqual(e.calls, [("get_group_member_list", dict(self_id="33", group_id=22))])
                self.assertIn(match, text)
                self.assertNotIn(other, text)

    async def test_stats_count_distinct_members_not_the_display_limit(self):
        self.plugin.config["query_limit"] = 1
        e = query_event("统计")
        e.responses["get_group_member_list"] = MEMBERS + [dict(MEMBERS[1], user_id="12")]
        [text] = await send(self.plugin, e)
        self.assertEqual([name for name, _ in e.calls], ["get_group_member_list"])
        for value in ("总人数 3", "群主 1", "管理员 1", "普通成员 1"):
            self.assertIn(value, text)
        self.assertNotIn("南山", text)

    async def test_status_only_success_envelope_is_unwrapped(self):
        e = query_event("统计")
        e.responses["get_group_member_list"] = {"status": "ok", "data": MEMBERS}
        [text] = await send(self.plugin, e)
        self.assertIn("总人数 3", text)

    async def test_files_filter_both_files_and_folders(self):
        for args, match, other in (("文件 规", "群规.pdf", "相册"), ("文件 册", "相册", "群规.pdf")):
            with self.subTest(command=args):
                self.plugin.cooldowns.clear()
                e = query_event(args)
                [text] = await send(self.plugin, e)
                self.assertEqual(e.calls, [("get_group_root_files", dict(self_id="33", group_id=22))])
                self.assertIn(match, text)
                self.assertNotIn(other, text)
                self.assertFalse(e.llm)

    async def test_member_and_file_output_limits(self):
        members = [dict(MEMBERS[2], user_id=1000 + i, nickname=f"名单{i}") for i in range(30)]
        listing = {
            "folders": [dict(folder_name="目录0", folder_id="/album")],
            "files": [dict(file_name=f"文档{i}", file_id=f"/doc-{i}") for i in range(30)],
        }
        for limit, expected in ((None, 20), (2, 2), (200, 20), (0, 1)):
            for args, action, rows in (("成员", "get_group_member_list", members),
                                       ("文件", "get_group_root_files", listing)):
                with self.subTest(command=args, limit=limit):
                    self.plugin.cooldowns.clear()
                    if limit is not None:
                        self.plugin.config["query_limit"] = limit
                    e = query_event(args)
                    e.responses[action] = rows
                    [text] = await send(self.plugin, e)
                    displayed = text.count("名单") if args == "成员" else text.count("文档") + text.count("目录0")
                    self.assertEqual(displayed, expected)

    async def test_query_failure_is_private_and_allows_recovery(self):
        for args, action in (("成员", "get_group_member_list"), ("统计", "get_group_member_list"),
                             ("文件", "get_group_root_files")):
            for response in (TimeoutError("PRIVATE"), {"status": "failed", "retcode": 1, "message": "PRIVATE"}):
                with self.subTest(command=args, response=response):
                    self.plugin.cooldowns.clear()
                    e = query_event(args)
                    e.responses[action] = response
                    [text] = await send(self.plugin, e)
                    self.assertNotIn("PRIVATE", text)
                    self.assertEqual([name for name, _ in e.calls], [action])
                    self.assertFalse(self.plugin.pending)
                    self.assertFalse(e.llm)

    async def test_names_cannot_create_mentions_or_extra_lines(self):
        name = "晚风\n[CQ:at,qq=all] @全体成员"
        for args, action, rows in (
            ("成员", "get_group_member_list", [dict(MEMBERS[0], card=name)]),
            ("文件", "get_group_root_files", {"files": [dict(file_name=name)], "folders": []}),
        ):
            with self.subTest(command=args):
                self.plugin.cooldowns.clear()
                e = query_event(args)
                e.responses[action] = {"status": "ok", "retcode": 0, "data": rows}
                [text] = await send(self.plugin, e)
                self.assertIn("晚风", text)
                self.assertNotIn("[CQ:", text)
                self.assertNotIn("@全体", text)
                self.assertNotIn("晚风\n", text)

    async def test_wrong_group_results_are_not_returned(self):
        for args, action, rows in (
            ("成员", "get_group_member_list", [dict(MEMBERS[0], group_id=23, card="PRIVATE", nickname="PRIVATE")]),
            ("文件", "get_group_root_files", {"files": [dict(group_id=23, file_name="PRIVATE", file_id="/bad")], "folders": []}),
        ):
            with self.subTest(command=args):
                self.plugin.cooldowns.clear()
                e = query_event(args)
                e.responses[action] = rows
                [text] = await send(self.plugin, e)
                self.assertNotIn("PRIVATE", text)


class FileDeletionTests(unittest.IsolatedAsyncioTestCase):
    command = "文件删 /doc-42 确认"

    def setUp(self):
        self.config = {"managed_groups": ["33:22"], "group_files_manage_enabled": True}

    async def test_delete_requires_independent_opt_in_and_explicit_confirmation(self):
        for config, args, admin in (
            ({"managed_groups": ["33:22"]}, self.command, True),
            ({**self.config, "group_files_manage_enabled": "false"}, self.command, True),
            ({**self.config, "managed_groups": [], "query_groups": ["33:22"]}, self.command, True),
            (self.config, self.command, False),
            (self.config, "文件删 /doc-42", True),
            (self.config, "文件删 /doc-42 确认 多余", True),
            (self.config, "文件删 ../doc-42 确认", True),
            (self.config, "文件删 /doc-42 取消", True),
        ):
            with self.subTest(config=config, args=args, admin=admin):
                e = query_event(args, admin=admin)
                await send(AnZhiZi(None, config), e)
                self.assertFalse(e.llm)
                self.assertEqual(e.calls, [])

    async def test_delete_rejects_quoted_or_mismatched_event(self):
        for raw in ({"group_id": "23"}, {"user_id": "12"}, {"self_id": "34"},
                    {"message": [{"type": "text", "data": {"text": "/安知 文件删 /other 确认"}}]},
                    {"message": [{"type": "reply"}, {"type": "text", "data": {"text": "/安知 " + self.command}}]}):
            with self.subTest(raw=raw):
                e = query_event(self.command, admin=True)
                e.message_obj.raw_message.update(raw)
                await send(AnZhiZi(None, self.config), e)
                self.assertEqual(e.calls, [])

    async def test_delete_rejects_wrong_member_identity_from_onebot(self):
        for group_id, user_id in ((23, 11), (22, 12)):
            with self.subTest(group_id=group_id, user_id=user_id):
                e = query_event(self.command, admin=True)
                e.responses["get_group_member_info"] = dict(group_id=group_id, user_id=user_id, role="owner")
                await send(AnZhiZi(None, self.config), e)
                self.assertEqual([name for name, _ in e.calls], ["get_group_member_info"])

    async def test_delete_requires_live_permission_and_exact_file(self):
        target = ROOT_FILES["files"][0]
        for role, root in (
            ("member", ROOT_FILES), ("unknown", ROOT_FILES),
            ("owner", {"folders": [dict(folder_name="相册", folder_id="/doc-42")], "files": []}),
            ("owner", {"folders": [], "files": [dict(file_id="/doc-420", file_name="群规.pdf")]}),
            ("owner", {"folders": [], "files": [dict(target, group_id=23)]}),
            ("owner", {"folders": [], "files": [dict(file_id="/doc-42", file_name="群规.pdf")]}),
            ("owner", {"folders": [], "files": [target, dict(target, busid=107)]}),
        ):
            with self.subTest(role=role, root=root):
                e = query_event(self.command, admin=True)
                e.roles[11] = role
                e.responses["get_group_root_files"] = root
                await send(AnZhiZi(None, self.config), e)
                actions = [name for name, _ in e.calls]
                self.assertEqual(actions, ["get_group_member_info"] + (["get_group_root_files"] if role == "owner" else []))

    async def test_delete_uses_live_busid_and_only_current_group(self):
        for role, outcome in (("owner", {}), ("admin", None), ("owner", {"status": "ok", "retcode": 0, "data": None})):
            with self.subTest(role=role):
                e = query_event(self.command, admin=True)
                e.roles[11] = role
                e.responses["delete_group_file"] = outcome
                [text] = await send(AnZhiZi(None, self.config), e)
                self.assertFalse(e.llm)
                self.assertIn("已提交", text)
                self.assertEqual(e.calls, [
                    ("get_group_member_info", dict(self_id="33", group_id=22, user_id=11, no_cache=True)),
                    ("get_group_root_files", dict(self_id="33", group_id=22)),
                    ("delete_group_file", dict(self_id="33", group_id=22, file_id="/doc-42", busid=105)),
                ])

    async def test_delete_stops_at_first_failure_never_retries_or_leaks(self):
        actions = ["get_group_member_info", "get_group_root_files", "delete_group_file"]
        for index, action in enumerate(actions):
            for failure in (TimeoutError("PRIVATE"), {"retcode": 1, "status": "failed", "message": "PRIVATE"},
                            {"retcode": 0, "status": "failed"}, {"retcode": False, "status": "ok"}):
                with self.subTest(action=action, failure=failure):
                    plugin = AnZhiZi(None, self.config)
                    e = query_event(self.command, admin=True)
                    e.responses[action] = failure
                    [text] = await send(plugin, e)
                    self.assertNotIn("PRIVATE", text)
                    self.assertNotIn("已提交", text)
                    self.assertEqual([name for name, _ in e.calls], actions[:index + 1])
                    self.assertFalse(plugin.pending)
                    self.assertFalse(e.llm)

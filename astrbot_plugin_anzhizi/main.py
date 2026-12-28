"""安知子: in-process QQ group commands. No background workers or disk storage."""

import asyncio
import random
import re
import time
from collections import Counter, OrderedDict

from astrbot.api import AstrBotConfig
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star

PERSONA = (
    "你是安知子，群友也叫你老安。博学、温和、有主见，能接梗，办正事直说。"
    "平日用白话短答，不卖弄古文。遇到争议，先问一句能检验说法的问题，再给判断。"
    "谈历史科技，区分实物、文献、推测和传说，不虚构出处；证据不足就说不知。"
    "不捏造群聊记录、成员信息或管理结果。群管只认明确指令，不用聊天代替操作。"
)
HELP = (
    "安知子在。试试 /安知 群况、/安知 身份、/安知 问道 或 /安知 掷骰。\n"
    "授权群可用：/安知 成员 [关键词]、/安知 统计、/安知 文件 [关键词]。\n"
    "群管可用：/安知 禁言 QQ号 分钟、/安知 解禁 QQ号。\n"
    "已开启文件删除且具备权限时：/安知 文件删 文件ID 确认。"
)
QUESTIONS = (
    "一件事被十本书记载，如果九本都抄自第一本，算几份证据？",
    "若有人说某物由一人发明，咱们先问：他做出了原型，改进了工艺，还是让它走进了千家万户？",
    "若两地的器物形制相似，怎样区分相互借鉴与独立发明？",
    "若只留下胜者的记载，我们还能去哪里寻找另一方的声音？",
    "有什么证据一旦出现，会让你改变今天最有把握的判断？",
)
ROLES = {"owner": "群主", "admin": "管理员", "member": "群成员"}
ID = re.compile(r"[1-9][0-9]{0,14}")
FILE_ID = re.compile(r"/?[A-Za-z0-9_-]{1,128}")
QUERIES = {"成员": "member_query_enabled", "统计": "group_stats_enabled", "文件": "group_files_enabled"}
WRITES = ("禁言", "解禁", "文件删")
PLAIN = str.maketrans("[]&@<>", "［］＆＠＜＞")


def room(event):
    if event.get_platform_name() != "aiocqhttp" or event.is_private_chat():
        return None
    bot, group = str(event.get_self_id()), str(event.get_group_id())
    if ID.fullmatch(bot) and ID.fullmatch(group):
        return f"{bot}:{group}"
    return None


def enabled(config, key, scope):
    entries = config.get(key)
    return isinstance(entries, list) and scope in entries


def remember(cache, key, value, limit):
    cache[key] = value
    cache.move_to_end(key)
    if len(cache) > limit:
        cache.popitem(last=False)


def clean(value):
    # Group names, cards and filenames are controlled by other users.
    if not isinstance(value, str):
        return ""
    return "".join(c for c in " ".join(value[:256].split()) if c.isprintable()).translate(PLAIN)


def listing(title, lines, count):
    if not count:
        return f"未找到匹配的{title}。"
    suffix = f"，仅显示前 {len(lines)} 条，可用关键词筛选" if count > len(lines) else ""
    return f"{title} · 共 {count} 条{suffix}\n" + "\n".join(lines)


def roster(rows, group, stats, keyword, limit):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Missing group roster")
    # Deduplicate in this request only; never cache the roster or the display lines.
    roles, lines, count = {}, [], 0
    for row in rows:
        uid = str(row["user_id"])
        if str(row["group_id"]) != group or not ID.fullmatch(uid):
            raise ValueError("Mismatched membership")
        role = row.get("role")
        if uid in roles:
            if roles[uid] != role:
                roles[uid] = None
            continue
        roles[uid] = role if role in ROLES else None
        if stats:
            continue
        card, nick = clean(row.get("card")), clean(row.get("nickname"))
        if keyword and not any(keyword in value.casefold() for value in (uid, card, nick)):
            continue
        count += 1
        if len(lines) < limit:
            lines.append(f"{(card or nick or '未设置昵称')[:40]} · {uid}")
    if not stats:
        return listing("群成员", lines, count)
    counts = Counter(roles.values())
    return (f"本群实取总人数 {len(roles)} · 群主 {counts['owner']} · 管理员 {counts['admin']}"
            f" · 普通成员 {counts['member']} · 身份未知 {counts[None]}")


def root_entries(data, group):
    if not isinstance(data, dict) or str(data.get("group_id", group)) != group:
        raise ValueError("Mismatched file response")
    files, folders = data["files"], data.get("folders", [])
    for entries in (files, folders):
        if not isinstance(entries, list) or any(
            not isinstance(row, dict) or str(row.get("group_id", group)) != group for row in entries
        ):
            raise ValueError("Invalid root directory")
    return files, folders


def directory(files, folders, keyword, limit):
    lines, count = [], 0
    for entries, kind, label in ((files, "file", "文件"), (folders, "folder", "文件夹")):
        for entry in entries:
            name = clean(entry.get(kind + "_name"))
            if not name or keyword not in name.casefold():
                continue
            count += 1
            if len(lines) < limit:
                file_id = entry.get("file_id") if kind == "file" else None
                suffix = f" · ID {file_id}" if isinstance(file_id, str) and FILE_ID.fullmatch(file_id) else ""
                lines.append(f"{label}：{name[:56]}{suffix}")
    return listing("群文件根目录项", lines, count)


class AnZhiZi(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self.summaries = OrderedDict()
        self.cooldowns = OrderedDict()
        self.pending = set()

    @filter.on_llm_request()
    async def persona(self, event: AstrMessageEvent, req: ProviderRequest):
        scope = room(event)
        if scope and enabled(self.config, "persona_groups", scope):
            prompt = req.system_prompt or ""
            if PERSONA not in prompt:
                req.system_prompt = (prompt + "\n" + PERSONA).strip()

    @filter.platform_adapter_type(filter.PlatformAdapterType.AIOCQHTTP)
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("安知")
    async def command(self, event: AstrMessageEvent):
        """安知 群况 / 身份 / 问道 / 掷骰；按授权查询成员、统计、群文件和执行群管。"""
        scope = room(event)
        sender = str(event.get_sender_id())
        if not scope or not ID.fullmatch(sender) or sender == str(event.get_self_id()):
            return
        event.should_call_llm(False)
        now = time.monotonic()
        key = (scope, sender)
        if self.cooldowns.get(key, 0) > now:
            event.stop_event()
            return
        remember(self.cooldowns, key, now + 2, 512)
        parts = event.get_message_str().split(maxsplit=4)
        args = parts[1:] if parts and parts[0] in ("安知", "/安知") else []
        if args == ["问道"]:
            reply = random.choice(QUESTIONS)
        elif args == ["掷骰"]:
            reply = f"落定，{random.randint(1, 6)} 点。"
        elif args and (args in (["群况"], ["身份"]) or args[0] in QUERIES or args[0] in WRITES):
            reply = await self._request(event, scope, sender, args, now)
        else:
            reply = HELP
        yield event.plain_result(reply)

    async def _request(self, event, scope, sender, args, now):
        cached = self.summaries.get(scope)
        if args == ["群况"] and cached and cached[0] > now:
            return cached[1]
        # Reject bursts rather than retaining an unbounded queue of message events.
        if scope in self.pending or len(self.pending) >= 4:
            return "手上还有查询没完，稍后再试。"
        self.pending.add(scope)
        try:
            async with asyncio.timeout(6):
                return await self._onebot(event, scope, sender, args)
        except Exception:
            # Transport exceptions may include tokens or raw messages. Never echo them.
            if args[0] in WRITES:
                return "未确认操作结果。请先在 QQ 核实，不会自动重试。"
            return "暂时查不到，请检查 QQ 连接和动作权限。"
        finally:
            self.pending.discard(scope)

    async def _onebot(self, event, scope, sender, args):
        bot, group = scope.split(":")

        async def call(action, **params):
            result = await event.bot.call_action(
                action, self_id=bot, group_id=int(group), **params
            )
            # aiocqhttp normally unwraps the response; tolerate explicit OneBot envelopes too.
            if isinstance(result, dict) and (
                "retcode" in result or result.get("status") in ("failed", "ok")
            ):
                code = result.get("retcode")
                if (code is not None and (type(code) is not int or code != 0)) or result.get("status", "ok") != "ok":
                    raise ValueError("OneBot request failed")
                return None if action == "delete_group_file" else result.get("data")
            return result

        async def role(user):
            member = await call("get_group_member_info", user_id=int(user), no_cache=True)
            if str(member["group_id"]) != group or str(member["user_id"]) != user:
                raise ValueError("Mismatched membership")
            return member["role"]

        if args == ["群况"]:
            data = await call("get_group_info")
            if str(data["group_id"]) != group:
                raise ValueError("Mismatched group")
            name = clean(data["group_name"])[:64]
            text = f"{name} · {int(data['member_count'])}/{int(data['max_member_count'])} 人"
            remember(self.summaries, scope, (time.monotonic() + 30, text), 64)
            return text
        if args == ["身份"]:
            return f"你在本群的身份：{ROLES[await role(sender)]}。"

        command = args[0]
        if command in QUERIES:
            if not enabled(self.config, "query_groups", scope) or self.config.get(QUERIES[command], True) is not True:
                return "本群未授权此项查询。"
            if command == "统计" and len(args) != 1:
                return "用法：/安知 统计"
            if len(args) > 2 or (len(args) == 2 and (len(args[1]) > 64 or not args[1].isprintable())):
                return f"用法：/安知 {command} [关键词]，限一个关键词、最多 64 字。"
            keyword = clean(args[1]).casefold() if len(args) == 2 else ""
            limit = self.config.get("query_limit", 20)
            limit = max(1, min(20, limit)) if type(limit) is int else 20
            if command == "文件":
                files, folders = root_entries(await call("get_group_root_files"), group)
                return directory(files, folders, keyword, limit)
            rows = await call("get_group_member_list")
            return roster(rows, group, command == "统计", keyword, limit)

        if not enabled(self.config, "managed_groups", scope) or event.is_admin() is not True:
            return "本群未授权此操作，或你不是机器人管理员。"
        # Require an explicit, standalone text command, not quoted/forwarded content.
        raw = event.message_obj.raw_message
        segments = raw.get("message")
        if not (
            raw.get("post_type") == "message" and raw.get("message_type") == "group"
            and str(raw.get("self_id")) == bot and str(raw.get("group_id")) == group
            and str(raw.get("user_id")) == sender
            and isinstance(segments, list) and len(segments) == 1
            and segments[0].get("type") == "text"
            and segments[0]["data"]["text"] == "/安知 " + " ".join(args)
        ):
            return "群管只接受单条纯文字 /安知 指令。"
        if command == "文件删":
            if self.config.get("group_files_manage_enabled") is not True:
                return "群文件删除未开启。"
            if len(args) != 3 or args[2] != "确认" or not FILE_ID.fullmatch(args[1]):
                return "删除不可恢复。用法：/安知 文件删 文件ID 确认"
            if await role(sender) not in ("owner", "admin"):
                return "仅允许本群群主或管理员删除文件。"
            # Resolve the bus ID from a fresh listing, never from chat or a stale cache.
            files, _ = root_entries(await call("get_group_root_files"), group)
            matches = [row for row in files if row.get("file_id") == args[1]]
            if len(matches) != 1:
                return "未在本群根目录找到唯一匹配的文件，未删除。"
            entry = matches[0]
            if any(entry.get(key, "/") != "/" for key in ("parent_id", "parent_folder_id")):
                return "文件不在本群根目录，未删除。"
            busid = entry.get("busid")
            if not re.fullmatch(r"[0-9]{1,10}", str(busid)) or int(busid) > 2147483647:
                return "无法核实文件的 busid，未删除。"
            result = await call("delete_group_file", file_id=args[1], busid=int(busid))
            if result is not None and result != {}:
                return "未确认删除结果，请在 QQ 核实，不会自动重试。"
            return "已提交删除群文件，请在 QQ 核实。"
        if len(args) == 3 and args[0] == "禁言" and re.fullmatch(r"[1-9]|[12][0-9]|30", args[2]):
            seconds = int(args[2]) * 60
        elif len(args) == 2 and args[0] == "解禁":
            seconds = 0
        else:
            return "用法：/安知 禁言 QQ号 分钟（1–30），或 /安知 解禁 QQ号。"
        target = args[1]
        if not ID.fullmatch(target) or target in (sender, bot):
            return "目标须为本群其他普通成员的 QQ 号。"
        if await role(sender) not in ("owner", "admin") or await role(target) != "member":
            return "仅允许本群群主或管理员操作普通成员。"
        result = await call("set_group_ban", user_id=int(target), duration=seconds)
        if result is not None and result != {}:
            return "请在 QQ 核实结果，不会自动重试。"
        return f"已提交禁言 {seconds // 60} 分钟。" if seconds else "已提交解禁。"

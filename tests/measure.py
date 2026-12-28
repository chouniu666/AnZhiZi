"""Run from project root: python -B -m tests.measure. Synthetic, not container RSS."""

import asyncio
import gc
import time
import tracemalloc

from .test_commands import AnZhiZi, Event, query_event, send


async def measure(plugin, label, make_event, commands, users, expected_calls):
    tracemalloc.reset_peak()
    start = time.perf_counter()
    calls = 0
    replies = 0
    for i, user in enumerate(users):
        event = make_event(commands[i % len(commands)], user=str(user))
        replies += len(await send(plugin, event))
        calls += len(event.calls)
    del event
    gc.collect()
    live, peak = tracemalloc.get_traced_memory()
    print(f"{label}: {replies} replies; {calls} simulated lookups; {time.perf_counter()-start:.3f}s; "
          f"traced Python allocations (post-import): {live/1024:.1f} KiB retained, {peak/1024:.1f} KiB peak")
    assert replies == len(users) and calls == expected_calls
    assert len(plugin.cooldowns) <= 512 and len(plugin.summaries) <= 64 and not plugin.pending


async def main():
    tracemalloc.start()
    plugin = AnZhiZi(None, {"query_groups": ["33:22"]})
    # Separate the original cache-hit workload from the uncached read commands.
    await measure(plugin, "summary", Event, ("群况",), range(10000, 20000), 1)
    await measure(plugin, "members/stats/files", query_event, ("成员", "统计", "文件"), range(20000, 23000), 3000)


if __name__ == "__main__":
    asyncio.run(main())

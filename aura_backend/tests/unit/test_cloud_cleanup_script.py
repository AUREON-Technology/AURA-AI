"""``scripts/cloud_sandbox_janitor.py``: the one scheduled job runs the sandbox clean-up and the 30-day
session deletion (ADR-072 WP-05, WP-07). The services are real, over in-memory stores and a frozen
clock; the vendor is the stand-in broker."""

from __future__ import annotations

from types import SimpleNamespace

from scripts.cloud_sandbox_janitor import clean_up

from .test_cloud_retention import DAY, World


class _Janitor:
    def __init__(self, **counts: int) -> None:
        self.counts = {"errors": 0, **counts}

    async def run_once(self) -> dict[str, int]:
        return dict(self.counts)


def _container(world: World, janitor=None) -> SimpleNamespace:
    return SimpleNamespace(
        cloud_janitor=janitor, cloud_retention=world.retention,
        settings=SimpleNamespace(cloud_retention=world.settings))


async def test_one_run_does_both_and_the_second_has_nothing_left(clock) -> None:
    world = World(clock)
    await world.session("ana", "acme/old", "old")
    clock.advance(20 * DAY)
    await world.session("ana", "acme/new", "new")
    clock.advance(10 * DAY)  # "old" is now 30 days unused, "new" 10

    report, code = await clean_up(_container(world, _Janitor(orphan_sandboxes=1)))

    assert code == 0 and report["orphan_sandboxes"] == 1
    assert report["retention"]["deleted"] == 1 and await world.ids() == {"new"}
    assert ("ana", "old") not in world.chats  # its chat went with it

    again, code = await clean_up(_container(world, _Janitor()))
    assert (code, again["retention"]["deleted"]) == (0, 0)


async def test_off_or_dry_run_deletes_nothing(clock) -> None:
    for settings in ({"enabled": False, "dry_run": False}, {"enabled": True, "dry_run": True}):
        world = World(clock, **settings)
        await world.session("ana", "acme/old", "old")
        clock.advance(31 * DAY)
        report, code = await clean_up(_container(world, _Janitor()))
        assert code == 0 and await world.ids() == {"old"}
        assert ("retention" in report) is settings["enabled"]


async def test_records_still_go_after_cloud_sandboxes_are_switched_off(clock) -> None:
    world = World(clock)
    await world.session("ana", "acme/old", "old")
    clock.advance(31 * DAY)
    report, code = await clean_up(_container(world, janitor=None))
    assert code == 0 and "skipped" in report
    assert report["retention"]["deleted"] == 1 and await world.ids() == set()


async def test_a_failure_in_either_half_is_an_error_and_does_not_stop_the_other(clock) -> None:
    world = World(clock)
    await world.session("ana", "acme/old", "old")
    clock.advance(31 * DAY)
    report, code = await clean_up(_container(world, _Janitor(errors=1)))
    assert code == 1 and report["retention"]["deleted"] == 1  # the sandbox half failed, this did not

    await world.session("ana", "acme/next", "next")
    clock.advance(31 * DAY)
    world.chat_fails = True
    report, code = await clean_up(_container(world, _Janitor(orphan_sandboxes=2)))
    assert code == 1 and report["orphan_sandboxes"] == 2
    assert report["retention"]["failed"] == 1 and await world.ids() == {"next"}  # kept for the retry


async def test_a_store_that_is_down_is_reported_not_raised(clock) -> None:
    world = World(clock)

    async def down(**_kwargs):
        raise ConnectionError("no database: postgres://user:secret@host")

    world.store.list_refs = down
    report, code = await clean_up(_container(world, _Janitor()))
    assert code == 1 and report["retention"] == {"error": "ConnectionError"}  # and no connection string

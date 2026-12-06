"""Cloud consent, hours and capacity as the deployment wires them: settings, the container, the
consent routes, the turn-end save and account erasure. Over the stand-in broker only."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from api.admin_platform import _erase_core
from aura_core.api import Principal, build_app
from aura_core.config import load_settings
from aura_core.container import Container
from aura_core.domain.cloud_sandbox import (
    CLOUD_CONSENT_NOTICE_IS_PLACEHOLDER,
    CLOUD_CONSENT_NOTICE_VERSION,
    CloudConsentRequiredError,
)
from aura_core.domain.errors import ConfigurationError
from aura_core.domain.events import TurnCompleted
from aura_core.domain.identifiers import CorrelationId, UserId

from ._fake_sandbox_broker import BROKER_TOKEN, BROKER_URL, FakeSandboxBroker

_NAMES = (
    "AURA_SANDBOX_ENABLED", "AURA_SANDBOX_PROVIDER", "AURA_SANDBOX_BROKER_URL",
    "AURA_SANDBOX_BROKER_TOKEN", "AURA_SANDBOX_MONTHLY_HOURS_PER_SEAT",
    "AURA_SANDBOX_PLATFORM_MONTHLY_HOURS", "AURA_SANDBOX_PLATFORM_MAX_RUNNING",
    "AURA_SANDBOX_MAX_WORKSPACES_PER_USER", "AURA_SANDBOX_MAX_RUNNING_PER_USER",
)
ANA = UserId("ana")


@pytest.fixture
def configure(monkeypatch):
    for name in _NAMES:
        monkeypatch.delenv(name, raising=False)

    def _configure(**values):
        for name, value in values.items():
            monkeypatch.setenv(f"AURA_{name}", value)
        return load_settings(refresh=True, validate=False)

    yield _configure
    for name in _NAMES:
        monkeypatch.delenv(name, raising=False)
    load_settings(refresh=True, validate=False)


_URL = "http://sandbox-broker.railway.internal:8080"


def _cloud(configure, **extra):
    return configure(
        SANDBOX_ENABLED="true", SANDBOX_PROVIDER="railway", SANDBOX_BROKER_URL=_URL,
        SANDBOX_BROKER_TOKEN=BROKER_TOKEN, **extra)


@pytest.fixture
def broker():
    fake = FakeSandboxBroker()
    yield fake
    fake.cleanup()


@pytest.fixture
async def cloud(configure, broker):
    container = Container(_cloud(configure))
    container.cloud_sandbox_runner._transport = broker  # the stand-in, not a network
    yield container
    await container.shutdown()


class TestSettings:
    def test_the_adopted_defaults(self, configure) -> None:
        sandbox = configure().sandbox

        assert sandbox.monthly_hours_per_seat == 20.0
        assert sandbox.platform_monthly_hours == 200.0
        assert sandbox.platform_max_running == 20
        assert (sandbox.max_workspaces_per_user, sandbox.max_running_per_user) == (2, 1)

    def test_they_are_settings_not_constants(self, configure) -> None:
        sandbox = configure(
            SANDBOX_MONTHLY_HOURS_PER_SEAT="35", SANDBOX_PLATFORM_MONTHLY_HOURS="500",
            SANDBOX_PLATFORM_MAX_RUNNING="40", SANDBOX_MAX_WORKSPACES_PER_USER="3",
            SANDBOX_MAX_RUNNING_PER_USER="2").sandbox

        assert (sandbox.monthly_hours_per_seat, sandbox.platform_monthly_hours) == (35.0, 500.0)
        assert (sandbox.platform_max_running, sandbox.max_workspaces_per_user) == (40, 3)

    def test_running_more_than_may_exist_per_person_is_refused(self, configure) -> None:
        with pytest.raises(ConfigurationError, match="MAX_RUNNING_PER_USER"):
            configure(SANDBOX_MAX_WORKSPACES_PER_USER="1", SANDBOX_MAX_RUNNING_PER_USER="2")

    def test_everything_is_off_by_default(self, configure) -> None:
        settings = configure()

        assert settings.sandbox.enabled is False and settings.sandbox.provider == "docker"
        container = Container(settings)
        assert container.cloud_sandbox_runner is None and container.cloud_janitor is None
        assert container.workspace_manager is None


class TestWiring:
    async def test_the_docker_manager_has_no_cloud_limits(self, configure) -> None:
        container = Container(configure())
        assert container.cloud_allowance is not None  # asked by the gate whatever the provider
        assert container.cloud_janitor is None

    async def test_cloud_wires_the_allowance_the_meter_and_the_janitor(self, cloud) -> None:
        assert cloud.cloud_janitor is not None
        assert cloud.workspace_manager._limits is cloud.cloud_allowance
        assert cloud.cloud_allowance.limits.hours_per_seat == 20.0

    async def test_the_cloud_workspace_needs_the_consent_first(self, cloud, broker) -> None:
        with pytest.raises(CloudConsentRequiredError):
            await cloud.workspace_manager.open(ANA, "acme/widgets")
        assert broker.count("create") == 0

    async def test_a_turn_ending_saves_the_workspace_it_used(self, cloud, broker) -> None:
        await cloud.cloud_consent.accept(ANA, CLOUD_CONSENT_NOTICE_VERSION, at=cloud.clock.now())
        cloud.cloud_allowance.vouch(ANA, staff=True)  # no plan in this container: stands for staff
        opened = await cloud.workspace_manager.open(ANA, "acme/widgets")
        await cloud.cloud_sandbox_runner.write_file(opened.handle, "a.txt", "kept")
        cloud.workspace_manager.note_turn("turn-7", ANA, "acme/widgets")

        await cloud.events.publish(TurnCompleted(correlation_id=CorrelationId("turn-7")))
        for _ in range(100):  # the save runs in the background
            row = await cloud.cloud_sandbox_records.get(opened.record.id.value)
            if row.sandbox_id is None:
                break
            await asyncio.sleep(0.05)

        assert row.sandbox_id is None and row.checkpoint_name is not None
        assert broker.destroyed, "the sandbox was destroyed only after it was saved"



def _client(container, user: str = "eng-1", *, service: bool = False) -> TestClient:
    from tests.unit.test_engineer_consent import _client as engineer_client

    return engineer_client(container, user, service=service)


class TestConsentRoutes:
    def test_the_lifecycle_get_accept_withdraw_accept_again(self, container) -> None:
        with _client(container) as client:
            first = client.get("/api/v3/engineering/cloud-consent").json()
            assert first["accepted"] is False
            assert first["current_version"] == CLOUD_CONSENT_NOTICE_VERSION
            assert first["notice_is_placeholder"] is True
            assert "PLACEHOLDER" in first["notice_key"]

            accepted = client.post("/api/v3/engineering/cloud-consent",
                                   json={"notice_version": CLOUD_CONSENT_NOTICE_VERSION})
            assert accepted.status_code == 200 and accepted.json()["accepted"] is True

            withdrawn = client.delete("/api/v3/engineering/cloud-consent")
            assert withdrawn.json()["accepted"] is False
            assert client.delete("/api/v3/engineering/cloud-consent").status_code == 200  # idempotent
            assert client.get("/api/v3/engineering/cloud-consent").json()["accepted"] is False

            again = client.post("/api/v3/engineering/cloud-consent",
                                json={"notice_version": CLOUD_CONSENT_NOTICE_VERSION})
            assert again.json()["accepted"] is True

    def test_agreeing_to_an_older_notice_is_refused(self, container) -> None:
        with _client(container) as client:
            response = client.post("/api/v3/engineering/cloud-consent",
                                   json={"notice_version": "an-older-notice"})
            assert response.status_code == 409
            assert response.json()["error"] == "consent_version_mismatch"
            assert client.get("/api/v3/engineering/cloud-consent").json()["accepted"] is False

    def test_a_service_key_cannot_agree_for_anyone(self, container) -> None:
        with _client(container, service=True) as client:
            response = client.post("/api/v3/engineering/cloud-consent",
                                   json={"notice_version": CLOUD_CONSENT_NOTICE_VERSION})
            assert response.status_code == 403

    def test_people_are_independent_and_the_engineer_notice_is_separate(self, container) -> None:
        with _client(container, "alice") as alice, _client(container, "bob") as bob:
            alice.post("/api/v3/engineering/cloud-consent",
                       json={"notice_version": CLOUD_CONSENT_NOTICE_VERSION})
            assert bob.get("/api/v3/engineering/cloud-consent").json()["accepted"] is False
            assert alice.get("/api/v3/engineering/consent").json()["accepted"] is False


class TestHoursOnTheWorkspacesRoute:
    def test_a_docker_deployment_answers_as_before(self, container) -> None:
        with _client(container) as client:
            body = client.get("/api/v3/engineering/workspaces").json()
        assert "usage" not in body

    async def test_a_cloud_deployment_adds_the_usage_block(self, cloud) -> None:
        with _client(cloud, "alice") as client:
            body = client.get("/api/v3/engineering/workspaces").json()

        assert body["enabled"] is True
        assert set(body["usage"]) == {
            "period", "resets_at", "used_hours", "allowed_hours", "left_hours"}


class TestErasure:
    async def test_account_erasure_removes_sandboxes_checkpoints_consent_and_hours(
        self, cloud, broker
    ) -> None:
        other = UserId("someone-else")
        for user in (ANA, other):
            await cloud.cloud_consent.accept(user, CLOUD_CONSENT_NOTICE_VERSION, at=cloud.clock.now())
            cloud.cloud_allowance.vouch(user, staff=True)
            opened = await cloud.workspace_manager.open(user, f"{user.value}/repo")
            await cloud.cloud_sandbox_runner.write_file(opened.handle, "a.txt", "x")
        await cloud.workspace_manager.end_turn(ANA, [f"{ANA.value}/repo"])  # a checkpoint for Ana
        assert len(broker.sandboxes) == 1 and len(broker.checkpoints) == 1

        counts, failed = await _erase_core(cloud, ANA.value, set())

        assert failed == []
        assert counts["cloud_sandboxes"] >= 1
        assert len(broker.sandboxes) == 1 and not broker.checkpoints  # only the other person's
        assert await cloud.cloud_consent.get(ANA) is None
        assert await cloud.cloud_consent.get(other) is not None
        assert await cloud.sandbox_usage.running_count_for(ANA.value) == 0
        assert await cloud.workspace_manager.list_for_user(ANA) == []

    async def test_a_vendor_failure_is_reported_so_the_account_row_is_kept(self, cloud, broker) -> None:
        from ._fake_sandbox_broker import Fault

        await cloud.cloud_consent.accept(ANA, CLOUD_CONSENT_NOTICE_VERSION, at=cloud.clock.now())
        cloud.cloud_allowance.vouch(ANA, staff=True)
        opened = await cloud.workspace_manager.open(ANA, "ana/repo")
        await cloud.cloud_sandbox_runner.write_file(opened.handle, "a.txt", "x")
        broker.fail("destroy", Fault(status=502, code="provider_error"))

        counts, failed = await _erase_core(cloud, ANA.value, set())

        assert "cloud_sandboxes" in failed
        assert await cloud.cloud_sandbox_records.list_for_owner(ANA.value), "kept for the retry"
        _counts, failed_again = await _erase_core(cloud, ANA.value, set())
        assert failed_again == [] and not broker.sandboxes

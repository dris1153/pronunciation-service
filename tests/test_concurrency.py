"""Tests for the ML inference concurrency semaphore (Phase 02)."""
from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from app.core.concurrency import (
    _detect_available_cpus,
    _semaphore,
    inference_semaphore,
)


class TestDetectCpus:
    def test_returns_at_least_one(self):
        assert _detect_available_cpus() >= 1

    def test_capped_at_max(self, monkeypatch):
        from app.core import concurrency
        # Force a huge affinity set → must still be capped at the constant.
        monkeypatch.setattr(
            concurrency.os, "sched_getaffinity",
            lambda _: set(range(64)), raising=False,
        )
        monkeypatch.setattr(concurrency, "_cgroup_cpu_limit", lambda: None)
        assert _detect_available_cpus() == concurrency.MAX_CONCURRENT_INFERENCES_CAP


class TestCgroupQuota:
    @pytest.mark.parametrize(
        ("cpu_max", "expected"),
        [("max 100000\n", None), ("150000 100000\n", 2), ("50000 100000\n", 1),
         ("200000 100000\n", 2), ("garbage\n", None)],
    )
    def test_parses_cpu_max(self, monkeypatch, tmp_path, cpu_max, expected):
        from app.core import concurrency

        f = tmp_path / "cpu.max"
        f.write_text(cpu_max)
        monkeypatch.setattr(concurrency, "_CPU_MAX", f)
        assert concurrency._cgroup_cpu_limit() == expected

    def test_missing_file_means_no_limit(self, monkeypatch, tmp_path):
        from app.core import concurrency

        monkeypatch.setattr(concurrency, "_CPU_MAX", tmp_path / "absent")
        assert concurrency._cgroup_cpu_limit() is None

    def test_quota_caps_affinity(self, monkeypatch):
        from app.core import concurrency

        monkeypatch.setattr(
            concurrency.os, "sched_getaffinity", lambda _: {0, 1, 2, 3}, raising=False
        )
        monkeypatch.setattr(concurrency, "_cgroup_cpu_limit", lambda: 1)
        assert concurrency._affinity_cpus() == 1
        monkeypatch.setattr(concurrency, "_cgroup_cpu_limit", lambda: None)
        assert concurrency._affinity_cpus() == 4


class TestThreadsPerSlot:
    @pytest.mark.parametrize(
        ("cpus", "slots", "expected"),
        [(4, 2, 2), (4, 3, 1), (2, 1, 2), (2, 3, 1), (8, 3, 2)],
    )
    def test_divides_cores_across_slots(self, monkeypatch, cpus, slots, expected):
        from app.core import concurrency

        monkeypatch.setattr(concurrency, "_affinity_cpus", lambda: cpus)
        monkeypatch.setattr(concurrency, "_resolve_concurrency", lambda: slots)
        assert concurrency.threads_per_slot() == expected


@pytest.fixture(autouse=True)
def _fresh_semaphore():
    """Clear the lru_cache so each test gets a Semaphore bound to its own loop."""
    _semaphore.cache_clear()
    yield
    _semaphore.cache_clear()


class TestInferenceSemaphore:
    """Verify the context manager queues, then 503s on timeout."""

    @pytest.mark.asyncio
    async def test_singleton_within_loop(self):
        a = _semaphore()
        b = _semaphore()
        assert a is b
        assert isinstance(a, asyncio.Semaphore)

    @pytest.mark.asyncio
    async def test_queues_excess_requests(self):
        sem = _semaphore()
        limit = sem._value
        execution_order: list[int] = []

        async def job(job_id: int) -> None:
            async with inference_semaphore(timeout=10.0):
                execution_order.append(job_id)
                if job_id == 0:
                    await asyncio.sleep(0.05)

        tasks = [asyncio.create_task(job(i)) for i in range(limit + 2)]
        await asyncio.gather(*tasks)
        assert len(execution_order) == limit + 2

    @pytest.mark.asyncio
    async def test_queue_timeout_returns_503(self):
        sem = _semaphore()
        held = sem._value
        for _ in range(held):
            await sem.acquire()
        try:
            with pytest.raises(HTTPException) as exc:
                async with inference_semaphore(timeout=0.05):
                    pass
            assert exc.value.status_code == 503
            assert "Retry-After" in exc.value.headers
        finally:
            for _ in range(held):
                sem.release()

    @pytest.mark.asyncio
    async def test_releases_on_exception(self):
        sem = _semaphore()
        initial = sem._value
        with pytest.raises(ValueError, match="boom"):
            async with inference_semaphore(timeout=10.0):
                raise ValueError("boom")
        assert sem._value == initial

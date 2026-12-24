"""Checks on the deployment files (no Docker needed)."""
import os
import re
import signal
import subprocess
import time
from pathlib import Path

COMPOSE = (Path(__file__).parent.parent / "docker-compose.yml").read_text()


def _running(pid: str) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False


def test_worker_health_check_never_outlives_its_docker_timeout(tmp_path):
    """Docker stops waiting for a check that times out but does not kill it. On a busy server the `celery` processes
    left behind add up against the worker's memory limit, so the check has to end itself first."""
    worker = COMPOSE[COMPOSE.index("\n  worker:"):]
    command = re.search(r'"CMD-SHELL", "(celery .*|exec .*)"\]', worker).group(1).replace("$$", "$")
    docker_timeout = int(re.search(r"^      timeout: (\d+)s", worker, re.M).group(1))
    limit = re.match(r"exec timeout -k (\d+) (\d+) celery ", command)
    assert limit, "nothing ends the check when Docker gives up on it"
    kill_after, seconds = map(int, limit.groups())
    # Five seconds to spare: on a busy server the check itself starts late.
    assert seconds + kill_after + 5 <= docker_timeout

    # Run it for real, with shorter waits, against a celery that hangs and ignores the polite signal.
    fake = tmp_path / "celery"
    fake.write_text(f'#!/bin/sh\ntrap "" TERM\necho "$$ $@" > {tmp_path}/call\nwhile :; do sleep 0.2; done\n')
    fake.chmod(0o755)
    command = command.replace(limit.group(0), "exec timeout -k 1 1 celery ")
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "HOSTNAME": "h"}
    proc = subprocess.Popen(["sh", "-c", command], env=env)
    pid = None
    try:
        assert proc.wait(timeout=20) != 0
        pid, args = (tmp_path / "call").read_text().split(" ", 1)
        assert "inspect ping" in args and "celery@h" in args
        deadline = time.monotonic() + 5  # a killed process takes a moment to disappear
        while _running(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not _running(pid), "the check left its celery process running"
    finally:
        proc.kill()
        if pid and _running(pid):
            os.kill(int(pid), signal.SIGKILL)

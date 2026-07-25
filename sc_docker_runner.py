"""Host-side helpers for single-container vs-computer Docker matches."""

from __future__ import annotations

import glob
import logging
import os
import subprocess
import threading
from collections.abc import Callable

from django.utils import timezone

logger = logging.getLogger('test_lab')

MATCH_TIMEOUT_SEC = 7200
CLEANUP_TIMEOUT_SEC = 120
COMPOSE_FILE = 'docker-compose.vs_computer.yml'
BOT_TIMEOUT_MARKER = 'Bot process did not exit in time'


def compose_project(match_id: int) -> str:
    return f'match_{match_id}'


def pid_file_path(logs_dir: str, match_id: int) -> str:
    return os.path.join(logs_dir, f'{match_id}.docker.pid')


def parse_result(log_file_path: str) -> str | None:
    """Return the ``MATCH_RESULT:`` value from a container log, if present."""
    try:
        with open(log_file_path, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                if line.startswith('MATCH_RESULT:'):
                    return line.strip().split(':', 1)[1]
    except OSError:
        pass
    return None


def parse_duration(log_file_path: str) -> int | None:
    """Return the ``MATCH_DURATION:`` value from a container log, if present."""
    try:
        with open(log_file_path, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                if line.startswith('MATCH_DURATION:'):
                    return int(line.strip().split(':', 1)[1])
    except (OSError, ValueError):
        pass
    return None


def parse_bot_race(log_file_path: str) -> str:
    """Return the ``BOT_RACE:`` value from a container log, if present."""
    try:
        with open(log_file_path, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                if line.startswith('BOT_RACE:'):
                    return line.strip().split(':', 1)[1]
    except OSError:
        pass
    return ''


def _log_has_bot_timeout(log_file_path: str) -> bool:
    try:
        with open(log_file_path, 'r', encoding='utf-8', errors='replace') as f:
            return any(BOT_TIMEOUT_MARKER in line for line in f)
    except OSError:
        return False


def _is_compose_running(pid_path: str) -> bool:
    if not os.path.isfile(pid_path):
        return False
    try:
        with open(pid_path) as f:
            pid = int(f.read().strip())
    except (ValueError, OSError):
        return False
    from . import aiarena_runner
    return aiarena_runner._is_process_running(pid)


def docker_project_is_active(match_id: int) -> bool:
    """Return True if any container for this match compose project is running."""
    try:
        completed = subprocess.run(
            [
                'docker', 'ps', '-q',
                '--filter', f'label=com.docker.compose.project={compose_project(match_id)}',
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return bool(completed.stdout.strip())
    except Exception:
        return False


def match_docker_is_active(match_id: int, logs_dir: str) -> bool:
    """Return True if the host compose process or a match container is still up."""
    pid_path = pid_file_path(logs_dir, match_id)
    return _is_compose_running(pid_path) or docker_project_is_active(match_id)


def force_cleanup_match(match_id: int, cwd: str) -> None:
    """Kill and remove containers for a single-container match project."""
    project = compose_project(match_id)
    for subcommand in ('kill', 'down'):
        cmd = [
            'docker', 'compose',
            '-f', COMPOSE_FILE,
            '-p', project,
            subcommand,
        ]
        if subcommand == 'down':
            cmd.append('--remove-orphans')
        try:
            subprocess.run(
                cmd,
                cwd=cwd,
                capture_output=True,
                timeout=CLEANUP_TIMEOUT_SEC,
            )
        except Exception:
            logger.debug(
                'Match %d: compose %s failed (may already be gone)',
                match_id, subcommand, exc_info=True,
            )


def save_match_from_log(match_id: int, log_file_path: str, *, default: str = 'Crash') -> str:
    """Parse the container log and persist match fields. Returns the result."""
    from .models import Match

    result = parse_result(log_file_path) or default
    try:
        match = Match.objects.get(id=match_id)
        match.result = result
        match.end_timestamp = timezone.now()
        duration = parse_duration(log_file_path)
        if duration is not None:
            match.duration_in_game_time = duration
        bot_race = parse_bot_race(log_file_path)
        if bot_race:
            match.friendly_race = bot_race
        match.save()
    except Match.DoesNotExist:
        logger.error('Single-container match %d: Match record not found', match_id)
    return result


def run_match_monitor(
    match_id: int,
    command: list[str],
    cwd: str,
    log_file_path: str,
) -> None:
    """Launch docker compose, wait for completion, save result, and cleanup."""
    from . import match_queue

    pid_path = pid_file_path(os.path.dirname(log_file_path), match_id)
    proc: subprocess.Popen | None = None
    log_file = None

    try:
        log_file = open(log_file_path, 'w')
        creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
        proc = subprocess.Popen(
            command,
            cwd=cwd,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            creationflags=creation_flags,
        )
        with open(pid_path, 'w') as f:
            f.write(str(proc.pid))

        proc.wait(timeout=MATCH_TIMEOUT_SEC)
        log_file.close()
        log_file = None
        save_match_from_log(match_id, log_file_path)

    except subprocess.TimeoutExpired:
        logger.warning(
            'Single-container match %d: docker timed out after %ds',
            match_id, MATCH_TIMEOUT_SEC,
        )
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=30)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        save_match_from_log(match_id, log_file_path, default='Crash')

    except Exception:
        logger.exception('Single-container match %d: error', match_id)
        save_match_from_log(match_id, log_file_path, default='Crash')

    finally:
        if log_file is not None:
            try:
                log_file.close()
            except Exception:
                pass
        force_cleanup_match(match_id, cwd)
        try:
            os.remove(pid_path)
        except OSError:
            pass
        match_queue.notify_match_finished()


def try_recover_stale_match(
    match_id: int,
    log_file_path: str,
    cwd: str,
    pid_path: str,
) -> str | None:
    """Recover a pending match when compose has finished or is stuck.

    Returns the recovered result string, or ``None`` if the match is still
    running normally.
    """
    result = parse_result(log_file_path)
    compose_running = _is_compose_running(pid_path)
    bot_timed_out = _log_has_bot_timeout(log_file_path)

    if compose_running and not result and not bot_timed_out:
        return None

    if compose_running and bot_timed_out and not result:
        logger.warning(
            'Match %d: runner hung after bot timeout — forcing container cleanup',
            match_id,
        )

    force_cleanup_match(match_id, cwd)
    try:
        os.remove(pid_path)
    except OSError:
        pass

    if result:
        return result
    if bot_timed_out:
        return 'Crash'
    if not compose_running:
        return 'Crash'
    return None


def _apply_match_result(match_id: int, log_path: str | None, result: str) -> None:
    from .models import Match

    match_obj = Match.objects.get(id=match_id)
    match_obj.result = result
    match_obj.end_timestamp = timezone.now()
    if log_path:
        duration = parse_duration(log_path)
        if duration is not None:
            match_obj.duration_in_game_time = duration
        bot_race = parse_bot_race(log_path)
        if bot_race:
            match_obj.friendly_race = bot_race
    match_obj.save()


def recover_stale_matches(
    logs_dir: str,
    cwd: str,
    pending_match_ids: list[int],
    *,
    force: bool = False,
) -> dict[int, str]:
    """Scan pending matches and recover any whose docker process is done or stuck."""
    from .models import Match

    if logs_dir:
        os.makedirs(logs_dir, exist_ok=True)

    recovered: dict[int, str] = {}
    for match_id in pending_match_ids:
        try:
            log_files = glob.glob(os.path.join(logs_dir, f'{match_id}_*.log')) if logs_dir else []
            pid_path = pid_file_path(logs_dir, match_id) if logs_dir else ''
            docker_active = (
                match_docker_is_active(match_id, logs_dir)
                if logs_dir else docker_project_is_active(match_id)
            )

            if log_files:
                log_path = log_files[0]
                result = try_recover_stale_match(match_id, log_path, cwd, pid_path)
                if result is None and force and docker_active:
                    logger.warning('Match %d: --force killing active container', match_id)
                    force_cleanup_match(match_id, cwd)
                    result = parse_result(log_path) or 'Crash'
                if result is None:
                    continue
                _apply_match_result(match_id, log_path, result)
                recovered[match_id] = result
                continue

            if docker_active:
                if not force:
                    logger.info('Match %d: docker still active (no log yet)', match_id)
                    continue
                logger.warning('Match %d: --force killing active container (no log file)', match_id)
                force_cleanup_match(match_id, cwd)
                try:
                    os.remove(pid_path)
                except OSError:
                    pass
                _apply_match_result(match_id, None, 'Crash')
                recovered[match_id] = 'Crash'
                continue

            # Pending row with no log and no docker — orphaned slot holder.
            force_cleanup_match(match_id, cwd)
            try:
                os.remove(pid_path)
            except OSError:
                pass
            _apply_match_result(match_id, None, 'Crash')
            recovered[match_id] = 'Crash'
        except Match.DoesNotExist:
            logger.error('Stale recovery: match %d not found', match_id)
        except Exception:
            logger.exception('Error recovering single-container match %d', match_id)

    return recovered


def make_launcher(
    match_id: int,
    command: list[str],
    cwd: str,
    log_file_path: str,
) -> Callable[[], None]:
    """Return a zero-arg launcher that starts the match monitor thread."""

    def _launcher() -> None:
        def _run() -> None:
            run_match_monitor(match_id, command, cwd, log_file_path)

        thread = threading.Thread(target=_run, daemon=True)
        thread.start()

    return _launcher

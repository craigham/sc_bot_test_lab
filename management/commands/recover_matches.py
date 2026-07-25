"""Recover stuck matches and drain the launch queue.

Use when Pending matches are blocking the queue after a crashed or hung
docker container (e.g. "Bot process did not exit in time — killing").

Examples::

    # Recover finished/stuck matches and start queued matches
    python quickstart/manage.py recover_matches

    # Also kill containers that are still running for Pending matches
    python quickstart/manage.py recover_matches --force
"""

from __future__ import annotations

import os

from django.core.management.base import BaseCommand

from test_lab import aiarena_runner, match_queue, sc_docker_runner
from test_lab.models import Match
from test_lab.views import AIARENA_COMPOSE_PATH, _get_logs_dir


class Command(BaseCommand):
    help = 'Recover stuck Pending matches, clean up docker, and drain the queue'

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            '--force',
            action='store_true',
            help='Kill docker containers for Pending matches that are still running',
        )

    def handle(self, *args, **options) -> None:
        force: bool = options['force']
        pending_before = Match.objects.filter(result='Pending').count()
        queued_before = Match.objects.filter(result='Queued').count()

        self.stdout.write(
            f'Before: {pending_before} pending, {queued_before} queued'
        )

        aiarena_recovered: dict[int, str] = {}
        try:
            aiarena_recovered = aiarena_runner.check_stale_pending_matches()
        except Exception as exc:
            self.stderr.write(self.style.ERROR(f'Aiarena recovery failed: {exc}'))

        if aiarena_recovered:
            self.stdout.write(self.style.SUCCESS(
                f'Recovered aiarena matches: {aiarena_recovered}'
            ))
        else:
            self.stdout.write('No aiarena matches recovered')

        logs_dir = _get_logs_dir()
        pending_ids: list[int] = []
        for match_id in Match.objects.filter(result='Pending').values_list('id', flat=True):
            if os.path.isdir(aiarena_runner.get_run_dir(match_id)):
                continue
            pending_ids.append(match_id)

        sc_docker_recovered: dict[int, str] = {}
        try:
            sc_docker_recovered = sc_docker_runner.recover_stale_matches(
                logs_dir, AIARENA_COMPOSE_PATH, pending_ids, force=force,
            )
        except Exception as exc:
            self.stderr.write(self.style.ERROR(f'SC docker recovery failed: {exc}'))

        if sc_docker_recovered:
            self.stdout.write(self.style.SUCCESS(
                f'Recovered vs-computer matches: {sc_docker_recovered}'
            ))
        else:
            self.stdout.write('No vs-computer matches recovered')

        started = 0
        try:
            started = match_queue.drain_queue()
        except Exception as exc:
            self.stderr.write(self.style.ERROR(f'Queue drain failed: {exc}'))

        pending_after = Match.objects.filter(result='Pending').count()
        queued_after = Match.objects.filter(result='Queued').count()

        self.stdout.write(
            f'After: {pending_after} pending, {queued_after} queued'
        )
        if started:
            self.stdout.write(self.style.SUCCESS(f'Started {started} queued match(es)'))
        elif queued_after:
            self.stdout.write(
                'Queued matches remain — check max concurrent bots or running Pending matches'
            )
        else:
            self.stdout.write('Queue is clear')

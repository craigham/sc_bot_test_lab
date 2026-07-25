"""test_lab patch: load TBone via run_vs_computer.py (Blizzard AI test matches).

Without this file, run_docker.sh uses run_vs_computer_external.py + run.py,
which falls back to stand_alone_game() when --StartPort is omitted and ignores
RACE/BUILD/DIFFICULTY from the test harness.
"""

from terranbot.terry2 import T2

BOT_NAME = "T2"
BOT_DEFAULT_RACE = "Terran"


def create_bot():
    return T2()

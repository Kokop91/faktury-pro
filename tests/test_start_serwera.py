"""Start wbudowanego serwera (gui/main.py:WatekSerwera) w spakowanej appce."""

import subprocess
import sys
from pathlib import Path

KORZEN = Path(__file__).resolve().parents[1]


def test_serwer_laduje_sie_mimo_resztek_po_starej_instalacji(tmp_path):
    # Instalacja na starszej wersji zostawiala w _internal niepelne katalogi
    # bibliotek - importuja sie jako puste pakiety.
    for nazwa in ("websockets", "httptools"):
        (tmp_path / nazwa).mkdir()

    kod = (
        "import sys; sys.path[:0] = sys.argv[1:]\n"
        "from gui.main import WatekSerwera\n"
        "WatekSerwera('127.0.0.1', 0)._server.config.load()\n"
    )
    wynik = subprocess.run(
        [sys.executable, "-B", "-c", kod, str(tmp_path), str(KORZEN)],
        cwd=KORZEN,
        capture_output=True,
        text=True,
    )

    assert wynik.returncode == 0, wynik.stderr

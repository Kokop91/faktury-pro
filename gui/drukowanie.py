"""Bezposredni wydruk dokumentow (Faza 30) - zamiast Pobierz PDF -> zapisz ->
znajdz -> otworz -> drukuj, appka od razu wysyla PDF do systemowego mechanizmu
druku Windows.

Mechanizm: `win32api.ShellExecute(0, "print", sciezka, None, ".", 0)` - ten sam
czasownik powloki co "Drukuj" z menu kontekstowego Eksploratora, wiec korzysta
z juz skojarzonej aplikacji/sterownika bez wlasnej logiki wyboru drukarki.
`nShowCmd=0` (SW_HIDE) gwarantuje brak widocznego okna, co ma znaczenie przy
pakowaniu --windowed (patrz faktury_pro.spec) - appka nie ma wlasnej konsoli,
wiec nic nie powinno migac. `pywin32` jest juz zaleznoscia (requirements.txt),
`win32api` importowany leniwie wewnatrz funkcji - mirror gui/diagnostyka.py."""

import tempfile
import threading
from pathlib import Path

from gui.api_client import ApiError

# Kody bledow ShellExecute <= 32 (dokumentacja Win32) - najczesciej spotykane
# w kontekscie drukowania PDF-a bez zainstalowanej aplikacji skojarzonej.
_KODY_BLEDOW_SHELLEXECUTE: dict[int, str] = {
    0: "Brak wystarczających zasobów systemowych do wykonania wydruku.",
    2: "Nie znaleziono pliku do wydrukowania.",
    3: "Nie znaleziono ścieżki do pliku tymczasowego.",
    5: "Odmowa dostępu podczas próby wydrukowania pliku.",
    8: "Brak pamięci do wykonania wydruku.",
    26: "Konflikt udostępniania pliku uniemożliwił wydruk.",
    27: "Nazwa pliku tymczasowego jest niepoprawna.",
    31: (
        "Brak programu skojarzonego z drukowaniem plików PDF (np. przeglądarki "
        "lub czytnika PDF) - zainstaluj taki program i spróbuj ponownie."
    ),
}

# Sprzatanie pliku tymczasowego jest opoznione - ShellExecute jest asynchroniczne
# (oddaje PDF do skojarzonej aplikacji/spoolera i wraca natychmiast), wiec
# natychmiastowe usuniecie mogloby wyscigowo trafic w trakcie samego druku.
_OPOZNIENIE_SPRZATANIA_S = 30.0


def _sprobuj_usunac(sciezka: Path) -> None:
    try:
        sciezka.unlink()
    except OSError:
        # Plik moze byc nadal otwarty przez konsumenta druku, albo juz
        # usuniety recznie - w obu przypadkach nie ma to znaczenia dla
        # uzytkownika, wiec nigdy nie zglaszamy tego jako bledu.
        pass


def drukuj_pdf(tresc: bytes) -> None:
    """Zapisuje `tresc` do pliku tymczasowego i wysyla go do domyslnej drukarki.
    Podnosi `gui.api_client.ApiError` (nie wlasny typ wyjatku) z polskim
    komunikatem, zeby wywolujacy (uruchom_w_tle + istniejace `except ApiError`
    w ekranach szczegolow) obslugiwal bledy druku dokladnie tak samo jak bledy
    pobrania PDF."""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as plik:
        plik.write(tresc)
        sciezka = Path(plik.name)

    try:
        import win32api

        kod = win32api.ShellExecute(0, "print", str(sciezka), None, ".", 0)
    except Exception as e:
        _sprobuj_usunac(sciezka)
        raise ApiError(f"Nie udało się wydrukować dokumentu: {e}") from e

    if isinstance(kod, int) and kod <= 32:
        _sprobuj_usunac(sciezka)
        komunikat = _KODY_BLEDOW_SHELLEXECUTE.get(
            kod, f"Nie udało się wydrukować dokumentu (kod błędu {kod})."
        )
        raise ApiError(komunikat)

    threading.Timer(_OPOZNIENIE_SPRZATANIA_S, _sprobuj_usunac, args=(sciezka,)).start()

import logging
import os
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import requests

if getattr(sys, "frozen", False):
    # WeasyPrint (Faza 3) laduje Pango/fontconfig przez dlopen juz przy imporcie
    # modulu weasyprint.text.ffi - w wersji spakowanej PyInstallerem natywne
    # biblioteki (.dll) i pliki konfiguracyjne fontconfig sa dolaczone przez
    # pyinstaller-hooks-contrib (hook-weasyprint.py, patrz faktury-pro.spec), ale
    # samego WSKAZANIA fontconfigowi NA te dolaczone pliki appka musi dokonac
    # sama - inaczej fontconfig probuje wkompilowanej podczas budowania sciezki
    # z maszyny budujacej (np. C:\msys64\...), ktorej nie ma na komputerze
    # uzytkownika koncowego, i PDF generuje sie bez zadnych czcionek/tekstu.
    # MUSI byc ustawione PRZED pierwszym importem weasyprint - stad na samej
    # gorze tego pliku, przed jakimkolwiek innym importem z gui/app.
    os.environ.setdefault("FONTCONFIG_PATH", str(Path(sys._MEIPASS) / "etc" / "fonts"))  # type: ignore[attr-defined]


def _skonfiguruj_logowanie() -> None:
    """W trybie spakowanym --windowed (Faza 18A) proces nie ma konsoli -
    sys.stdout/sys.stderr sa None. Domyslna konfiguracja logowania uvicorn
    (uvicorn.logging.DefaultFormatter) przy KAZDYM logu sprawdza
    `self.stream.isatty()`, zeby zdecydowac o kolorach - to wywala sie z
    `AttributeError: 'NoneType' object has no attribute 'isatty'` i appka
    nie startuje w ogole, gdy strumien to None.

    Naprawa w dwoch krokach, TA SAMA sciezka kodu w obu trybach (deweloperskim
    i spakowanym) - rozroznione samym stanem sys.stdout/sys.stderr, nie
    osobnym if/else:
    1. Gdy stdout/stderr sa None, przekierowujemy je na plik logu (zamiast
       os.devnull, zeby zachowac mozliwosc diagnozowania problemow w
       przyszlosci) - %LOCALAPPDATA%/FakturyPro/logs/app.log, ten sam wzorzec
       katalogu co prywatny Postgres z Fazy 18B. W trybie deweloperskim
       stdout/stderr NIE sa None (jest prawdziwa konsola), wiec ten krok jest
       pomijany i terminal dziala jak dotychczas.
    2. WatekSerwera przekazuje log_config=None do uvicorn.Config (patrz
       nizej), wylaczajac WLASNA konfiguracje logowania uvicorn (zrodlo
       awarii) - zamiast tego appka konfiguruje logging.basicConfig sama,
       piszac na sys.stderr (ktory po kroku 1 zawsze jest bezpiecznym,
       prawdziwym strumieniem - albo konsola, albo plik logu).
    """
    if sys.stdout is None or sys.stderr is None:
        katalog_logow = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "FakturyPro" / "logs"
        katalog_logow.mkdir(parents=True, exist_ok=True)
        plik_logu = open(katalog_logow / "app.log", "a", encoding="utf-8", errors="replace", buffering=1)
        sys.stdout = plik_logu
        sys.stderr = plik_logu

    # WARNING, nie INFO - zeby zachowac dotychczasowa cisza konsoli w trybie
    # deweloperskim (biblioteki takie jak weasyprint logguja sporo na poziomie
    # INFO, ktore wczesniej i tak nie bylo nigdzie wypisywane, bo nic nie
    # wywolywalo logging.basicConfig). Plik logu ma lapac realne problemy,
    # nie kazdy krok przetwarzania.
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
        force=True,
    )


_skonfiguruj_logowanie()

HOST = "127.0.0.1"
PORT = 8000
HEALTH_URL = f"http://{HOST}:{PORT}/health"
TIMEOUT_STARTU_S = 15.0
INTERWAL_POLLINGU_S = 0.3


def _serwer_odpowiada(timeout: float = 0.5) -> bool:
    try:
        odpowiedz = requests.get(HEALTH_URL, timeout=timeout)
        return odpowiedz.status_code == 200
    except requests.exceptions.RequestException:
        return False


class WatekSerwera:
    """Uruchamia FastAPI (uvicorn) WEWNATRZ tego samego procesu co GUI, na
    osobnym watku (Faza 18A).

    Etap 1/2 uruchamialy serwer jako osobny PODPROCES (`sys.executable -m
    uvicorn ...`) - to dzialalo, dopoki `sys.executable` bylo prawdziwym
    python.exe z zainstalowanym pakietem uvicorn. Po spakowaniu PyInstallerem
    `sys.executable` to sama spakowana aplikacja (nie ma w niej ogolnego
    interpretera obsługującego `-m dowolny_modul`), wiec ten mechanizm przestaje
    dzialac. Alternatywa (osobny, drugi plik .exe dla samego backendu) wymagalaby
    budowania i utrzymywania DWOCH oddzielnych paczek PyInstallera oraz
    wywolywania jednej z drugiej wzgledna sciezka, co jest krucha przy roznych
    ukladach dystrybucji (installer / przenosne archiwum ZIP / tryb
    deweloperski) - a to dokladnie ten rodzaj problemu, ktory ma zniknac w
    Fazie 18. Watek w tym samym procesie eliminuje cala te kategorie problemow:
    jeden plik wykonywalny, bez zaleznosci od wzglednych sciezek do drugiego
    procesu.

    Petla Tk (mainloop, watek glowny) i petla asyncio uvicorn (ten watek) nie
    koliduja - kazda dziala we wlasnym watku. Uzyta wersja uvicorn (>=0.35,
    patrz Server.capture_signals) sama pomija instalacje handlerow sygnalow,
    gdy nie jest wywolana z watku glownego, wiec nie trzeba tego nigdzie
    recznie wylaczac.
    """

    def __init__(self, host: str, port: int):
        import uvicorn

        from app.main import app as aplikacja_fastapi

        self._server = uvicorn.Server(
            uvicorn.Config(
                aplikacja_fastapi,
                host=host,
                port=port,
                log_level="warning",
                # log_config=None: wylacza WLASNA konfiguracje logowania uvicorn
                # (uvicorn.logging.DefaultFormatter), ktora w trybie spakowanym
                # --windowed (sys.stdout/stderr = None) wywala sie na .isatty() -
                # patrz _skonfiguruj_logowanie() na gorze tego pliku, ktora
                # konfiguruje logging.basicConfig zamiast tego, PRZED startem
                # tego watku.
                log_config=None,
                # Bez "auto": appka nie ma websocketow, a wykrywanie opcjonalnych
                # bibliotek po samym imporcie lapalo puste resztki folderow po
                # starszej instalacji (np. _internal/websockets) i serwer nie
                # startowal.
                ws="none",
                http="h11",
            )
        )
        self._watek = threading.Thread(target=self._server.run, daemon=True)

    def uruchom(self) -> None:
        self._watek.start()

    def dziala(self) -> bool:
        return self._watek.is_alive()

    def zatrzymaj(self) -> None:
        self._server.should_exit = True
        self._watek.join(timeout=5)


def _uruchom_serwer() -> WatekSerwera | None:
    """Zwraca watek serwera nalezacy do nas, albo None gdy serwer juz odpowiadal
    (np. zostal uruchomiony przez wczesniejsza sesje appki) - wtedy go nie
    zatrzymujemy przy zamknieciu okna, bo nie my go uruchomilismy.
    """
    if _serwer_odpowiada():
        return None

    watek = WatekSerwera(HOST, PORT)
    watek.uruchom()
    return watek


def _czekaj_na_serwer(watek: WatekSerwera | None) -> bool:
    if watek is None:
        return True

    start = time.monotonic()
    while time.monotonic() - start < TIMEOUT_STARTU_S:
        if not watek.dziala():
            # Watek serwera zakonczyl sie przedwczesnie - np. port zajety przez cos innego.
            return False
        if _serwer_odpowiada():
            return True
        time.sleep(INTERWAL_POLLINGU_S)
    return False


def zatrzymaj_serwer(watek: WatekSerwera | None) -> None:
    if watek is None:
        return
    watek.zatrzymaj()


def _pokaz_blad_startu(tekst: str) -> None:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("Nie można uruchomić aplikacji", tekst)
    root.destroy()


def _pokaz_juz_uruchomione() -> None:
    root = tk.Tk()
    root.withdraw()
    messagebox.showinfo("Faktury Pro", "Faktury Pro już jest uruchomione.")
    root.destroy()


def _uruchom_prywatny_postgres_jesli_trzeba():
    """Zwraca uruchomiony PostgresPrywatny, albo None, jesli appka dziala w
    trybie deweloperskim (DATABASE_URL podane jawnie w .env - patrz
    app.config.UZYWA_PRYWATNEGO_POSTGRESA) i laczy sie z Postgresem, ktorym
    opiekuje sie deweloper recznie, tak jak w Etapie 1/2 - w tym trybie appka
    NIE dotyka prywatnej instancji w ogole (Faza 18B jest wylacznie dla
    uzytkownika koncowego, bez wlasnego .env).

    Zwraca (postgres, blad) - `blad` to czytelny komunikat po polsku, jesli
    start albo przygotowanie schematu sie nie udalo (postgres jest wtedy juz
    zatrzymany), albo None przy powodzeniu.
    """
    from app.config import UZYWA_PRYWATNEGO_POSTGRESA

    if not UZYWA_PRYWATNEGO_POSTGRESA:
        return None, None

    from gui.postgres_serwer import PostgresPrywatny, upewnij_baze_i_migracje

    postgres = PostgresPrywatny()
    postgres.uruchom()
    if not postgres.czekaj_az_gotowy():
        postgres.zatrzymaj()
        return None, (
            "Nie udało się uruchomić wbudowanej bazy danych aplikacji.\n\n"
            "Sprawdź, czy port 55432 nie jest zajęty przez inny program."
        )

    try:
        upewnij_baze_i_migracje()
    except Exception as e:  # noqa: BLE001 - pokazujemy uzytkownikowi cokolwiek pojdzie nie tak
        postgres.zatrzymaj()
        return None, f"Nie udało się przygotować bazy danych aplikacji:\n\n{e}"

    return postgres, None


def _przygotuj_backend_z_paskiem_postepu():
    """Owija start prywatnego Postgresa (jesli dotyczy) + migracje Alembic +
    serwer FastAPI w pasek postepu (Faza 18D) - bez tego caly ten etap (kilka
    sekund, dluzej przy pierwszym initdb+migracjach) byl calkowicie niemy.
    Zadna z owijanych funkcji sie nie zmienia, tylko wykonuja sie teraz w tle
    pod oknem `gui/windows/ekran_startu.py`.

    Zwraca (postgres_prywatny, watek_serwera, blad) - identycznie jak dawny
    bezposredni ciag wywolan w main()."""
    from gui.windows.ekran_startu import pokaz_podczas

    def zadanie(zglos_status):
        zglos_status("Przygotowywanie bazy danych...")
        postgres_prywatny, blad_postgresa = _uruchom_prywatny_postgres_jesli_trzeba()
        if blad_postgresa is not None:
            return postgres_prywatny, None, blad_postgresa

        zglos_status("Uruchamianie serwera aplikacji...")
        watek = _uruchom_serwer()
        if not _czekaj_na_serwer(watek):
            zatrzymaj_serwer(watek)
            if postgres_prywatny is not None:
                postgres_prywatny.zatrzymaj()
            return None, None, (
                "Serwer aplikacji nie uruchomił się poprawnie.\n\n"
                "Sprawdź, czy port 8000 nie jest zajęty przez inny program "
                "i czy baza danych (Docker / Postgres) jest uruchomiona."
            )

        return postgres_prywatny, watek, None

    return pokaz_podczas(zadanie)


def _ustaw_app_user_model_id() -> None:
    """Bez tego Windows grupuje/identyfikuje proces appki pod domyslnym
    AppUserModelID wyprowadzonym z samej sciezki .exe - w praktyce prowadzi to
    do mylenia appki z hostujacym ja interpreterem (np. przy uruchomieniu z
    poziomu skrotu kontra bezposrednio) przy grupowaniu okien na pasku zadan i
    przy wiazaniu przypietego skrotu z dzialajacym oknem. Ustawiane jawnym
    identyfikatorem PRZED utworzeniem jakiegokolwiek okna Tk (patrz wywolanie
    na samym poczatku main()), zeby obowiazywalo od pierwszego okna
    (ekran logowania / splash startu). Bezpieczne wywolac zawsze (appka jest
    Windows-only - patrz CLAUDE.md, uzywa juz win32crypt/DPAPI do tokena
    KSeF), wiec bez gatowania po sys.frozen jak w przypadku FONTCONFIG_PATH
    wyzej (ktory dotyczy tylko wersji spakowanej)."""
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FakturyPro.Desktop")
    except Exception:
        pass


def main() -> None:
    # Blokada pojedynczej instancji (patrz gui/blokada_instancji.py po pelne
    # uzasadnienie) - sprawdzana JAKO PIERWSZA rzecz w main(), przed
    # jakimkolwiek oknem, backendem czy prywatnym Postgresem. Bez tego dwa
    # rownoczesnie dzialajace procesy Faktury Pro probowalyby naraz zajac
    # ten sam port lokalnego serwera i te sama baze danych.
    from gui.blokada_instancji import (
        aktywuj_istniejace_okno,
        uzyskaj_blokade,
        zwolnij_blokade,
    )

    if not uzyskaj_blokade():
        aktywuj_istniejace_okno()
        _pokaz_juz_uruchomione()
        return

    _ustaw_app_user_model_id()

    # customtkinter wlacza automatyczne DPI awareness (SetProcessDpiAwareness) na
    # Windows juz przy imporcie modulu (patrz ScalingTracker.deactivate_automatic_dpi_awareness
    # = False domyslnie) - dla ostrego renderowania na ekranach skalowanych NIE wolno
    # wywolywac ctk.deactivate_automatic_dpi_awareness() nigdzie w kodzie appki.
    from gui import nastawienia

    nastawienia.zastosuj_tryb_wygladu()

    # Wiele profili firm (Faza 25) - ekran wyboru profilu jest PIERWSZA rzecza
    # po blokadzie instancji/wygladzie, PRZED dotychczasowym ekranem hasla i
    # PRZED startem backendu/prywatnego Postgresa, bo od wybranego profilu
    # zalezy, do KTOREJ bazy appka sie polaczy - musi byc rozstrzygniete,
    # zanim app.config zostanie w ogole zaimportowane (patrz app/profil.py).
    # W trybie deweloperskim (.env z jawnym DATABASE_URL) profile nie
    # istnieja w ogole - appka laczy sie z baza administrowana recznie przez
    # dewelopera, dokladnie jak przed ta faza.
    from app import profil

    profil_wybrany = None  # WynikWyboruProfilu | None
    if not profil.czy_tryb_deweloperski():
        from gui import migracja_profili

        migracja_profili.migruj_jesli_trzeba()

        from gui.windows.ekran_wyboru_profilu import pokaz_ekran_wyboru_profilu

        profil_wybrany = pokaz_ekran_wyboru_profilu()
        if profil_wybrany is None:
            zwolnij_blokade()
            return

        profil.ustaw_aktywny_profil(profil_wybrany.profil.id, profil_wybrany.profil.nazwa_bazy)

        from gui import profile_rejestr

        profile_rejestr.oznacz_uzyty(profil_wybrany.profil.id)

    from gui import auth

    # Haslo appki jest wymagane PRZED startem bazy/serwera tylko, jesli juz
    # istnieje (Faza 6) - to plik lokalny, sprawdzenie natychmiastowe, przed
    # dotknieciem bazy. Gdy hasla jeszcze nie ma (pierwsze uruchomienie),
    # stary ekran logowania jest pomijany w ogole - pytanie o haslo przechodzi
    # do Kroku 2 kreatora pierwszego uruchomienia (Faza 18D), ktory rusza juz
    # PO starcie backendu, bo Krok 1 (dane firmy) potrzebuje dzialajacego API.
    if auth.czy_haslo_ustawione():
        from gui.windows.ekran_logowania import pokaz_ekran_logowania

        if not pokaz_ekran_logowania():
            return

    postgres_prywatny, watek, blad = _przygotuj_backend_z_paskiem_postepu()
    if blad is not None:
        _pokaz_blad_startu(blad)
        return

    from gui import proces_aplikacji

    proces_aplikacji.zarejestruj(watek, postgres_prywatny)

    from gui.api_client import ApiError
    from gui.windows.kreator_pierwszego_uruchomienia import uruchom_kreator_jesli_potrzebny

    try:
        kontynuowac = uruchom_kreator_jesli_potrzebny()
    except ApiError as e:
        zatrzymaj_serwer(watek)
        if postgres_prywatny is not None:
            postgres_prywatny.zatrzymaj()
        _pokaz_blad_startu(f"Nie udało się przygotować aplikacji:\n\n{e.komunikat}")
        return

    if not kontynuowac:
        zatrzymaj_serwer(watek)
        if postgres_prywatny is not None:
            postgres_prywatny.zatrzymaj()
        return

    if profil_wybrany is not None:
        # Domyka nazwe wyswietlana profilu w rejestrze (Faza 25) - potrzebne
        # zarowno dla nowo utworzonego profilu (kreator dopiero co zapisal
        # Firme), jak i dla zmigrowanego profilu "legacy" (Firma juz
        # istniala, wiec kreator w ogole sie nie pokazal - to jedyne miejsce,
        # ktore odswiezy jego placeholder "Nowa firma" na prawdziwa nazwe).
        # Nie krytyczne - blad tutaj nie przerywa startu appki, tylko
        # zostawia nazwe w pickerze nieaktualna do nastepnego udanego startu.
        from gui import api_client, profile_rejestr

        try:
            firma = api_client.pobierz_firme()
            profile_rejestr.ustaw_nazwe(profil_wybrany.profil.id, firma["nazwa"])
        except ApiError:
            pass

    from gui.windows.glowne_okno import GlowneOkno

    okno = GlowneOkno()

    def _przy_zamknieciu() -> None:
        okno.zapisz_geometrie()
        zatrzymaj_serwer(watek)
        if postgres_prywatny is not None:
            postgres_prywatny.zatrzymaj()
        zwolnij_blokade()
        okno.destroy()

    okno.protocol("WM_DELETE_WINDOW", _przy_zamknieciu)
    okno.mainloop()


if __name__ == "__main__":
    main()

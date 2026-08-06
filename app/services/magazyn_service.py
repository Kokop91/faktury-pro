from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import (
    Budowa,
    DokumentMagazynowy,
    Firma,
    Klient,
    Magazyn,
    PozycjaDokumentuMagazynowego,
    Produkt,
    StanMagazynowy,
)
from app.models.enums import (
    RodzajZdarzeniaHistorii,
    StatusDokumentuMagazynowego,
    TrybBlokadyStanu,
    TypDokumentuHistorii,
    TypDokumentuMagazynowego,
)
from app.schemas.magazyn import (
    DokumentMagazynowyCreate,
    DokumentMagazynowyUpdate,
    MagazynCreate,
    ProduktCreate,
    ProduktImportWiersz,
    ProduktImportWynik,
    RuchMagazynowyOut,
    StanMagazynowyOut,
)
from app.services import historia_zmian_service
from app.services.numeracja_magazynowa import nastepny_numer_dokumentu_magazynowego


def _sformatuj_blad_walidacji(e: ValidationError) -> str:
    """Mirror app/services/klienci.py:_sformatuj_blad_walidacji - zduplikowane
    celowo, patrz _pobierz_jedyna_firme powyzej po to samo uzasadnienie."""
    pierwszy = e.errors()[0]
    komunikat = str(pierwszy.get("msg", ""))
    if komunikat.startswith("Value error, "):
        komunikat = komunikat[len("Value error, ") :]
    pole = ".".join(str(czesc) for czesc in pierwszy.get("loc", ()) if czesc != "body")
    return f"{pole}: {komunikat}" if pole else komunikat

# Typy dokumentow zwiekszajace stan w magazynie docelowym vs zmniejszajace stan
# w magazynie zrodlowym - MM robi obie rzeczy naraz. Patrz PLAN_PROJEKTU.md 3.3.
TYPY_ZWIEKSZAJACE_DOCELOWY: frozenset[TypDokumentuMagazynowego] = frozenset(
    {
        TypDokumentuMagazynowego.PZ,
        TypDokumentuMagazynowego.PW,
        TypDokumentuMagazynowego.MM,
    }
)
TYPY_ZMNIEJSZAJACE_ZRODLOWY: frozenset[TypDokumentuMagazynowego] = frozenset(
    {
        TypDokumentuMagazynowego.WZ,
        TypDokumentuMagazynowego.RW,
        TypDokumentuMagazynowego.MM,
    }
)

# Ktory z (magazyn_zrodlowy, magazyn_docelowy) jest wymagany dla danego typu.
WYMAGANE_MAGAZYNY: dict[TypDokumentuMagazynowego, tuple[bool, bool]] = {
    TypDokumentuMagazynowego.PZ: (False, True),
    TypDokumentuMagazynowego.WZ: (True, False),
    TypDokumentuMagazynowego.PW: (False, True),
    TypDokumentuMagazynowego.RW: (True, False),
    TypDokumentuMagazynowego.MM: (True, True),
}


def _pobierz_jedyna_firme(db: Session) -> Firma:
    """Mirror app/services/klienci.py - zduplikowane celowo, osobny modul
    biznesowy (magazyn) nie powinien zalezec od modulu klientow/faktur."""
    firmy = db.execute(select(Firma)).scalars().all()
    if len(firmy) != 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Brak skonfigurowanej firmy (lub jest ich wiecej niz jedna) - "
                "dodaj dokladnie jeden rekord Firma przed uzyciem modulu magazynowego."
            ),
        )
    return firmy[0]


# --- Produkty ---


def utworz_produkt(db: Session, dane: ProduktCreate) -> Produkt:
    firma = _pobierz_jedyna_firme(db)
    produkt = Produkt(firma_id=firma.id, **dane.model_dump())
    db.add(produkt)
    db.commit()
    db.refresh(produkt)
    return produkt


def pobierz_produkt(db: Session, produkt_id: int) -> Produkt:
    produkt = db.get(Produkt, produkt_id)
    if produkt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono produktu o podanym id.",
        )
    return produkt


def ustaw_koszt_zakupu(
    db: Session, produkt_id: int, koszt_zakupu_grosze: int | None
) -> Produkt:
    """Faza 25 - jedyny sposob edycji istniejacego produktu dzis (Produkt
    poza tym jest create-only, patrz brak PUT/PATCH w app/api/produkty.py).
    Swiadomie waskie: tylko to jedno pole, zeby umozliwic uzupelnienie kosztu
    na juz istniejacych produktach bez budowania pelnego edytora."""
    produkt = pobierz_produkt(db, produkt_id)
    produkt.koszt_zakupu_grosze = koszt_zakupu_grosze
    db.commit()
    db.refresh(produkt)
    return produkt


def lista_produktow(
    db: Session, skip: int, limit: int, tylko_aktywne: bool
) -> list[Produkt]:
    zapytanie = select(Produkt)
    if tylko_aktywne:
        zapytanie = zapytanie.where(Produkt.aktywny.is_(True))
    zapytanie = zapytanie.order_by(Produkt.nazwa).offset(skip).limit(limit)
    return list(db.execute(zapytanie).scalars().all())


def importuj_produkty(
    db: Session, wiersze: list[ProduktImportWiersz], zapisz: bool
) -> list[ProduktImportWynik]:
    """Import zbiorczy z pliku CSV (Faza 26) - mirror
    app/services/klienci.py:importuj_klientow (patrz tam po pelne uzasadnienie
    `zapisz=False` jako "suchej" walidacji uzywanej do podgladu w GUI). Produkt
    nie ma zadnego naturalnego unikalnego pola jak NIP klienta, wiec duplikat
    jest wykrywany po nazwie (bez rozroznienia wielkosci liter) - wystarczajace
    zeby uchronic przed przypadkowym zaimportowaniem tego samego katalogu
    dwa razy (Produkt jest create-only, wiec bledny duplikat nie da sie potem
    naprawic edycja - patrz komentarz przy utworz_produkt)."""
    nazwy_w_bazie = {
        nazwa.strip().lower() for nazwa in db.execute(select(Produkt.nazwa)).scalars().all()
    }
    nazwy_w_tym_imporcie: set[str] = set()

    wyniki: list[ProduktImportWynik] = []
    for wiersz in wiersze:
        surowe = wiersz.model_dump(exclude={"numer_wiersza"}, exclude_none=True)
        nazwa_znormalizowana = str(surowe.get("nazwa", "")).strip().lower()

        if nazwa_znormalizowana and (
            nazwa_znormalizowana in nazwy_w_bazie
            or nazwa_znormalizowana in nazwy_w_tym_imporcie
        ):
            wyniki.append(
                ProduktImportWynik(
                    numer_wiersza=wiersz.numer_wiersza,
                    sukces=False,
                    komunikat=(
                        f"Produkt „{surowe.get('nazwa')}” już istnieje w katalogu "
                        "(albo powtarza się w pliku)."
                    ),
                )
            )
            continue

        try:
            dane = ProduktCreate(**surowe)
        except ValidationError as e:
            wyniki.append(
                ProduktImportWynik(
                    numer_wiersza=wiersz.numer_wiersza,
                    sukces=False,
                    komunikat=_sformatuj_blad_walidacji(e),
                )
            )
            continue

        if nazwa_znormalizowana:
            nazwy_w_tym_imporcie.add(nazwa_znormalizowana)

        if not zapisz:
            wyniki.append(ProduktImportWynik(numer_wiersza=wiersz.numer_wiersza, sukces=True))
            continue

        produkt = utworz_produkt(db, dane)
        wyniki.append(
            ProduktImportWynik(
                numer_wiersza=wiersz.numer_wiersza,
                sukces=True,
                produkt=produkt,
            )
        )
    return wyniki


# --- Magazyny ---


def utworz_magazyn(db: Session, dane: MagazynCreate) -> Magazyn:
    firma = _pobierz_jedyna_firme(db)
    magazyn = Magazyn(firma_id=firma.id, **dane.model_dump())
    db.add(magazyn)
    db.commit()
    db.refresh(magazyn)
    return magazyn


def pobierz_magazyn(db: Session, magazyn_id: int) -> Magazyn:
    magazyn = db.get(Magazyn, magazyn_id)
    if magazyn is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono magazynu o podanym id.",
        )
    return magazyn


def lista_magazynow(
    db: Session, skip: int, limit: int, tylko_aktywne: bool
) -> list[Magazyn]:
    zapytanie = select(Magazyn)
    if tylko_aktywne:
        zapytanie = zapytanie.where(Magazyn.aktywny.is_(True))
    zapytanie = zapytanie.order_by(Magazyn.nazwa).offset(skip).limit(limit)
    return list(db.execute(zapytanie).scalars().all())


# --- Stany magazynowe ---


def _pobierz_lub_utworz_stan(
    db: Session, produkt_id: int, magazyn_id: int
) -> StanMagazynowy:
    stan = db.execute(
        select(StanMagazynowy)
        .where(
            StanMagazynowy.produkt_id == produkt_id,
            StanMagazynowy.magazyn_id == magazyn_id,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if stan is None:
        stan = StanMagazynowy(
            produkt_id=produkt_id, magazyn_id=magazyn_id, ilosc=Decimal("0")
        )
        db.add(stan)
        db.flush()

    return stan


def _zmien_ilosc(
    db: Session, produkt_id: int, magazyn_id: int, delta: Decimal
) -> StanMagazynowy:
    stan = _pobierz_lub_utworz_stan(db, produkt_id, magazyn_id)
    stan.ilosc = stan.ilosc + delta
    db.flush()
    return stan


def _sprawdz_ujemny_stan(
    firma: Firma, stan: StanMagazynowy, produkt: Produkt, magazyn: Magazyn
) -> str | None:
    if stan.ilosc >= 0:
        return None

    komunikat = (
        f"Stan produktu '{produkt.nazwa}' w magazynie '{magazyn.nazwa}' spadl "
        f"ponizej zera (aktualnie {stan.ilosc} {produkt.jednostka_miary})."
    )
    if firma.tryb_blokady_ujemnego_stanu == TrybBlokadyStanu.BLOKUJ:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=komunikat)
    return komunikat


def _zbuduj_stan_out(stan: StanMagazynowy) -> StanMagazynowyOut:
    return StanMagazynowyOut(
        id=stan.id,
        produkt_id=stan.produkt_id,
        magazyn_id=stan.magazyn_id,
        produkt_nazwa=stan.produkt.nazwa,
        jednostka_miary=stan.produkt.jednostka_miary,
        magazyn_nazwa=stan.magazyn.nazwa,
        ilosc=stan.ilosc,
        stan_minimalny=stan.stan_minimalny,
        ponizej_minimum=(
            stan.stan_minimalny is not None and stan.ilosc < stan.stan_minimalny
        ),
    )


def lista_stanow_magazynowych(
    db: Session, magazyn_id: int | None
) -> list[StanMagazynowyOut]:
    zapytanie = (
        select(StanMagazynowy)
        .join(Produkt)
        .options(
            joinedload(StanMagazynowy.produkt), joinedload(StanMagazynowy.magazyn)
        )
        .order_by(Produkt.nazwa)
    )
    if magazyn_id is not None:
        zapytanie = zapytanie.where(StanMagazynowy.magazyn_id == magazyn_id)
    stany = db.execute(zapytanie).scalars().all()
    return [_zbuduj_stan_out(stan) for stan in stany]


# --- Dokumenty magazynowe ---


def _waliduj_magazyny_dokumentu(
    typ: TypDokumentuMagazynowego,
    magazyn_zrodlowy_id: int | None,
    magazyn_docelowy_id: int | None,
) -> None:
    wymaga_zrodlowy, wymaga_docelowy = WYMAGANE_MAGAZYNY[typ]

    if wymaga_zrodlowy and magazyn_zrodlowy_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Dokument typu '{typ.value}' wymaga wskazania magazynu zrodlowego.",
        )
    if not wymaga_zrodlowy and magazyn_zrodlowy_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Dokument typu '{typ.value}' nie moze miec wskazanego "
                "magazynu zrodlowego."
            ),
        )
    if wymaga_docelowy and magazyn_docelowy_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Dokument typu '{typ.value}' wymaga wskazania magazynu docelowego.",
        )
    if not wymaga_docelowy and magazyn_docelowy_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Dokument typu '{typ.value}' nie moze miec wskazanego "
                "magazynu docelowego."
            ),
        )
    if (
        typ == TypDokumentuMagazynowego.MM
        and magazyn_zrodlowy_id == magazyn_docelowy_id
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Magazyn zrodlowy i docelowy musza byc rozne dla przesuniecia MM.",
        )


def utworz_dokument_magazynowy(
    db: Session,
    dane: DokumentMagazynowyCreate,
    *,
    commit: bool = True,
    status_poczatkowy: StatusDokumentuMagazynowego = StatusDokumentuMagazynowego.ROBOCZY,
) -> tuple[DokumentMagazynowy, list[str]]:
    """Tworzy dokument magazynowy z pozycjami i aplikuje zmiany StanMagazynowy.
    Domyslnie cala operacja to jedna transakcja (jeden db.commit() na koncu) - kazdy
    HTTPException podniesiony w trakcie (nieprawidlowy produkt, usluga w
    dokumencie, tryb "blokuj" ponizej zera) powoduje, ze sesja zamyka sie bez
    commitu i wszystkie czastkowe zmiany znikaja (patrz app/database.py get_db).

    `commit=False` - do uzycia gdy wywolujacy sam tworzy WIECEJ NIZ JEDEN dokument
    magazynowy w ramach jednej wiekszej operacji (patrz
    inwentaryzacja_service.zamknij_inwentaryzacje) i musi je zcommitowac razem z
    reszta zmian JEDNYM db.commit() - w przeciwnym razie proces przerwany miedzy
    dwoma niezaleznymi commitami (np. RW juz zapisane, PW jeszcze nie) prowadzi
    do podwojnego naliczenia korekty przy ponownej probie (kazdy dokument ma
    wlasny, juz zatwierdzony wplyw na stan, wiec retry tworzy je od nowa).

    `status_poczatkowy` (Faza 27) - domyslnie ROBOCZY (edytowalny) dla zwyklego,
    recznego tworzenia dokumentu. inwentaryzacja_service.zamknij_inwentaryzacje
    przekazuje ZATWIERDZONY - korekty PW/RW generowane automatycznie przy
    zamknieciu spisu sa nierozerwalnie zwiazane z JUZ zakonczonym, zablokowanym
    spisem, wiec nie powinny zostac samodzielnie "do poprawki" niezaleznie od
    niego (edycja niezgodna z migawka spisu byłaby myląca).
    """
    _waliduj_magazyny_dokumentu(
        dane.typ, dane.magazyn_zrodlowy_id, dane.magazyn_docelowy_id
    )

    magazyn_zrodlowy = (
        pobierz_magazyn(db, dane.magazyn_zrodlowy_id)
        if dane.magazyn_zrodlowy_id is not None
        else None
    )
    magazyn_docelowy = (
        pobierz_magazyn(db, dane.magazyn_docelowy_id)
        if dane.magazyn_docelowy_id is not None
        else None
    )

    produkty_wg_id: dict[int, Produkt] = {}
    for pozycja_in in dane.pozycje:
        if pozycja_in.produkt_id in produkty_wg_id:
            continue
        produkt = db.get(Produkt, pozycja_in.produkt_id)
        if produkt is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Nie znaleziono produktu o id {pozycja_in.produkt_id}.",
            )
        if not produkt.jest_magazynowy:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Produkt '{produkt.nazwa}' jest usluga (jest_magazynowy=False) "
                    "i nie moze wystepowac w dokumencie magazynowym."
                ),
            )
        produkty_wg_id[pozycja_in.produkt_id] = produkt

    if dane.kontrahent_id is not None and db.get(Klient, dane.kontrahent_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Nie znaleziono kontrahenta o id {dane.kontrahent_id}.",
        )
    if dane.budowa_id is not None and db.get(Budowa, dane.budowa_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Nie znaleziono budowy o id {dane.budowa_id}.",
        )

    firma = _pobierz_jedyna_firme(db)
    numer = nastepny_numer_dokumentu_magazynowego(
        db, dane.typ, dane.data_dokumentu.year, dane.data_dokumentu.month
    )

    dokument = DokumentMagazynowy(
        typ=dane.typ,
        status=status_poczatkowy,
        numer=numer,
        data_dokumentu=dane.data_dokumentu,
        magazyn_zrodlowy_id=dane.magazyn_zrodlowy_id,
        magazyn_docelowy_id=dane.magazyn_docelowy_id,
        faktura_powiazana_id=dane.faktura_powiazana_id,
        numer_faktury_tekst=dane.numer_faktury_tekst,
        kontrahent_id=dane.kontrahent_id,
        budowa_id=dane.budowa_id,
        uwagi=dane.uwagi,
        zamowienie_zrodlowe_id=dane.zamowienie_zrodlowe_id,
    )
    db.add(dokument)
    db.flush()
    historia_zmian_service.zapisz_wpis(
        db,
        TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY,
        dokument.id,
        RodzajZdarzeniaHistorii.UTWORZENIE,
        f"Utworzono dokument magazynowy {numer} (typ {dane.typ.value.upper()}).",
    )

    ostrzezenia: list[str] = []
    for pozycja_in in dane.pozycje:
        produkt = produkty_wg_id[pozycja_in.produkt_id]
        db.add(
            PozycjaDokumentuMagazynowego(
                dokument_id=dokument.id,
                produkt_id=produkt.id,
                ilosc=pozycja_in.ilosc,
                notatka=pozycja_in.notatka,
                cena_zakupu_netto_grosze=pozycja_in.cena_zakupu_netto_grosze,
            )
        )

        if dane.typ in TYPY_ZMNIEJSZAJACE_ZRODLOWY:
            stan = _zmien_ilosc(
                db, produkt.id, dane.magazyn_zrodlowy_id, -pozycja_in.ilosc
            )
            ostrzezenie = _sprawdz_ujemny_stan(firma, stan, produkt, magazyn_zrodlowy)
            if ostrzezenie:
                ostrzezenia.append(ostrzezenie)

        if dane.typ in TYPY_ZWIEKSZAJACE_DOCELOWY:
            _zmien_ilosc(db, produkt.id, dane.magazyn_docelowy_id, pozycja_in.ilosc)

    if commit:
        db.commit()
    else:
        db.flush()
    db.refresh(dokument)
    return dokument, ostrzezenia


def pobierz_dokument_magazynowy(db: Session, dokument_id: int) -> DokumentMagazynowy:
    zapytanie = (
        select(DokumentMagazynowy)
        .options(selectinload(DokumentMagazynowy.pozycje))
        .where(DokumentMagazynowy.id == dokument_id)
    )
    dokument = db.execute(zapytanie).scalar_one_or_none()
    if dokument is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono dokumentu magazynowego o podanym id.",
        )
    return dokument


def _wymagaj_roboczego(dokument: DokumentMagazynowy) -> None:
    if dokument.status != StatusDokumentuMagazynowego.ROBOCZY:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Nie mozna edytowac dokumentu w statusie '{dokument.status.value}' - "
                "edycja jest mozliwa tylko dla dokumentow w statusie 'roboczy'."
            ),
        )


def aktualizuj_dokument_magazynowy(
    db: Session, dokument_id: int, dane: DokumentMagazynowyUpdate
) -> tuple[DokumentMagazynowy, list[str]]:
    """Edycja dokumentu magazynowego (Faza 27) - TYLKO w statusie 'roboczy'
    (patrz _wymagaj_roboczego), mirror app/services/faktury.py:aktualizuj_fakture.

    Typ dokumentu i magazyn(y) sa niezmienne (patrz DokumentMagazynowyUpdate) -
    edycja pozycji cofa efekt STARYCH pozycji na stan magazynowy (dokladnie
    odwrotna operacja niz przy tworzeniu) i nalicza go od nowa dla NOWYCH
    pozycji, dokladnie ta sama logika (w tym tryb ostrzegaj/blokuj) co
    utworz_dokument_magazynowy - appka NIGDY nie odracza wplywu na stan do
    momentu zatwierdzenia (patrz status_dokumentu_magazynowego w modelu), wiec
    kazda zmiana ilosci musi natychmiast skorygowac to, co juz zostalo
    naliczone."""
    dokument = pobierz_dokument_magazynowy(db, dokument_id)
    _wymagaj_roboczego(dokument)

    if dane.data_dokumentu is not None:
        dokument.data_dokumentu = dane.data_dokumentu
    if dane.kontrahent_id is not None:
        if db.get(Klient, dane.kontrahent_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Nie znaleziono kontrahenta o id {dane.kontrahent_id}.",
            )
        dokument.kontrahent_id = dane.kontrahent_id
    if dane.budowa_id is not None:
        if db.get(Budowa, dane.budowa_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Nie znaleziono budowy o id {dane.budowa_id}.",
            )
        dokument.budowa_id = dane.budowa_id
    if dane.uwagi is not None:
        dokument.uwagi = dane.uwagi

    ostrzezenia: list[str] = []
    opis_edycji = f"Zaktualizowano dane dokumentu {dokument.numer}."
    if dane.pozycje is not None:
        firma = _pobierz_jedyna_firme(db)

        produkty_wg_id: dict[int, Produkt] = {}
        for pozycja_in in dane.pozycje:
            if pozycja_in.produkt_id in produkty_wg_id:
                continue
            produkt = db.get(Produkt, pozycja_in.produkt_id)
            if produkt is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Nie znaleziono produktu o id {pozycja_in.produkt_id}.",
                )
            if not produkt.jest_magazynowy:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Produkt '{produkt.nazwa}' jest usluga (jest_magazynowy=False) "
                        "i nie moze wystepowac w dokumencie magazynowym."
                    ),
                )
            produkty_wg_id[pozycja_in.produkt_id] = produkt

        # Migawka "stara -> nowa ilosc" per produkt na potrzeby wpisu historii
        # (Faza 30) - musi byc zebrana PRZED wyczyszczeniem dokument.pozycje
        # nizej, bo po .clear() stare pozycje juz nie sa dostepne.
        stary_wg_produktu: dict[int, Decimal] = {}
        nazwa_wg_produktu: dict[int, str] = {}
        jednostka_wg_produktu: dict[int, str] = {}
        for stara in dokument.pozycje:
            stary_wg_produktu[stara.produkt_id] = (
                stary_wg_produktu.get(stara.produkt_id, Decimal("0")) + stara.ilosc
            )
            nazwa_wg_produktu[stara.produkt_id] = stara.produkt.nazwa
            jednostka_wg_produktu[stara.produkt_id] = stara.produkt.jednostka_miary
        nowy_wg_produktu: dict[int, Decimal] = {}
        for pozycja_in in dane.pozycje:
            nowy_wg_produktu[pozycja_in.produkt_id] = (
                nowy_wg_produktu.get(pozycja_in.produkt_id, Decimal("0")) + pozycja_in.ilosc
            )
        for produkt_id, produkt in produkty_wg_id.items():
            nazwa_wg_produktu[produkt_id] = produkt.nazwa
            jednostka_wg_produktu[produkt_id] = produkt.jednostka_miary

        fragmenty_zmian: list[str] = []
        for produkt_id in sorted(set(stary_wg_produktu) | set(nowy_wg_produktu)):
            stara_ilosc = stary_wg_produktu.get(produkt_id, Decimal("0"))
            nowa_ilosc = nowy_wg_produktu.get(produkt_id, Decimal("0"))
            if stara_ilosc == nowa_ilosc:
                continue
            fragmenty_zmian.append(
                f"{nazwa_wg_produktu[produkt_id]}: {stara_ilosc} → {nowa_ilosc} "
                f"{jednostka_wg_produktu[produkt_id]}"
            )
        if fragmenty_zmian:
            opis_edycji = (
                f"Zaktualizowano pozycje dokumentu {dokument.numer}: "
                + "; ".join(fragmenty_zmian)
                + "."
            )

        # Cofniecie efektu starych pozycji - dokladnie odwrotny kierunek delty
        # niz przy tworzeniu (patrz utworz_dokument_magazynowy). Robione PRZED
        # naliczeniem nowych pozycji, zeby np. zmiana ilosci tego samego
        # produktu na tym samym dokumencie dala poprawny wynik koncowy, a nie
        # przejsciowy blad o zejsciu ponizej zera w trybie "blokuj".
        for stara in dokument.pozycje:
            if dokument.typ in TYPY_ZMNIEJSZAJACE_ZRODLOWY:
                _zmien_ilosc(db, stara.produkt_id, dokument.magazyn_zrodlowy_id, stara.ilosc)
            if dokument.typ in TYPY_ZWIEKSZAJACE_DOCELOWY:
                _zmien_ilosc(db, stara.produkt_id, dokument.magazyn_docelowy_id, -stara.ilosc)

        dokument.pozycje.clear()
        db.flush()

        magazyn_zrodlowy = (
            pobierz_magazyn(db, dokument.magazyn_zrodlowy_id)
            if dokument.magazyn_zrodlowy_id is not None
            else None
        )

        for pozycja_in in dane.pozycje:
            produkt = produkty_wg_id[pozycja_in.produkt_id]
            db.add(
                PozycjaDokumentuMagazynowego(
                    dokument_id=dokument.id,
                    produkt_id=produkt.id,
                    ilosc=pozycja_in.ilosc,
                    notatka=pozycja_in.notatka,
                    cena_zakupu_netto_grosze=pozycja_in.cena_zakupu_netto_grosze,
                )
            )

            if dokument.typ in TYPY_ZMNIEJSZAJACE_ZRODLOWY:
                stan = _zmien_ilosc(
                    db, produkt.id, dokument.magazyn_zrodlowy_id, -pozycja_in.ilosc
                )
                ostrzezenie = _sprawdz_ujemny_stan(firma, stan, produkt, magazyn_zrodlowy)
                if ostrzezenie:
                    ostrzezenia.append(ostrzezenie)

            if dokument.typ in TYPY_ZWIEKSZAJACE_DOCELOWY:
                _zmien_ilosc(db, produkt.id, dokument.magazyn_docelowy_id, pozycja_in.ilosc)

    historia_zmian_service.zapisz_wpis(
        db,
        TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY,
        dokument.id,
        RodzajZdarzeniaHistorii.EDYCJA,
        opis_edycji,
    )
    db.commit()
    db.refresh(dokument)
    return dokument, ostrzezenia


def zatwierdz_dokument_magazynowy(db: Session, dokument_id: int) -> DokumentMagazynowy:
    """Jedyne mozliwe przejscie statusu (ROBOCZY -> ZATWIERDZONY, patrz
    StatusDokumentuMagazynowego) - nieodwracalne, appka nie oferuje powrotu do
    'roboczy'. Nie dotyka stanu magazynowego (juz naliczony przy utworzeniu/
    kazdej edycji) - to WYLACZNIE blokada dalszej edycji."""
    dokument = pobierz_dokument_magazynowy(db, dokument_id)
    _wymagaj_roboczego(dokument)
    dokument.status = StatusDokumentuMagazynowego.ZATWIERDZONY
    historia_zmian_service.zapisz_wpis(
        db,
        TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY,
        dokument.id,
        RodzajZdarzeniaHistorii.ZATWIERDZENIE,
        f"Zatwierdzono dokument {dokument.numer} - dokument zablokowany do dalszej edycji.",
    )
    db.commit()
    db.refresh(dokument)
    return dokument


def lista_dokumentow_magazynowych(
    db: Session,
    skip: int,
    limit: int,
    typ: TypDokumentuMagazynowego | None,
    magazyn_id: int | None,
    data_od: date | None,
    data_do: date | None,
    faktura_powiazana_id: int | None = None,
    zamowienie_zrodlowe_id: int | None = None,
) -> list[DokumentMagazynowy]:
    zapytanie = select(DokumentMagazynowy).options(
        selectinload(DokumentMagazynowy.pozycje)
    )
    if typ is not None:
        zapytanie = zapytanie.where(DokumentMagazynowy.typ == typ)
    if magazyn_id is not None:
        zapytanie = zapytanie.where(
            or_(
                DokumentMagazynowy.magazyn_zrodlowy_id == magazyn_id,
                DokumentMagazynowy.magazyn_docelowy_id == magazyn_id,
            )
        )
    if data_od is not None:
        zapytanie = zapytanie.where(DokumentMagazynowy.data_dokumentu >= data_od)
    if data_do is not None:
        zapytanie = zapytanie.where(DokumentMagazynowy.data_dokumentu <= data_do)
    if faktura_powiazana_id is not None:
        zapytanie = zapytanie.where(
            DokumentMagazynowy.faktura_powiazana_id == faktura_powiazana_id
        )
    if zamowienie_zrodlowe_id is not None:
        zapytanie = zapytanie.where(
            DokumentMagazynowy.zamowienie_zrodlowe_id == zamowienie_zrodlowe_id
        )

    zapytanie = (
        zapytanie.order_by(DokumentMagazynowy.id.desc()).offset(skip).limit(limit)
    )
    return list(db.execute(zapytanie).scalars().unique().all())


# --- Historia ruchow produktu ---


def historia_ruchow_produktu(db: Session, produkt_id: int) -> list[RuchMagazynowyOut]:
    """Historia wszystkich ruchow magazynowych danego produktu. Jedna pozycja
    dokumentu MM daje DWA ruchy (ujemny w zrodlowym, dodatni w docelowym) -
    pozostale typy daja jeden ruch w swoim jedynym magazynie. Nie ma pojecia
    "kto" - appka jest jednostanowiskowa i auth nie jest jeszcze zaimplementowane
    (Faza 6), wiec ta kolumna z sekcji 3.7 planu jest tu celowo pominieta.
    """
    produkt = pobierz_produkt(db, produkt_id)  # 404, jesli produkt nie istnieje

    zapytanie = (
        select(PozycjaDokumentuMagazynowego)
        .join(DokumentMagazynowy)
        .options(
            joinedload(PozycjaDokumentuMagazynowego.dokument).joinedload(
                DokumentMagazynowy.magazyn_zrodlowy
            ),
            joinedload(PozycjaDokumentuMagazynowego.dokument).joinedload(
                DokumentMagazynowy.magazyn_docelowy
            ),
        )
        .where(PozycjaDokumentuMagazynowego.produkt_id == produkt_id)
        .order_by(DokumentMagazynowy.data_dokumentu.desc(), DokumentMagazynowy.id.desc())
    )
    pozycje = db.execute(zapytanie).scalars().unique().all()

    ruchy: list[RuchMagazynowyOut] = []
    for pozycja in pozycje:
        dokument = pozycja.dokument
        wspolne = {
            "dokument_id": dokument.id,
            "typ_dokumentu": dokument.typ,
            "numer_dokumentu": dokument.numer,
            "data_dokumentu": dokument.data_dokumentu,
            "produkt_id": produkt.id,
            "produkt_nazwa": produkt.nazwa,
            "notatka": pozycja.notatka,
            "utworzono": dokument.utworzono,
        }
        if dokument.typ in TYPY_ZMNIEJSZAJACE_ZRODLOWY:
            ruchy.append(
                RuchMagazynowyOut(
                    magazyn_id=dokument.magazyn_zrodlowy_id,
                    magazyn_nazwa=dokument.magazyn_zrodlowy.nazwa,
                    zmiana_ilosci=-pozycja.ilosc,
                    **wspolne,
                )
            )
        if dokument.typ in TYPY_ZWIEKSZAJACE_DOCELOWY:
            ruchy.append(
                RuchMagazynowyOut(
                    magazyn_id=dokument.magazyn_docelowy_id,
                    magazyn_nazwa=dokument.magazyn_docelowy.nazwa,
                    zmiana_ilosci=pozycja.ilosc,
                    **wspolne,
                )
            )

    return ruchy

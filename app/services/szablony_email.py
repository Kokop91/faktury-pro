"""Wspoldzielony renderer szablonow email (Faza 31) - wydzielony z
app/services/przypomnienia_service.py (Faza 23, pierwszy uzytkownik tego
wzorca), zeby wysylka dokumentow (Faza 31) mogla go reuzyc bez duplikowania."""


class SlownikBezpieczny(dict):
    """`str.format_map` z tym slownikiem nigdy nie rzuca KeyError na
    nieznanym placeholderze w recznie edytowanym szablonie (Ustawienia) -
    zamiast tego zostawia go w tekscie tak jak wpisany (`{cos}`), zeby
    uzytkownik od razu widzial literowke zamiast dostac 500 przy wysylce."""

    def __missing__(self, klucz: str) -> str:
        return "{" + klucz + "}"


def renderuj(
    temat_szablon: str | None,
    tresc_szablon: str | None,
    domyslny_temat: str,
    domyslna_tresc: str,
    kontekst: dict,
) -> tuple[str, str]:
    slownik = SlownikBezpieczny(kontekst)
    temat = (temat_szablon or domyslny_temat).format_map(slownik)
    tresc = (tresc_szablon or domyslna_tresc).format_map(slownik)
    return temat, tresc

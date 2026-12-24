# Plan dalszego rozwoju Faktury Pro

## Cel

Najpierw ograniczyć ryzyko błędów w dokumentach, rozliczeniach i eksporcie podatkowym. Dopiero potem rozwijać funkcje wygody. Plan opiera się na `ETAP_4_ROZWOJU.md`, `CHECKLIST_WYDANIA.md` oraz przeglądzie błędów KSeF/JPK/faktur. Nie obejmuje wdrożeń ani zmian reguł księgowych bez potwierdzenia.

## Zasady prowadzenia prac

- Jedna faza na raz; każda zmiana ma test regresji, review i pełny `pytest`.
- Kwoty pozostają liczone w groszach; migracje sprawdzamy na kopii bazy i na aktualizacji ze starszej wersji.
- Integracje z KSeF najpierw testujemy atrapami; połączenie z testowym KSeF wymaga osobnej zgody.
- Nie zmieniamy reguł VAT, dat JPK ani numeracji bez potwierdzenia księgowej/użytkownika.
- Wydanie blokuje błąd kwot, utrata danych, luka w numeracji, możliwość dublowania faktur lub nieudana migracja.

## Faza 1 — domknięcie odporności KSeF

**Priorytet: krytyczny.**

1. Dodać ścieżkę ręcznego sprawdzenia i rozstrzygnięcia starych rekordów „w toku” bez numeru sesji; nie pozwalać na ponowną wysyłkę, dopóki wynik KSeF nie jest znany.
2. W widoku faktury odświeżać status po timeoutie i pokazywać przycisk sprawdzenia statusu; analogicznie odświeżać listę po wysyłce zbiorczej.
3. Rozstrzygnąć duplikat 440 bez numeru oryginału: domyślnie blokować anulowanie do czasu sprawdzenia KSeF i jasno komunikować powód.
4. Oddzielić faktury testowe od produkcyjnych przy korektach i fakturach końcowych; weryfikować zgodność środowiska dokumentu pierwotnego.
5. Uzupełnić ręczne testy UI i testy integracyjne na testowym KSeF po uzyskaniu zgody.

**Gotowe, gdy:** testy równoległej i zbiorczej wysyłki, timeoutu, UPO, duplikatu 440, anulowania, statusu i zgodności środowisk przechodzą; UI nie sugeruje ponownej wysyłki przy nierozstrzygniętym statusie.

## Faza 2 — poprawność JPK i rozliczeń

**Priorytet: krytyczny; zależności: decyzje księgowe.**

1. JPK kwartalny: sumowanie wszystkich miesięcy kwartału, prawidłowe okresy deklaracji i numer KSeF.
2. Korekty: ustalony model wprowadzania danych po korekcie i liczenia różnicy, w tym korekta do zera, korekty w górę/w dół i różne stawki VAT.
3. Zaliczki i faktury końcowe: jednokrotne ujęcie w KSeF, JPK, należnościach i PDF.
4. Waluty: kurs, PLN w JPK/KSeF, należności wielowalutowe oraz progi MPP według potwierdzonej reguły.
5. Potwierdzić datę decydującą o miesiącu JPK oraz sposób prezentacji VAT dla faktur walutowych z księgową.

**Gotowe, gdy:** kontrolne kwoty zgadzają się w PDF, FA(3), JPK, należnościach i dashboardzie; eksport przechodzi XSD oraz niezależną kontrolę kwot.

## Faza 3 — płatności, dokumenty i spójność danych

**Priorytet: wysoki.**

- Proformy nie zwiększają przychodu ani należności.
- Status „opłacona” wymaga wpłaty albo dopisuje uzgodnioną płatność.
- Zaległość częściowo opłaconej faktury pokazuje pozostałe saldo.
- Zapisana precyzja ilości odpowiada wartości pozycji.
- Zmiana roku w roboczej fakturze nie tworzy luki ani dubla numeru.
- Pusta/niepoprawna waluta kończy się walidacją API z czytelnym komunikatem, nie błędem bazy.

## Faza 4 — backup i odzyskiwanie (Etap 4, Faza 22)

Zachować kolejność i szczegółowe wymagania z `ETAP_4_ROZWOJU.md`: kopia bazy i powiązanych plików do wskazanej lokalizacji, szyfrowanie, przypomnienie o przeterminowanym backupie oraz test pełnego przywrócenia po symulowanej awarii. To pierwsza większa funkcja rozwojowa po stabilizacji błędów finansowych.

## Faza 5 — rozwój funkcjonalny po stabilizacji

Kolejność z istniejącego Etapu 4, do potwierdzenia według potrzeb użytkownika:

1. Przypomnienia o płatnościach (Faza 23), z akceptacją wysyłki i historią.
2. Oferty i zamówienia przed fakturą (Faza 24), bez traktowania oferty jako dokumentu księgowego.
3. Raport rentowności i prognoza przepływów (Faza 25), z jawnym rozróżnieniem danych rzeczywistych i szacunków.
4. Import/eksport CSV (Faza 26), z mapowaniem, walidacją i podglądem przed zapisem.

## Faza 6 — wygodny i przyrostowy moduł aktualizacji

**Priorytet: wysoki, po naprawieniu i ustabilizowaniu obecnego wydania.**

1. Odświeżyć ekran aktualizacji: czytelna karta z numerem wersji, krótką listą zmian, rozmiarem pobierania, postępem i jasnym komunikatem o następnym kroku.
2. Przygotowywać aktualizacje przyrostowe, które pobierają i podmieniają wyłącznie zmienione składniki, zamiast za każdym razem pobierać pełny instalator.
3. Dodać manifest wersji i sum kontrolnych (np. SHA-256), żeby przed zastosowaniem sprawdzać kompletność i integralność pakietu.
4. Stosować zmianę atomowo: zachować kopię poprzednich plików, zweryfikować nową wersję i w razie błędu automatycznie wrócić do działającej wersji.
5. Zachować pełny instalator jako bezpieczny wariant awaryjny, gdy dla danej wersji nie ma pakietu przyrostowego albo aktualizacja nie może zostać zastosowana.
6. Pokazywać aktualny etap i czytelne błędy: pobieranie, weryfikacja, instalacja, restart, brak miejsca, przerwane połączenie oraz możliwość ponowienia.

**Gotowe, gdy:** ekran aktualizacji jest spójny z resztą aplikacji, pakiet zawiera tylko zmienione składniki, aktualizacja przechodzi z poprzedniej wspieranej wersji, a uszkodzony lub niekompletny pakiet nie psuje działającej instalacji. Pełny instalator pozwala odtworzyć aplikację w razie niepowodzenia.

**Warunek techniczny:** przed wdrożeniem sprawdzić, czy układ PyInstallera `onedir` można bezpiecznie aktualizować plikami przyrostowymi. Jeśli nie, rozważyć delta-pakiet różnicowy lub mały updater nakładający zmiany, z niezmienionym pełnym instalatorem jako fallbackiem.

## Decyzje do zebrania przed odpowiednimi fazami

| Temat | Potrzebna decyzja |
|---|---|
| Korekty | Czy użytkownik podaje stan po korekcie, a program wylicza różnicę? Jak pokazać nadpłatę? |
| „Opłacona” bez wpłaty | Automatycznie dodać wpłatę z datą czy zablokować zmianę statusu? |
| Numeracja | Czy zmiana roku dla roboczej faktury ma być blokowana, czy numer nadawany dopiero przy wystawieniu? |
| JPK i waluty | Data sprzedaży czy wystawienia; sposób liczenia i prezentacji VAT w PLN. Potwierdza księgowa. |
| KSeF | Zgoda na testowe środowisko oraz sposób ręcznego rozstrzygania starych rekordów i duplikatów. |

## Kryteria zamknięcia każdej fazy

1. Każdy zgłoszony błąd ma test regresji.
2. Pełny `pytest` przechodzi bez pomijania istniejących testów.
3. Tester niezależnie przegląda zakres i testy.
4. Migracje przechodzą upgrade/downgrade i zachowują dane na kopii testowej.
5. Ręczne przepływy UI są zapisane; nieprzetestowane integracje są jawnie wymienione.
6. Publikacja następuje dopiero po spełnieniu checklisty wydania.

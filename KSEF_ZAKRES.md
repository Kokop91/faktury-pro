# Zakres KSeF (stan 2026-12-26)

## Działa
- Zapis dokładnego XML wysyłki (`faktury.ksef_xml`, migracja `b8d2f4a61c95`).
- Numer KSeF i KOD I (QR) na PDF faktur przyjętych; dla wcześniej przyjętych
  „Sprawdź status KSeF” pobiera XML z KSeF (token z prawem odczytu faktur).
- Faktury kosztowe: kopiowanie numeru KSeF i tytułu przelewu.
  Przy MPP numer KSeF i kwoty trzeba wpisać w formularzu split payment banku.

## Poza wydaniem - czeka na właściciela
| Punkt | Co nie działa | Czego potrzeba |
|---|---|---|
| Logowanie certyfikatem (A1) | tylko token | certyfikat KSeF Authentication |
| Sprzedaż „zw” (A3) | wysyłka zablokowana z komunikatem | podstawa zwolnienia potwierdzona z księgową |
| Offline24 (A4) | brak trybu; QR tylko dla przyjętych | certyfikat KSeF Offline z kluczem |

Nie ma też: identyfikatora zbiorczego (IZ) przy płatnościach.
Nic nie sprawdzono na prawdziwym ani testowym KSeF (tylko atrapy).

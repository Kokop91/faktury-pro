from pydantic import BaseModel, Field


class WyslijDokumentEmailIn(BaseModel):
    """`adres_do` opcjonalny - gdy pominiety/None, serwis uzywa domyslnego
    adresu kontrahenta (klient/dostawca/kontrahent, zaleznie od typu
    dokumentu); podany jawnie nadpisuje go WYLACZNIE na czas tej wysylki
    (nigdy nie zapisuje sie do kartoteki kontrahenta)."""

    adres_do: str | None = Field(default=None, max_length=255)


class WyslijEmailOut(BaseModel):
    powodzenie: bool
    komunikat: str

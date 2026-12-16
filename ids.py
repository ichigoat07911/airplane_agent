import secrets

PNR_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

def make_pnr() -> str:
    return "".join(secrets.choice(PNR_ALPHABET) for _ in range(6))
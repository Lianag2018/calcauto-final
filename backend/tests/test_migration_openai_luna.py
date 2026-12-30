"""30 déc. 2026 : gpt-4o quitte l'API OpenAI le 14 janvier 2027 ; remplaçant officiel gpt-6-luna,
effort de raisonnement `none`. Lecture du code seulement, aucun appel réel."""
import pathlib
import re

SOURCE = (pathlib.Path(__file__).resolve().parents[1] / "routers" / "invoice.py").read_text(encoding="utf8")


def test_la_lecture_des_factures_n_appelle_plus_un_modele_retire():
    assert not re.search(r"""["']gpt-(4o|4\.1)(-mini)?["']""", SOURCE)
    assert SOURCE.count('model="gpt-6-luna"') == 1


def test_l_appel_suit_le_format_de_gpt6():
    appel = SOURCE[SOURCE.index('model="gpt-6-luna"'):][:400]
    assert 'extra_body={"reasoning_effort": "none", "max_completion_tokens": 2000}' in appel
    assert "max_tokens=" not in appel
    assert "temperature=0.0" in appel

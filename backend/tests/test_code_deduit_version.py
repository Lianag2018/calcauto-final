"""Fiche sans code de modèle : code déduit de la version s'il est le seul possible (18 déc. 2026).

Le Gladiator Sport 4x4 #46058 n'avait pas de code : CalcAuto hésitait entre
« Gladiator (JTJL98) » et « Gladiator (excluding all JTJL98 models) » et le
calcul prenait le taux alternatif de 6,99 %, que TAQ n'offre pas pour la Sport.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from services.model_code_suggest import infer_code
from services.program_matching import describe_vehicle, match_program

MASTER = {
    'JTJL98': {'brand': 'Jeep', 'model': 'Gladiator', 'trim': 'Sport', 'drive': '4x4'},
    'JTJH98': {'brand': 'Jeep', 'model': 'Gladiator', 'trim': 'Mojave', 'drive': '4x4'},
    'JTJS98': {'brand': 'Jeep', 'model': 'Gladiator', 'trim': 'Rubicon', 'drive': '4x4'},
    'DT6H98': {'brand': 'Ram', 'model': '1500', 'trim': 'Big Horn', 'cab': 'Crew Cab', 'drive': '4x4'},
    'DT6H91': {'brand': 'Ram', 'model': '1500', 'trim': 'Big Horn', 'cab': 'Crew Cab', 'drive': '4x4'},
}
PROGRAMS = [
    {'id': 'a', 'brand': 'Jeep', 'model': 'Gladiator', 'trim': '(JTJL98)', 'year': 2026},
    {'id': 'b', 'brand': 'Jeep', 'model': 'Gladiator', 'trim': '(excluding all JTJL98 models)', 'year': 2026},
]


def test_version_avec_traction_donne_le_seul_code():
    assert infer_code(MASTER, 'Jeep', 'Gladiator', 'Sport 4x4') == 'JTJL98'
    assert infer_code(MASTER, 'Jeep', 'Gladiator', 'Mojave') == 'JTJH98'


def test_plusieurs_codes_possibles_rien_n_est_devine():
    assert infer_code(MASTER, 'Ram', '1500', 'Big Horn', 'Crew Cab') == ''
    assert infer_code(MASTER, 'Jeep', 'Gladiator', '') == ''
    assert infer_code(MASTER, 'Jeep', 'Gladiator', 'Willys Edition Spéciale') == ''


def test_sans_code_le_programme_reste_douteux_puis_le_code_deduit_tranche():
    sans = match_program(describe_vehicle('Jeep', 'Gladiator', 'Sport 4x4', 2026), PROGRAMS)
    assert not sans['certain'] and 'code de produit' in sans['reason']
    code = infer_code(MASTER, 'Jeep', 'Gladiator', 'Sport 4x4')
    avec = match_program(describe_vehicle('Jeep', 'Gladiator', 'Sport 4x4', 2026, code=code), PROGRAMS)
    assert avec['certain'] and avec['program']['id'] == 'a'


def test_mojave_garde_la_ligne_sans_jtjl98():
    code = infer_code(MASTER, 'Jeep', 'Gladiator', 'Mojave')
    r = match_program(describe_vehicle('Jeep', 'Gladiator', 'Mojave', 2026, code=code), PROGRAMS)
    assert r['certain'] and r['program']['id'] == 'b'

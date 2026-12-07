"""Ram 4500/5500 et 3500 châssis : rattachés à la ligne « Chassis Cab » (7 déc. 2026)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from services.program_matching import describe_vehicle, _line_models, _model_matches, match_program

CHASSIS = {'brand': 'Ram', 'model': 'Chassis Cab', 'trim': None, 'year': 2026}
PICKUP = {'brand': 'Ram', 'model': '2500/3500', 'trim': 'Gas Models (excl Chassis Cab Models)', 'year': 2026}


def _matches(vehicle, program):
    models, _ = _line_models(program)
    return _model_matches(vehicle, models)


def test_5500_site_matches_chassis_cab():
    v = describe_vehicle(brand='Ram', model='5500', trim='Tradesman', year=2026, body_style='Pickup')
    assert _matches(v, CHASSIS)


def test_dealerconnect_code_matches_chassis_cab():
    v = describe_vehicle(brand='Ram', model='3500', year=2027, code='DD3L62')
    assert _matches(v, CHASSIS)


def test_4500_matches_chassis_cab():
    assert _matches(describe_vehicle(brand='Ram', model='4500', year=2027), CHASSIS)


def test_3500_pickup_is_not_chassis_cab():
    v = describe_vehicle(brand='Ram', model='3500', trim='Tradesman', year=2027, code='D28L92')
    assert not _matches(v, CHASSIS)
    assert _matches(v, PICKUP)


def test_other_brand_never_chassis_cab():
    assert not _matches(describe_vehicle(brand='Jeep', model='5500'), CHASSIS)


def test_reference_codes_2026_all_chassis_cab():
    """Les 30 codes 2026 vus dans EZ Order le 7 déc. 2026 (DD3/DD8, DP4/DP9, DP5/DP0)."""
    import json
    path = os.path.join(os.path.dirname(__file__), '..', 'data', 'model_codes_by_year.json')
    codes = json.load(open(path, encoding='utf-8'))['2026']
    ez_order = [f'{p}{s}' for p in ('DD3L', 'DD8L') for s in ('63', '64', '93')] + \
               [f'{p}{s}' for p in ('DP4L', 'DP9L', 'DP5L', 'DP0L') for s in ('63', '64', '65', '66', '93', '94')]
    assert len(ez_order) == 30
    for code in ez_order:
        info = codes[code]
        v = describe_vehicle(brand=info['brand'], model=info['model'], year=2026,
                             body_style=info['cab'], code=code)
        assert _matches(v, CHASSIS), code
        result = match_program(v, [dict(CHASSIS, id='cc'), dict(PICKUP, id='pk')])
        chosen = result['program'] or {}
        candidates = [c.get('id') for c in result['candidates']]
        assert chosen.get('id') == 'cc' or candidates == ['cc'], (code, chosen.get('id'), candidates)


def test_ez_order_2027_ram_codes_dated():
    """Les 31 codes Ram 2027 vus dans EZ Order le 7 déc. 2026 ont une fiche 2027."""
    import json
    path = os.path.join(os.path.dirname(__file__), '..', 'data', 'model_codes_by_year.json')
    codes = json.load(open(path, encoding='utf-8'))['2027']
    ez_order = ['VF1L11', 'VF1L12', 'VF1L13', 'VF2L12', 'VF2L13', 'VF2L16', 'VF3L12', 'VF3L13',
                'VF3L16', 'VF3L17', 'VF3L19', 'VF3L32', 'VF3L34', 'VF3L35', 'VF2L26', 'VF3L27',
                'DT6L41', 'DT6S48', 'DT6S98', 'DT6R98', 'DT6L98', 'DT6L91', 'DT6H98', 'DT6H91',
                'DT6T98', 'DT6T91', 'DT6X98', 'DT6P98', 'DT6P91', 'DT6M98', 'DT6M91']
    missing = [c for c in ez_order if c not in codes]
    assert not missing, missing
    promaster = {'brand': 'Ram', 'model': 'ProMaster', 'trim': None, 'year': 2027}
    for code in ez_order[:16]:
        info = codes[code]
        v = describe_vehicle(brand='Ram', model=info['model'], trim=info['trim'], year=2027, code=code)
        assert _matches(v, promaster), code
        assert not _matches(v, CHASSIS), code


def test_ez_order_2027_other_brands_dated():
    """Chrysler, Dodge, Fiat et Jeep 2027 vus dans EZ Order le 7 déc. 2026 : chaque code a sa fiche 2027,
    à la bonne marque et au bon modèle (le Wrangler 2027 manquait)."""
    import json
    path = os.path.join(os.path.dirname(__file__), '..', 'data', 'model_codes_by_year.json')
    codes = json.load(open(path, encoding='utf-8'))['2027']
    ez_order = {
        ('Jeep', 'Cherokee'): ['KMJM74', 'KMJP74', 'KMJS74'],
        ('Jeep', 'Compass'): ['MPJL74', 'MPJM74', 'MPJH74', 'MPJP74'],
        ('Jeep', 'Gladiator'): ['JTJL98', 'JTJP98', 'JTJH98', 'JTJS98'],
        ('Jeep', 'Wrangler'): ['JLJL72', 'JLJL74', 'JLJP74', 'JLJS72', 'JLJS74', 'JLJX74'],
        ('Dodge', 'Charger'): ['LBEP29', 'LBEP49'],
        ('Dodge', 'Durango'): ['WDEH75', 'WDES75', 'WDEX75', 'WDEM75'],
        ('Fiat', '500e'): ['FGEP24'],
    }
    for (brand, model), wanted in ez_order.items():
        for code in wanted:
            assert code in codes, code
            assert (codes[code]['brand'], codes[code]['model']) == (brand, model), code
    others = ['WLJH74', 'WLJH75', 'WSJM75', 'WSJH75', 'WSJP75', 'WSJR75', 'WSJM76', 'WSJH76', 'WSJP76',
              'WSJR76', 'RUCL53', 'RUCH53', 'RUFH53', 'RUFT53', 'RUFS53']
    assert not [c for c in others if c not in codes]


def test_ez_order_2026_all_brands():
    """Toutes les marques 2026 vues dans EZ Order le 7 déc. 2026 : chaque code a sa fiche 2026
    (les Cutaway et Window Van ProMaster manquaient ; Durango SRT Hellcat, Charger R/T 2 portes
    et Pacifica hybride étaient mal décrits)."""
    import json
    path = os.path.join(os.path.dirname(__file__), '..', 'data', 'model_codes_by_year.json')
    codes = json.load(open(path, encoding='utf-8'))['2026']
    ram = 'DJ7L91 DJ7L92 DJ7H91 DJ7H92 DJ7X91 DJ7P91 DJ7P92 DJ7M91 DJ7M92 DJ7P81 DJ7M81 DJ7L62 DJ7H62 DD3L63 DD3L64 DD3L93 DD8L63 DD8L64 DD8L93 D28L91 D28L92 D28H91 D28H92 D28P91 D28P92 D28M91 D28M92 D28P81 D28M81 D28L62 D28H62 DP4L93 DP4L94 DP9L93 DP9L94 DP4L63 DP4L64 DP4L65 DP4L66 DP9L63 DP9L64 DP9L65 DP9L66 DP5L93 DP5L94 DP0L93 DP0L94 DP5L63 DP5L64 DP5L65 DP5L66 DP0L63 DP0L64 DP0L65 DP0L66 VF1L11 VF1L12 VF1L13 VF2L12 VF2L13 VF2L16 VF3L12 VF3L13 VF3L16 VF3L17 VF3L19 VF3L32 VF3L34 VF3L35 VFLL16 VFLL17 VF2L26 VF3L27 DT6L41 DT6H41 DT6S98 DT6R98 DT6L98 DT6L91 DT6H98 DT6H91 DT6T98 DT6T91 DT6X98 DT6P98 DT6P91 DT6M98 DT6M91 '.split()
    assert len(ram) == 88
    others = {
        ('Chrysler', 'Grand Caravan'): ['RUCL53'],
        ('Chrysler', 'Pacifica'): ['RUCH53', 'RUCT53', 'RUFH53', 'RUFT53', 'RUFS53', 'RUET53', 'RUES53'],
        ('Dodge', 'Charger'): ['LBEL29', 'LBEL49', 'LBEP29', 'LBEP49'],
        ('Dodge', 'Durango'): ['WDEH75', 'WDES75', 'WDEM75'],
        ('Fiat', '500e'): ['FGEP24'],
        ('Jeep', 'Wrangler'): ['JLJL72', 'JLJL74', 'JLJP74', 'JLJS72', 'JLJS74', 'JLJX74'],
    }
    jeep = ['KMJM74', 'KMJP74', 'MPJM74', 'MPJH74', 'MPJP74', 'JTJL98', 'JTJH98', 'JTJS98', 'WLJH74', 'WLJH75',
            'WSJM75', 'WSJH75', 'WSJR75', 'WSJM76', 'WSJH76', 'WSJR76', 'EJXM74']
    from product_code_lookup import lookup_product_code
    missing = [c for c in ram + jeep + sum(others.values(), []) if not lookup_product_code(c, year=2026)]
    assert not missing, missing
    for c in ram:
        assert lookup_product_code(c, year=2026)['brand'] == 'Ram', c
    for (brand, model), wanted in others.items():
        for c in wanted:
            info = lookup_product_code(c, year=2026)
            assert (info['brand'], model in info['model']) == (brand, True), (c, info['model'])
    assert codes['WDEM75']['trim'] == 'SRT Hellcat'
    assert codes['LBEL29']['trim'] == 'R/T' and codes['RUES53']['trim'] == 'Pinnacle PHEV'
    promaster = {'brand': 'Ram', 'model': 'ProMaster', 'trim': None, 'year': 2026}
    for c in ['VF3L32', 'VF3L34', 'VF3L35', 'VF2L26', 'VF3L27', 'VFLL16', 'VFLL17']:
        v = describe_vehicle(brand='Ram', model=codes[c]['model'], trim=codes[c]['trim'], year=2026, code=c)
        assert _matches(v, promaster) and not _matches(v, CHASSIS), c

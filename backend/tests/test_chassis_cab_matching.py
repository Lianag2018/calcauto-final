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

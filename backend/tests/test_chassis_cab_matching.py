"""Ram 4500/5500 et 3500 châssis : rattachés à la ligne « Chassis Cab » (7 déc. 2026)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from services.program_matching import describe_vehicle, _line_models, _model_matches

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

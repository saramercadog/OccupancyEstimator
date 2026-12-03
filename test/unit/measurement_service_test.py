from unittest.mock import MagicMock, patch

import pytest

from backend.services import measurement_service as service


@pytest.mark.parametrize('estimate, expected', [(7.6, 8), (-2.0, 0)])
def test_process_measurement_uses_one_connection(estimate, expected):
    measurement = dict(start_cycle_id=1, end_cycle_id=10, timestamp=1234567890.0,
                       total_probes=100, unique_mac_addresses=50, unique_mac_2plus=20,
                       unique_mac_3plus=10, probes_rssi_75=60, probes_rssi_80=80)
    conn = MagicMock()
    with patch.object(service, 'get_connection') as connect, \
         patch.object(service, 'get_measurement_window', return_value=None), \
         patch.object(service, 'get_active_room', return_value={'id': 2, 'max_capacity': 50}), \
         patch.object(service, 'insert_measurement', return_value=5) as insert, \
         patch.object(service, 'predict_occupancy', return_value=estimate) as predict, \
         patch.object(service, 'insert_prediction', return_value=9) as save:
        connect.return_value.__enter__.return_value = conn
        assert service.process_measurement(measurement) == 9
        insert.assert_called_once_with(conn, measurement, 2)
        predict.assert_called_once_with(measurement, 50)
        save.assert_called_once_with(conn, 5, expected, service.MODEL_VERSION)
        connect.return_value.__exit__.assert_called_once_with(None, None, None)

"""Tests for CanBusMonitor.

These replay recorded frames. They never open a CAN interface and write no
files. Run from the repository root:

    python3 -m pytest tests
"""
import os

import can

from context import CanBusMonitor

DATA = os.path.join(os.path.dirname(__file__), 'data', 'engine_start_2022_bms.txt')


def frame(ident: str, payload: str) -> can.Message:
    """Build a frame from text such as ('351', '15 01 F0 0A F0 0A EB 00')."""
    return can.Message(
        arbitration_id=int(ident, 16),
        data=bytes(int(b, 16) for b in payload.split()),
        is_extended_id=len(ident) > 3)


def recorded_frames():
    """BMS frames from a candump of an engine start (2022-06-16, REC Q).
    Lines look like: can0  351   [8]  19 01 EF 0A EF 0A E7 00"""
    with open(DATA) as f:
        for line in f:
            parts = line.split()
            if len(parts) >= 4 and parts[0] == 'can0':
                yield frame(parts[1], ' '.join(parts[3:]))


def test_no_value_before_the_first_frame():
    bms = CanBusMonitor()
    for param in bms.parameters:
        assert bms.getmeasurement(param) == ''
    assert set(bms.allmeasurements.values()) == {''}


def test_columns_keep_their_order():
    bms = CanBusMonitor()
    assert bms.parameters == [
        'rec-q-can.CVL.V',
        'rec-q-can.CCL.A',
        'rec-q-can.DVL.V',
        'rec-q-can.DCL.A',
        'rec-q-can.SOC.%',
        'rec-q-can.SOH.%',
        'rec-q-can.SOC_HR.%',
        'rec-q-can.Battery Voltage.V',
        'rec-q-can.Battery Current.A',
        'rec-q-can.Battery Temp.C',
        'rec-q-can.Min Cell Voltage.V',
        'rec-q-can.Max Cell Voltage.V',
        'rec-q-can.Min Temperature.C',
        'rec-q-can.Max Temperature.C',
        'rec-q-can.Rated Capacity.AH',
        'rec-q-can.Online Capacity.AH',
        'rec-q-can.Warning Bits.binary',
        'rec-q-can.Alarm Bits.binary',
        'rec-q-can.Min Cell Voltage ID.string',
        'rec-q-can.Max Cell Voltage ID.string',
        'rec-q-can.Min Temperature ID.string',
        'rec-q-can.Max Temperature ID.string',
        'rec-q-can.Modules OK.count',
        'rec-q-can.Modules Blocking Charge.count',
        'rec-q-can.Modules Blocking Discharge.count',
        'rec-q-can.Modules Offline.count',
        'rec-q-can.Serial.string',
        'rec-q-can.Alarms.string',
        'rec-q-can.Warnings.string',
        'rec-q-can.Firmware Version.string',
    ]


# Frames captured from the REC 2Q (serial 2Q-3288) on 2026-12-17.

def test_2q_limits():
    bms = CanBusMonitor()
    bms(frame('351', '15 01 F0 0A F0 0A EB 00'))
    assert bms.getmeasurement('rec-q-can.CVL.V') == '27.7'
    assert bms.getmeasurement('rec-q-can.CCL.A') == '280.0'
    assert bms.getmeasurement('rec-q-can.DCL.A') == '280.0'
    assert bms.getmeasurement('rec-q-can.DVL.V') == '23.5'


def test_2q_soc():
    bms = CanBusMonitor()
    bms(frame('355', '45 00 63 00 00 00'))
    assert bms.getmeasurement('rec-q-can.SOC.%') == '69'
    assert bms.getmeasurement('rec-q-can.SOH.%') == '99'
    # The 2Q leaves the high-resolution SOC at zero: blank, not 0.0.
    assert bms.getmeasurement('rec-q-can.SOC_HR.%') == ''


def test_high_resolution_soc_is_decoded_when_sent():
    bms = CanBusMonitor()
    bms(frame('355', '45 00 63 00 0B 1B'))  # 0x1B0B = 6923 -> 69.23 %
    assert bms.getmeasurement('rec-q-can.SOC_HR.%') == '69.23'
    bms(frame('355', '00 00 63 00 00 00'))  # an empty battery really is 0.0
    assert bms.getmeasurement('rec-q-can.SOC_HR.%') == '0.0'


def test_2q_cell_and_sensor_ids():
    bms = CanBusMonitor()
    bms(frame('374', '36 00 00 00 00 00 00 00'))
    bms(frame('375', '31 00 00 00 00 00 00 00'))
    bms(frame('376', '32 00 00 00 00 00 00 00'))
    bms(frame('377', '33 00 00 00 00 00 00 00'))
    assert bms.getmeasurement('rec-q-can.Min Cell Voltage ID.string') == '6'
    assert bms.getmeasurement('rec-q-can.Max Cell Voltage ID.string') == '1'
    assert bms.getmeasurement('rec-q-can.Min Temperature ID.string') == '2'
    assert bms.getmeasurement('rec-q-can.Max Temperature ID.string') == '3'


def test_id_text_cannot_break_a_csv_row():
    bms = CanBusMonitor()
    bms(frame('374', '62 30 2C 22 6D 33 FF 00'))  # b0,"m3 then a non-ASCII byte
    assert bms.getmeasurement('rec-q-can.Min Cell Voltage ID.string') == 'b0__m3_'
    bms(frame('374', '00 00 00 00 00 00 00 00'))
    assert bms.getmeasurement('rec-q-can.Min Cell Voltage ID.string') == ''


def test_2q_module_counts():
    bms = CanBusMonitor()
    bms(frame('372', '01 00 00 00 00 00 00 00'))
    assert bms.getmeasurement('rec-q-can.Modules OK.count') == '1'
    assert bms.getmeasurement('rec-q-can.Modules Blocking Charge.count') == '0'
    assert bms.getmeasurement('rec-q-can.Modules Blocking Discharge.count') == '0'
    assert bms.getmeasurement('rec-q-can.Modules Offline.count') == '0'


def test_module_count_frame_with_only_the_first_field():
    bms = CanBusMonitor()
    bms(frame('372', '08 00'))
    assert bms.getmeasurement('rec-q-can.Modules OK.count') == '8'
    assert bms.getmeasurement('rec-q-can.Modules Offline.count') == ''


def test_serial_number():
    bms = CanBusMonitor()
    bms(frame('380', '32 51 2D 33 32 38 38 00'))
    assert bms.getmeasurement('rec-q-can.Serial.string') == '2Q-3288'
    bms(frame('380', '31 51 2D 31 38 34 35 00'))
    assert bms.getmeasurement('rec-q-can.Serial.string') == '1Q-1845'


def test_2q_voltage_current_temperature():
    bms = CanBusMonitor()
    bms(frame('356', '57 0A 46 00 AA 00'))
    assert bms.getmeasurement('rec-q-can.Battery Voltage.V') == '26.47'
    assert bms.getmeasurement('rec-q-can.Battery Current.A') == '7.0'
    assert bms.getmeasurement('rec-q-can.Battery Temp.C') == '17.0'


def test_2q_cell_voltages_and_temperatures():
    bms = CanBusMonitor()
    bms(frame('373', 'E9 0C F1 0C 20 01 22 01'))
    assert bms.getmeasurement('rec-q-can.Min Cell Voltage.V') == '3.305'
    assert bms.getmeasurement('rec-q-can.Max Cell Voltage.V') == '3.313'
    assert bms.getmeasurement('rec-q-can.Min Temperature.C') == '15'
    assert bms.getmeasurement('rec-q-can.Max Temperature.C') == '17'


def test_2q_alarm_and_warning_bits():
    bms = CanBusMonitor()
    bms(frame('35A', 'A8 28 AA 80 A8 02 02 06'))
    assert bms.getmeasurement('rec-q-can.Alarm Bits.binary') == '10101000 00101000 10101010 10000000'
    assert bms.getmeasurement('rec-q-can.Warning Bits.binary') == '10101000 00000010 00000010 00000110'


def test_discharge_current_is_negative():
    bms = CanBusMonitor()
    bms(frame('356', '32 0A EA FF 13 01'))
    assert bms.getmeasurement('rec-q-can.Battery Current.A') == '-2.2'
    assert bms.getmeasurement('rec-q-can.Battery Temp.C') == '27.5'


def test_temperature_below_zero_is_negative_not_6550():
    bms = CanBusMonitor()
    bms(frame('356', '57 0A 46 00 CE FF'))  # 0xFFCE = -50 -> -5.0 C
    assert bms.getmeasurement('rec-q-can.Battery Temp.C') == '-5.0'


def test_capacity_frames():
    bms = CanBusMonitor()
    bms(frame('379', '2F 02 EA FF 13 01 00 00'))
    bms(frame('35F', '00 00 02 08 2E 02 00 00'))
    assert bms.getmeasurement('rec-q-can.Rated Capacity.AH') == '560'
    assert bms.getmeasurement('rec-q-can.Online Capacity.AH') == '558'


def test_short_frame_is_ignored():
    bms = CanBusMonitor()
    bms(frame('351', '15 01'))
    bms(frame('35A', 'A8 28 AA 80'))
    assert set(bms.allmeasurements.values()) == {''}


def test_frames_from_other_devices_are_ignored():
    bms = CanBusMonitor()
    bms(frame('305', '00 00 00 00 00 00 00 00'))
    bms(frame('19FEA380', '31 01 46 0A 02 00 7D 45'))
    assert set(bms.allmeasurements.values()) == {''}


def test_recording_of_an_engine_start():
    bms = CanBusMonitor()
    seen = {param: set() for param in bms.parameters}
    count = 0
    for msg in recorded_frames():
        bms(msg)
        count += 1
        for param, value in bms.allmeasurements.items():
            seen[param].add(value)
    assert count == 669

    def numbers(param):
        return [float(v) for v in seen[param] if v != '']

    assert numbers('rec-q-can.CVL.V') == [28.1]
    assert numbers('rec-q-can.CCL.A') == [279.9]
    assert numbers('rec-q-can.SOC.%') == [30.0]
    assert max(numbers('rec-q-can.Battery Voltage.V')) == 26.11
    assert min(numbers('rec-q-can.Battery Current.A')) == -3.3
    assert numbers('rec-q-can.Battery Temp.C') == [27.5]
    assert max(numbers('rec-q-can.Max Cell Voltage.V')) == 3.267
    assert numbers('rec-q-can.Rated Capacity.AH') == [560.0]
    assert numbers('rec-q-can.Online Capacity.AH') == [558.0]
    assert seen['rec-q-can.Serial.string'] - {''} == {'1Q-1845'}
    assert seen['rec-q-can.Firmware Version.string'] - {''} == {'2.8'}
    assert seen['rec-q-can.Alarms.string'] - {''} == {'none active'}
    assert seen['rec-q-can.Warnings.string'] - {''} == {'none active'}
    assert seen['rec-q-can.Modules OK.count'] - {''} == {'1'}
    # Every column got a value from this recording, except the
    # high-resolution SOC, which the REC Q sent as zero.
    empty = [param for param in bms.parameters if not seen[param] - {''}]
    assert empty == ['rec-q-can.SOC_HR.%']


def test_serial_number_longer_than_eight_characters_spans_two_frames():
    bms = CanBusMonitor()
    bms(frame('380', '41 42 43 44 45 46 47 48'))
    assert bms.getmeasurement('rec-q-can.Serial.string') == 'ABCDEFGH'
    bms(frame('381', '49 4A 4B 00 00 00 00 00'))
    assert bms.getmeasurement('rec-q-can.Serial.string') == 'ABCDEFGHIJK'


def test_2q_serial_with_an_all_zero_second_frame():
    bms = CanBusMonitor()
    bms(frame('381', '00 00 00 00 00 00 00 00'))
    assert bms.getmeasurement('rec-q-can.Serial.string') == ''
    bms(frame('380', '32 51 2D 33 32 38 38 00'))
    bms(frame('381', '00 00 00 00 00 00 00 00'))
    assert bms.getmeasurement('rec-q-can.Serial.string') == '2Q-3288'


def test_module_count_not_supported_is_empty():
    bms = CanBusMonitor()
    bms(frame('372', '01 00 FF FF FF FF 00 00'))
    assert bms.getmeasurement('rec-q-can.Modules OK.count') == '1'
    assert bms.getmeasurement('rec-q-can.Modules Blocking Charge.count') == ''
    assert bms.getmeasurement('rec-q-can.Modules Blocking Discharge.count') == ''
    assert bms.getmeasurement('rec-q-can.Modules Offline.count') == '0'


def test_2q_alarm_frames_have_nothing_active_in_either_current_direction():
    bms = CanBusMonitor()
    for data in ('A8 28 AA 80 A8 02 02 06', 'A8 A8 A8 80 A8 82 00 06'):
        bms(frame('35A', data))
        assert bms.getmeasurement('rec-q-can.Alarms.string') == 'none active'
        assert bms.getmeasurement('rec-q-can.Warnings.string') == 'none active'


def test_active_alarms_and_warnings_are_named():
    bms = CanBusMonitor()
    # Alarms: high voltage (byte 0 bits 2+3) and cell imbalance (byte 3
    # bits 0+1) active, the rest OK. Warnings: high charge current (byte 6
    # bits 0+1) active.
    bms(frame('35A', 'A6 AA AA A9 AA AA A9 AA'))
    assert bms.getmeasurement('rec-q-can.Alarms.string') == 'High voltage; Cell imbalance'
    assert bms.getmeasurement('rec-q-can.Warnings.string') == 'High charge current'


def test_every_alarm_name_is_at_its_place():
    from recq.canbus import ALARM_NAMES
    for index, name in enumerate(ALARM_NAMES[:13]):
        data = [0xAA] * 8
        data[index // 4] = 0xAA & ~(0b11 << (2 * (index % 4))) | (0b01 << (2 * (index % 4)))
        bms = CanBusMonitor()
        bms(frame('35A', ' '.join('{:02X}'.format(b) for b in data)))
        assert bms.getmeasurement('rec-q-can.Alarms.string') == name
        assert bms.getmeasurement('rec-q-can.Warnings.string') == 'none active'


def test_system_status_and_reserved_warning_bits_are_not_warnings():
    bms = CanBusMonitor()
    bms(frame('35A', 'AA AA AA AA AA AA AA 56'))  # byte 7: 01 01 01 10
    assert bms.getmeasurement('rec-q-can.Warnings.string') == 'none active'


def test_an_undefined_pair_is_listed_with_a_question_mark():
    bms = CanBusMonitor()
    bms(frame('35A', 'AB AA AA EA AA AA AA AA'))  # general = 11, reserved 15 = 11
    assert bms.getmeasurement('rec-q-can.Alarms.string') == 'General?; Reserved 15?'


def test_firmware_version():
    bms = CanBusMonitor()
    bms(frame('35F', '00 00 01 07 2B 02 00 00'))
    assert bms.getmeasurement('rec-q-can.Firmware Version.string') == '1.7'
    bms(frame('35F', '00 00 02 08 2E 02 00 00'))
    assert bms.getmeasurement('rec-q-can.Firmware Version.string') == '2.8'


def test_the_word_for_nothing_active_is_not_one_pandas_reads_as_missing():
    from recq.canbus import NONE_ACTIVE
    # pandas.read_csv default missing-value words (its documentation).
    missing = {'', '#N/A', '#N/A N/A', '#NA', '-1.#IND', '-1.#QNAN', '-NaN', '-nan',
               '1.#IND', '1.#QNAN', '<NA>', 'N/A', 'NA', 'NULL', 'NaN', 'None', 'n/a',
               'nan', 'null'}
    assert NONE_ACTIVE not in missing

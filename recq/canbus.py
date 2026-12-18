from can.listener import Listener
from instrument_logger import Instrument

import time
import queue
from threading import Thread, setprofile

# For documentation of IDs see http://www.rec-bms.com/datasheet/UserManual9R_SMA.pdf
# The 0x35F and 0x37x-0x38x frames follow Victron's "CAN-bus BMS Protocol"
# (wiki page third_party_lithium_to_victron, printed 2021-04-17; a copy is
# at https://www.scribd.com/document/942009501/Document). The REC manuals
# list these ids without layouts. That document gives: 0x35F online
# capacity, 0x372 the four module counts (0xFFFF = not supported),
# 0x374-0x377 the cell and temperature id strings, 0x379 installed
# capacity, 0x380 and 0x381 the two halves of the serial number.
CHARGE_DISCHARGE_LIMITS_ID =        0x351
SOC_SOH_ID =                        0x355
BATTERY_VOLT_CURRENT_TEMP_ID =      0x356
ALARM_WARNING_ID =                  0x35A
MANUFACTURER_ID =                   0x35E
CHEM_HWVERS_CAPACITY_SWVERS_ID =    0x35F
# Unknown =                         0x360  (REC 2Q; all zero bytes when seen;
#                                          not in the 2021 Victron document)
# Unknown =                         0x370
MODULE_COUNTS_ID =                  0x372
MIN_MAX_CELL_VOLT_TEMP_ID =         0x373
MIN_CELL_VOLT_ID_ID =               0x374
MAX_CELL_VOLT_ID_ID =               0x375
MIN_TEMP_ID_ID =                    0x376
MAX_TEMP_ID_ID =                    0x377
RATED_CAPACITY =                    0x379
# Serial number: first 8 characters in 0x380, last 8 in 0x381 (all zeros
# when the serial is 8 characters or less, as on the REC Q and 2Q).
SERIAL_NUMBER_ID =                  0x380
SERIAL_NUMBER_REST_ID =             0x381

KELVN_TO_C = 273 # rounded


# Frame 0x35A: four bytes of alarms, then four bytes of warnings, two bits
# each, in this order from byte 0 bits 0+1 upwards. Names are from Victron's
# "CAN-bus BMS Protocol" table; None marks a pair that table calls reserved.
# In each pair the lower bit means active and the upper bit means not
# active: 01 active, 10 OK, 00 not reported. The Victron pages seen do not
# state this; it is how diyBMS (victron_canbus.cpp) builds the frame and
# what dfch/BydCanProtocol observed on a BYD battery ("AA" = all OK).
ALARM_NAMES = (
    'General', 'High voltage', 'Low voltage', 'High temperature',
    'Low temperature', 'High temperature charge', 'Low temperature charge', 'High current',
    'High charge current', 'Contactor', 'Short circuit', 'BMS internal',
    'Cell imbalance', None, None, None,
)
# The warnings follow the same order. In the last byte only the first pair
# (cell imbalance) is a warning: bits 2+3 are "system status (online/
# offline)", whose encoding is not known (the REC 2Q sends 01 there while
# running), and the rest is reserved. Those pairs are not decoded.
WARNING_NAMES = ALARM_NAMES[:13]


NONE_ACTIVE = 'none active'


def _active(four_bytes, names):
    """The names of the alarms or warnings that are active, joined with
    "; ", or "none active" when none is (not "None": tools such as pandas
    read that word as a missing value). A pair that reads 11, which the protocol
    does not define, is listed with a question mark."""
    found = []
    for index, name in enumerate(names):
        pair = (four_bytes[index // 4] >> (2 * (index % 4))) & 0b11
        if pair in (0b01, 0b11):
            label = name or 'Reserved ' + str(index)
            found.append(label if pair == 0b01 else label + '?')
    return '; '.join(found) or NONE_ACTIVE


def _count(two_bytes):
    """A module count, or None for 0xFFFF, which the protocol uses for a
    field the battery does not support."""
    value = int.from_bytes(two_bytes, 'little')
    return None if value == 0xFFFF else value


def _text(data):
    """ASCII text from a frame, up to the first zero byte, or None if empty.
    Anything that would break a CSV row (commas, quotes, control and
    non-ASCII characters) becomes an underscore."""
    raw = bytes(data).split(b'\x00', 1)[0]
    text = ''.join(chr(b) if 32 <= b < 127 and chr(b) not in ',"' else '_' for b in raw).strip()
    return text or None


class CanBusMonitor(Listener, Instrument):

    def __init__(self):

        # Every value is None until a frame provides it. None is written as
        # an empty string by getmeasurement, so a log never shows a 0 that
        # the BMS did not send.
        self.charge_voltage_limit = None
        self.charge_current_limit = None
        self.discharge_current_limit = None
        self.discharge_voltage_limit = None
        self.state_of_charge = None
        self.state_of_health = None
        self.state_of_charge_hi_res = None
        self.battery_voltage = None
        self.battery_current = None
        self.battery_temperature = None
        self.min_cell_voltage = None
        self.max_cell_voltage = None
        self.min_temperature = None
        self.max_temperature = None
        self.rated_capacity = None
        self.online_capacity = None
        self.warningBytes = None
        self.alarmBytes = None
        self.warningBits = None
        self.alarmBits = None
        self.min_cell_voltage_id = None
        self.max_cell_voltage_id = None
        self.min_temperature_id = None
        self.max_temperature_id = None
        self.modules_ok = None
        self.modules_blocking_charge = None
        self.modules_blocking_discharge = None
        self.modules_offline = None
        self.serial_number = None
        self.alarms_active = None
        self.warnings_active = None
        self.firmware_version = None
        self._serial_first = None
        self._serial_rest = None

    @property
    def name(self) -> str:
        """Required for Instrument"""
        return "rec-q-can"


    @property
    def allmeasurements(self) -> 'dict':
        """Required for Instrument"""
        all_meas = {}
        for param in self.parameters:
            all_meas[param] = self.getmeasurement(param)
        return all_meas
    
    @property
    def parameters(self) -> 'list[str]':
        """Required for Instrument"""
        return [
            self.name + '.CVL.V', 
            self.name + '.CCL.A', 
            self.name + '.DVL.V',
            self.name + '.DCL.A',
            self.name + '.SOC.%',
            self.name + '.SOH.%',
            self.name + '.SOC_HR.%',
            self.name + '.Battery Voltage.V',
            self.name + '.Battery Current.A',
            self.name + '.Battery Temp.C',
            self.name + '.Min Cell Voltage.V',
            self.name + '.Max Cell Voltage.V',
            self.name + '.Min Temperature.C',
            self.name + '.Max Temperature.C',
            self.name + '.Rated Capacity.AH',
            self.name + '.Online Capacity.AH',
            self.name + '.Warning Bits.binary',
            self.name + '.Alarm Bits.binary',
            # Added after the columns above so their order is unchanged.
            self.name + '.Min Cell Voltage ID.string',
            self.name + '.Max Cell Voltage ID.string',
            self.name + '.Min Temperature ID.string',
            self.name + '.Max Temperature ID.string',
            self.name + '.Modules OK.count',
            self.name + '.Modules Blocking Charge.count',
            self.name + '.Modules Blocking Discharge.count',
            self.name + '.Modules Offline.count',
            self.name + '.Serial.string',
            self.name + '.Alarms.string',
            self.name + '.Warnings.string',
            self.name + '.Firmware Version.string']
    
    def getmeasurement(self, name: str) -> str:
        """Required for Instrument. An empty string means no frame has
        provided the value yet."""
        values = {
            self.name + '.CVL.V': self.charge_voltage_limit,
            self.name + '.CCL.A': self.charge_current_limit,
            self.name + '.DVL.V': self.discharge_voltage_limit,
            self.name + '.DCL.A': self.discharge_current_limit,
            self.name + '.SOC.%': self.state_of_charge,
            self.name + '.SOH.%': self.state_of_health,
            self.name + '.SOC_HR.%': self.state_of_charge_hi_res,
            self.name + '.Battery Voltage.V': self.battery_voltage,
            self.name + '.Battery Current.A': self.battery_current,
            self.name + '.Battery Temp.C': self.battery_temperature,
            self.name + '.Min Cell Voltage.V': self.min_cell_voltage,
            self.name + '.Max Cell Voltage.V': self.max_cell_voltage,
            self.name + '.Min Temperature.C': self.min_temperature,
            self.name + '.Max Temperature.C': self.max_temperature,
            self.name + '.Rated Capacity.AH': self.rated_capacity,
            self.name + '.Online Capacity.AH': self.online_capacity,
            self.name + '.Warning Bits.binary': self.warningBits,
            self.name + '.Alarm Bits.binary': self.alarmBits,
            self.name + '.Min Cell Voltage ID.string': self.min_cell_voltage_id,
            self.name + '.Max Cell Voltage ID.string': self.max_cell_voltage_id,
            self.name + '.Min Temperature ID.string': self.min_temperature_id,
            self.name + '.Max Temperature ID.string': self.max_temperature_id,
            self.name + '.Modules OK.count': self.modules_ok,
            self.name + '.Modules Blocking Charge.count': self.modules_blocking_charge,
            self.name + '.Modules Blocking Discharge.count': self.modules_blocking_discharge,
            self.name + '.Modules Offline.count': self.modules_offline,
            self.name + '.Serial.string': self.serial_number,
            self.name + '.Alarms.string': self.alarms_active,
            self.name + '.Warnings.string': self.warnings_active,
            self.name + '.Firmware Version.string': self.firmware_version,
        }
        value = values.get(name)
        return '' if value is None else str(value)


    def on_message_received(self, msg):
        """Requiremed method for Listener"""
        self.translateMessageAndUpdate(msg)

    def __call__(self, msg):
        """method for Listener"""
        self.on_message_received(msg)

    # def can_rx_task(self):
    #     while True:
    #         message = self.bus.recv()
    #         self.translateMessageAndUpdate(message)


    def translateMessageAndUpdate(self, message):
        # A frame shorter than its layout is ignored rather than half-decoded.
        if message.arbitration_id == CHARGE_DISCHARGE_LIMITS_ID and len(message.data) >= 8:
            self.charge_voltage_limit = round(0.1 * int.from_bytes(message.data[0:2], 'little'), 1)
            self.charge_current_limit = round(0.1 * int.from_bytes(message.data[2:4], 'little'), 1)
            self.discharge_current_limit = round(0.1 * int.from_bytes(message.data[4:6], 'little'), 1)
            self.discharge_voltage_limit = round(0.1 * int.from_bytes(message.data[6:8], 'little'), 1)

        if message.arbitration_id == SOC_SOH_ID and len(message.data) >= 6:
            self.state_of_charge = int.from_bytes(message.data[0:2], 'little')
            self.state_of_health = int.from_bytes(message.data[2:4], 'little')
            hi_res = int.from_bytes(message.data[4:6], 'little')
            if hi_res == 0 and self.state_of_charge != 0:
                # The REC Q and 2Q leave this field at zero: no value.
                self.state_of_charge_hi_res = None
            else:
                self.state_of_charge_hi_res = round(0.01 * hi_res, 2)

        if message.arbitration_id == BATTERY_VOLT_CURRENT_TEMP_ID and len(message.data) >= 6:
            self.battery_voltage = round(0.01 * int.from_bytes(message.data[0:2], 'little'), 2)
            self.battery_current = round(0.1 * int.from_bytes(message.data[2:4], 'little', signed=True), 1)
            # Signed, like the current: below 0 C an unsigned read gives about 6550 C.
            self.battery_temperature = round(0.1 * int.from_bytes(message.data[4:6], 'little', signed=True), 1)

        if message.arbitration_id == MIN_MAX_CELL_VOLT_TEMP_ID and len(message.data) >= 8:
            self.min_cell_voltage = round(0.001 * int.from_bytes(message.data[0:2], 'little'), 3)
            self.max_cell_voltage = round(0.001 * int.from_bytes(message.data[2:4], 'little'), 3)
            self.min_temperature = int.from_bytes(message.data[4:6], 'little') - KELVN_TO_C
            self.max_temperature = int.from_bytes(message.data[6:8], 'little') - KELVN_TO_C

        if message.arbitration_id == MODULE_COUNTS_ID and len(message.data) >= 2:
            self.modules_ok = _count(message.data[0:2])
            if len(message.data) >= 8:
                self.modules_blocking_charge = _count(message.data[2:4])
                self.modules_blocking_discharge = _count(message.data[4:6])
                self.modules_offline = _count(message.data[6:8])

        # Which cell or sensor the 0x373 minimum and maximum belong to, as
        # text chosen by the BMS (the REC sends the cell number).
        if message.arbitration_id == MIN_CELL_VOLT_ID_ID:
            self.min_cell_voltage_id = _text(message.data)
        if message.arbitration_id == MAX_CELL_VOLT_ID_ID:
            self.max_cell_voltage_id = _text(message.data)
        if message.arbitration_id == MIN_TEMP_ID_ID:
            self.min_temperature_id = _text(message.data)
        if message.arbitration_id == MAX_TEMP_ID_ID:
            self.max_temperature_id = _text(message.data)

        # The two halves are joined as they arrive. The protocol calls the
        # serial complete only once 0x381 has been received; this does not
        # wait for it, so that a BMS which never sends 0x381 still shows
        # its serial.
        if message.arbitration_id == SERIAL_NUMBER_ID:
            self._serial_first = _text(message.data)
        if message.arbitration_id == SERIAL_NUMBER_REST_ID:
            self._serial_rest = _text(message.data)
        if message.arbitration_id in (SERIAL_NUMBER_ID, SERIAL_NUMBER_REST_ID):
            self.serial_number = ((self._serial_first or '') + (self._serial_rest or '')) or None

        if message.arbitration_id == RATED_CAPACITY and len(message.data) >= 2:
            self.rated_capacity = int.from_bytes(message.data[0:2], 'little')
            if self.rated_capacity > 250:
                self.rated_capacity += 1

        if message.arbitration_id == CHEM_HWVERS_CAPACITY_SWVERS_ID and len(message.data) >= 6:
            # "Online capacity" in Victron's CAN-bus BMS protocol: the capacity
            # that is installed and available, not the charge left. It does
            # not follow SOC (558 Ah at 30 % SOC in 2022, 555 Ah at 71 % in
            # 2026). Named "Remaining Capacity.AH" up to version 0.0.4.
            self.online_capacity = int.from_bytes(message.data[4:6], 'little')
            # Two bytes, most significant first. Shown as "major.minor" with
            # both bytes read as plain numbers (1.7 for the bytes 01 07). How
            # REC encodes a minor version above 9 is not known.
            self.firmware_version = str(message.data[2]) + '.' + str(message.data[3])

        if message.arbitration_id == ALARM_WARNING_ID and len(message.data) >= 8:
            self.alarmBytes = message.data[0:4]
            bits = ''
            for byte in self.alarmBytes:
                bits += '{0:0>8b}'.format(byte) + ' '
            self.alarmBits = bits[:-1]

            self.warningBytes = message.data[4:8]
            bits = ''
            for byte in self.warningBytes:
                bits += '{0:0>8b}'.format(byte) + ' '
            self.warningBits = bits[:-1]

            self.alarms_active = _active(self.alarmBytes, ALARM_NAMES)
            self.warnings_active = _active(self.warningBytes, WARNING_NAMES)

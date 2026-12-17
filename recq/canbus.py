from can.listener import Listener
from instrument_logger import Instrument

import time
import queue
from threading import Thread, setprofile

# For documentation of IDs see http://www.rec-bms.com/datasheet/UserManual9R_SMA.pdf
CHARGE_DISCHARGE_LIMITS_ID =        0x351
SOC_SOH_ID =                        0x355
BATTERY_VOLT_CURRENT_TEMP_ID =      0x356
ALARM_WARNING_ID =                  0x35A
MANUFACTURER_ID =                   0x35E
CHEM_HWVERS_CAPACITY_SWVERS_ID =    0x35F
# Unknown =                         0x370
MIN_MAX_CELL_VOLT_TEMP_ID =         0x373
# Unknown =                         0x374
# Unknown =                         0x375
# Unknown =                         0x376
# Unknown =                         0x377
RATED_CAPACITY =                    0x379
# Unknown =                         0x380

KELVN_TO_C = 273 # rounded

#TODO: Add latest decyphering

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
        self.remaining_capacity = None
        self.warningBytes = None
        self.alarmBytes = None
        self.warningBits = None
        self.alarmBits = None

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
            self.name + '.Remaining Capacity.AH',
            self.name + '.Warning Bits.binary',
            self.name + '.Alarm Bits.binary']
    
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
            self.name + '.Remaining Capacity.AH': self.remaining_capacity,
            self.name + '.Warning Bits.binary': self.warningBits,
            self.name + '.Alarm Bits.binary': self.alarmBits,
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
            self.state_of_charge_hi_res = round(0.01 * int.from_bytes(message.data[4:6], 'little'), 2)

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

        if message.arbitration_id == RATED_CAPACITY and len(message.data) >= 2:
            self.rated_capacity = int.from_bytes(message.data[0:2], 'little')
            if self.rated_capacity > 250:
                self.rated_capacity += 1

        if message.arbitration_id == CHEM_HWVERS_CAPACITY_SWVERS_ID and len(message.data) >= 6:
            self.remaining_capacity = int.from_bytes(message.data[4:6], 'little')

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

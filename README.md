# recq

This is a package to collect operating information from the REC Q BMS via CANBUS, Binary Inputs, and later RS-485.

This is an expirement in packaging following [this guide](https://packaging.python.org/tutorials/packaging-projects/), as modified by [this guide](https://docs.python-guide.org/writing/structure/), and some help from section 2.2 of the [setup script documentation](https://docs.python.org/3/distutils/setupscript.html).

### Getting Started

Note, this code depends a a very specific set of hardware running.  Some details can be found [here](https://github.com/natecostello/van_two_point_oh/blob/master/blog/2021-4-08/rpi-to-rec-q-can-comms.md).

```
%python3 -m pip install git+https://github.com/natecostello/rec_bms_status.git
```
```
%python3
>>>from recq.binary import BinaryMonitor
>>> b = BinaryMonitor()
>>> b.chargeEnable
1
>>> b.sysPlus
0
>>> b.contactor
1

>>> from recq.canbus import CanBusMonitor
>>> import can
>>> c = CanBusMonitor()
>>> c(can.Message(arbitration_id=0x351, data=bytes.fromhex("1501F00AF00AEB00"), is_extended_id=False))
>>> c.charge_current_limit
280.0
>>> c.getmeasurement('rec-q-can.CVL.V')
'27.7'
```

`CanBusMonitor` is a python-can listener: attach it to a `can.Notifier` on a live bus, or call it with recorded frames as above.  It only reads frames and never sends any.  On the van, bring the interface up listen-only:

```
sudo /sbin/ip link set can0 up type can bitrate 250000 listen-only on
```

A value is an empty string (attribute `None`) until a frame provides it.  (Up to version 0.0.2 the numeric values read `0`; the warning and alarm bits were already empty.)  The decoder was written for the REC Q and also matches the REC 2Q for the frames it decodes:

| Frame | Columns |
|---|---|
| 0x351 | `CVL.V`, `CCL.A`, `DCL.A`, `DVL.V` |
| 0x355 | `SOC.%`, `SOH.%`, `SOC_HR.%` (the REC Q and 2Q send zero for the high-resolution SOC; it is left empty when it is zero while `SOC.%` is not) |
| 0x356 | `Battery Voltage.V`, `Battery Current.A`, `Battery Temp.C` |
| 0x35A | `Alarm Bits.binary`, `Warning Bits.binary`: the raw bits.  `Alarms.string`, `Warnings.string`: the names of those that are active, joined with `; `, or `none active` (see below) |
| 0x35F | `Online Capacity.AH`: the capacity that is installed and available (about rated capacity times state of health), not the charge left.  It does not follow SOC.  Up to version 0.0.4 this column was called `Remaining Capacity.AH`; CSV logs made before then use that name.  `Firmware Version.string`: bytes 2 and 3 as `major.minor` (`1.7` for the bytes `01 07`); how REC encodes a minor version above 9 is not known |
| 0x372 | `Modules OK.count`, `Modules Blocking Charge.count`, `Modules Blocking Discharge.count`, `Modules Offline.count`: each is left empty when the battery sends 0xFFFF (not supported) |
| 0x373 | `Min Cell Voltage.V`, `Max Cell Voltage.V`, `Min Temperature.C`, `Max Temperature.C` |
| 0x374 - 0x377 | `Min Cell Voltage ID.string`, `Max Cell Voltage ID.string`, `Min Temperature ID.string`, `Max Temperature ID.string`: which cell or sensor the 0x373 values belong to (the REC sends the cell number) |
| 0x379 | `Rated Capacity.AH` |
| 0x380, 0x381 | `Serial.string`: the first 8 characters and the last 8, joined.  0x381 is all zeros when the serial is 8 characters or less |

**Alarms and warnings.**  Frame 0x35A carries 16 alarm fields and 16 warning fields of two bits each.  In the raw columns each byte is printed most significant bit first, so the pairs read right to left.  A pair of `01` is active, `10` is not active, and `00` is not reported; that encoding is how [diyBMS](https://github.com/stuartpittaway/diyBMSv4ESP32/blob/master/ESPController/src/victron_canbus.cpp) builds the frame and what [dfch/BydCanProtocol](https://github.com/dfch/BydCanProtocol) observed, not something the Victron pages seen state.  The names, in order: General, High voltage, Low voltage, High temperature, Low temperature, High temperature charge, Low temperature charge, High current, High charge current, Contactor, Short circuit, BMS internal, Cell imbalance.

The REC 2Q reports "High current" only while discharging and "High charge current" only while charging (the other reads `00`), so the raw bits change whenever the current changes direction.  That is not an alarm, and `Alarms.string` and `Warnings.string` stay `none active` through it.  (Version 0.0.7 wrote `None` for this; it was changed because pandas reads `None` in a CSV as a missing value.)  No capture so far contains an active alarm or warning, so the names are untested against a real one.  The "system status" pair in the last byte is not decoded.

The REC manuals list these ids without layouts.  The alarm and warning names and positions in 0x35A and the layouts for 0x35F (firmware version at offset 2, online capacity at offset 4), 0x372, 0x374 - 0x377, 0x379, 0x380 and 0x381 are from Victron's "CAN-bus BMS Protocol" document (wiki page `third_party_lithium_to_victron`, printed 2021-04-17; a [copy is on Scribd](https://www.scribd.com/document/942009501/Document)), and agree with [diyBMS](https://github.com/stuartpittaway/diyBMSv4ESP32/blob/master/ESPController/src/victron_canbus.cpp) where it implements them.  A module count the battery does not support is sent as 0xFFFF and left empty.  The last three module counts have only been seen as zero.  0x360 (REC 2Q) is not decoded: it is not in that document and was all zeros when seen.

### Tests

```
%python3 -m pip install . pytest
%python3 -m pytest tests
```

The tests replay frames recorded on the van (`tests/data/`).  They need no BMS, never open a CAN interface and write no files.  The two `tests/hardware_check_*.py` scripts are manual checks for the Pi with the BMS wired up; pytest does not run them.

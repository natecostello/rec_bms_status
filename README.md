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

A value is an empty string (attribute `None`) until a frame provides it.  (Up to version 0.0.2 the numeric values read `0`; the warning and alarm bits were already empty.)  The decoder was written for the REC Q and also matches the REC 2Q for the frames it decodes: 0x351, 0x355, 0x356, 0x35A, 0x35F, 0x373 and 0x379.

### Tests

```
%python3 -m pip install . pytest
%python3 -m pytest tests
```

The tests replay frames recorded on the van (`tests/data/`).  They need no BMS, never open a CAN interface and write no files.  The two `tests/hardware_check_*.py` scripts are manual checks for the Pi with the BMS wired up; pytest does not run them.

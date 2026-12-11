from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from circuitbench.vcd import Transition, VCDReader


class StreamingVCDTests(unittest.TestCase):
    def test_partial_flush_preserves_exact_time_and_aliases(self):
        reader = VCDReader(lambda name: None if name.endswith(".unobserved") else name)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "trace.vcd"
            path.write_bytes(b"""$timescale
  10 fs
$end
$scope module U $end
$var wire 4 ! word [3:0] $end
$var wire 4 ! alias [3:0] $end
$var wire 1 @ unobserved $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
bx !
1@
$end
#337
b10""")
            reader.read(path)
            self.assertEqual(reader.transitions,[
                Transition(0,"U.word","xxxx"), Transition(0,"U.alias","xxxx")])
            with path.open("ab") as writer:
                writer.write(b" !\n#500\nbz !\n")
            reader.read(path)
            self.assertEqual(reader.transitions[2:],[
                Transition(3370,"U.word","0010"), Transition(3370,"U.alias","0010"),
                Transition(5000,"U.word","zzzz"), Transition(5000,"U.alias","zzzz")])
            reader.read(path)
            self.assertEqual(len(reader.transitions),6)


class BatchVCDTests(unittest.TestCase):
    def test_aliases_exact_times_event_and_empty_signal(self):
        from circuitbench.hdl import read_vcd

        with TemporaryDirectory() as folder:
            path = Path(folder) / "batch.vcd"
            path.write_text("""$timescale 1 fs $end
$scope module dut $end
$var wire 4 ! data [3:0] $end
$var wire 4 ! alias [3:0] $end
$var event 1 @ tick $end
$var wire 1 & empty $end
$upscope $end
$enddefinitions $end
#3375
bx !
1@
#5625
b101 !""", encoding="ascii")
            self.assertEqual(read_vcd(path), {
                "dut.data": [(3.375, "xxxx"), (5.625, "0101")],
                "dut.alias": [(3.375, "xxxx"), (5.625, "0101")],
                "dut.tick": [(3.375, "1")],
                "dut.empty": [],
            })

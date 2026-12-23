#!/usr/bin/env python3
"""Re-elaborate the VDot block in the existing VIMacU snapshot, without building XS.

Supply the Scala 2.13.12 compiler, Chisel 6.3.0 and its dependencies via
CHISEL_CLASSPATH, the plugin jar via CHISEL_PLUGIN and firtool 1.62.1 via PATH.
The surrounding VIMacU ports, MAC and pipeline logic come from the XS export.
"""
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "rtl/src/main/scala/xiangshan/backend"
SV = ROOT / "docs/synthesis/VIMacU_chisel.sv"


def elaborate(work):
    source = (BACKEND / "fu/wrapper/VIMacU.scala").read_text()
    block = source[source.index("  private val vdotTerms"):source.index("  /**\n    * [[typeMod]]")]
    (work/'VDotExport.scala').write_text('''import chisel3._
import chisel3.util._
import xiangshan.backend.decode.VDotType
import _root_.circt.stage.ChiselStage

class VDotExport extends Module with RequireAsyncReset {
  val io = IO(new Bundle {
    val in = new Bundle {
      val valid = Input(Bool())
      val bits = new Bundle {
        val ctrl = new Bundle { val fuOpType = Input(UInt(9.W)) }
        val data = new Bundle { val src = Input(Vec(3, UInt(128.W))) }
      }
    }
  })
  val dataWidth = 128
  val latency = 2
  val fuOpType = io.in.bits.ctrl.fuOpType
  val vs1 = io.in.bits.data.src(0)
  val vs2 = io.in.bits.data.src(1)
  val oldVd = io.in.bits.data.src(2)
''' + block +'''
  val result = IO(Output(UInt(128.W)))
  result := vdotResult
}

object Export extends App {
  print(ChiselStage.emitCHIRRTL(new VDotExport))
}
''')
    cp = os.environ["CHISEL_CLASSPATH"]
    subprocess.run(["java", "-cp", cp, "scala.tools.nsc.Main", "-usejavacp",
                    "-Xplugin:" + os.environ["CHISEL_PLUGIN"], "-language:reflectiveCalls",
                    "-d", work, work / "VDotExport.scala", BACKEND / "decode/VDotType.scala"],
                   check=True)
    fir = subprocess.check_output(["java", "-cp", cp + os.pathsep + str(work), "Export"])
    sv = subprocess.check_output(["firtool", "--format=fir", "--strip-debug-info", "--disable-all-randomization",
                                  "--lowering-options=disallowLocalVariables,disallowPackedArrays"],
                                 input=fir).decode()
    body = sv[sv.index(");\n") + 3:sv.index("  `ifdef ENABLE_INITIAL_REG_")]
    if "assign result = {96'h0, vdotSum32S2};" not in sv or "[63:0] vdotS1Bus;" not in body:
        raise ValueError("VDot port or register layout changed, refresh the XS wrapper")
    return body.replace("_GEN", "_vdotGEN")


if __name__ == "__main__":
    template = SV.read_text()
    start = template.index("  // BEGIN VDOT_EXPORT\n") + len("  // BEGIN VDOT_EXPORT\n")
    end = template.index("  // END VDOT_EXPORT")
    with tempfile.TemporaryDirectory() as directory:
        SV.write_text(template[:start] + elaborate(Path(directory)) + template[end:])

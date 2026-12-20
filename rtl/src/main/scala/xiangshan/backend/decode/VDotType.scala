package xiangshan.backend.decode

import chisel3._
import chisel3.util.BitPat

/**
  * CIE2026 custom vdot.vv / vdotacc.vv internal FuOp.
  *
  * VimacType uses:
  *   [8:7] pad
  *   [6]   vs2 signed
  *   [5]   vs1 signed
  *   [4]   old vd signed
  *   [3]   widen
  *   [2:0] opcode
  *
  * 01_110_0_000 (vdot.vv) and 01_110_0_001 (vdotacc.vv) keep the upper
  * pad bits [8:7] = 01 disjoint from all standard VimacType operations.
  */
object VDotType {
  val vdot: BitPat    = BitPat("b011100000")
  val vdotacc: BitPat = BitPat("b011100001")

  def isVDot(fuOpType: UInt): Bool = {
    fuOpType(8, 1) === "b01110000".U(8.W)
  }

  def isVDotOnly(fuOpType: UInt): Bool = {
    fuOpType === "b011100000".U(9.W)
  }

  def isVDotAcc(fuOpType: UInt): Bool = {
    fuOpType === "b011100001".U(9.W)
  }
}

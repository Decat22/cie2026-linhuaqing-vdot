package xiangshan.backend.decode

import chisel3._
import chisel3.util.BitPat

/**
  * CIE2026 custom vdot.vv / vdotacc.vv / vdot16.vv / vdot16acc.vv internal FuOp.
  *
  * VimacType uses:
  *   [8:7] pad
  *   [6]   vs2 signed
  *   [5]   vs1 signed
  *   [4]   old vd signed
  *   [3]   widen
  *   [2:0] opcode
  *
  * 01_110_0_0xx keeps the upper pad bits [8:7] = 01 disjoint from all
  * standard VimacType operations:
  *   01_110_0_000 (0x0e0): vdot.vv      (8-term)
  *   01_110_0_001 (0x0e1): vdotacc.vv   (8-term + old_vd)
  *   01_110_0_010 (0x0e2): vdot16.vv    (16-term full 128-bit)
  *   01_110_0_011 (0x0e3): vdot16acc.vv (16-term full 128-bit + old_vd)
  */
object VDotType {
  val vdot: BitPat      = BitPat("b011100000")
  val vdotacc: BitPat   = BitPat("b011100001")
  val vdot16: BitPat    = BitPat("b011100010")
  val vdot16acc: BitPat = BitPat("b011100011")

  def isVDot(fuOpType: UInt): Bool = {
    fuOpType(8, 2) === "b0111000".U(7.W)
  }

  def isVDotOnly(fuOpType: UInt): Bool = {
    isVDot(fuOpType) && !fuOpType(0)
  }

  def isVDotAcc(fuOpType: UInt): Bool = {
    isVDot(fuOpType) && fuOpType(0)
  }

  def isVDot16(fuOpType: UInt): Bool = {
    isVDot(fuOpType) && fuOpType(1)
  }
}

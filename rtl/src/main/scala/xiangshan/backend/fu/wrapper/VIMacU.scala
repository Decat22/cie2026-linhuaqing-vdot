package xiangshan.backend.fu.wrapper

import org.chipsalliance.cde.config.Parameters
import chisel3._
import chisel3.util._
import utility.XSError
import xiangshan.backend.fu.FuConfig
import xiangshan.backend.fu.vector.Bundles.{VLmul, VSew}
import xiangshan.backend.fu.vector.utils.VecDataSplitModule
import xiangshan.backend.fu.vector.{Mgu, Utils, VecPipedFuncUnit, VecSrcTypeModule}
import xiangshan.ExceptionNO
import xiangshan.backend.decode.VDotType
import yunsuan.VialuFixType
import yunsuan.encoding.Opcode.VimacOpcode
import yunsuan.encoding.{VdType, Vs1IntType, Vs2IntType}
import yunsuan.{OpType, VimacType}
import yunsuan.vector.mac.VIMac64b

class VIMacSrcTypeModule extends VecSrcTypeModule {

  private val opcode  = VimacType.getOpcode(fuOpType)
  private val vs2Sign = VimacType.vs2Sign(fuOpType)
  private val vs1Sign = VimacType.vs1Sign(fuOpType)
  private val vdSign  = VimacType.vdSign(fuOpType)
  private val format  = VimacType.getFormat(fuOpType)
  private val widen   = format === VimacType.FMT.VVW

  private val vs2IntType = Cat(0.U(1.W), vs2Sign)
  private val vs1IntType = Cat(0.U(1.W), vs1Sign)
  private val vdIntType  = Cat(0.U(1.W),  vdSign)

  private val vsewX2 = vsew + 1.U

  private val vs2Type = Cat(vs2IntType, vsew)
  private val vs1Type = Cat(vs1IntType, vsew)
  private val vdType  = Cat( vdIntType, Mux(widen, vsewX2, vsew))

  private val widenIllegal = widen && vsewX2 === VSew.e8

  io.out.illegal := widenIllegal
  io.out.vs2Type := vs2Type
  io.out.vs1Type := vs1Type
  io.out.vdType  := vdType
}

class VIMacU(cfg: FuConfig)(implicit p: Parameters) extends VecPipedFuncUnit(cfg) {
  XSError(io.in.valid && io.in.bits.ctrl.fuOpType === VimacType.dummy, "VialuF OpType not supported")

  // params alias
  private val dataWidth = cfg.destDataBits
  private val dataWidthOfDataModule = 64
  private val numVecModule = dataWidth / dataWidthOfDataModule

  // io alias
  private val opcode  = VimacType.getOpcode(fuOpType)
  private val format  = VimacType.getFormat(fuOpType)
  private val widen   = format === VimacType.FMT.VVW
  private val exchangeVs2Vd = VimacOpcode.overWriteMultiplicand(opcode)

  // modules
  private val typeMod = Module(new VIMacSrcTypeModule)
  private val vs2Split = Module(new VecDataSplitModule(dataWidth, dataWidthOfDataModule))
  private val vs1Split = Module(new VecDataSplitModule(dataWidth, dataWidthOfDataModule))
  private val oldVdSplit  = Module(new VecDataSplitModule(dataWidth, dataWidthOfDataModule))
  private val vimacs = Seq.fill(numVecModule)(Module(new VIMac64b))
  private val mgu = Module(new Mgu(dataWidth))

  // ==========================================================
  // CIE2026 unified vdot.vv / vdotacc.vv / vdot16.vv / vdot16acc.vv datapath:
  //   2-Stage Fused Baugh-Wooley + Cut@4 Delay-Balanced (TDM) Dadda
  //   Carry-Save Tree (with direct oldVd[31:0] CSA injection)
  //   + Split 16-bit Sklansky CPA + 12-bit {-1, 0, +1} Carry-Select
  //
  // Architectural semantics for VLEN = 128, SEW = 8:
  //   vdot.vv / vdotacc.vv     (LMUL in {m1, mf2}, vl >= 8) : 8-term  INT8 dot
  //   vdot16.vv / vdot16acc.vv (LMUL == m1,        vl >= 16): 16-term INT8 dot
  //   vdot*.vv     : vd[31:0] = dot,                            vd[127:32] = 0
  //   vdot*acc.vv  : vd[31:0] = (old_vd[31:0] + dot) mod 2^32,  vd[127:32] = 0
  //
  // Microarchitectural optimizations (aligned with CertainLatency(2)):
  //   1. Fuses 16x signed INT8 multipliers + 32-bit oldVd[31:0] accumulate
  //      into one unified 32-bit Baugh-Wooley CSA array (global constant
  //      0xFFF81000 = 2^32 - 2^19 + 2^12), shared across 8-term & 16-term
  //      modes without extra bias muxes (gated upper 8 lanes emit 8*32512).
  //   2. Stage 0 compresses cols 0..19 down to height <= 4 (109 total FFs);
  //      Stage 1 runs 2 Dadda steps (3 -> 2) on cols 0..19, a 16-bit Sklansky
  //      CPA on cols 4..19, and a parallel 12-bit {-1,0,+1} carry-select on
  //      acc_hi[31:20] (eliminating the 14-col upper HA ripple).
  //   3. Bidirectional operand isolation & clock gating: gates both vs1 & vs2
  //      inputs to unused vdot lanes and isolates VIMac64b split inputs when
  //      executing vdot/vdotacc/vdot16/vdot16acc.
  // ==========================================================

  private val vdotTerms = 16
  private val vdotSplitCol = 20
  private val vdotAccHiWidth = 32 - vdotSplitCol
  private val vdotClearWidth = dataWidth - 32
  require(latency == 2, s"vdot/vdotacc/vdot16 2-stage CSA pipeline expects latency == 2, got $latency")
  private val inIsVDot    = io.in.valid && VDotType.isVDot(fuOpType)
  private val inIsVDotAcc = io.in.valid && VDotType.isVDotAcc(fuOpType)
  private val inIsVDot16  = io.in.valid && VDotType.isVDot16(fuOpType)
  private val s1IsVDot    = RegNext(inIsVDot, false.B)

  private val vdotA = (0 until vdotTerms).map { m =>
    val laneEn = if (m < 8) inIsVDot else inIsVDot16
    Mux(laneEn, vs1(8 * m + 7, 8 * m), 0.U(8.W))
  }
  private val vdotB = (0 until vdotTerms).map { m =>
    val laneEn = if (m < 8) inIsVDot else inIsVDot16
    Mux(laneEn, vs2(8 * m + 7, 8 * m), 0.U(8.W))
  }
  private val vdotAccIn = Mux(inIsVDotAcc, oldVd(31, 0), 0.U(32.W))

  private def vdotDaddaStep(
    curCols: Array[Seq[(Bool, Int)]],
    width: Int,
    targetH: Int,
    lowOneCols: Int
  ): Array[Seq[(Bool, Int)]] = {
    val nxt = Array.fill(width)(scala.collection.mutable.ArrayBuffer.empty[(Bool, Int)])
    var carriesIn = 0
    for (w <- 0 until width) {
      val th = if (w < lowOneCols) 1 else targetH
      val pool = scala.collection.mutable.ArrayBuffer(curCols(w).sortBy(_._2): _*)
      var excess = (pool.length + carriesIn) - th
      var carriesOut = 0
      while (excess > 0 && pool.length >= 2) {
        if (excess >= 2 && pool.length >= 3) {
          val (a, da) = pool.remove(0)
          val (b, db) = pool.remove(0)
          val (c, dc) = pool.remove(0)
          val t = a ^ b
          val dt = math.max(da, db) + 1
          val s = t ^ c
          val ds = math.max(dt, dc) + 1
          if (w + 1 < width) {
            val co = (a & b) | (t & c)
            nxt(w + 1) += ((co, math.max(da, math.max(db, dc)) + 1))
            carriesOut += 1
          }
          nxt(w) += ((s, ds))
          excess -= 2
        } else {
          val (a, da) = pool.remove(0)
          val (b, db) = pool.remove(0)
          val s = a ^ b
          val ds = math.max(da, db) + 1
          if (w + 1 < width) {
            val co = a & b
            nxt(w + 1) += ((co, ds))
            carriesOut += 1
          }
          nxt(w) += ((s, ds))
          excess -= 1
        }
      }
      nxt(w) ++= pool
      carriesIn = carriesOut
    }
    nxt.map(_.toSeq)
  }

  private val vdotS0Width = vdotSplitCol + 1
  private val vdotS0Init = Array.fill(vdotS0Width)(scala.collection.mutable.ArrayBuffer.empty[(Bool, Int)])
  for (m <- 0 until vdotTerms) {
    for (i <- 0 until 7; j <- 0 until 7) {
      vdotS0Init(i + j) += (((vdotA(m)(i) & vdotB(m)(j)), 2))
    }
    for (i <- 0 until 7) {
      vdotS0Init(i + 7) += ((!(vdotA(m)(i) & vdotB(m)(7)), 3))
    }
    for (j <- 0 until 7) {
      vdotS0Init(j + 7) += ((!(vdotA(m)(7) & vdotB(m)(j)), 3))
    }
    vdotS0Init(14) += (((vdotA(m)(7) & vdotB(m)(7)), 2))
  }
  // Global 16-lane Baugh-Wooley bias = 2^32 - 16*32512 = 0xFFF81000:
  // bit 12 (0x1000) and bit 19 (0x80000) are injected into Stage 0;
  // bits 20..31 (all 1s = -1 mod 2^12) are folded into the 12-bit carry-select.
  private val vdotGlobalBias = BigInt("FFF81000", 16)
  for (w <- 0 until vdotSplitCol) {
    if (vdotGlobalBias.testBit(w)) {
      vdotS0Init(w) += ((true.B, 0))
    }
  }
  for (w <- 0 until vdotSplitCol) {
    vdotS0Init(w) += ((vdotAccIn(w), 1))
  }

  private val vdotDaddaBase = Seq(141, 94, 63, 42, 28, 19, 13, 9, 6, 4, 3, 2)
  private val vdotMaxH0 = vdotS0Init.map(_.length).max
  private val vdotS0Sched = vdotDaddaBase.filter(h => h >= 4 && h < vdotMaxH0)
  private val vdotS0Cols = vdotS0Sched.zipWithIndex.foldLeft(vdotS0Init.map(_.toSeq)) {
    case (cols, (th, idx)) => vdotDaddaStep(cols, vdotS0Width, th, math.min(idx, 4))
  }
  require(vdotS0Cols(vdotSplitCol).isEmpty, s"Stage 0 spilled into split col $vdotSplitCol")

  private val vdotS0Flat: Seq[Bool] = (0 until vdotSplitCol).flatMap(w => vdotS0Cols(w).map(_._1))
  private val vdotS1Bus    = RegEnable(Cat(vdotS0Flat.reverse), inIsVDot)
  private val vdotAccHiS1  = RegEnable(vdotAccIn(31, vdotSplitCol), inIsVDot)

  private val vdotS1Width = vdotSplitCol + 1
  private val vdotS1Init = Array.fill(vdotS1Width)(scala.collection.mutable.ArrayBuffer.empty[(Bool, Int)])
  private var vdotBusOffset = 0
  for (w <- 0 until vdotSplitCol) {
    val colLen = vdotS0Cols(w).length
    for (k <- 0 until colLen) {
      vdotS1Init(w) += ((vdotS1Bus(vdotBusOffset + k), 0))
    }
    vdotBusOffset += colLen
  }

  private val vdotS1Cols = Seq(3, 2).foldLeft(vdotS1Init.map(_.toSeq)) {
    case (cols, th) => vdotDaddaStep(cols, vdotS1Width, th, if (th == 2) 4 else 0)
  }
  require(vdotS1Cols(vdotSplitCol).length <= 1, s"Stage 1 generated ${vdotS1Cols(vdotSplitCol).length} carries into split col")
  private val vdotCarryCsa = if (vdotS1Cols(vdotSplitCol).nonEmpty) vdotS1Cols(vdotSplitCol)(0)._1 else false.B

  // Columns 0..3 are already single-bit final sums; run 16-bit Sklansky prefix CPA on columns 4..19
  private val vdotCpaStart = 4
  private val vdotCpaWidth = vdotSplitCol - vdotCpaStart
  private val vdotCpaSteps = log2Ceil(vdotCpaWidth)
  require((0 until vdotCpaStart).forall(w => vdotS1Cols(w).length == 1))
  require((vdotCpaStart until vdotSplitCol).forall(w => vdotS1Cols(w).length <= 2))
  private val vdotX = (vdotCpaStart until vdotSplitCol).map(w => if (vdotS1Cols(w).nonEmpty) vdotS1Cols(w)(0)._1 else false.B)
  private val vdotY = (vdotCpaStart until vdotSplitCol).map(w => if (vdotS1Cols(w).length >= 2) vdotS1Cols(w)(1)._1 else false.B)

  private val vdotP0 = (0 until vdotCpaWidth).map(i => vdotX(i) ^ vdotY(i))
  private val vdotG0 = (0 until vdotCpaWidth).map(i => vdotX(i) & vdotY(i))
  private val (_, vdotGFinal) = (0 until vdotCpaSteps).foldLeft((vdotP0, vdotG0)) {
    case ((pCur, gCur), step) =>
      val half = 1 << step
      val block = half << 1
      val pNext = pCur.toArray
      val gNext = gCur.toArray
      for (base <- 0 until vdotCpaWidth by block) {
        val loIdx = base + half - 1
        if (loIdx < vdotCpaWidth) {
          for (hiIdx <- (base + half) until math.min(base + block, vdotCpaWidth)) {
            gNext(hiIdx) = gCur(hiIdx) | (pCur(hiIdx) & gCur(loIdx))
            if (step < vdotCpaSteps - 1) {
              pNext(hiIdx) = pCur(hiIdx) & pCur(loIdx)
            }
          }
        }
      }
      (pNext.toIndexedSeq, gNext.toIndexedSeq)
  }

  private val vdotLowBits  = (0 until vdotCpaStart).map(w => vdotS1Cols(w)(0)._1)
  private val vdotHighBits = Seq(vdotP0(0)) ++ (1 until vdotCpaWidth).map(i => vdotP0(i) ^ vdotGFinal(i - 1))
  private val vdotCarryCpa = vdotGFinal(vdotCpaWidth - 1)
  private val vdotAccHiM1  = vdotAccHiS1 - 1.U(vdotAccHiWidth.W)
  private val vdotAccHiP1  = vdotAccHiS1 + 1.U(vdotAccHiWidth.W)
  private val vdotHiIfCpa0 = Mux(vdotCarryCsa, vdotAccHiS1, vdotAccHiM1)
  private val vdotHiIfCpa1 = Mux(vdotCarryCsa, vdotAccHiP1, vdotAccHiS1)
  private val vdotSumHi    = Mux(vdotCarryCpa, vdotHiIfCpa1, vdotHiIfCpa0)
  private val vdotSum32S1  = Cat(vdotSumHi, Cat((vdotLowBits ++ vdotHighBits).reverse))
  private val vdotSum32S2  = RegEnable(vdotSum32S1, s1IsVDot)

  private val vdotResult = Cat(
    0.U(vdotClearWidth.W),
    vdotSum32S2
  )

  /**
    * [[typeMod]]'s in connection
    */
  typeMod.io.in.fuOpType := fuOpType
  typeMod.io.in.vsew := vsew
  typeMod.io.in.isReverse := isReverse
  typeMod.io.in.isExt := isExt
  typeMod.io.in.isDstMask := vecCtrl.isDstMask
  typeMod.io.in.isMove := isMove

  /**
    * In connection of [[vs2Split]], [[vs1Split]] and [[oldVdSplit]]
    */
  private val macInEn = io.in.valid && !inIsVDot
  vs2Split.io.inVecData   := Mux(macInEn, vs2, 0.U(dataWidth.W))
  vs1Split.io.inVecData   := Mux(macInEn, vs1, 0.U(dataWidth.W))
  oldVdSplit.io.inVecData := Mux(macInEn, oldVd, 0.U(dataWidth.W))

  /**
    * [[vimacs]]'s in connection
    */
  // Vec(vs2(31,0), vs2(63,32), vs2(95,64), vs2(127,96)) ==>
  // Vec(
  //   Cat(vs2(95,64),  vs2(31,0)),
  //   Cat(vs2(127,96), vs2(63,32)),
  // )
  private val vs2GroupedVec: Vec[UInt] = VecInit(vs2Split.io.outVec32b.zipWithIndex.groupBy(_._2 % 2).map(x => x._1 -> x._2.map(_._1)).values.map(x => Cat(x.reverse)).toSeq)
  private val vs1GroupedVec: Vec[UInt] = VecInit(vs1Split.io.outVec32b.zipWithIndex.groupBy(_._2 % 2).map(x => x._1 -> x._2.map(_._1)).values.map(x => Cat(x.reverse)).toSeq)

  private val vs2VecUsed: Vec[UInt] = Mux(widen, vs2GroupedVec, vs2Split.io.outVec64b)
  private val vs1VecUsed: Vec[UInt] = Mux(widen, vs1GroupedVec, vs1Split.io.outVec64b)
  private val oldVdVecUsed: Vec[UInt] = WireInit(oldVdSplit.io.outVec64b)

  vimacs.zipWithIndex.foreach {
    case (mod, i) =>
      mod.io.fire        := macInEn
      mod.io.info.vm     := vm
      mod.io.info.ma     := vma
      mod.io.info.ta     := vta
      mod.io.info.vlmul  := vlmul
      mod.io.info.vl     := srcVConfig.vl
      mod.io.info.vstart := vstart
      mod.io.info.uopIdx := vuopIdx
      mod.io.info.vxrm   := vxrm
      mod.io.srcType(0)  := typeMod.io.out.vs2Type
      mod.io.srcType(1)  := typeMod.io.out.vs1Type
      mod.io.vdType      := typeMod.io.out.vdType
      mod.io.vs1         := vs1VecUsed(i)
      mod.io.vs2         := Mux(!exchangeVs2Vd, vs2VecUsed(i), oldVdVecUsed(i))
      mod.io.oldVd       := Mux(!exchangeVs2Vd, oldVdVecUsed(i), vs2VecUsed(i))
      mod.io.highHalf    := VimacOpcode.highHalf(opcode)
      mod.io.isMacc      := VimacOpcode.isMacc(opcode)
      mod.io.isSub       := VimacOpcode.isSub(opcode)
      mod.io.widen       := widen
      mod.io.isFixP      := VimacOpcode.isFixP(opcode)
  }

  /**
    * [[mgu]]'s in connection
    */
  private val outIsVDot = VDotType.isVDot(outCtrl.fuOpType)
  private val outVd = Cat(vimacs.reverse.map(_.io.vd))
  private val outFormat = VimacType.getFormat(outCtrl.fuOpType)
  private val outWiden = outFormat === VimacType.FMT.VVW
  private val outVxsat = Cat(vimacs.reverse.map(_.io.vxsat))

  private val outEew = Mux(outWiden, outVecCtrl.vsew + 1.U, outVecCtrl.vsew)
  mgu.io.in.vd := outVd
  mgu.io.in.oldVd := outOldVd
  mgu.io.in.mask := outSrcMask
  mgu.io.in.info.ta := outVecCtrl.vta
  mgu.io.in.info.ma := outVecCtrl.vma
  mgu.io.in.info.vl := outVl
  mgu.io.in.info.vlmul := outVecCtrl.vlmul
  mgu.io.in.info.valid := io.out.valid && !outIsVDot
  mgu.io.in.info.vstart := outVecCtrl.vstart
  mgu.io.in.info.eew := outEew
  mgu.io.in.info.vsew := outVecCtrl.vsew
  mgu.io.in.info.vdIdx := outVecCtrl.vuopIdx
  mgu.io.in.info.narrow := 0.B
  mgu.io.in.info.dstMask := 0.B
  mgu.io.in.isIndexedVls := false.B

  // CIE2026 vdot.vv / vdotacc.vv / vdot16.vv / vdot16acc.vv bypass normal element-wise
  // MGU result because they produce a single INT32 reduction result in vd[31:0] with vd[127:32] = 0.
  // Dynamic legality contract (vill, vstart != 0, vm == 0, reg misalignment caught at Decode):
  //   8-term  (vdot.vv / vdotacc.vv)     : SEW == e8, LMUL in {m1, mf2}, vl >= 8
  //   16-term (vdot16.vv / vdot16acc.vv) : SEW == e8, LMUL == m1,        vl >= 16
  private val outIsVDot16 = VDotType.isVDot16(outCtrl.fuOpType)
  private val outVDotLmulLegal = Mux(
    outIsVDot16,
    outVecCtrl.vlmul === VLmul.m1,
    (outVecCtrl.vlmul === VLmul.m1) || (outVecCtrl.vlmul === VLmul.mf2)
  )
  private val outVDotMinVl = Mux(outIsVDot16, 16.U, 8.U)
  private val outVDotIllegal = (outVecCtrl.vsew =/= VSew.e8) || !outVDotLmulLegal || (outVl < outVDotMinVl)

  io.out.bits.res.data := Mux(
    outIsVDot,
    vdotResult,
    mgu.io.out.vd
  )

  io.out.bits.res.vxsat.get := Mux(
    outIsVDot,
    false.B,
    (outVxsat & mgu.io.out.active).orR
  )

  io.out.bits.ctrl.exceptionVec.get(ExceptionNO.illegalInstr) := Mux(
    outIsVDot,
    outVDotIllegal,
    mgu.io.out.illegal
  )
}

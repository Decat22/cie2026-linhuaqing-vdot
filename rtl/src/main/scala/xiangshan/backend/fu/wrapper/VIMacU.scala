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
  // CIE2026 vdot.vv + vdotacc.vv unified datapath:
  //   2-Stage Fused Baugh-Wooley + Delay-Balanced (TDM) Dadda
  //   Carry-Save Tree (with direct oldVd[31:0] CSA injection)
  //   + Single 29-bit Sklansky Parallel-Prefix CPA
  //
  // Architectural semantics for VLEN = 128, SEW = 8, LMUL in {m1, mf2}, vl >= 8:
  //   dot8 = sum(vs1[i] * vs2[i]), i = 0..7 (signed INT8 -> INT32)
  //   vdot.vv    : vd[31:0] = dot8,                           vd[127:32] = 0
  //   vdotacc.vv : vd[31:0] = (old_vd[31:0] + dot8) mod 2^32, vd[127:32] = 0
  //
  // Microarchitectural optimizations (aligned with CertainLatency(2)):
  //   1. Fuses 8x signed INT8 multipliers + 32-bit oldVd[31:0] accumulate
  //      into one unified 32-bit Baugh-Wooley CSA array (global constant
  //      0xFFFC0800 = 2^32 - 2^18 + 2^11), requiring only ONE final CPA.
  //   2. Stage 0 compresses cols 0..19 (8x8 Baugh-Wooley + 2^11 + acc[18:0])
  //      from height 65 -> 6 (cols 0..2 -> 1; 87 CSA FFs + 13 upper acc FFs);
  //      Stage 1 folds 0xFFFC0000 + acc[31:19], reduces height 6 -> 2, and
  //      completes with a single 29-bit Sklansky CPA (cols 3..31).
  //   3. Bidirectional power gating: single-operand multiplicative gating
  //      freezes vdot CSA tree on non-VDOT ops, and !inIsVDot gates VIMac64b.
  // ==========================================================

  private val vdotTerms = 8
  private val vdotClearWidth = dataWidth - 32
  require(latency == 2, s"vdot/vdotacc 2-stage CSA pipeline expects latency == 2, got $latency")
  private val inIsVDot    = io.in.valid && VDotType.isVDot(fuOpType)
  private val inIsVDotAcc = io.in.valid && VDotType.isVDotAcc(fuOpType)
  private val s1IsVDot    = RegNext(inIsVDot, false.B)

  private val vdotA     = (0 until vdotTerms).map(m => Mux(inIsVDot, vs1(8 * m + 7, 8 * m), 0.U(8.W)))
  private val vdotB     = (0 until vdotTerms).map(m => vs2(8 * m + 7, 8 * m))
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
            nxt(w + 1) += ((co, math.max(dt, dc) + 2))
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

  private val vdotS0Width = 20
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
  vdotS0Init(11) += ((true.B, 0))
  for (w <- 0 until 19) {
    vdotS0Init(w) += ((vdotAccIn(w), 1))
  }

  private val vdotS0Cols = Seq(63, 42, 28, 19, 13, 9, 6).zipWithIndex.foldLeft(vdotS0Init.map(_.toSeq)) {
    case (cols, (th, idx)) => vdotDaddaStep(cols, vdotS0Width, th, math.min(idx, 3))
  }

  private val vdotS0Flat: Seq[Bool] = vdotS0Cols.toSeq.flatMap(_.map(_._1))
  private val vdotS1Bus   = RegEnable(Cat(vdotS0Flat.reverse), inIsVDot)
  private val vdotAccHiS1 = RegEnable(vdotAccIn(31, 19), inIsVDot)

  private val vdotS1Width = 32
  private val vdotS1Init = Array.fill(vdotS1Width)(scala.collection.mutable.ArrayBuffer.empty[(Bool, Int)])
  private var vdotBusOffset = 0
  for (w <- 0 until vdotS0Width) {
    val colLen = vdotS0Cols(w).length
    for (k <- 0 until colLen) {
      vdotS1Init(w) += ((vdotS1Bus(vdotBusOffset + k), 0))
    }
    vdotBusOffset += colLen
  }
  for (w <- 19 until 32) {
    vdotS1Init(w) += ((vdotAccHiS1(w - 19), 0))
  }
  for (w <- 18 until 32) {
    vdotS1Init(w) += ((true.B, 0))
  }

  private val vdotS1Cols = Seq(4, 3, 2).foldLeft(vdotS1Init.map(_.toSeq)) {
    case (cols, th) => vdotDaddaStep(cols, vdotS1Width, th, if (th == 2) 3 else 0)
  }

  // Columns 0..2 are already single-bit final sums; run 29-bit Sklansky prefix CPA on columns 3..31
  private val vdotCpaStart = 3
  private val vdotCpaWidth = vdotS1Width - vdotCpaStart
  private val vdotX = (vdotCpaStart until vdotS1Width).map(w => if (vdotS1Cols(w).nonEmpty) vdotS1Cols(w)(0)._1 else false.B)
  private val vdotY = (vdotCpaStart until vdotS1Width).map(w => if (vdotS1Cols(w).length >= 2) vdotS1Cols(w)(1)._1 else false.B)

  private val vdotP0 = (0 until vdotCpaWidth).map(i => vdotX(i) ^ vdotY(i))
  private val vdotG0 = (0 until vdotCpaWidth).map(i => vdotX(i) & vdotY(i))
  private val (_, vdotGFinal) = (0 until 5).foldLeft((vdotP0, vdotG0)) {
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
            if (step < 4) {
              pNext(hiIdx) = pCur(hiIdx) & pCur(loIdx)
            }
          }
        }
      }
      (pNext.toIndexedSeq, gNext.toIndexedSeq)
  }

  private val vdotLowBits  = (0 until vdotCpaStart).map(w => vdotS1Cols(w)(0)._1)
  private val vdotHighBits = Seq(vdotP0(0)) ++ (1 until vdotCpaWidth).map(i => vdotP0(i) ^ vdotGFinal(i - 1))
  private val vdotSum32S1  = Cat((vdotLowBits ++ vdotHighBits).reverse)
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
  vs2Split.io.inVecData := vs2
  vs1Split.io.inVecData := vs1
  oldVdSplit.io.inVecData := oldVd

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
      mod.io.fire        := io.in.valid && !inIsVDot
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
  mgu.io.in.info.valid := io.out.valid
  mgu.io.in.info.vstart := outVecCtrl.vstart
  mgu.io.in.info.eew := outEew
  mgu.io.in.info.vsew := outVecCtrl.vsew
  mgu.io.in.info.vdIdx := outVecCtrl.vuopIdx
  mgu.io.in.info.narrow := 0.B
  mgu.io.in.info.dstMask := 0.B
  mgu.io.in.isIndexedVls := false.B

  // CIE2026 vdot.vv / vdotacc.vv bypass normal element-wise MGU result because
  // they produce a single INT32 reduction result in vd[31:0] with vd[127:32] = 0.
  // Dynamic legality contract: SEW == e8, LMUL in {m1, mf2}, vl >= 8
  // (vill, vstart != 0, vm == 0, and register misalignment are caught at Decode).
  private val outIsVDot = VDotType.isVDot(outCtrl.fuOpType)
  private val outVDotLmulLegal = (outVecCtrl.vlmul === VLmul.m1) || (outVecCtrl.vlmul === VLmul.mf2)
  private val outVDotIllegal = (outVecCtrl.vsew =/= VSew.e8) || !outVDotLmulLegal || (outVl < 8.U)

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

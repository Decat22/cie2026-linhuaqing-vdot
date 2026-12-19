package xiangshan.backend.fu.wrapper

import org.chipsalliance.cde.config.Parameters
import chisel3._
import chisel3.util._
import utility.XSError
import xiangshan.backend.fu.FuConfig
import xiangshan.backend.fu.vector.Bundles.VSew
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
  // CIE2026 vdot.vv datapath (2-stage balanced pipeline + operand gating)
  //
  // Official semantics for VLEN = 128, SEW = 8:
  //   use only the LOW 8 signed INT8 elements from vs1
  //   use only the LOW 8 signed INT8 elements from vs2
  //
  // result = sum(vs1[i] * vs2[i]), i = 0..7
  //
  // Source bytes [127:64] are intentionally ignored.
  // The maximum positive result is 8 * (-128 * -128) = 131072,
  // which requires 19 signed bits. The architectural result is
  // written as signed INT32 in vd[31:0], with vd[dataWidth-1:32] cleared.
  //
  // Pipeline partitioning (aligned with VimacCfg CertainLatency(2)):
  //   Stage 0: operand-gated 8x signed INT8 multipliers -> 8x 16-bit product regs
  //   Stage 1: 3-level balanced reduction tree (16->17->18->19 bit) -> 19-bit sum reg
  //   Output : sign-extend 19->32 bit and zero-pad upper (dataWidth - 32) bits
  //
  // Compared to a single-stage combinational block + 128-bit SNReg(2), this
  // splits the critical path across both pipeline stages, suppresses spurious
  // switching on non-VDOT ops, and eliminates redundant zero/sign-ext registers.
  // ==========================================================

  private val vdotTerms = 8
  private val vdotClearWidth = dataWidth - 32
  require(latency == 2, s"vdot 2-stage pipeline expects latency == 2, got $latency")
  private val inIsVDot = io.in.valid && VDotType.isVDot(fuOpType)
  private val s1IsVDot = RegNext(inIsVDot, false.B)

  // Stage 0: operand isolation + 8 signed INT8 x INT8 multipliers
  private val vdotProductsS0 = (0 until vdotTerms).map { i =>
    val a = Mux(inIsVDot, vs1(8 * i + 7, 8 * i), 0.U(8.W)).asSInt
    val b = Mux(inIsVDot, vs2(8 * i + 7, 8 * i), 0.U(8.W)).asSInt
    a * b
  }

  private val vdotProductsS1 = VecInit(vdotProductsS0.map(p => RegEnable(p, inIsVDot)))

  // Stage 1: 3-level balanced reduction tree (16 -> 17 -> 18 -> 19 signed bits)
  private val vdotSumL1 = (0 until 4).map { i =>
    vdotProductsS1(2 * i) +& vdotProductsS1(2 * i + 1)
  }

  private val vdotSumL2 = (0 until 2).map { i =>
    vdotSumL1(2 * i) +& vdotSumL1(2 * i + 1)
  }

  private val vdotSumS1 = vdotSumL2(0) +& vdotSumL2(1)
  private val vdotSumS2 = RegEnable(vdotSumS1, s1IsVDot)

  // Output formatting: sign-extend 19-bit sum to 32-bit, zero-pad upper bits
  private val vdotSum32 = Wire(SInt(32.W))
  vdotSum32 := vdotSumS2

  private val vdotResult = Cat(
    0.U(vdotClearWidth.W),
    vdotSum32.asUInt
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
      mod.io.fire        := io.in.valid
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

  // CIE2026 vdot.vv bypasses normal element-wise MGU result because
  // it produces one INT32 reduction result rather than an SEW=8 vector.
  private val outIsVDot = VDotType.isVDot(outCtrl.fuOpType)
  private val outVDotIllegal = outVecCtrl.vsew =/= VSew.e8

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

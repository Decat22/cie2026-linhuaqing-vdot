`timescale 1ns/1ps
module tb_vdot_booth;
 reg clk=0,rst_n=0,in_is_vdot=0,in_is_vdotacc=0;
 reg [127:0] vs1=0,vs2=0,old_vd=0;
 wire [127:0] vd8,vd16;
 vdot_booth #(.LANES(8)) d8(clk,rst_n,in_is_vdot,in_is_vdotacc,vs1,vs2,old_vd,vd8);
 vdot_booth #(.LANES(16)) d16(clk,rst_n,in_is_vdot,in_is_vdotacc,vs1,vs2,old_vd,vd16);
 always #5 clk=~clk;
 integer n,l,seed=32'h1c2b3a49,checks=0;
 reg pending=0;
 reg [31:0] expect8=0,expect16=0, calc8,calc16;
 reg signed [7:0] aa,bb;
 reg signed [31:0] s8,s16;
 reg [31:0] out8hold=0,out16hold=0;
 task cycle;
  begin
   @(posedge clk);
   if (pending) begin
    #1;
    if (vd8 !== {96'b0,expect8} || vd16 !== {96'b0,expect16}) begin
     $display("FAIL check=%0d vd8=%h exp8=%h vd16=%h exp16=%h",checks,vd8,expect8,vd16,expect16); $fatal(1);
    end
    checks=checks+1;
    out8hold=expect8; out16hold=expect16;
   end else if (checks > 0) begin
    #1;
    if (vd8 !== {96'b0,out8hold} || vd16 !== {96'b0,out16hold}) begin
     $display("FAIL hold check=%0d vd8=%h vd16=%h",checks,vd8,vd16); $fatal(1);
    end
   end
   @(negedge clk);
   pending = rst_n && in_is_vdot;
   if (pending) begin
    s8=0; s16=0;
    for(l=0;l<16;l=l+1) begin
     aa=$signed(vs1[l*8 +: 8]); bb=$signed(vs2[l*8 +: 8]);
     if(l<8) s8=s8+aa*bb;
     s16=s16+aa*bb;
    end
    calc8=(in_is_vdotacc ? old_vd[31:0] : 0)+s8;
    calc16=(in_is_vdotacc ? old_vd[31:0] : 0)+s16;
    expect8=calc8; expect16=calc16;
   end
   if (!rst_n) pending=0;
  end
 endtask
 initial begin
  // Reset, then directed extremes and 15,000 random cycles with bubbles.
  repeat(2) cycle(); rst_n=1;
  for(n=0;n<15000;n=n+1) begin
   in_is_vdot=($random(seed)%5)!=0;
   in_is_vdotacc=($random(seed)&1)!=0;
   for(l=0;l<16;l=l+1) begin
    vs1[l*8 +: 8]=$random(seed); vs2[l*8 +: 8]=$random(seed);
   end
   old_vd=$random(seed); old_vd[31:0]=$random(seed);
   if(n<4) begin
    in_is_vdot=1; in_is_vdotacc=1; old_vd[31:0]=32'hfffffff0;
    vs1={16{8'h80}}; vs2={16{n[0]?8'h80:8'h7f}};
   end
   cycle();
  end
  in_is_vdot=0; cycle(); cycle();
  $display("PASS: %0d outputs checked (8 and 16 lanes)",checks); $finish;
 end
endmodule

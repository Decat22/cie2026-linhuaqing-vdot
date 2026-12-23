// extract_fa uses X for carry and Y for sum. A zero third input denotes an HA.
(* techmap_celltype = "$fa" *)
module map_fa #(parameter WIDTH=1, parameter [WIDTH-1:0] _TECHMAP_CONSTMSK_C_=0,
                parameter [WIDTH-1:0] _TECHMAP_CONSTVAL_C_=0)
    (input [WIDTH-1:0] A, B, C, output [WIDTH-1:0] X, Y);
    genvar i;
    generate for (i=0; i<WIDTH; i=i+1) begin : bits
        if (_TECHMAP_CONSTMSK_C_[i] && !_TECHMAP_CONSTVAL_C_[i]) begin : ha
            HA_X1 add(.A(A[i]), .B(B[i]), .CO(X[i]), .S(Y[i]));
        end else begin : fa
            FA_X1 add(.A(A[i]), .B(B[i]), .CI(C[i]), .CO(X[i]), .S(Y[i]));
        end
    end endgenerate
endmodule

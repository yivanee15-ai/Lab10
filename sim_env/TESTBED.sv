`timescale 1ns/1ps
`include "INF.sv"
`include "Usertype.sv"
`include "pseudo_DRAM.sv"
`include "PATTERN.sv"
`ifdef WITH_CHECKER
`include "CHECKER.sv"
`endif
`include "QME.sv"

module TESTBED;
  parameter real CYCLE = 15.0;
  logic clk;
  INF inf();
  initial clk = 0;
  always #(CYCLE/2.0) clk = ~clk;
  QME         u_qme  (.clk(clk), .inf(inf.QME));
  pseudo_DRAM u_dram (.clk(clk), .inf(inf.DRAM));
  PATTERN     u_pat  (.clk(clk), .inf(inf.PATTERN));
`ifdef WITH_CHECKER
  Checker     u_chk  (.clk(clk), .inf(inf.CHECKER));
`endif
  final if (u_dram.errors != 0) $display("[DRAM-CHECK] %0d protocol problems seen by the stand-in DRAM", u_dram.errors);
endmodule

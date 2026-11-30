/*
++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
NYCU Institute of Electronic
2026 Fall IC Design Laboratory 
Lab10: SystemVerilog Coverage & Assertion 
File Name   : TESTBED.sv
Module Name : TESTBED
Release version : v1.0 (Release Date: Nov-2026)
Author : Li-Hsun Hsu
//   Copyright (c) 2026, OASIS Lab
//   All Right Reserved
++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
*/

`timescale 1ns/1ps
`define CYCLE_TIME 15.0

// The memory setting of every round.  pseudo_DRAM.sv switches a few rounds of
// ./01_run to the setting those rounds need.
`define DRAM_LATENCY 30
`define DRAM_STALL   0
`define DRAM_WSTALL  0

`ifdef ASSERT
  `define DRAM_STRICTNESS 0
  `define DRAM_FILE ""
`else
  `define DRAM_STRICTNESS 1
  `define DRAM_FILE "../00_TESTBED/DRAM/dram.dat"
`endif

`include "Usertype.sv"
`include "INF.sv"
`include "../00_TESTBED/pseudo_DRAM.sv"

`ifdef RTL
  `include "QME.sv"
  `include "PATTERN.sv"
  `include "CHECKER.sv"
`elsif COV
  `include "TA_QME.sv"
  `include "PATTERN.sv"
  `include "CHECKER.sv"
`elsif ASSERT
  `include "TA_QME.sv"
  `include "TA_PATTERN.sv"
  `include "CHECKER.sv"
`endif

module TESTBED;

parameter simulation_cycle = `CYCLE_TIME;
  reg  SystemClock;

  INF             inf(SystemClock);
  PATTERN         test_p(.clk(SystemClock), .inf(inf));
  pseudo_DRAM     #(.DRAM_IMAGE(`DRAM_FILE),
                    .DRAM_R_LATENCY(`DRAM_LATENCY),
                    .DRAM_B_LATENCY(`DRAM_LATENCY),
                    .DRAM_W_STALL(`DRAM_WSTALL),
                    .DRAM_AR_AW_STALL(`DRAM_STALL),
                    .DRAM_REORDER(0),
                    .DRAM_SEED(1),
                    .DRAM_MAXOUT(8),
                    .DRAM_STRICT(`DRAM_STRICTNESS))
                  dram_r(.clk(SystemClock), .inf(inf));
  CHECKER         checker_p(.clk(SystemClock), .inf(inf));
  QME             dut_p(.clk(SystemClock), .inf(inf));

 //------ Generate Clock ------------
  initial begin
    SystemClock = 0;
	#30
    forever begin
      #(simulation_cycle/2.0)
        SystemClock = ~SystemClock;
    end
  end

//------ Dump FSDB File ------------
initial begin
  $fsdbDumpfile("QME.fsdb");
  $fsdbDumpvars(0,"+all");
  $fsdbDumpSVA;
end

//------ Coverage time limit ------------
// The coverage round has to reach every goal inside COV_TIME_LIMIT ns of
// simulated time.  The number is the one $finish reports.
`ifdef COV
localparam real COV_TIME_LIMIT = 12000000.0;
final begin
  if ($realtime > COV_TIME_LIMIT)
    $display("COVERAGE TIME %0.0f ns : over the %0.0f ns limit",
             $realtime, COV_TIME_LIMIT);
  else
    $display("COVERAGE TIME %0.0f ns : within the %0.0f ns limit",
             $realtime, COV_TIME_LIMIT);
end
`endif

endmodule

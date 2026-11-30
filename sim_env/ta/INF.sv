/*
++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
NYCU Institute of Electronic
2026 Fall IC Design Laboratory 
Lab09: SystemVerilog Design and Verification 
File Name   : INF.sv
Module Name : INF
Release version : v1.0 (Release Date: Nov-2026)
Author : Li-Hsun Hsu
//   Copyright (c) 2026, OASIS Lab
//   All Right Reserved
++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
*/

interface INF(input logic clk);
    import  usertype::*;

    logic rst_n;

    // QME.sv INPUT from PATTERN
    logic in_valid_action;
    logic in_valid_date;
    logic in_valid_team;      // Match and Query drive this twice: Home then Away
    logic in_valid_option;
    Data  D;

    // QME.sv OUTPUT TO PATTERN
    logic         out_valid;
    logic         complete;
    Warn_Msg      warn_msg;
    logic [127:0] out_info;

    // QME to DRAM
    logic [1:0]   AR_ID;
    logic [16:0]  AR_ADDR;
    logic [7:0]   AR_LEN;
    logic [2:0]   AR_SIZE;
    logic [1:0]   AR_BURST;
    logic         AR_VALID;
    logic         R_READY;
    logic [1:0]   AW_ID;
    logic [16:0]  AW_ADDR;
    logic [7:0]   AW_LEN;
    logic [2:0]   AW_SIZE;
    logic [1:0]   AW_BURST;
    logic         AW_VALID;
    logic [127:0] W_DATA;
    logic [15:0]  W_STRB;
    logic         W_LAST;
    logic         W_VALID;
    logic         B_READY;

    // DRAM to QME
    logic         AR_READY;
    logic [1:0]   R_ID;
    logic [127:0] R_DATA;
    logic [1:0]   R_RESP;
    logic         R_LAST;
    logic         R_VALID;
    logic         AW_READY;
    logic         W_READY;
    logic [1:0]   B_ID;
    logic [1:0]   B_RESP;
    logic         B_VALID;

    modport PATTERN(
        input  out_valid, complete, warn_msg, out_info,
               AR_ID, AR_ADDR, AR_LEN, AR_SIZE, AR_BURST, AR_VALID, AR_READY,
               R_ID, R_DATA, R_RESP, R_LAST, R_VALID, R_READY,
               AW_ID, AW_ADDR, AW_LEN, AW_SIZE, AW_BURST, AW_VALID, AW_READY,
               W_DATA, W_STRB, W_LAST, W_VALID, W_READY,
               B_ID, B_RESP, B_VALID, B_READY,
        output rst_n, in_valid_action, in_valid_date, in_valid_team,
               in_valid_option, D
    );

    modport DRAM(
        input  rst_n,
               AR_ID, AR_ADDR, AR_LEN, AR_SIZE, AR_BURST, AR_VALID, R_READY,
               AW_ID, AW_ADDR, AW_LEN, AW_SIZE, AW_BURST, AW_VALID,
               W_DATA, W_STRB, W_LAST, W_VALID, B_READY,
        output AR_READY, R_ID, R_DATA, R_RESP, R_LAST, R_VALID,
               AW_READY, W_READY, B_ID, B_RESP, B_VALID
    );

    modport QME(
        input  rst_n, in_valid_action, in_valid_date, in_valid_team,
               in_valid_option, D,
               AR_READY, R_ID, R_DATA, R_RESP, R_LAST, R_VALID,
               AW_READY, W_READY, B_ID, B_RESP, B_VALID,
        output out_valid, complete, warn_msg, out_info,
               AR_ID, AR_ADDR, AR_LEN, AR_SIZE, AR_BURST, AR_VALID, R_READY,
               AW_ID, AW_ADDR, AW_LEN, AW_SIZE, AW_BURST, AW_VALID,
               W_DATA, W_STRB, W_LAST, W_VALID, B_READY
    );

    modport CHECKER(
        input  rst_n, in_valid_action, in_valid_date, in_valid_team,
               in_valid_option, D,
               out_valid, complete, warn_msg, out_info,
               AR_ID, AR_ADDR, AR_LEN, AR_SIZE, AR_BURST, AR_VALID, AR_READY,
               R_ID, R_DATA, R_RESP, R_LAST, R_VALID, R_READY,
               AW_ID, AW_ADDR, AW_LEN, AW_SIZE, AW_BURST, AW_VALID, AW_READY,
               W_DATA, W_STRB, W_LAST, W_VALID, W_READY,
               B_ID, B_RESP, B_VALID, B_READY
    );

endinterface //INF()

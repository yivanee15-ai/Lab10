/*
++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
NYCU Institute of Electronic
2026 Fall IC Design Laboratory 
Lab09: SystemVerilog Design and Verification 
File Name   : Usertype.sv
Module Name : usertype
Release version : v1.0 (Release Date: Nov-2026)
Author : Li-Hsun Hsu
//   Copyright (c) 2026, OASIS Lab
//   All Right Reserved
++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
*/

`ifndef QME_USERTYPE_SV
`define QME_USERTYPE_SV

package usertype;

typedef logic [8:0] Data;   // the single command payload bus

typedef enum logic [1:0] { Build_Team = 2'd0,
                           Training   = 2'd1,
                           Match      = 2'd2,
                           Query      = 2'd3
                           } Action ;   // in_valid_action carries D[1:0]

typedef enum logic [1:0] { TypeA = 2'd0,   // balanced
                           TypeB = 2'd1,   // catch-up
                           TypeC = 2'd2,   // floor
                           TypeD = 2'd3    // diminishing
                           } Train_Type ;   // in_valid_option carries D[3:2]

typedef enum logic [1:0] { Easy      = 2'd0,   // Exp threshold  2048
                           Normal    = 2'd1,   // Exp threshold  8192
                           Hard      = 2'd2,   // Exp threshold 16384
                           ModeRsvd3 = 2'd3    // reserved -> Option_Warn
                           } Train_Mode ;   // in_valid_option carries D[1:0]

typedef enum logic [2:0] { No_Warn         = 3'd0,
                           Date_Warn       = 3'd1,   // Query: DeltaDays > 90
                           Team_Warn       = 3'd2,   // Match/Query: Home == Away
                           Roster_Warn     = 3'd3,   // Build Team: under seven starters
                           Option_Warn     = 3'd4,   // Training: Slot 7 or Train_Mode 3
                           Exp_Warn        = 3'd5,   // Training: Exp below the threshold
                                                     // 3'd6 unused
                           Saturation_Warn = 3'd7    // clamped, still commits
                           } Warn_Msg ;

//################################################## Don't revise the code above

//#################################
// Type your user define type here
//#################################

//################################################## Don't revise the code below
endpackage
import usertype::*; //import usertype into $unit

`endif

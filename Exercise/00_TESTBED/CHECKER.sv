// ============================================================================
// Lab10 CHECKER : cover groups (10 items of the specification) and 14 assertions
//  - every assertion prints "Assertion X is violated" and stops the simulation (first violation only)
//  - assertions are not checked while rst_n is low
//  - cycle numbers are counted at the rising edge; values are the ones sampled by that edge
// ============================================================================
`include "Usertype.sv"
module CHECKER(input clk, INF.CHECKER inf);
import usertype::*;

  // ------------------------------------------------------------------ constants
  localparam int GAP_MIN = 2;      // legal distance (cycles) between two input valids of one command
  localparam int GAP_MAX = 6;      //   (2..5 cycles after the previous valid, or 2..5 idle cycles in between)
  localparam logic [1:0] ACT_BUILD = 2'd0, ACT_TRAIN = 2'd1, ACT_MATCH = 2'd2, ACT_QUERY = 2'd3;

  // ------------------------------------------------------------------ local copies of the interface
  logic va, vd, vt, vo, ov;
  assign va = inf.in_valid_action;
  assign vd = inf.in_valid_date;
  assign vt = inf.in_valid_team;
  assign vo = inf.in_valid_option;
  assign ov = inf.out_valid;

  // ------------------------------------------------------------------ cover groups
`ifndef VERILATOR
  // 1. Action
  covergroup cg_action with function sample(logic [1:0] a);
    option.per_instance = 1;
    cp_act : coverpoint a { bins act_b[] = {[0:3]}; option.at_least = 200; }
    // 6. transitions Build_Team..Query => Build_Team..Query
    cp_trn : coverpoint a { bins trn_b[] = ([0:3] => [0:3]); option.at_least = 200; }
  endgroup

  // 2,3,4. Train_Type, Train_Mode, Slot x Type x Mode
  covergroup cg_option with function sample(logic [2:0] slot, logic [1:0] ttype, logic [1:0] tmode);
    option.per_instance = 1;
    cp_type : coverpoint ttype { bins ty_b[] = {[0:3]}; option.at_least = 200; }
    cp_mode : coverpoint tmode { bins mo_b[] = {[0:2]}; option.at_least = 200; }
    cp_slot : coverpoint slot  { bins sl_b[] = {[0:6]}; option.at_least = 20; }
    cp_type2: coverpoint ttype { bins ty2_b[] = {[0:3]}; option.at_least = 20; }
    cp_mode2: coverpoint tmode { bins mo2_b[] = {[0:2]}; option.at_least = 20; }
    cx_opt  : cross cp_slot, cp_type2, cp_mode2 { option.at_least = 20; }
  endgroup

  // 5. warn_msg
  covergroup cg_warn with function sample(logic [2:0] w);
    option.per_instance = 1;
    cp_warn : coverpoint w {
      bins w_no = {3'b000}; bins w_date = {3'b001}; bins w_team = {3'b010}; bins w_roster = {3'b011};
      bins w_opt = {3'b100}; bins w_exp = {3'b101}; bins w_sat = {3'b111};
      option.at_least = 20;
    }
  endgroup

  // 7. Attack / Defense / Speed written back by a completed Training
  covergroup cg_attr with function sample(logic [15:0] atk, logic [15:0] dfn, logic [15:0] spd);
    option.per_instance = 1;
    cp_atk : coverpoint atk { option.auto_bin_max = 32; option.at_least = 3; }
    cp_dfn : coverpoint dfn { option.auto_bin_max = 32; option.at_least = 3; }
    cp_spd : coverpoint spd { option.auto_bin_max = 32; option.at_least = 3; }
  endgroup

  // 8. (Home, Away) x result of a completed Match
  covergroup cg_match with function sample(logic [1:0] home, logic [1:0] away, logic [1:0] res);
    option.per_instance = 1;
    cp_home : coverpoint home { bins h_b[] = {[0:3]}; }
    cp_away : coverpoint away { bins a_b[] = {[0:3]}; }
    cp_res  : coverpoint res  { bins r_b[] = {[0:2]}; }
    cx_match : cross cp_home, cp_away, cp_res {
      option.at_least = 20;
      ignore_bins same0 = binsof(cp_home) intersect {0} && binsof(cp_away) intersect {0};
      ignore_bins same1 = binsof(cp_home) intersect {1} && binsof(cp_away) intersect {1};
      ignore_bins same2 = binsof(cp_home) intersect {2} && binsof(cp_away) intersect {2};
      ignore_bins same3 = binsof(cp_home) intersect {3} && binsof(cp_away) intersect {3};
    }
  endgroup

  // 9. every player of every team is chosen as a starter at least once
  covergroup cg_roster with function sample(logic [1:0] team, logic [3:0] pid);
    option.per_instance = 1;
    cp_team : coverpoint team { bins t_b[] = {[0:3]}; }
    cp_pid  : coverpoint pid  { bins p_b[] = {[0:15]}; }
    cx_roster : cross cp_team, cp_pid { option.at_least = 1; }
  endgroup

  // 10. DeltaDays of Query  (cat: 0 = 0 days, 1 = 1..89, 2 = 90, 3 = more than 90 (Date_Warn), 4 = cross-year)
  covergroup cg_delta with function sample(logic [2:0] cat);
    option.per_instance = 1;
    cp_delta : coverpoint cat {
      bins d_zero = {0}; bins d_1_89 = {1}; bins d_90 = {2}; bins d_gt90 = {3}; bins d_cross_year = {4};
      option.at_least = 20;
    }
  endgroup

  cg_action cg_act_i = new();
  cg_option cg_opt_i = new();
  cg_warn   cg_wrn_i = new();
  cg_attr   cg_atr_i = new();
  cg_match  cg_mat_i = new();
  cg_roster cg_ros_i = new();
  cg_delta  cg_dlt_i = new();
`endif

  // ------------------------------------------------------------------ shadow counters (Verilator has no covergroup)
`ifdef VERILATOR
  int sh_act [0:3]; int sh_trn [0:15]; int sh_typ [0:3]; int sh_mod [0:2]; int sh_cross [0:83];
  int sh_warn [0:7]; int sh_atk [0:31]; int sh_dfn [0:31]; int sh_spd [0:31]; int sh_mat [0:35];
  int sh_ros [0:63]; int sh_dlt [0:4]; int sh_prev_act = -1;
  initial begin
    for (int i = 0; i < 4; i++) sh_act[i] = 0;   for (int i = 0; i < 16; i++) sh_trn[i] = 0;
    for (int i = 0; i < 4; i++) sh_typ[i] = 0;   for (int i = 0; i < 3; i++) sh_mod[i] = 0;
    for (int i = 0; i < 84; i++) sh_cross[i] = 0; for (int i = 0; i < 8; i++) sh_warn[i] = 0;
    for (int i = 0; i < 32; i++) begin sh_atk[i] = 0; sh_dfn[i] = 0; sh_spd[i] = 0; end
    for (int i = 0; i < 36; i++) sh_mat[i] = 0;  for (int i = 0; i < 64; i++) sh_ros[i] = 0;
    for (int i = 0; i < 5; i++) sh_dlt[i] = 0;
  end
  task automatic sh_miss(input string n, input int cnt, input int at_least, inout int missing);
    if (cnt < at_least) begin missing++; end
  endtask
  final begin
    int missing = 0, total = 0;
    for (int i = 0; i < 4; i++)  begin total++; if (sh_act[i] < 200) missing++; end
    for (int i = 0; i < 16; i++) begin total++; if (sh_trn[i] < 200) missing++; end
    for (int i = 0; i < 4; i++)  begin total++; if (sh_typ[i] < 200) missing++; end
    for (int i = 0; i < 3; i++)  begin total++; if (sh_mod[i] < 200) missing++; end
    for (int i = 0; i < 84; i++) begin total++; if (sh_cross[i] < 20) missing++; end
    for (int i = 0; i < 8; i++)  if (i != 6) begin total++; if (sh_warn[i] < 20) missing++; end
    for (int i = 0; i < 32; i++) begin total += 3; if (sh_atk[i] < 3) missing++; if (sh_dfn[i] < 3) missing++; if (sh_spd[i] < 3) missing++; end
    for (int i = 0; i < 36; i++) begin total++; if (sh_mat[i] < 20) missing++; end
    for (int i = 0; i < 64; i++) begin total++; if (sh_ros[i] < 1) missing++; end
    for (int i = 0; i < 5; i++)  begin total++; if (sh_dlt[i] < 20) missing++; end
    $display("[SHADOW-COV] bins=%0d missing=%0d", total, missing);
    if (missing != 0) begin
      for (int i = 0; i < 84; i++) if (sh_cross[i] < 20) $display("  cross[%0d] = %0d", i, sh_cross[i]);
      for (int i = 0; i < 36; i++) if (sh_mat[i] < 20) $display("  match[%0d] = %0d", i, sh_mat[i]);
      for (int i = 0; i < 64; i++) if (sh_ros[i] < 1) $display("  roster[%0d]", i);
      for (int i = 0; i < 8; i++) if (i != 6 && sh_warn[i] < 20) $display("  warn[%0d] = %0d", i, sh_warn[i]);
      for (int i = 0; i < 32; i++) begin
        if (sh_atk[i] < 3) $display("  atk bin %0d = %0d", i, sh_atk[i]);
        if (sh_dfn[i] < 3) $display("  dfn bin %0d = %0d", i, sh_dfn[i]);
        if (sh_spd[i] < 3) $display("  spd bin %0d = %0d", i, sh_spd[i]);
      end
      for (int i = 0; i < 5; i++) if (sh_dlt[i] < 20) $display("  delta bin %0d = %0d", i, sh_dlt[i]);
    end
  end
`endif

  // ------------------------------------------------------------------ assertion state
  bit        stopped = 0;
  task automatic viol(input int n);
    if (!stopped) begin
      stopped = 1;
      $display("Assertion %0d is violated", n);
      $finish;
    end
  endtask

  int        cyc = 0;
  bit        prev_ov = 0;
  int        rd_out = 0, wr_out = 0;                    // outstanding reads / writes
  bit        rd_act [0:3]; bit wr_act [0:3];             // active ARID / AWID
  bit        ar_pv, aw_pv, w_pv;                          // VALID && !READY in the previous cycle
  logic [1:0] ar_id_q, aw_id_q, ar_bur_q, aw_bur_q; logic [16:0] ar_addr_q, aw_addr_q; logic [7:0] ar_len_q, aw_len_q;
  logic [2:0] ar_siz_q, aw_siz_q; logic [127:0] w_data_q; logic [15:0] w_strb_q; bit w_last_q;
  int        wq_len [0:7]; int wq_n = 0; int w_beat = 0;  // accepted write bursts waiting for data
  // command sequencing
  typedef enum int {S_IDLE = 0, S_FIELDS = 1, S_AWAIT = 2} cmd_state_t;
  cmd_state_t st = S_IDLE;
  int        exp_kind [0:2];                              // expected next valid: 1 date, 2 team, 3 option
  int        exp_n = 0, exp_i = 0;
  int        last_valid_cyc = 0, out_cyc = 0; bit seen_out = 0;
  // fields captured for the cover groups
  logic [1:0] cur_act = 0; logic [1:0] f_team0 = 0, f_team1 = 0; int f_nteam = 0; logic [3:0] f_qmonth = 0;
  int        md [0:11] = '{31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};

`ifdef GAPSTAT
  int gmin7 = 999, gmax7 = 0, gmin8 = 999, gmax8 = 0;
  final $display("GAPSTAT field_gap min=%0d max=%0d out_to_action min=%0d max=%0d", gmin7, gmax7, gmin8, gmax8);
`endif
  // per-cycle condition flags
  bit c1, c2, c3, c4, c5, c6, c7, c8, c9, c10, c11, c12, c13, c14;
  bit any_valid, first_in_cmd;
  int d_gap, nvalid;
  logic [3:0] dmon; logic [4:0] dday;
  logic [127:0] oi;

  always @(posedge clk or negedge inf.rst_n) begin
    if (inf.rst_n !== 1'b1) begin
      prev_ov = 0; rd_out = 0; wr_out = 0; ar_pv = 0; aw_pv = 0; w_pv = 0; wq_n = 0; w_beat = 0;
      for (int i = 0; i < 4; i++) begin rd_act[i] = 0; wr_act[i] = 0; end
      st = S_IDLE; seen_out = 0; exp_n = 0; exp_i = 0; cyc = 0;
    end else begin
      cyc++;
      oi = inf.out_info;
      any_valid = va | vd | vt | vo;
      nvalid = int'(va) + int'(vd) + int'(vt) + int'(vo);
      c1 = 0; c2 = 0; c3 = 0; c4 = 0; c5 = 0; c6 = 0; c7 = 0; c8 = 0; c9 = 0; c10 = 0; c11 = 0; c12 = 0; c13 = 0; c14 = 0;

      // ---- 1. out_valid is high for exactly one cycle
      c1 = ov && prev_ov;
      // ---- 2. complete, warn_msg and out_info are 0 while out_valid is low
      c2 = !ov && (inf.complete !== 1'b0 || inf.warn_msg !== 3'b000 || inf.out_info !== 128'b0);
      // ---- 3. out_info is 0 if complete is 0; complete is 1 iff warn_msg is No_Warn or Saturation_Warn
      if (ov) begin
        if (inf.complete === 1'b0 && inf.out_info !== 128'b0) c3 = 1;
        if (inf.complete !== ((inf.warn_msg === 3'b000) || (inf.warn_msg === 3'b111))) c3 = 1;
      end
      // ---- 4. all AXI transactions have completed before out_valid rises
      if (ov) c4 = (rd_out != 0) || (wr_out != 0) || (inf.AR_VALID === 1'b1) || (inf.AW_VALID === 1'b1);
      // ---- 5. input valids never overlap
      c5 = nvalid > 1;
      // ---- 6. no input valid while out_valid is high
      c6 = ov && any_valid;

      // ---- 7, 8, 9. command sequencing and spacing
      if (any_valid) begin
        case (st)
          S_IDLE: begin
            if (!va) c9 = 1;                                          // a field without its action
            else if (seen_out) begin
              d_gap = cyc - out_cyc; if (d_gap < GAP_MIN || d_gap > GAP_MAX) c8 = 1;
`ifdef GAPSTAT
              if (d_gap < gmin8) gmin8 = d_gap; if (d_gap > gmax8) gmax8 = d_gap;
`endif
            end
          end
          S_FIELDS: begin
            if (va) c9 = 1;                                           // previous command is missing a field
            else begin
              if ((exp_kind[exp_i] == 1 && !vd) || (exp_kind[exp_i] == 2 && !vt) || (exp_kind[exp_i] == 3 && !vo)) c9 = 1;   // wrong order
              else begin
                d_gap = cyc - last_valid_cyc; if (d_gap < GAP_MIN || d_gap > GAP_MAX) c7 = 1;
`ifdef GAPSTAT
                if (d_gap < gmin7) gmin7 = d_gap; if (d_gap > gmax7) gmax7 = d_gap;
`endif
              end
            end
          end
          default: begin                                              // all fields sent, waiting for out_valid
            if (va) c8 = 1;                                           // next operation before out_valid
            else c9 = 1;                                              // extra field
          end
        endcase
      end

      // ---- 10. the input date follows the calendar of a non-leap year
      if (vd) begin
        dmon = inf.D[8:5]; dday = inf.D[4:0];
        if (dmon < 1 || dmon > 12) c10 = 1;
        else if (dday < 1 || dday > md[dmon - 1]) c10 = 1;
      end

      // ---- 11. ARID / AWID are not reused while the transaction is active
      if (inf.AR_VALID === 1'b1 && inf.AR_READY === 1'b1 && rd_act[inf.AR_ID]) c11 = 1;
      if (inf.AW_VALID === 1'b1 && inf.AW_READY === 1'b1 && wr_act[inf.AW_ID]) c11 = 1;

      // ---- 12. VALID and payload are held until the handshake
      if (ar_pv && !(inf.AR_VALID === 1'b1 && inf.AR_ID === ar_id_q && inf.AR_ADDR === ar_addr_q && inf.AR_LEN === ar_len_q &&
                     inf.AR_SIZE === ar_siz_q && inf.AR_BURST === ar_bur_q)) c12 = 1;
      if (aw_pv && !(inf.AW_VALID === 1'b1 && inf.AW_ID === aw_id_q && inf.AW_ADDR === aw_addr_q && inf.AW_LEN === aw_len_q &&
                     inf.AW_SIZE === aw_siz_q && inf.AW_BURST === aw_bur_q)) c12 = 1;
      if (w_pv && !(inf.W_VALID === 1'b1 && inf.W_DATA === w_data_q && inf.W_STRB === w_strb_q && inf.W_LAST === w_last_q)) c12 = 1;

      // ---- 13. every AR / AW request is legal, W_STRB is all ones
      if (inf.AR_VALID === 1'b1 && (inf.AR_ADDR[3:0] !== 4'b0 || inf.AR_LEN > 8'd3 || inf.AR_SIZE !== 3'b100 || inf.AR_BURST !== 2'b01)) c13 = 1;
      if (inf.AW_VALID === 1'b1 && (inf.AW_ADDR[3:0] !== 4'b0 || inf.AW_LEN > 8'd3 || inf.AW_SIZE !== 3'b100 || inf.AW_BURST !== 2'b01)) c13 = 1;
      if (inf.W_VALID === 1'b1 && inf.W_STRB !== 16'hFFFF) c13 = 1;

      // ---- 14. write data follows the write address
      if (inf.W_VALID === 1'b1) begin
        if (wq_n == 0) c14 = 1;                                                  // no AW accepted in an earlier cycle
        else if (inf.W_LAST !== (w_beat == wq_len[0])) c14 = 1;                  // WLAST only on the last beat
      end

      if (c1)  viol(1);   if (c2)  viol(2);   if (c3)  viol(3);   if (c4)  viol(4);   if (c5)  viol(5);
      if (c6)  viol(6);   if (c7)  viol(7);   if (c8)  viol(8);   if (c9)  viol(9);   if (c10) viol(10);
      if (c11) viol(11);  if (c12) viol(12);  if (c13) viol(13);  if (c14) viol(14);

      // ================================================================ state update
      // ---- AXI bookkeeping (the cycle of a last R beat / B response still counts as active above)
      if (inf.R_VALID === 1'b1 && inf.R_READY === 1'b1 && inf.R_LAST === 1'b1) begin rd_act[inf.R_ID] = 0; rd_out--; end
      if (inf.B_VALID === 1'b1 && inf.B_READY === 1'b1) begin wr_act[inf.B_ID] = 0; wr_out--; end
      if (inf.AR_VALID === 1'b1 && inf.AR_READY === 1'b1) begin rd_act[inf.AR_ID] = 1; rd_out++; end
      if (inf.AW_VALID === 1'b1 && inf.AW_READY === 1'b1) begin
        wr_act[inf.AW_ID] = 1; wr_out++;
      end
      if (inf.W_VALID === 1'b1 && inf.W_READY === 1'b1 && wq_n > 0) begin
        if (w_beat == wq_len[0]) begin
          for (int i = 0; i < 7; i++) wq_len[i] = wq_len[i+1];
          wq_n--; w_beat = 0;
        end else w_beat++;
      end
      if (inf.AW_VALID === 1'b1 && inf.AW_READY === 1'b1 && wq_n < 8) begin wq_len[wq_n] = inf.AW_LEN; wq_n++; end
      ar_pv = (inf.AR_VALID === 1'b1) && (inf.AR_READY !== 1'b1);
      ar_id_q = inf.AR_ID; ar_addr_q = inf.AR_ADDR; ar_len_q = inf.AR_LEN; ar_siz_q = inf.AR_SIZE; ar_bur_q = inf.AR_BURST;
      aw_pv = (inf.AW_VALID === 1'b1) && (inf.AW_READY !== 1'b1);
      aw_id_q = inf.AW_ID; aw_addr_q = inf.AW_ADDR; aw_len_q = inf.AW_LEN; aw_siz_q = inf.AW_SIZE; aw_bur_q = inf.AW_BURST;
      w_pv = (inf.W_VALID === 1'b1) && (inf.W_READY !== 1'b1);
      w_data_q = inf.W_DATA; w_strb_q = inf.W_STRB; w_last_q = inf.W_LAST;

      // ---- command sequencing
      if (any_valid && nvalid == 1) begin
        if (va) begin
          cur_act = inf.D[1:0]; f_nteam = 0;
          case (inf.D[1:0])
            ACT_BUILD: begin exp_kind[0] = 2; exp_n = 1; end
            ACT_TRAIN: begin exp_kind[0] = 2; exp_kind[1] = 3; exp_n = 2; end
            default:   begin exp_kind[0] = 1; exp_kind[1] = 2; exp_kind[2] = 2; exp_n = 3; end
          endcase
          exp_i = 0; st = S_FIELDS;
        end else if (st == S_FIELDS) begin
          if (vt) begin if (f_nteam == 0) f_team0 = inf.D[1:0]; else f_team1 = inf.D[1:0]; f_nteam++; end
          if (vd) f_qmonth = inf.D[8:5];
          exp_i++;
          if (exp_i == exp_n) st = S_AWAIT;
        end
        last_valid_cyc = cyc;
      end
      if (ov) begin st = S_IDLE; out_cyc = cyc; seen_out = 1; end
      prev_ov = ov;

      // ---------------------------------------------------------------- coverage sampling
      if (va) begin
`ifndef VERILATOR
        cg_act_i.sample(inf.D[1:0]);
`else
        sh_act[inf.D[1:0]]++;
        if (sh_prev_act >= 0) sh_trn[sh_prev_act * 4 + int'(inf.D[1:0])]++;
        sh_prev_act = int'(inf.D[1:0]);
`endif
      end
      if (vo) begin
`ifndef VERILATOR
        cg_opt_i.sample(inf.D[6:4], inf.D[3:2], inf.D[1:0]);
`else
        sh_typ[inf.D[3:2]]++;
        if (inf.D[1:0] < 3) sh_mod[inf.D[1:0]]++;
        if (inf.D[6:4] < 7 && inf.D[1:0] < 3) sh_cross[(int'(inf.D[6:4]) * 4 + int'(inf.D[3:2])) * 3 + int'(inf.D[1:0])]++;
`endif
      end
      if (ov) begin
`ifndef VERILATOR
        cg_wrn_i.sample(inf.warn_msg);
`else
        sh_warn[inf.warn_msg]++;
`endif
        if (inf.complete === 1'b1 && cur_act == ACT_TRAIN) begin
`ifndef VERILATOR
          cg_atr_i.sample(oi[127:112], oi[111:96], oi[95:80]);
`else
          sh_atk[oi[127:123]]++; sh_dfn[oi[111:107]]++; sh_spd[oi[95:91]]++;
`endif
        end
        if (inf.complete === 1'b1 && cur_act == ACT_MATCH) begin
`ifndef VERILATOR
          cg_mat_i.sample(f_team0, f_team1, oi[127:126]);
`else
          if (f_team0 != f_team1) sh_mat[((int'(f_team0) * 3) + ((f_team1 < f_team0) ? int'(f_team1) : int'(f_team1) - 1)) * 3 + int'(oi[127:126])]++;
`endif
        end
        if (inf.complete === 1'b1 && cur_act == ACT_BUILD) begin
          for (int k = 0; k < 7; k++) begin
`ifndef VERILATOR
            cg_ros_i.sample(f_team0, oi[127 - 4*k -: 4]);
`else
            sh_ros[int'(f_team0) * 16 + int'(oi[127 - 4*k -: 4])]++;
`endif
          end
        end
        if (cur_act == ACT_QUERY) begin
          if (inf.complete === 1'b1) begin
`ifndef VERILATOR
            if (oi[109:103] == 7'd0) cg_dlt_i.sample(3'd0);
            else if (oi[109:103] < 7'd90) cg_dlt_i.sample(3'd1);
            else if (oi[109:103] == 7'd90) cg_dlt_i.sample(3'd2);
            if (oi[118:115] > oi[127:124]) cg_dlt_i.sample(3'd4);
`else
            if (oi[109:103] == 7'd0) sh_dlt[0]++;
            else if (oi[109:103] < 7'd90) sh_dlt[1]++;
            else if (oi[109:103] == 7'd90) sh_dlt[2]++;
            if (oi[118:115] > oi[127:124]) sh_dlt[4]++;
`endif
          end else if (inf.warn_msg === 3'b001) begin
`ifndef VERILATOR
            cg_dlt_i.sample(3'd3);
`else
            sh_dlt[3]++;
`endif
          end
        end
      end
    end
  end
endmodule

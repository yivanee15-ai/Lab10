// ============================================================================
// Lab10 PATTERN : Quidditch Match Engine verification pattern
//  - stimulus  : coverage-directed command list (CMD_TAB) generated offline, sent as SystemVerilog
//  - golden    : complete behavioural model of the QME (Lab09 spec), initialised from dram.dat
//  - checks    : out_valid / complete / warn_msg / out_info of every command, latency (<= 2500),
//                no AR/AW handshake before the last input valid, empty AXI set for Team/Option warn,
//                final whole-DRAM comparison (DRAM image rebuilt from the AXI write traffic)
// Timing      : inputs are driven on the falling edge, outputs are sampled on the falling edge
//               (stable value of the previous rising edge).
// ============================================================================
`include "Usertype.sv"
program automatic PATTERN(input clk, INF.PATTERN inf);
import usertype::*;
  // ---------------------------------------------------------------- configuration
  localparam int NCMD     = @@NCMD@@;
  localparam int LAT_MAX  = 2500;
  localparam int IN_IDLE  = 2;     // idle cycles between two input valids of one command (distance 3)
  localparam int OUT_IDLE = 3;     // next action valid is sent 3 cycles after out_valid
  parameter string DRAM_FILE = "../00_TESTBED/DRAM/dram.dat";   // path used by the TA TESTBED

  // ---------------------------------------------------------------- stimulus table
  logic [15:0] cmd_tab [0:NCMD-1];
  initial begin
@@TABLE@@
  end

  // ---------------------------------------------------------------- golden state
  int pA [0:63]; int pD [0:63]; int pS [0:63]; int pE [0:63];       // attack, defense, speed, exp
  int ctx [0:3][0:6];                                                 // starters (slot 0..6)
  int rs_res [0:11]; int rs_m [0:11]; int rs_d [0:11]; int rs_sh [0:11]; int rs_sa [0:11];
  logic [7:0] init_mem [0:131071];                                    // dram.dat image
  logic [7:0] shadow   [0:131071];                                    // DRAM image rebuilt from AXI writes
  int cumd [0:12];

  // expected result of the current command
  int e_warn, e_comp; logic [127:0] e_info; int e_axi_free;           // e_axi_free = 1: no AXI traffic allowed
  int bld [0:6];

  // ---------------------------------------------------------------- bookkeeping
  int ncyc, cmd_i, n_last, dbg, stats;
  bit mon_en, inputs_done, got_out;
  longint lat_sum; int lat_max;
  longint lat_act [0:3]; int cnt_act [0:3];
  int cur_act;
  // AXI observation
  int awq_a [0:15]; int awq_l [0:15]; int awq_n; int w_beat; int n_ar_hs, n_aw_hs;

//MUT_BEGIN
  int nowrong;
//MUT_END
  task automatic wrong(input string why);
//MUT_BEGIN
    if (nowrong) return;
//MUT_END
    if (dbg) $display("[PATTERN] cmd#%0d act=%0d cycle=%0d : %s", cmd_i, cur_act, ncyc, why);
    $display("Wrong Answer");
    $finish;
  endtask

  // dram.dat is looked up in a few usual places (a +DRAM_FILE=<path> plusarg wins)
  function automatic string find_dram_file();
    string cand [0:7]; string pa; int fd;
    for (int i = 0; i < 8; i++) cand[i] = "";
    if ($value$plusargs("DRAM_FILE=%s", pa)) cand[0] = pa;
    cand[1] = DRAM_FILE;                    cand[2] = "../00_TESTBED/DRAM/dram.dat";
    cand[3] = "../00_TESTBED/dram.dat";     cand[4] = "dram.dat";
    cand[5] = "00_TESTBED/DRAM/dram.dat";   cand[6] = "../dram.dat"; cand[7] = "../../dram.dat";
    for (int i = 0; i < 8; i++)
      if (cand[i] != "") begin
        fd = $fopen(cand[i], "r");
        if (fd != 0) begin $fclose(fd); return cand[i]; end
      end
    return DRAM_FILE;
  endfunction

  // ---------------------------------------------------------------- helpers
  function automatic int doy_of(input int m, input int d); return cumd[m - 1] + d; endfunction
  function automatic int lfsr_next(input int x);
    logic [7:0] v; v = x[7:0];
    return {24'b0, v[6:0], v[7] ^ v[5] ^ v[4] ^ v[3]};
  endfunction
  function automatic logic [127:0] pack_prof(input int a, input int d, input int s, input int e);
    return {a[15:0], d[15:0], s[15:0], e[15:0], 64'b0};
  endfunction
  function automatic logic [127:0] pack_ctx(input int t);
    return {ctx[t][0][3:0], ctx[t][1][3:0], ctx[t][2][3:0], ctx[t][3][3:0], ctx[t][4][3:0], ctx[t][5][3:0], ctx[t][6][3:0], 100'b0};
  endfunction
  function automatic logic [127:0] pack_pair(input int i);
    return {rs_res[i][1:0], rs_m[i][3:0], rs_d[i][4:0], rs_sh[i][8:0], rs_sa[i][8:0], 99'b0};
  endfunction
  function automatic int pair_ix(input int h, input int a); return h * 3 + ((a < h) ? a : a - 1); endfunction
  function automatic logic [127:0] init_beat(input int addr);
    logic [127:0] v; for (int i = 0; i < 16; i++) v[8*i +: 8] = init_mem[addr + i]; return v;
  endfunction
  function automatic logic [127:0] shadow_beat(input int addr);
    logic [127:0] v; for (int i = 0; i < 16; i++) v[8*i +: 8] = shadow[addr + i]; return v;
  endfunction

  // ---------------------------------------------------------------- golden model
  task automatic load_state();
    logic [127:0] v;
    for (int t = 0; t < 4; t++) begin
      for (int p = 0; p < 16; p++) begin
        v = init_beat('h10000 + (t * 16 + p) * 16);
        pA[t*16+p] = v[127:112]; pD[t*16+p] = v[111:96]; pS[t*16+p] = v[95:80]; pE[t*16+p] = v[79:64];
      end
      v = init_beat('h10500 + t * 16);
      for (int k = 0; k < 7; k++) ctx[t][k] = v[124 - 4*k +: 4];
    end
    for (int i = 0; i < 12; i++) begin
      v = init_beat('h10800 + i * 16);
      rs_res[i] = v[127:126]; rs_m[i] = v[125:122]; rs_d[i] = v[121:117]; rs_sh[i] = v[116:108]; rs_sa[i] = v[107:99];
    end
  endtask

  // Build Team: returns 1 and fills bld[] on success
  function automatic bit g_build(input int t);
    int b, best, bk, bs, cand, bv; bit chosen [0:15];
    b = t * 16; best = -1; bk = 0; bs = 0;
    for (int p = 0; p < 16; p++) chosen[p] = 0;
    for (int k = 0; k < 16; k++) if (pD[b+k] >= 4096)
      for (int s = 0; s < 16; s++) if (pS[b+s] >= 4096 && s != k) if (pD[b+k] + pS[b+s] > best) begin
        best = pD[b+k] + pS[b+s]; bk = k; bs = s;
      end
    if (best < 0) return 0;
    chosen[bk] = 1; chosen[bs] = 1; bld[0] = bk; bld[6] = bs;
    for (int n = 0; n < 2; n++) begin
      cand = -1; bv = -1;
      for (int p = 0; p < 16; p++) if (pD[b+p] >= 4096 && !chosen[p] && pD[b+p] > bv) begin bv = pD[b+p]; cand = p; end
      if (cand < 0) return 0;
      chosen[cand] = 1; bld[4+n] = cand;
    end
    for (int n = 0; n < 3; n++) begin
      cand = -1; bv = -1;
      for (int p = 0; p < 16; p++) if (pA[b+p] >= 4096 && !chosen[p] && pA[b+p] > bv) begin bv = pA[b+p]; cand = p; end
      if (cand < 0) return 0;
      chosen[cand] = 1; bld[1+n] = cand;
    end
    return 1;
  endfunction

  task automatic g_exec_build(input int t);
    if (!g_build(t)) begin e_warn = 3; e_comp = 0; e_info = 0; end
    else begin
      for (int k = 0; k < 7; k++) ctx[t][k] = bld[k];
      e_warn = 0; e_comp = 1; e_info = pack_ctx(t);
    end
    e_axi_free = 0;
  endtask

  task automatic g_exec_train(input int t, input int slot, input int ty, input int mo);
    int pid, v [0:2], dl [0:2], o [0:2], tmp, a, d, s, e, r, need, sat;
    e_axi_free = 0;
    if (slot == 7 || mo == 3) begin e_warn = 4; e_comp = 0; e_info = 0; e_axi_free = 1; return; end
    pid = t * 16 + ctx[t][slot];
    a = pA[pid]; d = pD[pid]; s = pS[pid]; e = pE[pid];
    need = (mo == 0) ? 2048 : (mo == 1) ? 8192 : 16384;
    if (e < need) begin e_warn = 5; e_comp = 0; e_info = 0; return; end
    v[0] = a; v[1] = d; v[2] = s;
    case (ty)
      0: begin dl[0] = (a + d + s) / 8; dl[1] = dl[0]; dl[2] = dl[0]; end
      1: begin
        o[0] = 0; o[1] = 1; o[2] = 2;                       // stable ascending sort of (A,D,S)
        if (v[o[0]] > v[o[1]]) begin tmp = o[0]; o[0] = o[1]; o[1] = tmp; end
        if (v[o[1]] > v[o[2]]) begin tmp = o[1]; o[1] = o[2]; o[2] = tmp; end
        if (v[o[0]] > v[o[1]]) begin tmp = o[0]; o[0] = o[1]; o[1] = tmp; end
        dl[0] = 0; dl[1] = 0; dl[2] = 0;
        dl[o[0]] = v[o[1]] - v[o[0]]; dl[o[1]] = v[o[2]] - v[o[1]]; dl[o[2]] = 0;
      end
      2: begin for (int i = 0; i < 3; i++) dl[i] = (v[i] < 16383) ? 16383 - v[i] : 0; end
      default: begin
        for (int i = 0; i < 3; i++) begin tmp = 3000 + ((65535 - v[i]) >> 4); dl[i] = (tmp < 5047) ? tmp : 5047; end
      end
    endcase
    for (int i = 0; i < 3; i++) begin
      if (mo == 0) dl[i] = dl[i] - dl[i] / 4;
      else if (mo == 2) dl[i] = dl[i] + dl[i] / 4;
    end
    sat = 0;
    for (int i = 0; i < 3; i++) begin r = v[i] + dl[i]; if (r > 65535) begin r = 65535; sat = 1; end v[i] = r; end
    pA[pid] = v[0]; pD[pid] = v[1]; pS[pid] = v[2];
    e_warn = sat ? 7 : 0; e_comp = 1; e_info = pack_prof(v[0], v[1], v[2], e);
  endtask

  task automatic upd_team(input int t, input int dv_a, input int dv_e, output int sat);
    int pid, r;
    sat = 0;
    for (int k = 0; k < 7; k++) begin
      pid = t * 16 + ctx[t][k];
      r = pA[pid] + dv_a; if (r > 65535) begin r = 65535; sat = 1; end else if (r < 0) begin r = 0; sat = 1; end pA[pid] = r;
      r = pD[pid] + dv_a; if (r > 65535) begin r = 65535; sat = 1; end else if (r < 0) begin r = 0; sat = 1; end pD[pid] = r;
      r = pS[pid] + dv_a; if (r > 65535) begin r = 65535; sat = 1; end else if (r < 0) begin r = 0; sat = 1; end pS[pid] = r;
      r = pE[pid] + dv_e; if (r > 65535) begin r = 65535; sat = 1; end else if (r < 0) begin r = 0; sat = 1; end pE[pid] = r;
    end
  endtask

  task automatic g_exec_match(input int h, input int a, input int mm, input int dd);
    int ih [0:6]; int ia [0:6]; int hA, hD, aA, aD, interf, gh, ga, seed, r1, r2, res, sh, sa, s1, s2, ix, dh, de_h, dae;
    bit ch, ca;
    e_axi_free = 0;
    if (h == a) begin e_warn = 2; e_comp = 0; e_info = 0; e_axi_free = 1; return; end
    for (int k = 0; k < 7; k++) begin ih[k] = h * 16 + ctx[h][k]; ia[k] = a * 16 + ctx[a][k]; end
    hA = (pA[ih[1]] + pA[ih[2]] + pA[ih[3]]) / 3; hD = (pD[ih[0]] + pD[ih[4]] + pD[ih[5]]) / 3;
    aA = (pA[ia[1]] + pA[ia[2]] + pA[ia[3]]) / 3; aD = (pD[ia[0]] + pD[ia[4]] + pD[ia[5]]) / 3;
    interf = ((pS[ia[4]] > pS[ia[5]]) ? pS[ia[4]] : pS[ia[5]]) >> 2;
    gh = (hA >> 12) - (aD >> 14); if (gh < 0) gh = 0;
    ga = (aA >> 12) - (hD >> 14); if (ga < 0) ga = 0;
    seed = (doy_of(mm, dd) & 255) ^ h ^ (a << 2); if (seed == 0) seed = 1;
    r1 = lfsr_next(seed);
    ch = ((pS[ih[6]] >> 1) + (r1 << 8) - interf) >= 65536;
    ca = 0;
    if (!ch) begin r2 = lfsr_next(r1); ca = ((pS[ia[6]] >> 1) + (r2 << 8)) >= 65536; end
    sh = gh * 10 + (ch ? 150 : 0); sa = ga * 10 + (ca ? 150 : 0);
    if (ch) res = 0; else if (ca) res = 1; else res = (gh > ga) ? 0 : (gh < ga) ? 1 : 2;
    if (res == 0)      begin upd_team(h,  2048, 2048, s1); upd_team(a, -2048, -2048, s2); end
    else if (res == 1) begin upd_team(h, -2048, -2048, s1); upd_team(a,  2048,  2048, s2); end
    else               begin upd_team(h, -1024, 0, s1);     upd_team(a, -1024, 0, s2); end
    ix = pair_ix(h, a);
    rs_res[ix] = res; rs_m[ix] = mm; rs_d[ix] = dd; rs_sh[ix] = sh; rs_sa[ix] = sa;
    e_warn = (s1 || s2) ? 7 : 0; e_comp = 1; e_info = pack_pair(ix);
  endtask

  task automatic g_exec_query(input int h, input int a, input int mm, input int dd);
    int ix, dl;
    e_axi_free = 0;
    if (h == a) begin e_warn = 2; e_comp = 0; e_info = 0; e_axi_free = 1; return; end
    ix = pair_ix(h, a);
    dl = doy_of(mm, dd) - doy_of(rs_m[ix], rs_d[ix]); if (dl < 0) dl = dl + 365;
    if (dl > 90) begin e_warn = 1; e_comp = 0; e_info = 0; return; end
    e_warn = 0; e_comp = 1;
    e_info = {mm[3:0], dd[4:0], rs_m[ix][3:0], rs_d[ix][4:0], dl[6:0], rs_res[ix][1:0], rs_sh[ix][8:0], rs_sa[ix][8:0], 83'b0};
  endtask

  // ---------------------------------------------------------------- DRAM image comparison
  task automatic check_dram();
    logic [127:0] g, s;
    for (int t = 0; t < 4; t++) begin
      for (int p = 0; p < 16; p++) begin
        g = pack_prof(pA[t*16+p], pD[t*16+p], pS[t*16+p], pE[t*16+p]);
        if (shadow_beat('h10000 + (t * 16 + p) * 16) !== g) wrong("DRAM profile mismatch");
      end
      g = pack_ctx(t);
      if (shadow_beat('h10500 + t * 16) !== g) wrong("DRAM team context mismatch");
    end
    for (int i = 0; i < 12; i++) begin
      g = pack_pair(i);
      if (shadow_beat('h10800 + i * 16) !== g) wrong("DRAM pair record mismatch");
    end
    for (int i = 0; i < 131072; i++)
      if (!((i >= 'h10000 && i < 'h10400) || (i >= 'h10500 && i < 'h10540) || (i >= 'h10800 && i < 'h108C0)))
        if (shadow[i] !== init_mem[i]) wrong("DRAM byte outside the legal ranges was modified");
  endtask

  // ---------------------------------------------------------------- per-cycle monitor
  task automatic check_out();
    int lat;
    lat = ncyc - n_last;
    if (e_axi_free && (n_ar_hs != 0 || n_aw_hs != 0)) wrong("AXI traffic issued by a command that must not use AXI");
    if (inf.complete !== e_comp[0]) wrong("complete mismatch");
    if (inf.warn_msg !== e_warn[2:0]) wrong("warn_msg mismatch");
    if (inf.out_info !== e_info) wrong("out_info mismatch");
    if (lat - 1 > LAT_MAX) wrong("latency exceeds 2500 cycles");
    lat_sum += lat; if (lat > lat_max) lat_max = lat;
    lat_act[cur_act] += lat; cnt_act[cur_act]++;
  endtask

  task automatic monitor();
    int a;
    if (!mon_en) return;
    // ---- AXI handshakes (sampled mid-cycle, values are those the next rising edge will see)
    if (inf.AR_VALID === 1'b1 && inf.AR_READY === 1'b1) begin
      if (!inputs_done) wrong("AR handshake before the last input valid (prefetch)");
      n_ar_hs++;
    end
    if (inf.AW_VALID === 1'b1 && inf.AW_READY === 1'b1) begin
      if (!inputs_done) wrong("AW handshake before the last input valid (prefetch)");
      n_aw_hs++;
      if (awq_n < 16) begin awq_a[awq_n] = inf.AW_ADDR; awq_l[awq_n] = inf.AW_LEN; awq_n++; end
    end
    if (inf.W_VALID === 1'b1 && inf.W_READY === 1'b1 && awq_n > 0) begin
      a = awq_a[0] + 16 * w_beat;
      if (a >= 0 && a < 131072 - 15)
        for (int i = 0; i < 16; i++) if (inf.W_STRB[i]) shadow[a + i] = inf.W_DATA[8*i +: 8];
      if (w_beat == awq_l[0]) begin
        for (int i = 0; i < 15; i++) begin awq_a[i] = awq_a[i+1]; awq_l[i] = awq_l[i+1]; end
        awq_n--; w_beat = 0;
      end else w_beat++;
    end
    // ---- out_valid
    if (inf.out_valid === 1'b1) begin
      if (!inputs_done) wrong("out_valid without a pending command");
      else begin inputs_done = 0; got_out = 1; check_out(); end
    end else if (inf.out_valid !== 1'b0) wrong("out_valid is unknown");
  endtask

  task automatic tick();
    @(negedge clk);
    ncyc++;
    monitor();
  endtask
  task automatic idle(input int n); for (int i = 0; i < n; i++) tick(); endtask

  // ---------------------------------------------------------------- input pulses
  task automatic pulse_action(input int a);  inf.in_valid_action = 1; inf.D = {7'b0, a[1:0]}; tick(); inf.in_valid_action = 0; inf.D = 0; endtask
  task automatic pulse_date(input int m, input int d); inf.in_valid_date = 1; inf.D = {m[3:0], d[4:0]}; tick(); inf.in_valid_date = 0; inf.D = 0; endtask
  task automatic pulse_team(input int t);    inf.in_valid_team = 1;   inf.D = {7'b0, t[1:0]}; tick(); inf.in_valid_team = 0; inf.D = 0; endtask
  task automatic pulse_option(input int s, input int ty, input int mo);
    inf.in_valid_option = 1; inf.D = {s[2:0], ty[1:0], mo[1:0]}; tick(); inf.in_valid_option = 0; inf.D = 0;
  endtask
  task automatic last_mark(); n_last = ncyc; inputs_done = 1; got_out = 0; n_ar_hs = 0; n_aw_hs = 0; endtask

//MUT_BEGIN
  int mut, mut_cmd, mut_done;
  // sends one deliberately illegal command; returns 1 when the normal flow must be skipped
  task automatic send_mutated(input int act, input int t, input int slot, input int ty, input int mo, input int h, input int a, input int m, input int d);
    case (mut)
      5: begin pulse_action(2); idle(IN_IDLE); inf.in_valid_date = 1; inf.in_valid_team = 1; inf.D = {m[3:0], d[4:0]}; tick();
               inf.in_valid_date = 0; inf.in_valid_team = 0; inf.D = 0; idle(IN_IDLE); last_mark(); pulse_team(a); end
      71: begin pulse_action(0); last_mark(); pulse_team(t); end
      72: begin pulse_action(0); idle(8); last_mark(); pulse_team(t); end
      73: begin pulse_action(2); idle(IN_IDLE); pulse_date(m, d); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a); end
      74: begin pulse_action(2); idle(IN_IDLE); pulse_date(m, d); idle(IN_IDLE); pulse_team(h); idle(8); last_mark(); pulse_team(a); end
      75: begin pulse_action(1); idle(IN_IDLE); pulse_team(t); last_mark(); pulse_option(slot, ty, mo); end
      83: begin pulse_action(2); idle(IN_IDLE); pulse_date(m, d); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a);
               idle(2); pulse_action(0); end
      91: begin pulse_action(1); idle(IN_IDLE); pulse_team(t); idle(IN_IDLE); pulse_action(0); idle(IN_IDLE); pulse_team(1); end
      92: begin pulse_action(2); idle(IN_IDLE); pulse_date(m, d); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a);
               idle(IN_IDLE); pulse_option(1, 1, 1); end
      93: begin pulse_action(2); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); pulse_date(m, d); idle(IN_IDLE); pulse_team(a); end
      94: begin pulse_team(h); idle(IN_IDLE); pulse_action(0); end
      95: begin pulse_action(0); idle(IN_IDLE); last_mark(); pulse_team(t); idle(IN_IDLE); pulse_option(1, 1, 1); end
      96: begin pulse_action(3); idle(IN_IDLE); pulse_date(m, d); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); pulse_action(0); end
      101: begin pulse_action(3); idle(IN_IDLE); pulse_date(0, 5); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a); end
      102: begin pulse_action(3); idle(IN_IDLE); pulse_date(13, 5); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a); end
      103: begin pulse_action(3); idle(IN_IDLE); pulse_date(5, 0); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a); end
      104: begin pulse_action(3); idle(IN_IDLE); pulse_date(2, 29); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a); end
      105: begin pulse_action(3); idle(IN_IDLE); pulse_date(4, 31); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a); end
      106: begin pulse_action(3); idle(IN_IDLE); pulse_date(14, 1); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a); end
      107: begin pulse_action(3); idle(IN_IDLE); pulse_date(12, 32); idle(IN_IDLE); pulse_team(h); idle(IN_IDLE); last_mark(); pulse_team(a); end
      default: begin end
    endcase
  endtask
  function automatic int mut_act(input int k);
    case (k)
      71, 72, 95: return 0;  75: return 1;  91: return 1;  94: return 0;
      6: return 0; 81, 82: return 0;
      default: return 2;
    endcase
  endfunction
//MUT_END
  // ---------------------------------------------------------------- main
  logic [15:0] cw; int c_act, c_t, c_slot, c_ty, c_mo, c_h, c_a, c_doy, c_m, c_d;
  initial begin
    ncyc = 0; cmd_i = 0; n_last = 0; dbg = 0; stats = 0; mon_en = 0; inputs_done = 0; got_out = 0; lat_sum = 0; lat_max = 0; cur_act = 0;
    awq_n = 0; w_beat = 0; n_ar_hs = 0; n_aw_hs = 0;
//MUT_BEGIN
    mut = 0; mut_cmd = 40; mut_done = 0; nowrong = 0;
//MUT_END
    for (int i = 0; i < 4; i++) begin lat_act[i] = 0; cnt_act[i] = 0; end
    cumd[0] = 0; cumd[1] = 31; cumd[2] = 59; cumd[3] = 90; cumd[4] = 120; cumd[5] = 151;
    cumd[6] = 181; cumd[7] = 212; cumd[8] = 243; cumd[9] = 273; cumd[10] = 304; cumd[11] = 334; cumd[12] = 365;
    void'($value$plusargs("DBG=%d", dbg));
//MUT_BEGIN
    void'($value$plusargs("NOWRONG=%d", nowrong)); void'($value$plusargs("MUT=%d", mut)); void'($value$plusargs("MUT_CMD=%d", mut_cmd));
//MUT_END
    void'($value$plusargs("STATS=%d", stats));
    for (int i = 0; i < 131072; i++) init_mem[i] = 8'h00;
    $readmemh(find_dram_file(), init_mem);
    for (int i = 0; i < 131072; i++) shadow[i] = init_mem[i];
    load_state();
    inf.rst_n = 1; inf.in_valid_action = 0; inf.in_valid_date = 0; inf.in_valid_team = 0; inf.in_valid_option = 0; inf.D = 0;
    #1; inf.rst_n = 0;
    #20; inf.rst_n = 1;
    @(negedge clk); ncyc++;
    if (inf.out_valid !== 1'b0 || inf.complete !== 1'b0 || inf.warn_msg !== 3'b0 || inf.out_info !== 128'b0 ||
        inf.AR_VALID !== 1'b0 || inf.AW_VALID !== 1'b0 || inf.W_VALID !== 1'b0) wrong("outputs are not zero after reset");
    mon_en = 1;
    idle(3);
    for (cmd_i = 0; cmd_i < NCMD; cmd_i++) begin
      cw = cmd_tab[cmd_i]; c_act = cw[15:14]; cur_act = c_act;
      c_t = cw[1:0]; c_slot = cw[6:4]; c_ty = cw[3:2]; c_mo = cw[1:0];
      c_h = cw[12:11]; c_a = cw[10:9]; c_doy = cw[8:0];
      if (c_act == 1) begin c_t = cw[8:7]; end
      c_m = 1; while (c_m < 12 && c_doy > cumd[c_m]) c_m++;
      c_d = c_doy - cumd[c_m - 1];
      // golden result of this command (also updates the golden state)
      case (c_act)
        0: g_exec_build(c_t);
        1: g_exec_train(c_t, c_slot, c_ty, c_mo);
        2: g_exec_match(c_h, c_a, c_m, c_d);
        default: g_exec_query(c_h, c_a, c_m, c_d);
      endcase
//MUT_BEGIN
      if (mut != 0 && !mut_done && cmd_i >= mut_cmd && c_act == mut_act(mut)) begin
        mut_done = 1;
        if (mut == 6) begin pulse_action(0); idle(IN_IDLE); last_mark(); pulse_team(c_t); while (!got_out) tick(); pulse_action(0); idle(5); end
        else if (mut == 81 || mut == 82) begin
          pulse_action(0); idle(IN_IDLE); last_mark(); pulse_team(c_t); while (!got_out) tick();
          idle((mut == 81) ? 1 : 8); pulse_action(0); idle(5);
        end else begin send_mutated(c_act, c_t, c_slot, c_ty, c_mo, c_h, c_a, c_m, c_d); idle(40); end
      end else
//MUT_END
      // send the command
      case (c_act)
        0: begin pulse_action(0); idle(IN_IDLE); last_mark(); pulse_team(c_t); end
        1: begin pulse_action(1); idle(IN_IDLE); pulse_team(c_t); idle(IN_IDLE); last_mark(); pulse_option(c_slot, c_ty, c_mo); end
        default: begin
          pulse_action(c_act); idle(IN_IDLE); pulse_date(c_m, c_d); idle(IN_IDLE);
          pulse_team(c_h); idle(IN_IDLE); last_mark(); pulse_team(c_a);
        end
      endcase
      while (!got_out) begin
        tick();
        if (!got_out && ncyc - n_last > LAT_MAX + 2) wrong("timeout waiting for out_valid");
      end
      if (cmd_i != NCMD - 1) idle(OUT_IDLE);
    end
    check_dram();
    if (stats) $display("STATS cmds=%0d total_latency=%0d max_lat=%0d | build %0d/%0d train %0d/%0d match %0d/%0d query %0d/%0d | cycles=%0d",
        NCMD, lat_sum, lat_max, lat_act[0], cnt_act[0], lat_act[1], cnt_act[1], lat_act[2], cnt_act[2], lat_act[3], cnt_act[3], ncyc);
    $display("Congratulations");
    $finish;
  end
endprogram

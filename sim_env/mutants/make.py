#!/usr/bin/env python3
"""Generate mutant DUTs from the Lab09 v1 RTL.  F* = functional mutants (PATTERN must print Wrong Answer),
P* = AXI / output protocol mutants (CHECKER must print the listed assertion)."""
import os, re, json
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, '..', 'dut', 'QME_v1.sv')).read()

FUNC = [
 ('F01_qd_gt',        "qd[i] = (vD[16*i +: 16] >= 16'd4096);", "qd[i] = (vD[16*i +: 16] > 16'd4096);"),
 ('F02_qs_gt',        "qs[i] = (vS[16*i +: 16] >= 16'd4096);", "qs[i] = (vS[16*i +: 16] > 16'd4096);"),
 ('F03_qa_gt',        "qa[i] = (vA[16*i +: 16] >= 16'd4096);", "qa[i] = (vA[16*i +: 16] > 16'd4096);"),
 ('F04_tie_large_id', "(!found || v[16*i +: 16] > best)", "(!found || v[16*i +: 16] >= best)"),
 ('F05_ks_tie_K',     "(t1 == t2 && kstar[3:0] < k2[3:0])", "(t1 == t2 && kstar[3:0] > k2[3:0])"),
 ('F06_ks_opt',       "(!o2 || t1 > t2 ||", "(!o2 || t1 < t2 ||"),
 ('F07_typeA_plus1',  "2'd0: dl = {2'b0, sum[17:3]};", "2'd0: dl = {2'b0, sum[17:3]} + 17'd1;"),
 ('F08_typeB_delta',  "{1'b0, q1 - q0} : (rank == 2'd1)", "{1'b0, q2 - q0} : (rank == 2'd1)"),
 ('F09_typeC_16384',  "{1'b0, 16'd16383 - v}", "{1'b0, 16'd16384 - v}"),
 ('F10_typeD_shift',  "(16'hFFFF - v) >> 4", "(16'hFFFF - v) >> 3"),
 ('F11_typeD_cap',    "(t < 16'd5047) ? t : 16'd5047", "(t < 16'd5046) ? t : 16'd5046"),
 ('F12_hard_scale',   "2'd2: tdelta = dl + {2'b0, dl[16:2]};", "2'd2: tdelta = dl + {3'b0, dl[16:3]};"),
 ('F13_easy_scale',   "2'd0: tdelta = dl - {2'b0, dl[16:2]};", "2'd0: tdelta = dl - {3'b0, dl[16:3]};"),
 ('F14_exp_hard',     "(opt[1:0] == 2'd1) ? 16'd8192 : 16'd16384;", "(opt[1:0] == 2'd1) ? 16'd8192 : 16'd16383;"),
 ('F15_exp_normal',   "(opt[1:0] == 2'd1) ? 16'd8192 :", "(opt[1:0] == 2'd1) ? 16'd8191 :"),
 ('F16_exp_easy',     "need = (opt[1:0] == 2'd0) ? 16'd2048 :", "need = (opt[1:0] == 2'd0) ? 16'd2047 :"),
 ('F17_lfsr_tap',     "lfsr = {x[6:0], x[7] ^ x[5] ^ x[4] ^ x[3]};", "lfsr = {x[6:0], x[7] ^ x[5] ^ x[4] ^ x[2]};"),
 ('F18_seed_zero',    "seed = (s0 == 8'd0) ? 8'd1 : s0;", "seed = s0;"),
 ('F19_catchH_gt',    "catchH_c = (cH >= 18'd65536) && !cH[17];", "catchH_c = (cH > 18'd65536) && !cH[17];"),
 ('F20_catchA_gt',    "catchA_c = !catchH && (cA >= 18'd65536);", "catchA_c = !catchH && (cA > 18'd65536);"),
 ('F21_interf_shift', "fld(vS, 4'd12)) >> 2;", "fld(vS, 4'd12)) >> 3;"),
 ('F22_def_div',      "tdH = dAH / 18'd3; tdA = dAA / 18'd3;".replace("tdA", "tdA"), None),
 ('F23_draw_1000',    "default: chg = {1'b0, v} - 17'd1024;", "default: chg = {1'b0, v} - 17'd1000;"),
 ('F24_sat_no_exp',   "pupd = {ra[16] | rd[16] | rs[16] | re[16],", "pupd = {ra[16] | rd[16] | rs[16],"),
 ('F25_doy_month',    "((m > 4'd2) ? 9'd2 : 9'd0)", "((m > 4'd3) ? 9'd2 : 9'd0)"),
 ('F26_query_91',     "if (delta > 10'd90) begin", "if (delta > 10'd91) begin"),
 ('F27_query_wrap',   "(dd + 11'sd365)", "(dd + 11'sd364)"),
 ('F28_pairidx',      "((a < h) ? {2'b00, a} : {2'b00, a} - 4'd1)", "((a < h) ? {2'b00, a} : {2'b00, a})"),
 ('F29_opt_mode3',    "((inf.D[6:4] == 3'd7) || (inf.D[1:0] == 2'd3))", "((inf.D[6:4] == 3'd7))"),
 ('F30_draw_exp',     "re = (kind == 2'd2) ? {1'b0, e} : chg(e, kind);", "re = chg(e, kind);"),
 ('F31_one_beater',   "if (!pb0[4] || !pb1[4]) begin", "if (!pb0[4]) begin"),
 ('F32_avg_div',      "taH = sAH / 18'd3;", "taH = sAH / 18'd4;"),
 ('F33_goal_shift',   "gH <= (taH[15:12] > tdA[15:14] ? taH[15:12] - {2'b0, tdA[15:14]} : 4'd0);", "gH <= (taH[15:12] >= tdA[15:14] ? taH[15:12] - {2'b0, tdA[15:14]} : 4'd0);"),
 ('F34_score150',     "(catchH ? 9'd150 : 9'd0)", "(catchH ? 9'd140 : 9'd0)"),
 ('F35_a_wins_goal',  "else mres_c = (gH > gA) ? 2'd0 : (gH < gA) ? 2'd1 : 2'd2;", "else mres_c = (gH >= gA) ? 2'd0 : (gH < gA) ? 2'd1 : 2'd2;"),
 ('F36_loser_exp',    "2'd1: chg = {1'b0, v} - 17'd2048;", "2'd1: chg = {1'b0, v} - 17'd2047;"),
]
FUNC = [f for f in FUNC if f[2] is not None]

def mk_func():
    out = []
    for name, old, new in FUNC:
        assert SRC.count(old) == 1, (name, SRC.count(old))
        open(os.path.join(HERE, name + '.sv'), 'w').write(SRC.replace(old, new))
        out.append(dict(name=name, kind='func', expect='Wrong Answer', dut=name + '.sv', args=[], pat='final'))
    return out

# ----- protocol mutants: v1 renamed to QME_core + a wrapper that corrupts selected outputs
CORE = SRC.replace("module QME (input logic clk, INF.QME inf);", "module QME_core (input logic clk, INF.QME inf);")
assert CORE != SRC
OUTS = ['out_valid', 'complete', 'warn_msg', 'out_info', 'AR_ID', 'AR_ADDR', 'AR_LEN', 'AR_SIZE', 'AR_BURST', 'AR_VALID', 'R_READY',
        'AW_ID', 'AW_ADDR', 'AW_LEN', 'AW_SIZE', 'AW_BURST', 'AW_VALID', 'W_DATA', 'W_STRB', 'W_LAST', 'W_VALID', 'B_READY']
INS_DRAM = ['AR_READY', 'R_ID', 'R_DATA', 'R_RESP', 'R_LAST', 'R_VALID', 'AW_READY', 'W_READY', 'B_ID', 'B_RESP', 'B_VALID']
INS_USER = ['rst_n', 'in_valid_action', 'in_valid_date', 'in_valid_team', 'in_valid_option', 'D']

PROTO = {
 # name: (expected assertion, extra declarations/logic, overrides {out: expr}, core input overrides {in: expr}, plusargs)
 'P01_ov_2cycles':  (1, "logic ovx, cq; logic [2:0] wq; logic [127:0] iq;\n always_ff @(posedge clk) begin ovx <= core.out_valid && core.warn_msg == 3'b011; cq <= core.complete; wq <= core.warn_msg; iq <= core.out_info; end",
                     {'out_valid': 'core.out_valid | ovx', 'warn_msg': 'core.warn_msg | (ovx ? wq : 3\'b0)'}, {}, []),
 'P02_info_after':  (2, "logic ovq; logic [127:0] iq;\n always_ff @(posedge clk) begin ovq <= core.out_valid; iq <= core.out_info; end",
                     {'out_info': 'core.out_info | (ovq ? iq : 128\'b0)'}, {}, []),
 'P03_complete_low':(2, "logic ovq;\n always_ff @(posedge clk) ovq <= core.out_valid;",
                     {'complete': 'core.complete | (ovq & ~core.out_valid)'}, {}, []),
 'P04_warn_low':    (2, "logic ovq; logic [2:0] wq;\n always_ff @(posedge clk) begin ovq <= core.out_valid; wq <= core.warn_msg; end",
                     {'warn_msg': 'core.warn_msg | (ovq ? 3\'b001 : 3\'b0)'}, {}, []),
 'P05_info_nocomp': (3, "", {'out_info': "core.out_info | ((core.out_valid && !core.complete) ? 128'h1 : 128'h0)"}, {}, []),
 'P06_sat_incomplete': (3, "", {'complete': "core.complete & ~(core.warn_msg == 3'b111)"}, {}, []),
 'P07_opt_complete':(3, "", {'complete': "core.complete | (core.warn_msg == 3'b100)"}, {}, []),
 'P08_warn_110':    (3, "", {'warn_msg': "(core.warn_msg == 3'b011) ? 3'b110 : core.warn_msg"}, {}, []),
 'P09_early_ov':    (4, "logic [3:0] bdc;\n always_ff @(posedge clk) bdc <= inf.B_VALID ? ((bdc == 4'd15) ? 4'd15 : bdc + 4'd1) : 4'd0;",
                     {'B_READY': 'core.B_READY & (bdc >= 4\'d4)'}, {'B_VALID': 'inf.B_VALID & (bdc == 4\'d0)'}, []),
 'P10_arid_reuse':  (11, "", {'AR_ID': "2'd0"}, {}, []),
 'P11_awid_reuse':  (11, "", {'AW_ID': "2'd0"}, {}, []),
 'P12_ar_addr_chg': (12, "logic [1:0] war;\n always_ff @(posedge clk) war <= (inf.AR_VALID && !inf.AR_READY) ? ((war == 2'd3) ? 2'd3 : war + 2'd1) : 2'd0;",
                     {'AR_ADDR': "core.AR_ADDR ^ ((war == 2'd1) ? 17'h10 : 17'h0)"}, {}, ['+DRAM_AR_AW_STALL=4']),
 'P13_ar_valid_drop': (12, "logic [1:0] war;\n always_ff @(posedge clk) war <= (inf.AR_VALID && !inf.AR_READY) ? ((war == 2'd3) ? 2'd3 : war + 2'd1) : 2'd0;",
                     {'AR_VALID': "core.AR_VALID & ~(war == 2'd1)"}, {}, ['+DRAM_AR_AW_STALL=4']),
 'P14_aw_addr_chg': (12, "logic [1:0] wwr;\n always_ff @(posedge clk) wwr <= (inf.AW_VALID && !inf.AW_READY) ? ((wwr == 2'd3) ? 2'd3 : wwr + 2'd1) : 2'd0;",
                     {'AW_ADDR': "core.AW_ADDR ^ ((wwr == 2'd1) ? 17'h10 : 17'h0)"}, {}, ['+DRAM_AR_AW_STALL=4']),
 'P15_w_data_chg':  (12, "logic [1:0] wwd;\n always_ff @(posedge clk) wwd <= (inf.W_VALID && !inf.W_READY) ? ((wwd == 2'd3) ? 2'd3 : wwd + 2'd1) : 2'd0;",
                     {'W_DATA': "core.W_DATA ^ ((wwd == 2'd1) ? 128'h1 : 128'h0)"}, {}, ['+DRAM_W_STALL=4']),
 'P16_w_valid_drop':(12, "logic [1:0] wwd;\n always_ff @(posedge clk) wwd <= (inf.W_VALID && !inf.W_READY) ? ((wwd == 2'd3) ? 2'd3 : wwd + 2'd1) : 2'd0;",
                     {'W_VALID': "core.W_VALID & ~(wwd == 2'd1)"}, {}, ['+DRAM_W_STALL=4']),
 'P17_ar_unaligned':(13, "", {'AR_ADDR': "core.AR_ADDR | 17'h4"}, {}, []),
 'P18_ar_len4':     (13, "", {'AR_LEN': "core.AR_LEN | 8'd4"}, {}, []),
 'P19_aw_len4':     (13, "", {'AW_LEN': "core.AW_LEN | 8'd4"}, {}, []),
 'P20_ar_size':     (13, "", {'AR_SIZE': "3'b010"}, {}, []),
 'P21_aw_burst':    (13, "", {'AW_BURST': "2'b00"}, {}, []),
 'P22_wstrb':       (13, "", {'W_STRB': "16'hFFFE"}, {}, []),
 'P23_aw_unaligned':(13, "", {'AW_ADDR': "core.AW_ADDR | 17'h8"}, {}, []),
 'P24_wlast_low':   (14, "", {'W_LAST': "1'b0"}, {}, []),
 'P25_w_before_aw': (14, "logic hold; logic [1:0] hid; logic [16:0] ha; logic [7:0] hl; logic [2:0] hc;\n"
                         " always_ff @(posedge clk or negedge inf.rst_n) begin\n"
                         "   if (!inf.rst_n) begin hold <= 0; hc <= 0; hid <= 0; ha <= 0; hl <= 0; end\n"
                         "   else if (core.AW_VALID && !hold) begin hold <= 1; hc <= 0; hid <= core.AW_ID; ha <= core.AW_ADDR; hl <= core.AW_LEN; end\n"
                         "   else if (hold) begin if (hc != 3'd5) hc <= hc + 3'd1; else if (inf.AW_READY) hold <= 0; end\n"
                         " end",
                     {'AW_VALID': "hold && (hc == 3'd5)", 'AW_ID': 'hid', 'AW_ADDR': 'ha', 'AW_LEN': 'hl'}, {'AW_READY': "1'b1"}, []),
}

def wrapper(name, decl, ov, cin):
    L = ["module QME (input logic clk, INF.QME inf);", "  INF core();", "  QME_core u_core (.clk(clk), .inf(core.QME));"]
    for s in INS_USER: L.append("  assign core.%s = inf.%s;" % (s, s))
    for s in INS_DRAM: L.append("  assign core.%s = %s;" % (s, cin.get(s, 'inf.' + s)))
    if 'AW_READY' in cin: pass
    if decl: L.append(" " + decl)
    for s in OUTS: L.append("  assign inf.%s = %s;" % (s, ov.get(s, 'core.' + s)))
    L.append("endmodule")
    return "\n".join(L) + "\n"

def mk_proto():
    out = []
    for name, (assertion, decl, ov, cin, args) in PROTO.items():
        open(os.path.join(HERE, name + '.sv'), 'w').write(wrapper(name, decl, ov, cin) + "\n" + CORE)
        out.append(dict(name=name, kind='proto', expect='Assertion %d is violated' % assertion, dut=name + '.sv', args=args + ['+NOWRONG=1'], pat='mut'))
    return out

# ----- input-side (pattern) mutants for assertions 5..10: clean DUT, pattern with hooks
PAT = [(5, 5, 'overlap date/team valids'), (6, 6, 'valid in the out_valid cycle'), (7, 71, 'gap 1 (build)'), (7, 72, 'gap 9 (build)'),
       (7, 73, 'gap 1 date->team'), (7, 74, 'gap 9 team->team'), (7, 75, 'gap 1 team->option'),
       (8, 81, 'next action 1 cycle after out_valid'), (8, 82, 'next action 8 cycles after out_valid'), (8, 83, 'action before out_valid'),
       (9, 91, 'training without option'), (9, 92, 'extra option after match'), (9, 93, 'team before date'),
       (9, 94, 'team without action'), (9, 95, 'build with option'), (9, 96, 'query missing away team'),
       (10, 101, 'month 0'), (10, 102, 'month 13'), (10, 103, 'day 0'), (10, 104, '2/29'), (10, 105, '4/31'), (10, 106, 'month 14'), (10, 107, '12/32')]
def mk_pat():
    out = []
    for assertion, mut, desc in PAT:
        out.append(dict(name='M%03d_%s' % (mut, desc.replace(' ', '_').replace('/', '-')), kind='input', expect='Assertion %d is violated' % assertion,
                        dut='../dut/QME_v1.sv', args=['+MUT=%d' % mut, '+MUT_CMD=60'], pat='mut'))
    return out

if __name__ == '__main__':
    lst = mk_func() + mk_proto() + mk_pat()
    json.dump(lst, open(os.path.join(HERE, 'list.json'), 'w'), indent=1)
    print(len(lst), 'mutants')

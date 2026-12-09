// SPDX-License-Identifier: ISC
// Copyright (C) 2026 Sebastian Wittlich
// VGA test pattern for the XC2064: a moving XOR texture in 8 colours, 640x480 timing at 60 Hz.
//
// The clock is 8 MHz on P9 (GCLK), the fastest clock the Mega gives from Timer1. A line is 256 clocks
// (31.25 kHz, the same line rate as the common 25 MHz/800 VGA setups), a frame 525 lines (59.5 Hz).
// One clock is 3.125 pixels of the 640x480 mode, so the picture is 192 clocks wide (600 pixels) and
// 480 lines high. All sync and blanking positions are chosen so that they decode from few counter bits:
//
//   horizontal (clocks)  0..15 back porch | 16..207 visible | 208..223 front porch | 224..255 sync
//   vertical (lines)     0..31 back porch | 32..511 visible | 512..521 front porch | 522..523 sync | 524
//
// Both syncs are active low (the polarity of 640x480). Every output is registered, so all of them are
// one clock late and glitch-free. Pins in vga_xor.pcf.
//
// The texture is x XOR y. x is not the line position h but a second counter u that runs alongside h
// and skips one clock per frame: the texture moves left by one clock (3 pixels) per frame.
module top (
	input  clk,
	output hsync_n,
	output vsync_n,
	output r,
	output g,
	output b
);
	reg [7:0] h;        // clock within the line, wraps by itself
	reg [9:0] v;        // line, 0..524
	reg [7:0] u;        // like h, but stops for one clock per frame
	reg hs, vs, rr, gg, bb;                         // all flip-flops start at 0 after configuration

	wire line_end  = &h;
	wire frame_end = v[9] & v[3] & v[2];                // v == 524: the only value <= 524 with these bits
	wire h_vis     = h[7:4] != 4'd0 && h[7:4] < 4'd13;  // 16..207
	wire v_vis     = !v[9] && v[8:5] != 4'd0;           // 32..511

	always @(posedge clk) begin
		h <= h + 1'b1;
		if (line_end)
			v <= frame_end ? 10'd0 : v + 1'b1;
		if (!(line_end && frame_end))
			u <= u + 1'b1;
		hs <= !(&h[7:5]);                               // 224..255
		vs <= !(v[9] && v[3:1] == 3'b101);              // 522, 523
		rr <= h_vis && v_vis && (u[3] ^ v[5]);
		gg <= h_vis && v_vis && (u[4] ^ v[6]);
		bb <= h_vis && v_vis && (u[5] ^ v[7]);
	end

	assign hsync_n = hs;
	assign vsync_n = vs;
	assign {r, g, b} = {rr, gg, bb};
endmodule

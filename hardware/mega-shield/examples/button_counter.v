// SPDX-License-Identifier: ISC
// Copyright (C) 2026 Sebastian Wittlich
// Button counter for the Mega shield: an 8-bit counter on the LEDs D1..D8. It counts up slowly by
// itself, one step per 1024 clocks (about 1 Hz with the Mega's clock "k 1024"; the speed follows
// the clock), and one more per press of SW1. SW1 is wired to the Mega only (D13); the Mega
// debounces it and passes it on to P8 (High while pressed) and gives the clock on P9 (GCLK).
// The counting is done by the XC2064. Pins in button_counter.pcf.
// Test and SW1 pass-through: ../firmware/test_examples.py.
module top (
	input        clk,
	input        btn,
	output [7:0] leds
);
	reg [9:0] pre;      // prescaler for the slow steps
	reg [1:0] sync;     // btn comes from another clock domain: two flip-flops
	reg       prev;
	reg [7:0] ctr;      // all flip-flops start at 0 after configuration

	always @(posedge clk) begin
		pre  <= pre + 1'b1;
		sync <= {sync[0], btn};
		prev <= sync[1];
		if (&pre || (sync[1] && !prev))
			ctr <= ctr + 1'b1;
	end

	assign leds = ctr;
endmodule

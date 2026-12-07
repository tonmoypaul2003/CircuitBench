`timescale 1ns/1ps
module alarm_clock_tb;
    reg clk = 0;
    reg reset = 0;
    reg enable = 1;
    wire [4:0] hours;
    wire [5:0] minutes, seconds;
    wire alarm;
    alarm_clock dut(clk, reset, enable, 5'd0, 6'd1, hours, minutes, seconds, alarm);

    always #5 clk = ~clk;

    initial begin
        $dumpfile("waves.vcd");
        $dumpvars(0, alarm_clock_tb);
        #1 reset = 1;
        #1 reset = 0;
        repeat (60) @(negedge clk);
        if (minutes !== 1 || seconds !== 0 || alarm !== 1)
            $fatal(1, "Alarm failed at 00:01:00");
        repeat (86340) @(negedge clk);
        if (hours !== 0 || minutes !== 0 || seconds !== 0 || alarm !== 0)
            $fatal(1, "Midnight rollover failed");
        $display("PASS: alarm and midnight rollover");
        $finish;
    end
endmodule

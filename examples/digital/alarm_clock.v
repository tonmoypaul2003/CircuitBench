module alarm_clock (
    input wire clk,
    input wire reset,
    input wire enable,
    input wire [4:0] alarm_hour,
    input wire [5:0] alarm_minute,
    output reg [4:0] hours,
    output reg [5:0] minutes,
    output reg [5:0] seconds,
    output wire alarm
);
    always @(posedge clk or posedge reset) begin
        if (reset) begin
            hours <= 0;
            minutes <= 0;
            seconds <= 0;
        end else if (enable) begin
            if (seconds == 59) begin
                seconds <= 0;
                if (minutes == 59) begin
                    minutes <= 0;
                    hours <= hours == 23 ? 0 : hours + 1;
                end else begin
                    minutes <= minutes + 1;
                end
            end else begin
                seconds <= seconds + 1;
            end
        end
    end
    assign alarm = hours == alarm_hour && minutes == alarm_minute && seconds == 0;
endmodule

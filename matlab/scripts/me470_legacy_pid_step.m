function [duty, integralNext, errorNow] = me470_legacy_pid_step(Tin, Tsp, season, integralPrev, previousError)
% ME470 baseline: fixed-gain, slowly updated discrete PID.
%
% Inputs:
%   Tin, Tsp      current/target indoor temperatures [deg C]
%   season        'summer' (cooling) or 'winter' (heating)
%   integralPrev  accumulated error [deg C * min]
%   previousError previous sampled control error [deg C]
%
% Outputs:
%   duty          normalized HVAC demand 0..1 (NOT compressor speed)
%   integralNext  integrator for next call [deg C * min]
%   errorNow      current control error [deg C]
%
% This controller is updated every 30 minutes by Python and has no weather
% forecast, occupancy feedforward, adaptation, or scheduled gain changes.
% Fixed gains are deliberately simple/untuned; not designed to be optimal.
% Python then quantizes duty into 5-minute ON/OFF availability periods.
%
% Gains are initial demonstrator settings: NOT identified/tuned on EnergyPlus.
Kp = 0.55;  % normalized HVAC demand per deg C
Ki = 0.008; % normalized HVAC demand per (deg C * min)
Kd = 0.40;  % normalized HVAC demand * min per deg C
sampleMinutes = 30.0;

if strcmpi(season, 'summer')
    errorNow = Tin - Tsp;  % positive means cooling needed
elseif strcmpi(season, 'winter')
    errorNow = Tsp - Tin;  % positive means heating needed
else
    error('Expected season summer or winter, got: %s', season);
end

% Basic bounded integrator (degree-C-minutes). A simple form of antiwindup.
integralNext = max(-40.0, min(40.0, integralPrev + errorNow * sampleMinutes));
derivative = (errorNow - previousError) / sampleMinutes;

rawDemand = Kp * errorNow + Ki * integralNext + Kd * derivative;
duty = max(0.0, min(1.0, rawDemand));
end


function [duty, integralNext, errorNow] = me470_legacy_pid_step(Tin, Tsp, season, integralPrev, previousError)

%% 1. Controller time step
sampleMinutes = 30.0;

%% 2. Seasonal controller settings
if strcmpi(season, 'summer')

    % Cooling: positive error means room is too hot.
    errorNow = Tin - Tsp;

    Kp = 0.80;
    Ki = 0.005;
    Kd = 1.00;

    % Nominal HVAC availability near the setpoint.
    baseDuty = 0.30;

elseif strcmpi(season, 'winter')

    % Heating: positive error means room is too cold.
    errorNow = Tsp - Tin;

    Kp = 0.75;
    Ki = 0.005;
    Kd = 1.00;

    baseDuty = 0.45;

else
    error('Expected season summer or winter, got: %s', season);
end

%% 3. Derivative term
% Responds to the rate of change in temperature error.
derivative = (errorNow - previousError) / sampleMinutes;

%% 4. Integral term
% Accumulate temperature error to reduce steady-state offset.
integralLimit = 100.0;

candidateIntegral = integralPrev + errorNow * sampleMinutes;

candidateIntegral = max( ...
    -integralLimit, ...
    min(integralLimit, candidateIntegral) ...
);

%% 5. Compute preliminary PID demand
rawCandidate = baseDuty ...
    + Kp * errorNow ...
    + Ki * candidateIntegral ...
    + Kd * derivative;

%% 6. Conditional integration anti-windup

if (rawCandidate > 1.0 && errorNow > 0) || ...
   (rawCandidate < 0.0 && errorNow < 0)

    integralNext = integralPrev;

else
    integralNext = candidateIntegral;

end

%% 7. Final PID demand
rawDemand = baseDuty ...
    + Kp * errorNow ...
    + Ki * integralNext ...
    + Kd * derivative;

%% 8. Limit output to available HVAC range
duty = max(0.0, min(1.0, rawDemand));

end

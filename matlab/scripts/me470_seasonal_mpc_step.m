function commandC = me470_seasonal_mpc_step(Tin, Tout, Tsp, occ, previousCommand, season)
% ME470 CONTINUOUS THERMOSTAT INTERFACE CHECK (NOT YET TRAINED MPC).
% Called every 5 min by tradeshow_simulation.py.
%
% The command is the EnergyPlus PTAC thermostat SETPOINT, in deg C,
% NOT an on/off availability command or compressor power.
%
% Temporary two-sided proportional supervisory law. It deliberately uses
% NO provisional, untrained HVAC dynamics. Replace with identified-model
% MPC after collecting system-identification data.
%
% Tout and occ remain in the function signature for API compatibility;
% they will be inputs to the trained predictor.

if strcmpi(season, 'summer')
    seasonMin = 22.0;
    seasonMax = 30.0;
elseif strcmpi(season, 'winter')
    seasonMin = 18.0;
    seasonMax = 24.0;
else
    error('Unknown season: %s', season);
end

% Keep the commanded thermostat setpoint within 1 degree of visitor target.
lo = max(seasonMin, Tsp - 1.0);
hi = min(seasonMax, Tsp + 1.0);
if lo > hi
    error('Setpoint %.2f C is outside permitted %s range', Tsp, season);
end

if ~isfinite(previousCommand) || previousCommand < lo || previousCommand > hi
    previousCommand = Tsp;
end

% For cooling: Tin > Tsp -> lower cooling setpoint -> more cooling.
% For heating: Tin < Tsp -> raise heating setpoint -> more heating.
% Both have the same signed feedback expression.
rawCommand = Tsp + 0.75 * (Tsp - Tin);
rawCommand = max(lo, min(hi, rawCommand));

% Limit change to 0.25 deg C per 5-min control interval for a smoother test.
step = max(-0.25, min(0.25, rawCommand - previousCommand));
commandC = max(lo, min(hi, previousCommand + step));
end
